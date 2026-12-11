# Lab 02 — 하드닝된 태스크 정의와 Policy as Code

**목표**
- 태스크 정의 필드마다 *막는 위협*을 설명할 수 있게 됩니다.
- 실행 역할(execution role)과 태스크 역할(task role)을 분리하고 최소 권한으로 만드는 방법을 익힙니다.
- 보안 기본값이 사라지지 않도록 **합성 시점(CDK Aspect + cdk-nag), CI(린터), 운영 중(AWS Config)** 세 겹으로 지키는 구조를 만듭니다.

**소요**: 40분 · **파일**: `cdk/lib/constructs/hardened-fargate-service.ts`, `cdk/lib/aspects/ecs-security-guard.ts`, `tools/taskdef-lint.py`

---

## 1. 태스크 정의 위협 모델

`HardenedFargateService` Construct 가 강제하는 값과 그 이유입니다.

| 필드 | 값 | 막는 것 | 공격 시나리오 (없을 때) |
|---|---|---|---|
| `readonlyRootFilesystem` | `true` | 웹셸/백도어 설치, 바이너리 변조 | 업로드 취약점으로 `/usr/local/bin/x` 를 쓰고 실행 |
| `volumes: tmp` + `mountPoints: /tmp` | 쓰기 가능한 곳은 `/tmp` 하나 | 앱이 필요한 임시 쓰기는 허용 | — |
| `user` | `65532:65532` | 권한 상승, 파일 소유권 악용 | root 로 `/etc/passwd` 수정, 마운트된 볼륨 장악 |
| `linuxParameters.capabilities.drop` | `ALL` | raw socket(ARP 스푸핑), chown, setuid 비트 악용 | Docker 기본 capability 14개(`NET_RAW`, `CHOWN`, `SETUID` 등)로 같은 ENI 의 트래픽 조작 |
| `privileged` | `false` | 호스트 장치 접근 | (Fargate 는 원래 불가. EC2 launch type 에서는 치명적) |
| `linuxParameters.initProcessEnabled` | `true` | 좀비 프로세스 누적, SIGTERM 미전달 | 셸 래퍼 스크립트가 PID 1 이면 SIGTERM 이 앱에 안 가서 매번 SIGKILL → 진행 중 요청 유실 |
| `secrets` (Secrets Manager) | 평문 `environment` 금지 | 콘솔/API/로그로 비밀 노출 | `DescribeTaskDefinition` 권한만 있어도 평문 env 를 볼 수 있음 |
| `healthCheck` | `["CMD","/app","-healthcheck"]` | 프로세스는 살았지만 응답하지 않는 상태 | — (distroless 에는 curl 이 없으므로 **앱 바이너리 자체에 헬스체크 모드**를 둡니다) |
| `versionConsistency` | `enabled` | 배포 중 태그 드리프트 | Lab 01 |
| `ulimits.nofile` | 65535 | 대규모 연결에서 `too many open files` | Lab 06 |
| `stopTimeout` | 45s | 드레인 중 강제 종료 | Lab 06 |
| `logConfiguration.mode` | `non-blocking` + 25MiB 버퍼 | 로그 백엔드 지연 때문에 앱이 멈추는 문제 | Lab 08 |
| 서비스 `enableExecuteCommand` | `false` | 컨테이너 로그인 | Lab 03 |
| 서비스 `assignPublicIp` | `false` | 태스크 직접 노출 | — |
| 태스크 SG egress | VPC 443, S3 프리픽스 443, VPC 8080 만 | 횡적 이동, 유출 | `allowAllOutbound` 기본값 그대로 |

> **Fargate 가 이미 막아 주는 것**: `privileged`, `hostNetwork`, 호스트 경로 볼륨, `pidMode: host` 는 Fargate 에서 아예 쓸 수 없습니다. 하지만 같은 태스크 정의를 EC2 launch type / Managed Instances 로 옮기면 열립니다. 그래서 가드는 이 필드들도 검사합니다.

## 2. 두 개의 역할 — 가장 많이 틀리는 부분

```
실행 역할 (execution role)          태스크 역할 (task role)
 사용 주체: ECS/Fargate 에이전트       사용 주체: 앱 코드 (169.254.170.2)
 용도: 이미지 pull, 로그, 시크릿 주입    용도: 앱의 AWS API 호출
 노출: 앱이 이 자격증명에 접근할 수 없음   노출: 태스크 안 모든 프로세스가 접근 가능
```

