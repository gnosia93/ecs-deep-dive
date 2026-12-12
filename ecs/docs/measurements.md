# 실측 기록

서울 리전(ap-northeast-2)에 이 저장소의 스택을 실제로 배포해서 잰 값입니다. 환경과 시점에 따라 달라지므로 **직접 다시 재 보는 것**이 실습의 일부입니다.

- 측정일: 2026-12-11 ~ 12 (UTC)
- 계정: 워크샵 전용 계정, Fargate ARM64(Graviton), api·backend 모두 0.5 vCPU / 1 GiB
- 네트워크: NAT 없음, VPC 엔드포인트 경유

## Lab 01 — 이미지

| 이미지 | 기반 | 플랫폼 | 압축 크기 (ECR) | 빌드 시간 | 취약점 (BASIC) |
|---|---|---|---|---|---|
| `ecsdd/app:v1` | distroless/static:nonroot | arm64 + amd64 index | arm64 4.07 MB / amd64 4.41 MB | 52 s (캐시 없음) | 0 |
| `ecsdd/app:v2` | 같음 | 같음 | 같음 | 6 s (캐시) | 0 |
| `ecsdd/app:insecure` | golang 전체 + curl/jq, root | arm64 | 309,953,601 B (≈ 310 MB) | 44 s | — |

- 크기 비율: 약 70배
- 로컬 실행(`docker run --read-only --cap-drop ALL`): uid 65532, rootfs 쓰기 불가, `/bin/sh` 없음, 헬스체크 exit 0, SIGTERM → `/healthz` 503 → 5초 뒤 정상 종료. 압축 해제 크기 17.8 MB.

## Lab 03 — 로그인 차단 검증 (`verify-blocked.sh`)

| 검사 | 결과 |
|---|---|
| service.enableExecuteCommand | false → BLOCKED |
| ExecuteCommandAgent 주입 | 없음 → BLOCKED |
| 실제 execute-command | InvalidParameterException → BLOCKED |
| 이미지 셸 | `/bin/sh` 없음 → BLOCKED |
| 태스크 정의 린트 | PASS (error 0, info 1: 다이제스트 고정 권장) |
| 호출자 IAM 시뮬레이션 | **OPEN** — 관리자 IAM 사용자에 `ecsdd-deny-ecs-exec` 미부착 (의도된 교육 포인트) |

## Lab 04 — 반입 파이프라인

| 대상 | 한도 | 결과 |
|---|---|---|
| `public.ecr.aws/aws-observability/aws-for-fluent-bit:stable` | HIGH ≤ 5 | REJECTED (플랫폼당 HIGH 10) |
| 같음 | HIGH ≤ 10 (기본) | APPROVED → `approved/aws-observability/aws-for-fluent-bit:stable` (manifest list + 2 플랫폼) |

초기 구현은 플랫폼 수치를 합산해 HIGH 20 으로 거부했습니다. 실행되는 것은 플랫폼 하나이므로 **플랫폼별 최대값**이 맞습니다.

## Lab 05 — Service Connect

api → backend 10회 호출: backend 태스크 2개(2b, 2c)에 교대로 분산. 첫 호출 37–39 ms(연결 수립), 이후 2–5 ms.

## Lab 06 — 태스크 기동 시간 분해 (`measure-startup.sh`)

| 태스크 | AZ | provision + ENI | image pull | container start | total |
|---|---|---|---|---|---|
| api 1547… | 2b | 24.5 s | 1.6 s | 38.7 s | 64.8 s |
| api 50ba… | 2c | 23.3 s | 1.7 s | 24.0 s | 49.0 s |
| api e5b8… | 2a | 25.8 s | 1.6 s | 30.5 s | 57.8 s |
| backend 3c6f… | 2c | 25.4 s | 1.5 s | 28.2 s | 55.2 s |
| backend 945e… | 2b | 29.9 s | 1.5 s | 35.0 s | 66.4 s |

