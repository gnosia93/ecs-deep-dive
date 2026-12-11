# Lab 06 — 대규모 트래픽: 스케일아웃은 늦다. 그래서 무엇을 미리 해 두는가

**목표**
- 태스크 하나가 트래픽을 받기까지 걸리는 시간을 **단계별로 측정**하고, 어느 단계를 줄일 수 있는지 판단합니다.
- 오토스케일링을 **3단**(CPU 안전망 + 요청 수 + 예측)으로 설계합니다. 블루/그린 환경에서 `ALBRequestCountPerTarget` 이 깨지는 이유도 이해합니다.
- 스케일인, 배포, Spot 회수 때 요청을 잃지 않는 **그레이스풀 셧다운**과 502 의 원인을 정확히 이해합니다.
- 한도(서브넷 IP, 서비스·클러스터 한도, API 속도)를 설계 단계에서 반영합니다.

**소요**: 60분 · **도구**: k6 (선택: [설치](https://grafana.com/docs/k6/latest/set-up/install-k6/))

---

## 1. 스케일아웃 지연 분해

```
 트래픽 급증 ─▶ 지표 집계(1분) ─▶ 알람 평가(N 데이터포인트) ─▶ 스케일링 결정 ─▶ RunTask
   ─▶ [PROVISIONING] 용량 확보 + ENI 생성·연결
   ─▶ [PENDING]      이미지 pull (manifest → 레이어 다운로드 → 압축 해제)
   ─▶ [RUNNING]      컨테이너 시작 → 앱 초기화 → 컨테이너 헬스체크 startPeriod
   ─▶ ALB 타깃 등록 → healthy threshold × interval → 트래픽 수신
```

| 구간 | 대략적인 크기 | 줄이는 방법 |
|---|---|---|
| 지표 + 알람 | 1~3분 | 타깃 추적의 scale-out 알람은 3개 데이터포인트(약 3분)입니다. 더 빠른 반응이 필요하면 **예측 스케일링**이나 **스케줄 스케일링**으로 미리 늘립니다. 고해상도 지표가 필요하면 커스텀 지표와 step scaling 을 검토합니다 |
| PROVISIONING (ENI) | 수 초~수십 초 | 서브넷 IP 여유, Fargate 용량. 이 구간은 거의 제어할 수 없습니다 |
| 이미지 pull | **수 초~수 분** | 이미지를 작게(Lab 01), SOCI, zstd, 같은 리전 ECR + VPC 엔드포인트 |
| 앱 초기화 | 앱마다 다름 | JVM 은 CDS/AppCDS, 지연 초기화, 커넥션 풀 워밍 |
| ALB 헬스체크 | interval × healthy threshold | 이 워크샵: 10s × 2 = 20초. 기본값(30s × 5 = 150초)보다 훨씬 빠릅니다 |

### 측정
```bash
source scripts/env.sh
labs/06-large-scale-traffic/measure-startup.sh
```
```
task       capacity      az               provision+ENI image pull   start   total
3f9a1c2e4b FARGATE       ap-northeast-2a          12.3s       1.1s    0.6s   14.0s
...
```
Lab 01 의 `insecure` 이미지(310MB)로 같은 측정을 해 보면 image pull 구간이 크게 늘어납니다. 측정 결과는 [docs/measurements.md](../../docs/measurements.md) 에 정리했습니다.

## 2. 오토스케일링 3단 설계

| 단 | 정책 | 역할 | 이 워크샵 설정 |
|---|---|---|---|
| ① | 타깃 추적: `ECSServiceAverageCPUUtilization` | 어떤 부하 패턴이든 받쳐 주는 안전망 | 55%, scale-out 쿨다운 60s, scale-in 300s |
| ② | 타깃 추적: **요청 수 / 태스크 수 (metric math)** | 요청이 늘면 CPU 보다 먼저 반응 | 태스크당 분당 3,000건 (`-c requestsPerTaskPerMinute`) |
| ③ | **예측 스케일링** | 매일 반복되는 피크를 미리 준비 | `ForecastOnly` 로 시작 → 예측이 맞으면 `ForecastAndScale` |

여러 정책이 동시에 있으면 Application Auto Scaling 은 **가장 큰 용량을 요구하는 정책**을 따릅니다(scale-out 은 OR, scale-in 은 모든 정책이 동의해야 함).

### 왜 `ALBRequestCountPerTarget` 을 쓰지 않았나
이 미리 정의된 지표는 **타깃 그룹** 차원을 가집니다. 블루/그린 배포가 끝나면 운영 트래픽이 blue 에서 green 타깃 그룹으로 넘어가는데, 스케일링 정책은 여전히 처음 지정한 타깃 그룹을 봅니다. 그러면 지표가 0 이 되고 **스케일인이 시작됩니다.**
그래서 ALB 전체 `RequestCount` 를 `RunningTaskCount` 로 나눈 값을 직접 계산합니다.
```ts
metrics: [
  { id: 'req',   metricStat: { metric: { namespace: 'AWS/ApplicationELB', metricName: 'RequestCount', dimensions: [LoadBalancer] }, stat: 'Sum' } },
  { id: 'tasks', metricStat: { metric: { namespace: 'ECS/ContainerInsights', metricName: 'RunningTaskCount', dimensions: [Cluster, Service] }, stat: 'Average' } },
  { id: 'rpt',   expression: 'IF(tasks > 0, req / tasks, req)', returnData: true },
]
```
> **실측 함정**: 처음에는 0으로 나누지 않으려고 `req / MAX([tasks, 1])` 을 썼는데, 배포 시점에 `Unsupported operand type(s) for MAX` 로 실패했습니다. 타깃 추적의 metric math 에서는 배열 함수 대신 `IF` 같은 스칼라 연산을 쓰세요. `cdk/test` 에 이 실수를 막는 테스트가 있습니다.

### 실측: 반응 6분, 그리고 과잉 확장 (3 → 7 → 17)
ab 로 약 343 rps(동시 12, 8분)를 걸었을 때의 기록입니다. 목표는 태스크당 분당 3,000건, 시작은 3개 태스크입니다.

| 시각 (UTC) | 분당 요청 | RunningTaskCount | 태스크당 | 일어난 일 |
|---|---|---|---|---|
| 19:59:43 | — | 3 | — | 부하 시작 |
| 20:00 ~ 20:04 | 17k ~ 25k | 3 | 5,500 ~ 8,300 | 목표 초과. 알람은 3 데이터포인트 + 지표 수집 지연을 기다림 |
| **20:05:50** | 19.7k | 3 | 6,554 | **첫 스케일아웃 3 → 7** (부하 시작 후 약 6분). 계산: 3 × 6,554 / 3,000 ≈ 7 ✔ |
| 20:06 | 17.6k | **3** (아직) | 5,876 | 새 태스크가 떴지만 분모가 늦게 반영 |
| **20:08:50** | — | 7 | — | **두 번째 스케일아웃 7 → 17**. 계산: 현재 7 × (늦은 분모로 계산된) 5,876 / 3,000 ≈ 14 ~ 17 ✘ 과잉 |

두 가지를 배울 수 있습니다.
1. **반응은 생각보다 느리다.** 부하가 튄 뒤 첫 결정까지 약 6분, 태스크가 트래픽을 받기까지(1절, 약 1분 + 헬스체크) 더하면 7분 이상입니다. 그 사이는 이미 떠 있는 태스크가 버텨야 합니다. 이 실험에서는 3개 태스크가 343 rps 를 p99 56ms, 오류 0 으로 버텼습니다(가벼운 앱이기 때문입니다).
2. **"지표 ÷ 태스크 수" 정책은 분모가 늦으면 이중으로 센다.** 타깃 추적은 "용량을 늘리면 지표가 비례해서 줄어든다"고 가정하고 *현재 용량 × 지표/목표* 로 계산합니다. 분모(Container Insights `RunningTaskCount`)가 1~3분 늦게 따라오면, 이미 늘린 용량에 옛 지표를 곱해 또 늘립니다. 그래서 이 정책의 scale-out 쿨다운을 30초에서 **240초**로 늘렸습니다. 쿨다운 동안은 직전에 늘린 용량이 다음 계산에 포함되기 때문입니다. (조치 후 재측정은 아직 하지 않았습니다. 실습에서 직접 비교해 보세요.)

> 과잉 확장은 비용 문제일 뿐 장애는 아닙니다. 하지만 `maxCapacity`, 서브넷 IP, Fargate vCPU 할당량을 한 번에 소진할 수 있으므로 상한을 반드시 두세요.

### 예측 스케일링 관찰
```bash
aws application-autoscaling get-predictive-scaling-forecast \
  --service-namespace ecs --resource-id service/$CLUSTER/$API_SERVICE \
  --scalable-dimension ecs:service:DesiredCount --policy-name ecsdd-api-predictive \
  --start-time $(date -u +%FT%TZ) --end-time $(date -u -v+1d +%FT%TZ 2>/dev/null || date -u -d '+1 day' +%FT%TZ)
```
예측에는 최소 24시간의 이력이 필요합니다. 워크샵 당일에는 결과가 비어 있는 것이 정상입니다. 운영에서는 2주 이상 이력을 쌓은 뒤 판단하세요.

## 3. 부하 실험

터미널 두 개를 엽니다.
```bash
# 터미널 1: 스케일링 관찰
labs/06-large-scale-traffic/watch-scaling.sh
# 터미널 2: 스파이크 (20 → 400 rps, 8분 유지)
k6 run -e BASE_URL=$ALB_URL -e PEAK_RPS=400 labs/06-large-scale-traffic/k6/spike.js
```

관찰할 것:
1. 급증 후 **첫 스케일아웃까지 걸린 시간**과, 그 사이의 p99 지연·오류율
2. ② 요청 수 정책과 ① CPU 정책 중 어느 쪽이 먼저 발동하는지 (`describe-scaling-activities` 의 Description)
3. 램프다운 뒤 태스크 수가 바로 줄지 않는 이유 (scale-in 쿨다운 300s + 알람 15 데이터포인트)
4. 대시보드 `ecsdd-overview` 의 "Running tasks" 와 "Latency"

![dashboard](../../docs/images/console-cloudwatch-dashboard.png)

> **base 용량의 가치**: 스케일아웃이 따라잡기까지 몇 분 동안은 *이미 떠 있는 태스크*가 트래픽을 감당해야 합니다. `minCapacity` 는 평균이 아니라 **예상 순간 피크 ÷ 반응 시간 동안 버틸 수 있는 태스크당 처리량**으로 정합니다.

## 4. 용량 전략: Fargate + Fargate Spot
```bash
cd cdk && npx cdk deploy EcsDd-Service -c useSpot=true --require-approval never
```
```ts
[{ capacityProvider: 'FARGATE', base: 2, weight: 1 },
 { capacityProvider: 'FARGATE_SPOT', weight: 3 }]
```
- `base: 2`: 처음 2개는 항상 On-Demand 로 띄웁니다. Spot 이 한꺼번에 회수돼도 서비스는 살아 있습니다.
- 그 이후는 On-Demand 1 : Spot 3 비율로 배치합니다.
- Spot 회수 시에는 **2분 전 경고**와 함께 태스크에 SIGTERM 이 갑니다. 앱의 그레이스풀 셧다운(5절)이 그대로 적용되므로 따로 처리할 것이 없습니다. 대신 `stopTimeout` 은 120초를 넘을 수 없습니다.
- Spot 용량이 부족하면 Spot 태스크는 PROVISIONING 에서 대기합니다. 이때 On-Demand 로 자동 전환되지는 **않습니다.** 그래서 base 가 중요합니다.

## 5. 그레이스풀 셧다운과 502

태스크가 내려갈 때(스케일인, 배포, Spot 회수) 일어나는 순서는 다음과 같습니다.
```
1. ECS: 태스크를 DEACTIVATING 으로 → ALB 타깃 그룹에서 deregister 시작
2. ALB: 새 요청을 이 타깃으로 보내지 않음. 진행 중 연결은 deregistration_delay(30s) 동안 유지
3. ECS: 대기 후 STOPPING → 컨테이너에 SIGTERM
4. 앱: /healthz 503 (Service Connect 등 다른 경로도 빠지도록) → PRE_STOP_DELAY(5s) → 진행 중 요청 완료 → 종료
5. ECS: stopTimeout(45s) 이 지나도 살아 있으면 SIGKILL
```

| 설정 | 값 | 맞춰야 하는 관계 |
|---|---|---|
| ALB `deregistration_delay` | 30s | 가장 긴 정상 요청 시간보다 길게. 기본 300s 는 배포·스케일인을 5분씩 늦춥니다 |
| 앱 `PRE_STOP_DELAY` | 5s | 다른 클라이언트(Service Connect)의 엔드포인트 목록이 갱신될 시간 |
| 앱 `SHUTDOWN_TIMEOUT` | 30s | `stopTimeout` 보다 짧게 |
| `stopTimeout` | 45s | Fargate 최대 120s |
| 앱 HTTP `IdleTimeout` | **75s** | **ALB idle timeout(60s)보다 길게** |

### 502 의 가장 흔한 원인: keep-alive 타임아웃 역전
ALB 는 타깃과의 연결을 재사용합니다. 앱의 keep-alive 타임아웃이 ALB 보다 짧으면, 앱이 막 닫은 연결에 ALB 가 요청을 보내게 되고 그 요청은 **502** 가 됩니다. 트래픽이 많을수록 자주 납니다. Node.js(`server.keepAliveTimeout` 기본 5s), Gunicorn(`--keep-alive` 기본 2s) 같은 기본값이 대표적인 원인입니다. 이 앱은 `IdleTimeout: 75s` 로 설정했습니다.

### 확인 실험
부하를 거는 동안 서비스를 강제로 재배포해서 오류가 0 인지 확인합니다.
```bash
k6 run -e BASE_URL=$ALB_URL -e PEAK_RPS=100 labs/06-large-scale-traffic/k6/spike.js &
aws ecs update-service --cluster $CLUSTER --service $BACKEND_SERVICE --force-new-deployment >/dev/null
```

## 6. 한도와 설계

| 항목 | 값 (기본) | 설계 포인트 |
|---|---|---|
| 서브넷 IP | `/19` × 3AZ = 약 24,500 | awsvpc 는 태스크마다 IP 1개. 최대 태스크 수 × 2(배포 중 200%) 이상 확보 |
| 서비스당 태스크 | 5,000 | 넘으면 서비스를 샤딩(셀 아키텍처, Smartsheet 사례) |
| 클러스터당 서비스 | 5,000 | |
| 서비스당 타깃 그룹 | 5 (상향 불가) | 아임웹 사례 |
| Fargate 동시 vCPU | 계정·리전별 할당량 | 피크 × 배포 중 200% 기준으로 미리 상향 요청 |
| 태스크 시작 속도 | 서비스별·계정별 속도 제한 있음 | 수천 개를 한꺼번에 띄우는 시나리오는 사전 부하 테스트 필수 |
| ALB 용량 | 자동 확장, 급격한 증가에는 시간이 걸림 | 예정된 이벤트는 **LCU 예약**(Capacity Unit Reservation)으로 미리 확보 |

> 정확한 한도는 [Service Quotas](https://console.aws.amazon.com/servicequotas/) 콘솔에서 계정별로 확인하세요. 값은 바뀔 수 있습니다.

## 7. 토론 질문
1. 오늘 저녁 8시에 평소의 10배 트래픽이 예정돼 있습니다. 무엇을 하겠습니까? → 스케줄로 `minCapacity` 를 미리 올리고, ALB LCU 를 예약하고, Fargate vCPU 할당량을 확인하고, 이미지 pull 경로(엔드포인트)가 병목이 아닌지 확인합니다.
2. CPU 55% 목표는 너무 낮지 않나요? → 스케일아웃 반응 시간(약 3분) 동안 늘어날 부하를 받아낼 여유입니다. 반응 시간이 짧아질수록 목표를 올릴 수 있습니다.
3. Go 1.25 부터 GOMAXPROCS 가 컨테이너 CPU 한도를 자동으로 따릅니다. 이전 버전이나 다른 런타임에서는 어떤 문제가 있었나요? → 태스크는 1 vCPU 인데 호스트 코어 수만큼 스레드를 만들어 CPU 스로틀링과 지연 급증이 생겼습니다. JVM 은 `-XX:ActiveProcessorCount`, Node 는 `UV_THREADPOOL_SIZE` 를 확인하세요. (실측: 0.5 vCPU 태스크에서 Go 1.25 의 GOMAXPROCS 는 2 였습니다. 최솟값이 2 이기 때문입니다. 대시보드의 `gomaxprocs` 값을 확인해 보세요.)

> **현장 사례**: OrderServ(G8)는 대형 이미지 때문에 Fargate 태스크가 healthy 가 되기까지 5~7분이 걸려 EC2 Warm Pool 로 옮겼습니다. TVING(K3)은 jlink 경량화로 투입 속도를 65% 개선하고 스케줄 스케일링을 함께 씁니다. AB180(K1)은 scale-in 15분 대기 문제를 다뤘습니다. [docs/case-studies.md](../../docs/case-studies.md)