### 관리형 정책 `AmazonECSTaskExecutionRolePolicy` 의 함정
이 정책은 `ecr:BatchGetImage` 를 **`Resource: "*"`** 로 허용합니다. 누군가 태스크 정의의 이미지를 계정 안 아무 리포지토리로 바꿔도 실행됩니다. 그러면 "승인된 이미지만 실행" 통제(Lab 04, ISMS-P 2.6.7)가 깨집니다.

Construct 는 실행 역할을 직접 만듭니다.
```ts
actions:  ['ecr:BatchGetImage', 'ecr:GetDownloadUrlForLayer', 'ecr:BatchCheckLayerAvailability'],
resources: [appRepo.repositoryArn, 'arn:aws:ecr:<region>:<acct>:repository/approved/*'],
```
- `ecr:GetAuthorizationToken` 은 리소스 수준 권한을 지원하지 않으므로 `*` 입니다.
- 로그 쓰기는 자기 로그 그룹에만 허용합니다.
- **GuardDuty Runtime Monitoring 을 켜면** GuardDuty 가 사이드카를 자동으로 주입하는데, 그 이미지는 *GuardDuty 소유 계정의 ECR* 에서 받습니다. 실행 역할을 이렇게 좁혀 두면 사이드카 pull 이 실패할 수 있으니, GuardDuty 문서에 나온 리전별 리포지토리 ARN 을 `extraPullRepositoryArns` 에 추가하세요.

### 신뢰 정책에 `aws:SourceArn` / `aws:SourceAccount`
`ecs-tasks.amazonaws.com` 이 역할을 assume 할 때 *이 계정의 ECS 리소스*에서 온 요청만 허용합니다(confused deputy 방지).

### 태스크 역할에 `Deny ssmmessages:*`
ECS Exec 의 데이터 채널은 **태스크 역할**의 `ssmmessages:*` 권한으로 열립니다. Deny 를 명시해 두면 누군가 서비스에서 Exec 를 켜도 세션이 열리지 않습니다. 실수로 여는 것을 막는 두 번째 잠금장치입니다(Lab 03).

## 3. 세 겹의 가드

Kubernetes 에서는 Pod Security Admission 이나 Kyverno 가 *API 서버에서* 배포를 거부합니다. ECS 에는 그 역할을 하는 admission 단계가 없고, `RegisterTaskDefinition` 의 `privileged` 나 `readonlyRootFilesystem` 을 IAM 조건 키로 막을 수도 없습니다. 그래서 세 군데에서 같은 규칙을 검사합니다.

| 단계 | 도구 | 잡는 것 | 실패 시 |
|---|---|---|---|
| ① 합성 | `EcsSecurityGuard` (CDK Aspect) + **cdk-nag** AwsSolutions 팩 | CDK 로 만든 모든 태스크 정의/서비스 | `cdk synth` 실패 → PR 에서 차단 |
| ② CI / 배포 직전 | `tools/taskdef-lint.py` | CDK 밖에서 만든 JSON, 다른 팀의 파이프라인 | 종료 코드 1 |
| ③ 운영 중 | AWS Config 관리형 규칙 | 콘솔에서 누군가 직접 등록한 것 | 비준수 표시 + (Lab 03) EventBridge 알림 |

### 3.1 합성 시점 가드 체험
```bash
cd cdk
# 취약 데모 스택은 warn 모드: 위반이 경고로 보입니다
npx cdk synth EcsDd-InsecureDemo -c insecureDemo=true 2>&1 | grep EcsSecurityGuard
```
```
WARNING [EcsSecurityGuard:READONLY_ROOT] container "app": readonlyRootFilesystem=true 필요 (쓰기는 /tmp 볼륨으로)
WARNING [EcsSecurityGuard:NON_ROOT_USER] container "app": user=(미지정=root) - UID != 0 지정 필요
WARNING [EcsSecurityGuard:DROP_ALL_CAPS] container "app": linuxParameters.capabilities.drop 에 ALL 필요
WARNING [EcsSecurityGuard:NO_PLAINTEXT_SECRET_ENV] container "app": 평문 환경변수에 시크릿으로 보이는 키: DB_PASSWORD
WARNING [EcsSecurityGuard:NO_EXEC] enableExecuteCommand=true - 운영 서비스는 ECS Exec 금지
```

