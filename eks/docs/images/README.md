# EKS 워크샵 화면 모음

2026-12-12 서울 리전에 다시 배포해서 찍었습니다(EKS 1.37 Auto Mode). 찍은 뒤 바로 삭제했습니다.

- 계정 ID 는 `123456789012`, IAM 사용자 이름은 `workshop-user`, 접속 IP 는 `203.0.113.10`(문서용 주소)으로 바꿨습니다.
- 콘솔 오른쪽 위 계정 메뉴(계정 이름이 보이는 곳)는 `workshop-account` 상자로 덮었습니다.
- 콘솔은 읽기 전용 임시 세션(1시간)으로 열었습니다. 방법은 [`ecs/tools/screenshots/capture_console.py`](../../../ecs/tools/screenshots/capture_console.py), 터미널 그림은 [`render_terminal.py`](../../../ecs/tools/screenshots/render_terminal.py)를 씁니다.

---

## Lab 00 — 클러스터

### `console-eks-overview.png` — 클러스터 개요

![](console-eks-overview.png)

읽는 법:
- **Kubernetes 버전 1.37, 지원 기간**: 표준 지원이 끝나는 날짜가 보입니다. ISMS-P 2.10.8(패치 관리)에서 "버전 지원 종료 전에 올린다"의 근거가 이 칸입니다. Config 규칙 `eksdd-eks-cluster-supported-version` 이 같은 것을 자동으로 봅니다.
- **업그레이드 인사이트 5 (초록)**: Cluster Insights 가 점검한 항목 5개가 모두 통과. Lab 11 증적에 들어갑니다.
- **포드·노드 "데이터 사용 불가"**: 콘솔을 연 세션이 **쿠버네티스 권한이 없는** 읽기 전용 IAM 세션이라서입니다. 아래 `console-eks-compute-unauthorized.png` 참고.
- **IAM 액세스 항목 7**: 코드로 만든 것은 6개(관리자, 배포, 감사, break-glass, FIS, 노드)인데 7개입니다. 나머지 하나는 Auto Mode 가 스스로 만든 서비스 연결 역할 항목입니다(다음 그림).

### `console-eks-access.png` — 액세스 항목

![](console-eks-access.png)

- **인증 모드: EKS API** — aws-auth ConfigMap 을 보지 않습니다. 클러스터에 들어올 수 있는 IAM 주체는 이 목록이 전부입니다(ISMS-P 2.5.1).
- 첫 줄 `AWSServiceRoleForAmazonEKS` + 그룹 `eks:managed` 는 **Auto Mode 가 자동으로 넣은 항목**입니다. 노드·스토리지·로드밸런서·Pod Identity 등을 관리하는 정책 10여 개가 붙어 있습니다. 지우면 Auto Mode 가 동작하지 않으므로 지우지 말고, 권한 검토 때 "AWS 관리 항목"으로 분류해 기록합니다.
- `eksdd-auditor` 에는 `AmazonEKSViewPolicy` 만 붙어 있습니다. 이름이 비슷한 `AmazonEKSAdminViewPolicy` 는 Secret 을 읽을 수 있어서 쓰지 않았습니다.

### `console-eks-addons.png` — 추가 기능(애드온)

![](console-eks-addons.png)

- **지표 서버**: HPA 가 CPU 사용률을 읽는 데 필요합니다(Lab 06).
- **Amazon CloudWatch Observability**: 앱 로그(Fluent Bit)와 Container Insights. **EKS Pod Identity** 칸에 전용 역할이 연결되어 있습니다. 노드 역할에 CloudWatch 권한을 주지 않고 이 애드온의 서비스 계정에만 줬다는 뜻입니다.
- 이 애드온은 처음 배포 때 모든 파드에 Java 계측 컨테이너를 끼워 넣어 앱 파드가 전부 PSA 에 거부됐습니다. 지금은 `autoMonitor.monitorAllServices=false` 로 꺼 두었습니다(Lab 00 함정).

### `console-eks-compute-unauthorized.png` — IAM 권한만으로는 쿠버네티스가 안 보인다

![](console-eks-compute-unauthorized.png)

계정 전체를 읽을 수 있는 `ReadOnlyAccess` 세션인데도 노드 목록이 **Unauthorized** 입니다. 노드 풀도 "0개"로 나옵니다(실제로는 `shop`·`system`·`general-purpose` 가 돌고 있었습니다).

이것이 ECS 와 EKS 의 가장 큰 차이입니다. **IAM 권한과 쿠버네티스 권한은 따로**입니다. 콘솔에서 파드를 보려면 그 IAM 주체에 액세스 항목과 액세스 정책(예: `AmazonEKSViewPolicy`)이 있어야 합니다. 거꾸로 말하면, IAM 정책 검토만으로는 "누가 클러스터 안에서 무엇을 할 수 있나"를 알 수 없습니다(ISMS-P 2.5.6 → Lab 11 의 RBAC 추출).

### `terminal-cluster-status.png` — 노드는 파드가 생길 때 주문된다

![](terminal-cluster-status.png)

