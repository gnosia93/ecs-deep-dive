# Lab 08 — 관측성: 들어가지 않고 진단한다

**목표**
- 컨테이너 로그인을 막은 대신(Lab 03), **밖에서 보는 것만으로** 장애를 진단할 수 있는 관측성을 갖춥니다.
- Container Insights enhanced 의 태스크 단위 지표, 구조화 로그 + Logs Insights, 접속기록 쿼리를 다룹니다.
- 대규모 트래픽에서 로그 때문에 앱이 멈추지 않도록 하는 로그 드라이버 설정(non-blocking)과 FireLens 를 이해합니다.

**소요**: 25분

---

## 1. 세 가지 신호

| 신호 | 이 워크샵 구현 | 답해 주는 질문 |
|---|---|---|
| 지표 | ALB(요청, 5xx, 지연 p50/p99), Container Insights enhanced(태스크·컨테이너 CPU/메모리/네트워크/재시작), Service Connect 프록시 지표 | 지금 나빠지고 있는가? 어디서? |
| 로그 | 앱이 JSON 한 줄로 남기는 `access` 로그(사용자, IP, 경로, 상태, 지연, **버전/색상/태스크/AZ**) | 누가 무엇을 했고 무엇이 실패했는가? |
| 이벤트 | ECS 서비스 이벤트, 태스크 상태 변경(EventBridge), 배포 수명주기 | 무엇이 바뀌었는가? |

> 로그 한 줄마다 `version`, `color`, `task_id`, `az` 를 넣는 것이 핵심입니다. 그래야 "새 버전에서만 오류가 난다", "특정 AZ 의 태스크만 느리다" 를 쿼리 하나로 찾을 수 있습니다.

## 2. 대시보드 `ecsdd-overview`
CDK 가 만든 대시보드입니다(`cdk/lib/service-stack.ts`).
- ALB 요청 수 / 5xx 비율(롤백 기준선 5%) / p50·p99 지연
- 서비스별 실행 태스크 수, CPU, 메모리 (Container Insights)
- **버전·색상별 요청 수와 p99** (Logs Insights 위젯) → 블루/그린 중에 두 버전을 나란히 비교

![dashboard](../../docs/images/console-cloudwatch-dashboard.png)

실측 대시보드 읽기(서울, 1시간):
- **Running tasks** 가 3 → 6 → 3 으로 세 번 계단을 그립니다. 블루/그린·카나리 배포마다 green 태스크가 같은 수만큼 떴다가 bake 후 blue 가 정리된 흔적입니다.
- **Target 5xx rate** 의 19:35 스파이크(약 28%)는 Lab 07 3.2 불량 릴리스입니다. 운영 트래픽은 영향이 없었지만 ALB 전체 지표라 테스트 리스너 오류가 섞였습니다(Lab 07 함정 6).
- 19:50 의 요청·CPU 급증은 Lab 09 FIS 실험 중 걸어 둔 부하(ab, 동시 10, 약 240 rps)입니다. 이때 api 태스크 30% 를 종료했지만 5xx 는 0 이었습니다.

> 이 그림은 콘솔 캡처가 아니라 `tools/screenshots/render_dashboard.py` 가 `GetMetricWidgetImage` API 로 위젯을 렌더링해 합친 것입니다. 헤드리스 브라우저에서는 콘솔 그래프가 그려지지 않는 경우가 있습니다.

## 3. Logs Insights 쿼리
CDK 가 저장된 쿼리 두 개를 만들어 둡니다(콘솔 → Logs Insights → 저장된 쿼리).

```sql
-- ecsdd/5xx-by-task : 오류가 특정 태스크/버전/AZ 에 몰려 있는가
filter msg = "access" and status >= 500
| stats count(*) as errors by task_id, version, az
| sort errors desc
```

```sql
-- ecsdd/접속기록-ISMS-P-2.9.4 : 누가, 언제, 어디서, 무엇을
fields @timestamp, user, client_ip, method, path, status, task_id
| filter msg = "access"
| sort @timestamp desc
| limit 1000
```

```sql
-- 지연 분포를 버전별로 (Canary 중 비교)
filter msg = "access" and path = "/api/chain"
| stats pct(duration_ms, 50) as p50, pct(duration_ms, 99) as p99, count(*) as n by version, bin(1m)
```

## 4. 로그 드라이버: blocking vs non-blocking

| 모드 | 동작 | 위험 |
|---|---|---|
| `blocking` | 로그 전송이 막히면 앱의 stdout write 도 막힘 | CloudWatch 스로틀링이나 지연이 생기면 **앱 전체가 멈춤** |
| `non-blocking` + `max-buffer-size` | 메모리 버퍼에 쌓고, 넘치면 버림 | 버퍼를 넘으면 로그 유실 (앱은 계속 동작) |

이 워크샵은 `non-blocking` + 25MiB 버퍼를 씁니다. 가용성을 우선하는 선택입니다. **접속기록처럼 유실되면 안 되는 로그**는 다음 중 하나를 쓰세요.
- FireLens(Fluent Bit) 사이드카 + 파일 버퍼(스토리지 버퍼)
- 앱이 직접 Kinesis Data Firehose 나 SQS 로 전송(재시도 포함)

## 5. FireLens
```bash
cd cdk && npx cdk deploy EcsDd-Service -c useFireLens=true --require-approval never
```
- 사이드카 이미지는 Lab 04 에서 승인한 `approved/aws-observability/aws-for-fluent-bit:stable` 입니다. 인터넷이 없는 VPC 에서도 뜹니다.
- 사이드카에는 **컨테이너 재시작 정책**(`enableRestartPolicy`)이 켜져 있습니다. Fluent Bit 이 죽어도 태스크 전체를 다시 띄우지 않고 그 컨테이너만 재시작합니다.
- `enableECSLogMetadata: true` 로 클러스터, 태스크 ARN, 태스크 정의 같은 메타데이터가 로그에 자동으로 붙습니다.

## 6. 크래시 증거 보존
중지된 태스크의 정보(`stoppedReason`, 종료 코드)는 **약 1시간 뒤** API 에서 사라집니다. 태스크 상태 변경 이벤트를 EventBridge 로 받아 로그 그룹에 보관하세요.
```bash
aws events put-rule --name ecsdd-task-stopped --event-pattern '{"source":["aws.ecs"],"detail-type":["ECS Task State Change"],"detail":{"lastStatus":["STOPPED"]}}'
# 대상: CloudWatch Logs 로그 그룹 (보존 90일 이상)
```

## 7. 토론 질문
1. 접속기록(2.9.4)의 필수 항목 중 컨테이너 플랫폼이 채울 수 없는 것은 무엇인가요? → "처리한 정보주체"와 "수행 업무"는 애플리케이션만 알 수 있습니다. 앱의 로깅 요구사항으로 명시해야 합니다.
2. 월 1회 접속기록 점검(2.9.5)을 자동화하려면? → 저장된 쿼리 + EventBridge Scheduler + Lambda 로 이상 패턴(야간 대량 조회, 권한 밖 접근)을 뽑아 보고서로 만듭니다.

> **현장 사례**: OrderServ(G8)는 awslogs 버퍼 유실, 중지된 태스크 메타데이터 1시간 보존, 임시 스토리지 소실 문제를 FireLens, EventBridge 90일 보존, EFS 로 해결했습니다. Vanguard(G9)는 X-Ray 커스텀 어노테이션과 P50/P95 SLO 대시보드를 만들었습니다. [docs/case-studies.md](../../docs/case-studies.md)
