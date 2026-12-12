# Lab 03 — 컨테이너 로그인 차단 (EKS)

> ECS 판: [ecs/labs/03-block-container-login](../../../ecs/labs/03-block-container-login/README.md) — ECS 는 길이 사실상 하나(ECS Exec)였다

## 배울 것

- EKS 에서 "컨테이너나 노드 안으로 들어가는 길" 13가지와 각각을 닫는 방법
- **RBAC(누가) + 승인 정책(무엇을)** 두 겹으로 막는 이유
- 막았다는 것을 증명하고(verify-blocked.sh), 시도를 탐지하고(감사 로그 경보), 비상시에만 통제된 방식으로 여는 절차

## 1. 들어가는 길 전체 지도

| # | 경로 | ECS 에 있나 | 이 워크샵의 차단 | 탐지 |
|---|---|---|---|---|
| 1 | `kubectl exec` | ECS Exec | RBAC(아무에게도 안 줌) + VAP `eksdd-deny-interactive-access` | `PodExec` 경보 |
| 2 | `kubectl attach` | 없음 | VAP | `PodAttachOrPortForward` |
| 3 | `kubectl port-forward` | 없음 | VAP | `PodAttachOrPortForward` |
| 4 | `kubectl debug` (임시 컨테이너 주입) | 없음 | VAP (`pods/ephemeralcontainers`) | `EphemeralContainer` |
| 5 | `nodes/proxy` → kubelet 직접 호출 | 없음 | VAP(API 서버 경유분) + **RBAC 에 nodes/proxy 를 아무에게도 안 줌**(kubelet 직접 호출분) | `NodesProxy` |
| 6 | 배포 권한으로 "셸 있는 파드"를 새로 띄우기 | 새 태스크 정의 | VAP `image-provenance`(승인된 이미지만) + distroless | — |
| 7 | AWS 관리형 Edit/Admin 액세스 정책 | — | 쓰지 않음(그 안에 pods/exec 가 들어 있다) | 액세스 항목 변경 EventBridge |
| 8 | 컨테이너 안의 쿠버네티스 토큰 탈취 | 없음 | `automountServiceAccountToken: false` + VAP | — |
| 9 | 노드 SSM 세션 | (EC2 런치 타입) | Auto Mode 노드에는 SSM 에이전트 없음 | — |
| 10 | 노드 SSH | (EC2 런치 타입) | Auto Mode 노드에는 SSH 키 없음 | — |
| 11 | 파드 → IMDS → 노드 역할 | 없음(Fargate) | IMDSv2 + 홉 제한 1 | GuardDuty |
| 12 | aws-auth ConfigMap 에 몰래 권한 추가 | 없음 | `authenticationMode=API` | `RbacChange`, CloudTrail |
| 13 | 인터넷에서 API 서버로 | 없음 | 공개 주소 끄기(워크샵은 내 IP 만) | Config 규칙, `AnonymousRequest` |

## 2. 왜 두 겹인가: RBAC 만으로 부족한 이유

RBAC 는 "누가 무엇을 할 수 있나"를 정합니다. 문제는 권한이 **실수로 넓어지기 쉽다**는 점입니다.

- AWS 관리형 `AmazonEKSEditPolicy`, `AmazonEKSAdminPolicy` 는 쿠버네티스 기본 `edit`/`admin` 역할과 같아서 **pods/exec 를 포함**합니다. "배포만 하게 하려고" 준 권한이 곧 로그인 권한이 됩니다.
- 클러스터 관리자(`AmazonEKSClusterAdminPolicy`)는 당연히 exec 가 됩니다.

승인 정책은 권한과 상관없이 **요청 자체**를 봅니다. `eksdd-deny-interactive-access` 는 break-glass 그룹(`eksdd:breakglass`)이 아니면 **클러스터 관리자의 exec 도 거부**합니다. 이 조합 덕분에 "RBAC 실수 하나로 뚫리는" 일이 없습니다.

```yaml
# k8s/policies/deny-interactive-access.yaml (요약)
matchConstraints:
  resourceRules:
    - operations: ["CONNECT"]
      resources: ["pods/exec", "pods/attach", "pods/portforward", "pods/proxy", "nodes/proxy"]
    - operations: ["UPDATE"]
      resources: ["pods/ephemeralcontainers"]
validations:
  - expression: "request.userInfo.groups.exists(g, g == 'eksdd:breakglass')"
```

## 3. 실습

```bash
source scripts/env.sh
labs/03-block-container-login/verify-blocked.sh
```

실제 EKS(2026-12-12) 결과: **13개 중 12개 BLOCKED**, 13번(API 서버 공개 주소)은 내 IP 만 열어 둔 워크샵 설정이라 PARTIAL. 1~7번 출력:

```
결과     | 경로                                           | 근거
BLOCKED  | 1. kubectl exec (관리자)                       | ValidatingAdmissionPolicy 'eksdd-deny-interactive-access'
BLOCKED  | 2. kubectl attach (관리자)                     | ValidatingAdmissionPolicy 'eksdd-deny-interactive-access'
BLOCKED  | 3. kubectl port-forward (관리자)               | ValidatingAdmissionPolicy 'eksdd-deny-interactive-access'
BLOCKED  | 4. kubectl debug 임시 컨테이너 (관리자)        | ValidatingAdmissionPolicy 'eksdd-deny-interactive-access'
BLOCKED  | 5. nodes/proxy 로 kubelet 호출 (관리자)        | ValidatingAdmissionPolicy 'eksdd-deny-interactive-access'
BLOCKED  | 6. kubectl exec (배포 담당 역할)               | cannot create resource "pods/exec"
BLOCKED  | 7. Secret 조회 (배포 담당 역할)                | cannot list resource "secrets"
```

