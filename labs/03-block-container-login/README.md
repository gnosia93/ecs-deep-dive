# Lab 03 — 컨테이너 로그인 차단: 모든 문을 닫고, 닫혔음을 증명하고, 비상문만 통제해서 연다

**목표**
- ECS Exec 가 내부에서 어떻게 동작하는지 이해합니다. 그래야 어디를 막을지 정확히 고를 수 있습니다.
- "흔한 설정"의 컨테이너에 직접 들어가서 공격자가 무엇을 할 수 있는지 체험합니다.
- 컨테이너에 "들어가는" **6가지 경로**를 모두 막고, 막혔음을 스크립트로 증명합니다.
- 막아도 시도는 일어납니다. 시도를 탐지하고 알림을 받습니다.
- 장애 대응을 위해 **break-glass**(MFA, 시간 제한, 태그 범위, 전체 기록) 절차를 설계합니다.

**소요**: 50분 · **스택**: `EcsDd-Compliance`, `EcsDd-InsecureDemo`(선택)

> ISMS-P 2.6.2(정보시스템 접근)의 "접근통제 솔루션을 우회하는 경로" 결함 유형이 정확히 이 주제입니다. Kubernetes 의 `kubectl exec` 에 해당하는 것이 ECS 의 `ecs:ExecuteCommand` 입니다.

---

## 1. ECS Exec 의 내부 동작

```
 operator ──ecs:ExecuteCommand──▶ ECS API ──(세션 토큰)──▶ SSM Session Manager
                                     │                              ▲
                                     │ enableExecuteCommand=true     │ ssmmessages:* (태스크 역할!)
                                     ▼                              │
           ┌──────────────── 태스크 ────────────────────────────────┼───┐
           │  /managed-agents/execute-command/  ← ECS 가 SSM 에이전트 바이너리를 바인드 마운트 │
           │  amazon-ssm-agent  (컨테이너와 같은 네임스페이스, 같은 USER 로 명령 실행)           │
           │  [ app 컨테이너 ]                                                                  │
           └────────────────────────────────────────────────────────────────────────────────────┘
```

여기서 나오는 결론은 다음과 같습니다.

1. Exec 가 열리려면 **4가지가 모두** 갖춰져야 합니다. 하나만 막아도 열리지 않으니, 4가지를 *모두* 막아서 한 겹이 뚫려도 버티게 합니다.

   | 조건 | 막는 위치 |
   |---|---|
   | 호출자에게 `ecs:ExecuteCommand` 권한 | IAM 정책 / SCP |
   | 서비스·태스크의 `enableExecuteCommand=true` | IaC 기본값 + SCP 조건 키 `ecs:enable-execute-command` |
   | 태스크 역할의 `ssmmessages:*` | 태스크 역할에 명시적 Deny |
   | 태스크에서 SSM Messages 로 가는 네트워크 경로 | 엔드포인트 정책 / SG (이 워크샵은 break-glass 를 위해 열어 둠) |

2. 세션은 **컨테이너의 USER 로** 실행됩니다. non-root 이미지라면 Exec 로 들어와도 root 가 아닙니다.
3. Exec 는 *명령*을 실행합니다. 이미지에 `/bin/sh` 가 없으면 대화형 셸을 열 수 없습니다(distroless). 다만 이미지 안에 있는 다른 바이너리는 실행할 수 있다는 점은 기억하세요.
4. CloudTrail 에는 `ExecuteCommand` 이벤트 1건만 남습니다. **셸 안에서 친 명령은 클러스터에 설정한 Exec 로그 그룹에만 남습니다**(Lab 00 의 `logging=OVERRIDE`).

## 2. Part A — 공격 시연 (InsecureDemo)

`Dockerfile.bad` 이미지(root, 셸, curl)에 Exec 를 켜고 태스크 역할에 `ReadOnlyAccess` 를 붙인, 현실에서 자주 보는 구성입니다.

