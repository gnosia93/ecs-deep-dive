# 측정 기록 (EKS)

## 로컬 kind 시험 — 2026-12-12, 쿠버네티스 1.37.0 (kindest/node v1.37.0)

`tools/local-policy-test/run.sh` (`CHECK_FILTERS=1`)

### 승인 정책·PSA·RBAC: 22/22 통과

| 시험 | 기대 | 결과 | 거부한 주체 |
|---|---|---|---|
| 하드닝된 Deployment 의 파드 생성 | 허용 | 허용 | — |
| 태그 이미지 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| 다른 레지스트리 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| 쓰기 가능한 루트 파일시스템 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| 토큰 자동 마운트 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| 메모리 한도 없음 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| FIS 서비스 계정 도용 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| root / hostPath / hostNetwork / capability 추가 | 거부 | 거부 | PSA restricted (파드 단계) |
| 관리자 exec / attach / port-forward / debug / nodes-proxy | 거부 | 거부 | VAP `eksdd-deny-interactive-access` |
| 배포 담당 exec / Secret 조회 / NetworkPolicy 삭제 | 거부 | 거부 | RBAC |
| 배포 담당 Deployment 수정 | 허용 | 허용 | — |
| break-glass exec | 정책 통과 | 통과 (pause 이미지라 실행만 실패) | — |
| break-glass 다른 네임스페이스 | 거부 | 거부 | RBAC |

추가로 확인한 동작: PSA 는 `runAsUser: 0` Deployment 를 **경고만 하고 받아들인 뒤** ReplicaSet 의 파드 생성을 거부했다(`FailedCreate` 이벤트).

### 감사 로그 → CloudWatch 지표 필터: 8/8 통과

| 탐지 | 잡음 | 오탐 | 실제 응답 코드 |
|---|---|---|---|
| PodExec | 6/6 | 0/30 | 403, 101 |
| PodAttachOrPortForward | 4/4 | 0/30 | 403 |
| EphemeralContainer | 1/1 | 0/30 | 403 |
| NodesProxy | 1/1 | 0/30 | 403 |
| RbacChange | 20/20 | 0/30 | 201, 403 |
| GuardrailChange | 10/10 | 0/30 | 201 |
| SecretReadByHuman | 3/3 | 0/30 | 200, 403, 404 |
| AnonymousRequest | 1/1 | 0/30 | 403 |

고친 것: 첫 버전 `AnonymousRequest` 는 상태 확인(`/livez`, `/readyz`) 익명 요청까지 세서 19건 중 18건이 오탐이었다 → 리소스 접근만 세도록 수정.

## EKS 실측 — 2026-12-12, 서울 리전, EKS 1.37 Auto Mode, NAT 없는 VPC

배포 → 전 Lab 실행 → 삭제. 처음 배포에서 드러난 문제 6건을 고치고 다시 확인했다(아래 "실배포에서 고친 것").

### Lab 00 — 기반

| 항목 | 결과 |
|---|---|
| 클러스터 생성(CloudFormation) | 약 12분 |
| NAT 없이 노드 등록·이미지 받기 | 성공(VPC 엔드포인트만으로) |
| 앱 노드 | `shop` NodePool → c7g.large(arm64) 4대, 3개 AZ |
| 앱 화면 | `launch_type: eks`, 파드 이름·이미지 다이제스트 표시(Downward API), `rootfs_writable: false`, `uid: 65532`, `gomaxprocs: 1`(CPU 한도) |
| api → backend | 200, 7ms |
| ALB 공개 후 | 수 분 안에 인터넷 스캐너 요청(`/boaform/admin/login.asp` 등)이 접근 로그에 찍힘 |

### Lab 03 — 로그인 차단: 13개 중 12개 BLOCKED, 1개 PARTIAL(의도)

`verify-blocked.sh`: 관리자 exec·attach·port-forward·debug·nodes/proxy, 배포 담당 exec·Secret 조회, 토큰 마운트, 노드 SSM·SSH, IMDS, aws-auth 모두 BLOCKED. API 서버 공개 주소(내 IP/32)는 PARTIAL.

