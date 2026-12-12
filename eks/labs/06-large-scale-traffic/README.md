# Lab 06 — 대규모 트래픽 (EKS)

> ECS 판: [ecs/labs/06-large-scale-traffic](../../../ecs/labs/06-large-scale-traffic/README.md) — 실측: ENI ~25초, pull 1.6초, 시작 24~38초, 3→7→17 과잉 확장

## 배울 것

- 스케일아웃이 **두 단계**(파드 → 노드)라는 것: HPA 가 파드를 늘리고, 자리가 없으면 Auto Mode 가 노드를 늘린다
- 기동 시간 분해(measure-pod-startup.sh)
- 요청 수 기준 스케일링은 HPA 기본 기능에 없다 → KEDA
- 노드 정리(consolidation)·노드 교체가 트래픽을 끊지 않게: PDB, preStop, 등록 해제 지연

## 1. ECS 와 EKS 의 스케일링 비교

| | ECS Fargate | EKS Auto Mode |
|---|---|---|
| 확장 단위 | 태스크 하나 = 마이크로 VM 하나 | 파드는 이미 있는 노드에 빽빽하게. 노드가 모자라면 노드 추가 |
| 가장 느린 단계 | ENI 붙이기 + Fargate 용량 확보 | **새 노드가 필요할 때**: EC2 기동 + 노드 등록(수십 초). 자리 있으면 수 초 |
| CPU 기준 | 대상 추적 | HPA `averageUtilization` |
| 요청 수 기준 | `ALBRequestCountPerTarget` | **KEDA** aws-cloudwatch 스케일러 (`k8s/examples/keda-alb-requests.yaml`) |
| 예측 스케일링 | 예측 스케일링 정책 | 기본 없음. KEDA cron 스케일러로 시간대별 최소값, 또는 노드 미리 띄우기(낮은 우선순위 "자리 맡기" 파드) |
| 용량 비용 | Fargate Spot | NodePool `karpenter.sh/capacity-type: spot` + 중단 대비 PDB |

## 2. 기동 시간 분해

```bash
labs/06-large-scale-traffic/measure-pod-startup.sh 12
```

출력 예시(열 의미):

```
파드                       노드                   새노드  스케줄  노드준비  pull  시작  Ready
api-7c9...                 i-0ab...                          0s        -   1.2s    3s     6s
api-7c9...                 i-0cd...                  Y       0s      41s   1.4s   45s    48s
```

- **새노드 Y**: Auto Mode 가 NodeClaim 을 만들고 EC2 가 뜨기를 기다린 파드. 대부분이 이 시간입니다.
- 줄이는 방법: ① 노드를 조금 여유 있게(낮은 우선순위의 "자리 맡기" 파드가 자리를 차지하고 있다가 진짜 파드가 오면 밀려남) ② 이미지 작게(distroless, 이미 적용) ③ HPA `scaleUp` 정책을 공격적으로(이미 100%/30초)

실측(2026-12-12, c7g.large):

| 경우 | 파드 | Ready 까지 |
|---|---|---|
| 기존 노드에 자리 있음 (3→12) | 9개 | 중앙값 3초 |
| 새 노드 필요 (12→40) | 28개 | 중앙값 31초 (노드 준비 18~27초, 이미지 ≤1초) |

ECS Fargate 의 태스크 시작 24~38초와 비슷합니다. 차이는 **자리가 있으면 3초**라는 점 — 노드 여유분이 곧 확장 속도입니다.

### 함정: 줄일 때는 AZ 분산을 지키지 않는다 (실측)

40 → 3 으로 줄였더니 api 가 2b 1개, 2c 2개, **2a 0개**로 남았습니다. 토폴로지 분산은 "새로 놓을 때"만 적용되고, 축소할 때 어느 파드를 지울지는 분산을 보지 않습니다. 이 상태에서 Lab 09 의 2a 차단 실험은 아무 영향이 없어 보였습니다(가짜 안심). 대책: 축소 후 `rollout restart`, 또는 descheduler 의 `RemovePodsViolatingTopologySpreadConstraint`.

비슷한 것으로, 배포(롤링) 중에는 이전 버전 파드까지 분산 계산에 들어가 쏠림이 생깁니다(실측 2a:2, 2b:1, 2c:0) → `matchLabelKeys: ["pod-template-hash"]` 로 해결(매니페스트에 반영).

### 함정: 첫 배포에서 전부 한 AZ 에 놓인다 (재배포에서 실측)

재배포에서는 api 3개·backend 2개가 **모두 2b 의 노드 하나**에 놓였습니다. Auto Mode 가 shop 노드를 3개 AZ 에 주문했지만 2b 노드가 몇 초 먼저 Ready 가 됐고, 스케줄러는 토폴로지 분산을 **"지금 노드가 있는 AZ" 만으로** 계산해서 한 AZ 에 다 놓아도 skew 0 이라고 판단했습니다. `DoNotSchedule` 이어도 막지 못합니다.

대책: `minDomains: 3`. AZ 가 3개 미만으로 보이면 없는 AZ 를 "파드 0개"로 세므로, AZ 마다 하나씩 놓고 나머지는 다른 AZ 노드가 뜰 때까지 Pending 으로 기다립니다. 매니페스트에 반영한 뒤 다시 배포하자 api 가 2a·2b·2c 에 하나씩 놓였습니다.

## 3. 무중단을 위한 4종 세트

| 장치 | 설정 | 막는 것 |
|---|---|---|
| `preStop.sleep: 15` | 파드 스펙 | 종료 신호 직후에도 ALB 가 아직 그 파드로 보내는 요청 → 502 |
| `deregistration_delay=10` | Ingress 주석 | ALB 가 등록 해제를 너무 오래 기다리며 배포가 느려지는 것 |
| PDB `maxUnavailable: 1` | availability.yaml | 노드 정리·교체 때 한꺼번에 여러 파드가 빠지는 것 |
| `topologySpreadConstraints` (AZ 필수) | 파드 스펙 | 한 AZ 에 몰렸다가 그 AZ 장애로 전멸 |

ECS 는 이 중 앞의 두 개만 신경 쓰면 됐습니다. EKS 는 **노드가 수시로 바뀐다**(Auto Mode 정리 + 최대 21일 교체)는 점 때문에 PDB 가 필수입니다.

## 4. 함정

| 증상 | 원인 |
|---|---|
| HPA 가 `<unknown>/50%` | metrics-server 가 없음(ClusterStack 이 애드온으로 설치) 또는 파드에 `requests.cpu` 없음 |
| 확장 중 일부 파드가 계속 Pending | NodePool `limits.cpu: 64` 도달, 또는 AZ 분산 `DoNotSchedule` 인데 한 AZ 에 노드를 못 띄움 |
| 노드 정리 때마다 짧은 5xx | PDB 없음 또는 preStop 이 등록 해제보다 짧음 |
| GOMAXPROCS 가 노드 CPU 수로 잡힘 | Go 1.25 미만 또는 CPU 한도 없음. 매니페스트가 `GOMAXPROCS` 를 한도에서 주입 |