해석:
- 4 MB 이미지라 pull 은 2초 미만. 남은 시간의 대부분은 ENI 연결과 **컨테이너 시작 구간**(Service Connect 프록시 컨테이너가 먼저 준비되어야 함)입니다.
- 여기에 ALB 헬스체크(10 s × 2)와 타깃 추적 알람 평가(약 3분)가 더해집니다. 트래픽 급증부터 새 태스크가 요청을 받기까지 **4~5분**으로 잡으세요.
- 측정 대상은 스택 최초 생성 때의 태스크입니다. 스케일아웃 때 다시 재면 이미지 캐시가 없으므로 비슷하거나 조금 깁니다.

### 오토스케일링 반응 (ab 약 343 rps, 8분, 시작 3 태스크, 목표 태스크당 분당 3,000)
- 첫 스케일아웃: 부하 시작 후 **6분 7초**(3 → 7, 요청 수 정책)
- 두 번째: 3분 뒤 **7 → 17** — 분모(RunningTaskCount) 지연에 따른 과잉 확장. 요청 수 정책 scale-out 쿨다운 30s → 240s 로 조치(재측정 전)
- 부하 동안 164,839 요청, 연결·수신 오류 0, 비-2xx 0, p50 27 ms, p99 56 ms

## Lab 07 — 네이티브 Blue/Green 에서 실제로 겪은 실패

| 순서 | 증상 | 원인 | 조치 |
|---|---|---|---|
| 1 | 스택 생성 `No rollback candidate was found` | 첫 태스크가 실행 역할 DefaultPolicy 생성 전에 기동 → 시크릿 AccessDenied | `service.node.addDependency(executionRole)` |
| 1b | 1을 고친 뒤에도 같은 오류 (api 태스크가 하나도 안 뜸) | 훅 호출 역할(CDK 가 지연 생성)의 `lambda:InvokeFunction` 정책이 서비스보다 늦게 생성 + 게이트에 `ecs:DescribeTaskDefinition` 권한 누락 | 훅 역할을 직접 만들어 `role:` 로 전달 + 서비스 의존성, 권한 추가 |
| 2 | 모든 배포가 PRE_SCALE_UP 에서 FAILED (`verdicts: []`) | PRE_SCALE_UP 에서는 `containerImages` 가 null | 태스크 정의 이미지 → ECR 에서 다이제스트 해석 |
| 3 | 게이트 `ScanNotFoundException` | index 다이제스트로 스캔 조회 | 플랫폼별 manifest 로 풀어서 확인 |
| 4 | 훅이 FAILED 를 내면 CFN 은 `UPDATE_FAILED` | CFN 은 ECS 롤백을 실패로 본다 | 정상 동작. `statusReason` 으로 확인 |
| 5 | 다음 업데이트가 `IAM trust relationship ... misconfigured` 로 멈춤 | 4의 스택 롤백이 새로 만든 ECS 인프라 역할(GreenRole)을 삭제했는데 ECS 서비스 리비전은 그 ARN 을 참조 | 업데이트 취소 → 스택 삭제 → BLUE_GREEN 으로 재생성 |

2번은 게이트가 fail closed 로 설계된 대로 동작한 결과입니다. 운영 트래픽에는 영향이 없었습니다(롤백 시점에 green 태스크는 하나도 뜨지 않았음).

## 참고 — GOMAXPROCS
0.5 vCPU 태스크에서 앱이 보고한 `gomaxprocs` 는 **2** 였습니다. Go 1.25 의 컨테이너 인식 GOMAXPROCS 는 CPU 한도를 반올림하되 **최솟값을 2** 로 둡니다(호스트 코어가 2 이상일 때). 호스트 코어 수(수십 개)를 그대로 쓰던 이전 동작보다는 훨씬 낫지만, 0.25/0.5 vCPU 처럼 작은 태스크에서는 여전히 한도보다 큰 값입니다. 지연에 민감한 서비스라면 `GOMAXPROCS` 를 직접 지정하는 것도 고려하세요.