감사 로그 경보 8개 모두 ALARM 확인(시도 후 1~2분). 처음에는 0개였다 → 아래 수정 3·4.

| 관찰 | 값 |
|---|---|
| 상태 확인 익명 요청(`/healthz`·`/livez`·`/readyz`) | 15분에 약 1,270건 → 익명 요청을 전부 셌다면 경보가 계속 울렸을 것 |
| 인증 없는 리소스 요청 | `system:anonymous` 가 아니라 **사용자 없음 + 401**, `ResponseStarted` 단계로만 기록 |
| exec 시도(거부) | `ResponseStarted`·`ResponseComplete` 두 줄, 403 |
| 감사 로그 `user.extra` | IAM 사용자의 **액세스 키 ID** 가 들어 있음 → 감사 로그 그룹 읽기 권한도 통제 대상 |

### Lab 05 — 네트워크 정책

| 단계 | `/api/chain` |
|---|---|
| 평소 | 200, 7ms |
| backend 정책을 `app: nobody` 로 | 502, 5초 시간 초과(`context deadline exceeded`) |
| 되돌림 | 200 |

### Lab 06 — 기동 시간

| 경우 | 파드 | Ready 까지 |
|---|---|---|
| 기존 노드에 자리 있음 (3→12) | 9개 | 중앙값 **3초**, 최대 3초 (이미지 이미 있음) |
| 새 노드 필요 (12→40) | 28개 | 중앙값 **31초**, 최대 33초 — 노드 준비 18~27초, 이미지 받기 ≤1초 |

새 노드 7대(c7g.large 6 + xlarge 1)가 3개 AZ 에 생김. 참고로 ECS Fargate 실측은 태스크 시작 24~38초.

40→3 으로 줄인 뒤 api 파드가 2b 1개, 2c 2개, 2a 0개로 남았다 — **축소는 AZ 분산을 지키지 않는다.**

### Lab 07 — 불량 릴리스(FAIL_RATE=0.3)

| 단계 | 결과 |
|---|---|
| `kubectl rollout status` | **10초 만에 "성공"** |
| 이후 요청 200개 | 200 응답 140, 오류 60 (30%) — 롤링 배포는 막지 못함 |
| `rollout undo` 직후 200개 | 오류 9 — 종료 중인 불량 파드가 preStop 15초 동안 계속 응답 |
| 5xx 지표 필터 | 해당 5분 73건 → `eksdd-shop-5xx` ALARM |

(ECS 네이티브 블루/그린은 같은 릴리스를 스모크 테스트에서 막아 운영 트래픽 노출 0)

### Lab 09 — FIS

| 실험 | 결과 |
|---|---|
| `DeleteApi30` 첫 시도 | 시작 거부: 중지 조건 경보가 OK 가 아님(직전 Lab 07 의 5xx) — 중지 조건이 동작 |
| `DeleteApi30` 재시도 | **실패: "Target resolution returned empty set"**. 감사 로그에 FIS 요청 0건 → FIS 가 API 서버에 닿지 못함. API 서버 공개 주소를 내 IP 하나로만 열어 둔 것이 유력한 원인(0.0.0.0/0 으로 여는 시험은 보안상 하지 않음) |
| `AzNetworkDisrupt` 1차 | 오류 0 — 하지만 2a 에 api 파드가 없었음(위 축소 함정) |
| `AzNetworkDisrupt` 2차(AZ 마다 1개) | 측정한 134 요청 중 502 **2건**(2c 의 api → 2a 의 backend 시간 초과), 이후 정상. kubectl 실패 0 |

### Lab 11 — 증적 판정: 18개 중 16 ✅, 2 ⚠️(둘 다 공개 주소, 의도)