```bash
source scripts/env.sh
labs/01-image-architecture/build-push.sh insecure Dockerfile.bad      # Lab 01 에서 했다면 생략
cd cdk && npx cdk deploy EcsDd-InsecureDemo -c insecureDemo=true --require-approval never && cd ..
labs/03-block-container-login/attack-demo.sh
```

출력에서 확인할 것:

| 단계 | 결과 | 의미 |
|---|---|---|
| `id` | `uid=0(root)` | 컨테이너 안 root |
| `/proc/1/environ` | `DB_PASSWORD=P@ssw0rd-in-plaintext` | 평문 환경변수 시크릿은 프로세스 환경에서 그대로 보임 |
| `curl 169.254.170.2$AWS_CONTAINER_CREDENTIALS_RELATIVE_URI` | `AccessKeyId: ASIA...` | **태스크 역할 임시 자격증명 탈취.** 이 키로 노트북에서 계정 전체를 읽을 수 있음(ReadOnlyAccess) |
| `echo pwned > /usr/local/bin/backdoor` | 성공 | 쓰기 가능한 루트 FS → 백도어 설치 |
| `curl https://example.com` | `egress-blocked` | **이 워크샵 VPC 에는 NAT 가 없어서** 외부 유출/다운로드는 실패. egress-less 설계의 가치 |

> 공격 데모는 `-c insecureDemo=true` 로 `EcsDd-InsecureDemo` 스택을 배포한 뒤 실행합니다. 일부러 취약하게 만든 서비스(Exec 켜짐, root, 평문 시크릿, ReadOnlyAccess 역할)이므로 **실습이 끝나면 바로 삭제**하세요. 교재 검증 배포에서는 이 스택을 띄우지 않았습니다.

그다음 감사 기록을 봅니다.
```bash
# CloudTrail: "누가 언제 어느 태스크에" 만 남음
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=ExecuteCommand --max-results 3 \
  --query 'Events[].{t:EventTime,u:Username}'
# Exec 감사 로그: "안에서 무엇을 했는지" 가 남음 (KMS 암호화)
aws logs tail /ecsdd/ecs-exec-audit --since 15m
```

## 3. Part B — 6가지 로그인 경로와 차단

| # | 경로 | 차단 (이 워크샵 구현) | 위치 |
|---|---|---|---|
| 1 | **ECS Exec** | ① 서비스 `enableExecuteCommand=false` ② 태스크 역할 `Deny ssmmessages:*` ③ 사람/CI 역할에 `ecsdd-deny-ecs-exec` ④ (조직) SCP | Construct, `compliance-stack.ts`, `policies/scp-deny-ecs-exec.json` |
| 2 | **Exec 를 다시 켜는 변경** | `ecs:CreateService/UpdateService/RunTask/StartTask` 를 조건 키 `ecs:enable-execute-command=true` 로 Deny | 같은 정책 |
| 3 | **RunTask command override** — 같은 태스크 정의, 같은 태스크 역할로 `sh -c '...'` 실행 | 셸 없는 이미지 + 사람의 `ecs:RunTask` 권한 제한 + **탐지 규칙** `RunTaskCommandOverride` | `compliance-stack.ts` |
| 4 | **셸 자체** | distroless: `/bin/sh` 없음 | `app/Dockerfile` |
| 5 | **호스트 경유** (EC2 / Managed Instances) | Fargate 는 경로 없음. EC2 면 SSH 키 없음, SSM `StartSession` Deny, IMDS hop limit 1, `ECS_DISABLE_PRIVILEGED` | `policies/ec2-container-instance-hardening.md` |
| 6 | **앱 취약점(RCE)으로 들어온 경우** | read-only rootfs, non-root, `drop ALL`, egress-less VPC, 태스크 역할 최소 권한, GuardDuty Runtime 탐지 | Lab 02, Lab 00 |