> `kubectl attach` 는 거부되기 전에 "If you don't see a command prompt…" 안내문을 먼저 찍습니다. 접속된 게 아니라 kubectl 이 연결 시도 전에 출력하는 문구입니다. `-v=6` 으로 보면 `403 Forbidden` 이 보입니다.

## 4. 탐지: 시도는 막혀도 기록하고 알린다

`ComplianceStack` 이 컨트롤 플레인 감사 로그에 지표 필터 8개를 겁니다. **거부된 시도도** 감사 로그에 `ResponseComplete` 로 남기 때문에 "시도 횟수"를 셉니다.

| 경보 | 무엇을 | 실제 감사 로그로 시험한 결과 |
|---|---|---|
| `eksdd-audit-PodExec` | exec (성공 101, 거부 403) | 6/6 잡음, 오탐 0/30 |
| `eksdd-audit-PodAttachOrPortForward` | attach, port-forward | 4/4, 0/30 |
| `eksdd-audit-EphemeralContainer` | kubectl debug | 1/1, 0/30 |
| `eksdd-audit-NodesProxy` | nodes/proxy | 1/1, 0/30 |
| `eksdd-audit-RbacChange` | 사람이 Role/Binding 변경 | 20/20, 0/30 |
| `eksdd-audit-GuardrailChange` | 승인 정책·네트워크 정책 변경 | 10/10, 0/30 |
| `eksdd-audit-SecretReadByHuman` | 사람이 Secret 조회 | 3/3, 0/30 |
| `eksdd-audit-AnonymousRequest` | 인증 없이 리소스 접근 | 1/1, 0/30 |

시험 방법: kind 의 실제 감사 로그를 `aws logs test-metric-filter` 에 넣었습니다(AWS 에 아무것도 만들지 않는 API). `CHECK_FILTERS=1 eks/tools/local-policy-test/run.sh`

> **EKS 실배포에서 고친 것 (1) — 경보가 하나도 안 울렸다**: 필터는 exec 4건을 셌는데 경보는 OK 였다. 감사 로그가 CloudWatch 에 **1~3분 늦게** 도착하는데 경보는 "최근 1분"만 보고, 지표 기본값 0 이 빈 시간을 먼저 채웠기 때문. → 5분 중 1분(M of N) + 기본값 제거. 수정 후 8개 모두 시도 1~2분 안에 ALARM.
>
> **(2) — 익명 요청**: EKS 는 인증 없는 리소스 요청을 `system:anonymous` 가 아니라 **사용자 없음 + 401** 로, 그것도 `ResponseStarted` 단계로만 남긴다(kind 는 `system:anonymous` + 403). 두 경우를 모두 잡도록 바꿨다. 같은 15분 동안 상태 확인 익명 요청은 약 1,270건이었다.
>
> **(3) — 감사 로그에 액세스 키 ID**: IAM 사용자로 kubectl 을 쓰면 `user.extra.accessKeyId` 가 감사 로그에 남는다. 감사 로그 그룹을 읽을 수 있는 사람도 통제 대상이고, 사람은 IAM 사용자 대신 역할(Identity Center)로 접속하는 것이 좋다.
>
> **kind 시험으로 고친 것**: 처음에는 익명 요청을 전부 셌습니다. 실제 로그를 넣어 보니 `/livez`, `/readyz` 같은 상태 확인 요청이 익명으로 계속 들어와서, 한 번 시험하는 동안 19건이 잡혔고 그중 진짜는 1건이었습니다. 쿠버네티스 리소스에 접근한 익명 요청(`objectRef.resource` 가 있는 것)만 세도록 바꿨습니다.

누가 언제 들어갔는지 조회(Logs Insights):

```
fields @timestamp, user.username, objectRef.namespace, objectRef.name, objectRef.subresource, responseStatus.code
| filter @logStream like /kube-apiserver-audit/ and stage = "ResponseComplete"
| filter objectRef.subresource in ["exec","attach","portforward","ephemeralcontainers"]
| sort @timestamp desc
```

## 5. 비상 접속(break-glass)

1. 티켓 발급 → `eksdd-breakglass` 역할을 **MFA 로** 맡는다(세션 1시간). 이 순간 `eksdd-breakglass-assumed` EventBridge 규칙이 SNS 로 알린다.
2. `aws eks update-kubeconfig --name $CLUSTER --role-arn <BreakGlassRoleArn> --kubeconfig ~/.kube/eksdd-bg`
3. `kubectl -n shop exec ...` — shop 네임스페이스에서만 가능(Role 범위). 감사 로그에 사용자 이름이 `...assumed-role/eksdd-breakglass/<세션명>` 으로 남는다.
4. 작업 후 세션 만료. 사후 검토: Logs Insights 결과 + CloudTrail AssumeRole + 티켓을 묶어 보관(ISMS-P 2.5.6, 2.9.4).

> distroless 이미지에는 셸이 없어서 break-glass 로도 `exec -- sh` 는 안 됩니다. 디버깅이 필요하면 break-glass 그룹에 **임시로** `pods/ephemeralcontainers` 를 주고 승인된 디버그 이미지를 쓰는 절차를 따로 만드세요(정책은 이미 break-glass 그룹을 허용).

## 화면 (2026-12-12 재배포)

읽는 법은 [docs/images/README.md](../../docs/images/README.md) 에 있습니다.

![terminal-verify-blocked](../../docs/images/terminal-verify-blocked.png)
![terminal-audit-log-query](../../docs/images/terminal-audit-log-query.png)
![console-cloudwatch-audit-alarms](../../docs/images/console-cloudwatch-audit-alarms.png)