| 처음 결과 | 원인 | 고친 것 |
|---|---|---|
| Config 부적합 4개 | 같은 계정의 **다른 EKS 클러스터** 평가가 섞임(이 클러스터는 적합) | 이 클러스터 평가만 수집 |
| exec 류 권한 5건 | 4건은 kube-system 컨트롤러, 1건은 **CloudWatch 에이전트 애드온의 nodes/proxy** | 컨트롤러 제외, 애드온은 "예외 대장" 표시 |
| 승인 안 된 이미지 1개 | `status.image` 가 `sha256:…` 만 남는 경우 | `imageID` 로 판정 |
| 스캔 결과 없음 4개 | AWS 관리형 애드온 이미지(다른 계정 ECR) | 내 계정 이미지만. 앱은 arm64·amd64 모두 COMPLETE, Critical 0 |

### 실배포에서 고친 것

| # | 증상 | 원인 | 수정 |
|---|---|---|---|
| 1 | NodeClass 거부 | 사용자 NodeClass 는 `subnetSelectorTerms`·`securityGroupSelectorTerms` 필수 | 태그 기준 선택 추가 |
| 2 | 앱 파드 전부 PSA 거부 | CloudWatch Observability 애드온이 모든 파드에 OpenTelemetry Java init 컨테이너를 자동 주입 → restricted 위반 | 애드온 `autoMonitor.monitorAllServices=false` |
| 3 | 감사 경보가 안 울림 | 감사 로그가 1~3분 늦게 도착 + 1분 평가 + 지표 기본값 0 | 5분 중 1분(M of N), 기본값 제거 |
| 4 | 익명 경보가 안 울림 | EKS 는 사용자 없음 + 401 + ResponseStarted 로 기록 | 401 조건 추가(단계 조건 없이) |
| 5 | ALB 가 안 생김 | 상태 확인 간격 5초 = 제한 시간 기본 5초 | 제한 시간 3초 |
| 6 | 배포 중 AZ 쏠림(2a:2, 2b:1, 2c:0) | 분산 계산에 이전 버전 파드 포함 | `matchLabelKeys: [pod-template-hash]` |
| — | 옵션이 안 먹음 | zsh 는 `$VAR` 를 공백으로 나누지 않아 `-c a=1 -c b=2` 가 한 덩어리로 전달 | 옵션마다 따로 따옴표 |
| — | 실험 측정 스크립트가 중간에 멈춤 | 장애 중 kubectl 실패 + `set -e` | `set +e`, 호출마다 timeout |

### 재배포(2026-12-12 저녁, 화면 캡처용)에서 새로 찾은 것

화면은 [docs/images/](images/README.md) 에 설명과 함께 있습니다.

| 항목 | 결과 |
|---|---|
| 배포 | 약 15분 (CloudFormation 918초) |
| 첫 배포 파드 배치 | api 3개·backend 2개가 **모두 2b 노드 하나**에 → `minDomains: 3` 추가 후 2a·2b·2c 에 분산 |
| verify-blocked | 13개 중 12 BLOCKED, 1 PARTIAL (처음 실배포와 같음) |
| NetworkPolicy | 정책을 바꿔도 **이미 열린 연결은 20초 넘게 유지**(200). backend 재시작 후 새 연결은 502·5초 |
| 불량 릴리스(FAIL_RATE=0.3) | `rollout status` 9초 만에 성공, 200개 중 오류 63. undo 직후 64, 30초 뒤 0 |
| 경보 | `eksdd-audit-*` 8개 중 6개 ALARM(시도 후), RbacChange·shop-5xx 는 울렸다가 OK |
| 증적 판정 | 18개 중 16 적합, 2 주의 (처음 실배포와 같음) |
| 콘솔 | 읽기 전용 IAM 세션은 노드·파드를 못 본다(Unauthorized). 액세스 항목은 코드로 만든 6개 + Auto Mode 가 만든 `AWSServiceRoleForAmazonEKS`(`eks:managed`) 1개 = 7개 |

### 확인하지 못한 것

- break-glass 역할 사용 알림, 배포/감사 역할 실제 사용: MFA 가 필요한 역할이라 자동 시험 불가(권한은 `--as` 흉내로 확인)
- Pod Identity 로 Secrets Manager 읽기: 앱이 AWS SDK 를 쓰지 않아 미확인
- FIS 파드 실험: 위 원인으로 실패
- `k8s/examples/`(KEDA, Argo Rollouts)