### 3.1 조건 키 `ecs:enable-execute-command`
```json
{
  "Sid": "DenyEnablingExec",
  "Effect": "Deny",
  "Action": ["ecs:CreateService", "ecs:UpdateService", "ecs:RunTask", "ecs:StartTask"],
  "Resource": "*",
  "Condition": { "Bool": { "ecs:enable-execute-command": "true" } }
}
```
`ecs:ExecuteCommand` 만 막으면 권한 있는 누군가가 서비스에서 Exec 를 켠 뒤 다른 경로로 들어올 수 있습니다. *켜는 행위*도 막아야 합니다. 조직을 쓴다면 이 정책을 SCP 로 붙이고, break-glass 역할만 `aws:PrincipalArn` 으로 예외 처리합니다(`policies/scp-deny-ecs-exec.json`).

### 3.2 검증
```bash
labs/03-block-container-login/verify-blocked.sh
```
```
[1] 서비스/태스크 수준 Exec 플래그
  BLOCKED service.enableExecuteCommand=false
  BLOCKED SSM ExecuteCommandAgent 가 태스크에 주입되지 않음
[2] 실제 Exec 시도
  BLOCKED execute-command 거부: ... InvalidParameterException ... execute command was not enabled ...
[3] 이미지에 셸이 있는가
  BLOCKED /bin/sh 없음 (distroless)
[4] 태스크 정의 하드닝
  PASS  ecsdd-api:N  (error 0, ...)
[5] 사람 역할에 Exec 금지 정책이 붙어 있는가
  ...
```
[5] 가 `OPEN` 으로 나오면 실습용 IAM 사용자/역할에 `ecsdd-deny-ecs-exec` 를 붙이고 다시 실행하세요.
```bash
aws iam attach-user-policy --user-name <you> --policy-arn arn:aws:iam::$ACCOUNT_ID:policy/ecsdd-deny-ecs-exec
```

![verify blocked](../../docs/images/terminal-verify-blocked.png)

## 4. Part C — 탐지: 막혀도 "시도"는 신호다

`EcsDd-Compliance` 가 만드는 EventBridge 규칙들 → SNS `ecsdd-security-alerts` (`-c alertEmail=you@example.com` 으로 구독)

| 규칙 | 이벤트 | 왜 |
|---|---|---|
| `execute-command-attempt` | `ExecuteCommand` (성공/실패 모두) | 실패(AccessDenied)는 탈취된 자격증명이나 내부자를 알리는 강한 신호 |
| `exec-enabled` | Create/UpdateService, Run/StartTask + `enableExecuteCommand=true` | 문을 여는 시도 |
| `run-task-command-override` | Run/StartTask + `overrides.containerOverrides.command` | 경로 3 |
| `privileged-task-def` / `root-task-def` | `RegisterTaskDefinition` 의 `privileged=true` / `readonlyRootFilesystem=false` | 가드를 우회해 콘솔로 등록한 경우 |
| `ssm-session-to-host` | `ssm:StartSession` | 경로 5 |
| `guard-duty-runtime` | GuardDuty 발견 사항 (ECSCluster, severity ≥ 4) | 경로 6: 런타임 이상 행위 |

```bash
# 일부러 시도해서 알림을 받아 봅니다 (실패해도 이벤트는 발생)
aws ecs execute-command --cluster $CLUSTER --task <api 태스크 ARN> --container app --interactive --command /bin/sh
```

### GuardDuty Runtime Monitoring (Fargate)
계정에 이미 GuardDuty detector 가 있으면 기능만 켭니다.
```bash
DET=$(aws guardduty list-detectors --query 'DetectorIds[0]' --output text)
aws guardduty update-detector --detector-id $DET --features \
  '[{"Name":"RUNTIME_MONITORING","Status":"ENABLED","AdditionalConfiguration":[{"Name":"ECS_FARGATE_AGENT_MANAGEMENT","Status":"ENABLED"}]}]'
```
- 켜면 *새로 시작되는* Fargate 태스크에 GuardDuty 보안 에이전트 사이드카가 자동으로 붙습니다. 이미 떠 있는 태스크에는 붙지 않으니 서비스를 재배포하세요.
- 사이드카 이미지는 GuardDuty 계정의 ECR 에서 받습니다. 실행 역할을 좁혀 두었다면 해당 리포지토리 ARN 을 허용해야 합니다(Lab 02 2절).
- 사이드카가 GuardDuty 로 데이터를 보내려면 GuardDuty VPC 엔드포인트가 필요합니다. 에이전트 자동 관리가 켜져 있으면 GuardDuty 가 직접 만듭니다.
- 리버스 셸, 새 바이너리 실행, 크립토마이너 같은 행위를 탐지합니다. 컨테이너에 백신을 넣는 대신 *행위 탐지*로 2.10.9(악성코드 통제)를 대체하는 근거가 됩니다.