이제 운영 서비스를 일부러 망가뜨려 봅니다. `cdk/lib/constructs/hardened-fargate-service.ts` 에서 `readonlyRootFilesystem: true` 를 `false` 로 바꾸고 합성합니다.
```bash
npx cdk synth EcsDd-Service
# → ERROR [EcsSecurityGuard:READONLY_ROOT] ... / Synthesis finished with errors
```
원래대로 되돌리세요.

### 3.2 예외는 사유와 함께 코드로
FireLens(Fluent Bit) 같은 벤더 이미지는 루트 파일시스템에 쓰기가 필요할 수 있습니다. 가드를 끄지 말고 **해당 컨테이너, 해당 규칙만** 예외로 둡니다.
```ts
EcsSecurityGuard.exempt(taskDef, 'log-router', ['READONLY_ROOT'],
  'aws-for-fluent-bit 가 /fluent-bit/etc 에 설정을 렌더링함 (벤더 이미지, 2026-Q1 재검토)');
```
예외를 추가하는 PR 과 그 승인 기록이 곧 *보안 예외 승인 증적*입니다(ISMS-P 2.9.1). cdk-nag 예외도 같은 원칙으로 `cdk/lib/nag-suppressions.ts` 한 파일에 모았습니다.

### 3.3 CI 린터
```bash
python3 tools/taskdef-lint.py labs/02-hardened-taskdef/examples/*.json
python3 tools/taskdef-lint.py --family ecsdd-api          # 배포된 최신 리비전
python3 tools/taskdef-lint.py --all-active --format json  # 계정 전체 → 증적
```
CDK Aspect 에 없는 **허용 레지스트리 검사**(사내 ECR 이 아니면 ERROR)와 **값 패턴 검사**(AKIA… 액세스 키, PEM 개인키)가 추가돼 있습니다.

### 3.4 실제로 하드닝됐는지 앱이 스스로 증명
대시보드의 "런타임 보안 상태" 카드는 앱이 실행 중에 직접 확인한 값입니다. `/` 에 임시 파일을 만들어 보고, `getuid()` 결과를 표시합니다.
```bash
curl -s $ALB_URL/api/info | python3 -m json.tool | grep -E '"uid"|rootfs_writable|arch'
#   "uid": 65532,  "rootfs_writable": false,  "arch": "arm64"
```

## 4. 단위 테스트로 회귀 방지
보안 기본값은 리팩터링하다가 조용히 사라지기 쉽습니다. `cdk/test/workshop.test.ts` 는 다음을 검사합니다.
- 컨테이너가 read-only, non-root, `drop ALL`, init, version consistency 인지
- 모든 서비스가 Exec 비활성, 퍼블릭 IP 없음인지
- 실행 역할의 ECR pull 권한이 `*` 가 아닌지
- 태스크 역할에 `ssmmessages` Deny 가 있는지
- 가드가 8가지 위반을 모두 에러로 잡는지, 예외는 지정한 규칙만 면제하는지

```bash
cd cdk && npm test
```

## 5. 토론 질문
1. `readonlyRootFilesystem` 을 켰더니 앱이 `/var/cache/...` 에 쓰다가 죽습니다. 어떻게 하나요? → 그 경로에 빈 볼륨을 마운트합니다. 경로 목록은 `strace -e trace=file` 이나 `docker diff` 로 찾습니다.
2. 시크릿을 `secrets` 로 주입해도 컨테이너 안에서는 결국 환경변수입니다. 그러면 무엇이 나아진 건가요? → 태스크 정의/API/콘솔/CloudTrail 에 평문이 남지 않고, 시크릿 접근이 IAM 과 KMS 로 통제되며 접근 기록이 남습니다. 컨테이너 내부 노출까지 줄이려면 앱이 SDK 로 직접 가져오고 메모리에만 두는 방식을 씁니다.
3. 태스크 역할 권한이 전혀 없어도 되는 서비스는 어떤 건가요? → AWS API 를 호출하지 않는 서비스는 역할을 비워 두는 것이 가장 안전합니다. 이 워크샵의 api/backend 가 그렇습니다.