- `nodeclaims`: `shop-*` 은 앱용 NodePool(arm64, Graviton), `system-*` 과 `general-purpose-*` 는 Auto Mode 기본 NodePool 입니다. 노드 그룹을 미리 만들지 않았고, 파드가 Pending 이 되자 Auto Mode 가 주문했습니다.
- api 파드 3개가 서로 다른 노드에 있습니다. **처음에는 5개 파드가 모두 2b 의 노드 하나에 놓였습니다** — 아래 "재배포에서 새로 찾은 것 1" 참고.
- 승인 정책 3개, `shop` 네임스페이스 PSA `restricted` 강제.

---

## Lab 01–03 — 하드닝·로그인 차단

### `app-dashboard-eks.png` — 같은 앱, EKS 에서

![](app-dashboard-eks.png)

ECS 워크샵과 같은 앱입니다. ECS 메타데이터가 없으면 쿠버네티스 Downward API 값을 씁니다.
- `Launch type: eks`, `Task ID` 자리에 파드 이름, `AZ` 자리에 노드 이름(Downward API 로는 AZ 라벨을 바로 받을 수 없어서 노드 이름을 넣었습니다).
- `UID 65532 non-root`, `Root FS 읽기 전용`, `go / arm64` — 하드닝이 런타임에서 실제로 적용됐다는 증거입니다.
- 화면의 "Service Connect", "TASK METADATA V4" 같은 글자는 ECS 판 화면을 그대로 쓴 것입니다. EKS 에서 upstream 은 쿠버네티스 Service(`backend.shop.svc.cluster.local`)입니다.

### `terminal-local-policy-test.png` — 올리기 전에 노트북에서 정책 시험 (AWS 비용 0)

![](terminal-local-policy-test.png)

`eks/tools/local-policy-test/run.sh` 를 kind(도커 안의 쿠버네티스 1.37)에서 돌린 결과입니다.
- 위 8줄: kind 가 만든 **진짜 감사 로그**를 `aws logs test-metric-filter` 에 넣어, CloudWatch 지표 필터 8개가 잡아야 할 것은 잡고(예: 6/6) 엉뚱한 것은 안 잡는지(0/30) 확인했습니다. AWS 에 아무것도 만들지 않는 API 입니다.
- 아래 22줄: 승인 정책·PSA·RBAC 시험. "근거" 열을 보면 **누가 막았는지**가 다릅니다 — 이미지 출처는 `eksdd-image-provenance`, root/hostPath 는 PSA(`violates PodSecurity`), 배포 담당의 exec 는 RBAC(`cannot create resource`), 관리자의 exec 는 `eksdd-deny-interactive-access`.
- "is invalid" 로 끝나는 3줄은 `eksdd-workload-hardening` 이 Deployment 단계에서 거부한 것입니다(PSA 는 Deployment 를 경고만 하고 통과시키기 때문에 VAP 가 앞단에서 막도록 만들었습니다).

### `terminal-verify-blocked.png` — 들어가는 길 13개 (실제 EKS)

![](terminal-verify-blocked.png)

- 1~5: **클러스터 관리자**로 시도했는데도 승인 정책이 거부했습니다. RBAC 상으로는 관리자에게 권한이 있지만, 요청 자체를 보는 두 번째 방어선이 막은 것입니다.
- 6~7: 배포 담당 역할은 RBAC 단계에서 거부(애초에 권한이 없음).
- 9~11: Auto Mode 노드는 SSM 에 등록되지 않고 SSH 키가 없으며, IMDS 는 홉 제한 1 입니다.
- 13 PARTIAL: 워크샵 편의상 API 서버 공개 주소를 접속 IP 하나에만 열었습니다. 운영에서는 끕니다.

### `terminal-audit-log-query.png` — 거부된 시도도 감사 로그에 남는다

![](terminal-audit-log-query.png)

위 시험 직후 Logs Insights 로 조회한 결과입니다. 모두 `403`(거부)인데도 **누가, 언제, 어느 파드에, 어떤 방법(exec/attach/portforward/ephemeralcontainers/proxy)으로** 들어가려 했는지 남았습니다. 이 기록이 경보(아래)의 원천이고, ISMS-P 2.6.2·2.9.4 증적입니다.

참고: 배포 담당 역할을 흉내 낸 시도(`kubectl --as`)도 감사 로그의 `user.username` 에는 **실제로 요청한 사람**(흉내를 낸 관리자)으로 남습니다. 흉내 대상은 `impersonatedUser` 에 따로 남습니다.

### `console-cloudwatch-audit-alarms.png` — 감사 로그 경보

![](console-cloudwatch-audit-alarms.png)

- `eksdd-audit-*` 8개 중 6개가 **경보 상태**: 위 시도들에 반응한 것입니다. 조건 열의 "**5 분 내 1개의 데이터 포인트**"가 실배포에서 고친 부분입니다(감사 로그가 1~3분 늦게 도착하므로 1분만 보면 놓칩니다).
- `RbacChange`·`shop-5xx` 는 **정상**이지만 이미 한 번 울렸다 돌아온 상태입니다. RbacChange 는 매니페스트를 적용할 때(사람이 RoleBinding 생성), shop-5xx 는 Lab 07 불량 릴리스 때 울렸습니다.
- "작업이 활성화됨": SNS 주제(KMS 암호화)로 알림이 갑니다.