## 5. Part D — Break-glass: 비상문 설계

막기만 하면 장애 대응 중에 누군가 몰래 문을 엽니다. 처음부터 비상문을 *통제된 형태로* 만들어 둡니다.

| 요소 | 구현 |
|---|---|
| 별도 역할 | `ecsdd-breakglass-exec` (SCP 예외는 이 역할만) |
| 본인 확인 | 신뢰 정책 `aws:MultiFactorAuthPresent=true`, `MultiFactorAuthAge < 900` |
| 시간 제한 | `maxSessionDuration = 1h` |
| 범위 제한 | `aws:ResourceTag/breakglass = allowed` 태그가 있는 태스크에만 `ecs:ExecuteCommand` |
| 추적 | 세션 이름에 티켓 번호(`bg-INC1234`) → CloudTrail 에 남음. 세션 입출력은 Exec 감사 로그(KMS) |
| 운영 서비스 보호 | 운영 서비스는 그대로 두고, **같은 태스크 정의 + Exec + 태그**로 디버그용 태스크를 따로 띄움 |
| 사후 검토 | 알림 규칙이 break-glass 사용도 알림 → 사후 리뷰 티켓 |

```bash
labs/03-block-container-login/breakglass.sh arn:aws:iam::$ACCOUNT_ID:mfa/<you> 123456 INC1234
```

> **디버그용 태스크도 distroless 면 셸이 없습니다.** 그럴 때는 디버그 도구가 든 이미지를 *사이드카로* 붙인 디버그 전용 태스크 정의를 미리 만들어 두고(`pidMode: task` 로 프로세스 공유), 그 태스크 정의는 break-glass 역할만 실행할 수 있게 합니다. Kubernetes 의 ephemeral debug container 와 같은 패턴입니다.

## 6. 정리
```bash
cd cdk && npx cdk destroy EcsDd-InsecureDemo -c insecureDemo=true --force
```

## 7. 토론 질문
1. "Exec 를 막으면 장애 대응을 어떻게 하나요?" → 관측성(Lab 08)이 먼저입니다. 구조화 로그, 태스크 단위 지표, 분산 추적이 있으면 대부분의 장애는 들어가지 않고도 진단할 수 있습니다. 나머지는 break-glass 로 처리합니다.
2. 태스크 역할 자격증명이 탈취됐다면 어떻게 알 수 있나요? → 그 자격증명이 VPC 밖(다른 IP)에서 쓰이면 CloudTrail `sourceIPAddress` 가 달라집니다. 중요 리소스에는 리소스 정책에 `aws:SourceVpce`/`aws:SourceVpc` 조건을 걸어 *VPC 밖에서 쓰면 거부되게* 만듭니다.
3. EC2 launch type 에서 `docker exec` 를 완전히 막을 수 있나요? → 호스트에 아무도 들어갈 수 없게 하는 것이 유일한 방법입니다(Bottlerocket, SSH 키 없음, SSM Deny). 그래서 "로그인 차단"이 요구사항이면 Fargate 나 Managed Instances 가 유리합니다.

## ISMS-P 증적으로 쓰는 것
| 항목 | 증적 |
|---|---|
| 2.6.2 | 서비스별 `enableExecuteCommand=false` 목록, Exec 금지 정책과 부착 대상, break-glass 역할 정의, Exec 세션 기록 샘플 |
| 2.5.5 | break-glass 사용 이력(CloudTrail `AssumeRole` + 세션 이름), 사후 검토 기록 |
| 2.9.5 | Exec 시도 알림 이력, 월간 점검 보고서 |