---

## Lab 05 — 네트워크 정책

### `terminal-networkpolicy-test.png` — NetworkPolicy 는 **새 연결만** 막는다

![](terminal-networkpolicy-test.png)

재배포에서 새로 찾은 것입니다(아래 "새로 찾은 것 2").
1. 평소: api → backend 200.
2. backend 로 들어오는 길을 `app: nobody` 로 막았습니다.
3. **20초 뒤에도 200** — api 가 이미 열어 둔 연결(HTTP keep-alive)은 끊기지 않습니다. 정책은 새 연결에만 적용됩니다.
4. backend 를 재시작해 연결을 새로 맺게 하자
5. 502, 5초 시간 초과 — 이제 막힙니다.
6. 되돌리면 200.

교훈: "이 파드를 격리하라"는 사고 대응에서 **정책만 바꾸고 안심하면 안 됩니다.** 공격자가 이미 맺은 연결은 살아 있습니다. 정책 변경 후 해당 파드를 재시작(또는 노드 격리)해야 끝납니다. 시험할 때도 "막혔는지"는 반드시 새 연결로 확인하세요.

---

## Lab 07 — 배포

### `terminal-bad-release-rolling.png` — 롤링 배포는 "살아 있지만 틀린" 릴리스를 막지 못한다

![](terminal-bad-release-rolling.png)

- 요청의 30% 를 500 으로 돌려주는 불량 릴리스를 롤링 배포 → `rollout status` 가 **9초 만에 성공**.
- 이후 200개 요청 중 **63개 오류**(32%). 불량 버전이 운영 트래픽에 그대로 나갔습니다.
- `rollout undo` 직후에도 64개 오류 — 되돌리는 동안 불량 파드가 preStop 15초 동안 계속 응답합니다. 30초 뒤에야 0.
- 같은 시각 `eksdd-shop-5xx` 경보가 울렸지만(위 경보 화면) **아무것도 되돌리지 않습니다.** ECS 네이티브 블루/그린은 같은 릴리스를 스모크 테스트에서 막아 운영 노출이 0 이었습니다. EKS 에서는 Argo Rollouts 같은 도구로 조립해야 합니다.

---

## Lab 09 — GameDay

### `console-fis-templates.png` — FIS 실험 템플릿

![](console-fis-templates.png)

GameDayStack 이 만든 세 실험입니다. `DeleteApi30`·`DeleteBackend50` 은 FIS 가 쿠버네티스 API 를 불러 파드를 지우는 실험이라 **API 서버에 닿아야** 합니다. 이 워크샵처럼 API 서버를 IP 하나로 제한하거나 비공개로 두면 대상 조회에 실패합니다(Lab 09). `AzNetworkDisrupt` 는 서브넷 네트워크를 끊는 AWS 수준 실험이라 그 제약이 없습니다.

---

## Lab 11 — 증적

### `terminal-evidence-summary.png` — 18개 자동 판정

![](terminal-evidence-summary.png)

`collect-evidence.sh` 가 만든 `SUMMARY.md` 의 판정 부분입니다. **16 적합, 2 주의** — 주의 2개는 모두 워크샵 편의로 연 API 서버 공개 주소(2.6.2)와, 그 때문에 일부러 부적합이 뜨는 Config 규칙(2.10.1)입니다. 처음 실배포와 같은 결과가 재배포에서도 재현됐습니다.

- 2.5.6 "0건": exec 류 권한을 받은 사람·그룹이 break-glass 말고는 없음. CloudWatch 에이전트의 `nodes/proxy` 는 예외 대장에 기록.
- 2.6.2 "10 / 0 / 0": 지난 30일 접속 시도 10건, 성공 0건.
- 2.11.5 "8 / 2": 감사 경보 8개, 판정 시점에 ALARM 2개(경보는 시도 후 몇 분 지나면 OK 로 돌아갑니다).

---

## 재배포에서 새로 찾은 것

| # | 증상 | 원인 | 수정 |
|---|---|---|---|
| 1 | 처음 배포한 api 3개·backend 2개가 **모두 2b 의 노드 하나**에 놓임 | 그 순간 Ready 인 shop 노드가 2b 하나뿐이었다. 스케줄러는 토폴로지 분산을 "지금 노드가 있는 AZ" 만으로 계산해서 skew 0 으로 판단 | `minDomains: 3` — AZ 가 3개 미만이면 없는 AZ 를 0개로 세어, 다른 AZ 노드가 뜰 때까지 기다린다 (`k8s/base/*-deployment.yaml`) |
| 2 | NetworkPolicy 로 막았는데 20초 넘게 통함 | 이미 맺은 TCP 연결(keep-alive)은 정책 변경 후에도 유지 | 문서화. 격리·시험은 새 연결 기준(파드 재시작) |
