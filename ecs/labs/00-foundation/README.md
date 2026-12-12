# Lab 00 — Foundation: Fargate 의 내부 구조와 "기본값을 바꾼" 기반

**목표**
- Fargate 태스크 하나가 뜰 때 실제로 무엇이 만들어지는지(마이크로 VM, ENI, 에이전트) 이해합니다.
- 인터넷 경로가 **전혀 없는** VPC 에서 ECS 가 동작하려면 무엇이 필요한지 이해합니다.
- 클러스터 수준의 보안 설정 3가지를 이해합니다: Exec 감사 강제, Fargate 스토리지 CMK, Container Insights enhanced.

**소요**: 30분 · **스택**: `EcsDd-Foundation`

---

## 1. 배경 — Fargate 태스크 하나의 해부

```
┌──────────────────────────── Fargate 태스크 = 전용 마이크로 VM (Firecracker) ───────────────────────────┐
│  커널을 다른 고객/다른 태스크와 공유하지 않음 → 컨테이너 탈출이 곧 "호스트 장악"이 되지 않는 이유     │
│                                                                                                        │
│   Fargate agent / ECS agent (AWS 관리, 고객 접근 불가)                                                 │
│   ├─ 이미지 pull (실행 역할 자격증명)            ← ECR API/DKR 엔드포인트 + S3(레이어)                  │
│   ├─ 로그 전달 (awslogs)                         ← CloudWatch Logs 엔드포인트                           │
│   ├─ 시크릿 주입 (Secrets Manager/SSM)           ← Secrets Manager 엔드포인트, KMS                      │
│   └─ 169.254.170.2  태스크 역할 자격증명 엔드포인트 (태스크 안의 모든 프로세스가 접근 가능!)          │
│                                                                                                        │
│   [ app 컨테이너 ]  [ Service Connect(Envoy) ]  [ (선택) FireLens ]  [ (자동) GuardDuty 에이전트 ]     │
│                                                                                                        │
│   ENI (awsvpc) ── 태스크 전용 사설 IP + 태스크 전용 보안 그룹                                          │
└────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

300–400 레벨에서 꼭 짚어야 하는 사실:

1. **격리 경계는 VM 입니다.** EC2 launch type 에서는 여러 태스크가 한 커널을 공유합니다. 민감한 워크로드를 Fargate 에 두는 이유가 여기 있습니다. Kubernetes 세미나에서 "격리가 약하다"는 걱정에 대한 답이 "Fargate(태스크마다 격리)"인 것과 같은 이유입니다.
2. **이미지 pull, 로그 전송, 시크릿 주입은 *실행 역할(execution role)* 로 합니다.** 앱 코드가 쓰는 *태스크 역할(task role)* 과는 다른 역할입니다. Lab 02 에서 두 역할을 분리하는 의미를 다룹니다.
3. **169.254.170.2 는 태스크 안의 모든 프로세스가 접근할 수 있습니다.** 앱이 RCE 를 당하면 태스크 역할 자격 증명이 바로 노출됩니다. 그래서 "로그인 차단"은 태스크 역할 최소 권한과 한 세트로 봐야 합니다(Lab 03).
4. **awsvpc = 태스크마다 ENI 하나입니다.** 스케일아웃할 때 ENI 할당 시간이 기동 시간에 들어가고, 서브넷 IP 수가 최대 태스크 수의 상한이 됩니다(Lab 06). 이 워크샵은 앱 서브넷을 `/19`(8,187개 IP) × 3AZ 로 잡았습니다.

## 2. 무엇을 만드는가

| 리소스 | 설정 | 왜 |
|---|---|---|
| VPC | 3AZ, `public`(ALB 전용) + `app`(태스크), **NAT 0개** | 태스크가 인터넷으로 나갈 경로가 아예 없습니다. 악성코드 다운로드, C2 통신, 데이터 유출 경로를 설정으로 차단합니다 (ISMS-P 2.6.7) |
| 게이트웨이 엔드포인트 | S3 | ECR 이미지 **레이어는 S3 에서** 내려받습니다. 이게 없으면 pull 이 멈춥니다 |
| 인터페이스 엔드포인트 | ECR api, ECR dkr, Logs, Monitoring, STS, Secrets Manager, KMS, SSM, SSM Messages | 태스크 기동과 운영에 필요한 AWS API. SSM 두 개는 break-glass Exec 와 FIS 용이며 평상시에는 IAM 으로 막습니다 |
| Flow Logs | ALL → S3 | 차단된 연결 시도도 남깁니다 (2.6.1/2.9.4 증적) |
| KMS 키 | 회전 ON, 키 정책에 Logs/Fargate/EventBridge 를 **암호화 컨텍스트 조건**으로 허용 | ECR, 로그, Exec 세션, Fargate 임시 스토리지를 한 CMK 로 암호화합니다 |
| ECR `ecsdd/app` | `IMMUTABLE`, KMS, scan on push, 수명주기 정책 | 태그 덮어쓰기 금지: `v1` 이 다른 바이트를 가리키게 되는 일을 원천 차단합니다 |
| ECS 클러스터 | Container Insights **enhanced**, Exec 로깅 `OVERRIDE`(KMS + CloudWatch), Fargate 임시 스토리지 CMK, Service Connect 기본 네임스페이스 | 아래 3절 |
| ALB | 80(운영) + 8080(테스트) 리스너, `drop_invalid_header_fields`, desync `strictest`, idle 60s, 액세스 로그 | 8080 은 Blue/Green 의 테스트 트래픽용입니다 (Lab 07) |

### 왜 이 엔드포인트들이 "최소 집합"인가

NAT 를 없애고 태스크를 띄워 보면 어느 엔드포인트가 빠졌을 때 어떻게 실패하는지 확인할 수 있습니다.

| 빠진 엔드포인트 | 증상 (`stoppedReason`) |
|---|---|
| ECR api / dkr | `CannotPullContainerError: ... dial tcp ... i/o timeout` |
| S3 gateway | 매니페스트는 받는데 레이어에서 멈춤 → 같은 timeout |
| Logs | `ResourceInitializationError: failed to validate logger args` |
| Secrets Manager | `ResourceInitializationError: unable to pull secrets or registry auth` |
| KMS | KMS 로 암호화된 시크릿/이미지 복호화 실패 |
| STS | 앱이 AWS SDK 로 리전 STS 를 호출할 때 timeout (SDK 설정에 따라 다름) |

> **실습 팁**: 엔드포인트 하나를 콘솔에서 잠깐 지우고 `aws ecs describe-tasks ... --query 'tasks[].stoppedReason'` 으로 실패 메시지를 확인해 보세요. 운영 장애 대응에서 이 메시지를 알아보는 능력이 중요합니다.

## 3. 클러스터 수준 보안 설정 3가지

### 3.1 ECS Exec 감사 강제 (`executeCommandConfiguration.logging = OVERRIDE`)
Exec 를 *막는 것*은 Lab 03 의 주제입니다. 여기서는 막는 것이 실패하거나 break-glass 로 열었을 때를 대비해, 세션 **입출력 전체**를 KMS 로 암호화하고 CloudWatch Logs 그룹 `/ecsdd/ecs-exec-audit` 에 남기도록 클러스터에 강제합니다.

- `DEFAULT` 는 태스크의 awslogs 설정을 따르므로, 태스크 정의를 바꾸면 감사 로그를 끌 수 있습니다. `OVERRIDE` 는 클러스터 소유자가 정한 위치로 무조건 보냅니다.
- CloudTrail 에는 `ExecuteCommand` 호출 사실만 남습니다. **셸 안에서 실행한 명령은 이 로그 그룹에만 남습니다.** (Kubernetes 에서 `kubectl exec` 의 audit 로그에 셸 명령이 남지 않는 문제와 같습니다)

### 3.2 Fargate 임시 스토리지 CMK (`managedStorageConfiguration`)
Fargate 임시 스토리지는 기본적으로 AWS 소유 키로 암호화됩니다. 고객 관리형 키를 쓰면 다음이 가능해집니다.
- 키 정책으로 *어느 클러스터가* 이 키를 쓸 수 있는지 제한합니다. 암호화 컨텍스트 `aws:ecs:clusterName` 조건을 씁니다.
- 키 사용 내역이 CloudTrail 에 남아 2.7.2(암호키 관리) 증적이 됩니다.

키 정책 조각 (`cdk/lib/foundation-stack.ts`):
```json
{ "Principal": {"Service": "fargate.amazonaws.com"},
  "Action": "kms:GenerateDataKeyWithoutPlaintext",
  "Condition": {"StringEquals": {
    "kms:EncryptionContext:aws:ecs:clusterAccount": ["<account>"],
    "kms:EncryptionContext:aws:ecs:clusterName":    ["ecsdd-cluster"] }}}
```

### 3.3 Container Insights `enhanced`
기존 Container Insights 는 서비스 단위 지표만 줍니다. enhanced 는 **태스크·컨테이너 단위** 지표(CPU, 메모리, 네트워크, 재시작 횟수 등)와 큐레이션된 대시보드를 제공합니다. 대규모 서비스에서 "어느 태스크가 느린가"를 찾을 때 필요합니다(Lab 06, 08).

## 4. 실습

```bash
source scripts/env.sh
cd cdk && npm ci

# 합성만 해서 보안 가드/cdk-nag 결과 보기 (배포 전 리뷰)
npx cdk synth EcsDd-Foundation --quiet

# 배포 (약 6-8분, 엔드포인트 생성이 대부분)
npx cdk deploy EcsDd-Foundation --require-approval never
```

### 확인 1 — 인터넷 경로 없음
```bash
../labs/04-airgapped-supply-chain/verify-egress.sh
```
기대 결과: `app` 서브넷 라우팅 테이블에 `local` 과 S3 프리픽스 리스트(`pl-...`)만 있고 `0.0.0.0/0` 이 없어야 합니다. NAT 게이트웨이 수는 `0` 입니다.

### 확인 2 — 클러스터 설정
```bash
aws ecs describe-clusters --clusters $CLUSTER --include SETTINGS CONFIGURATIONS \
  --query 'clusters[0].{settings:settings,exec:configuration.executeCommandConfiguration,storage:configuration.managedStorageConfiguration}'
```
기대 결과: `containerInsights=enhanced`, `logging=OVERRIDE`, `fargateEphemeralStorageKmsKeyId` 가 설정되어 있어야 합니다.

![cluster](../../docs/images/console-ecs-cluster.png)

## 5. 토론 질문 (진행자용)

1. NAT 를 없애면 앱이 외부 SaaS(결제, 메시징)를 호출해야 할 때는 어떻게 하나요? → 전용 egress VPC + Network Firewall 도메인 허용 목록, 또는 PrivateLink 를 지원하는 SaaS 를 쓰는 방법을 비교합니다.
2. 인터페이스 엔드포인트 비용(엔드포인트 × AZ × 시간)과 NAT 데이터 처리 비용 중 어느 쪽이 큰가요? → 이미지 pull 이 많은 대규모 클러스터는 NAT 데이터 처리 비용이 압도적으로 큽니다. S3 게이트웨이 엔드포인트는 무료입니다.
3. 태스크가 `/19` 서브넷 3개를 다 쓰면 어떻게 되나요? → 태스크가 `PROVISIONING` 에서 실패합니다. 대안은 Lab 06 에서 다룹니다.

## 운영 체크리스트
- [ ] 앱 서브넷 라우팅에 `0.0.0.0/0` 이 없거나, 있다면 egress 필터링(Network Firewall)을 거친다
- [ ] 클러스터 Exec 로깅이 `OVERRIDE` + KMS 다
- [ ] Container Insights 가 enhanced 다 (계정 기본값: `aws ecs put-account-setting-default --name containerInsights --value enhanced`)
- [ ] ECR 리포지토리는 모두 `IMMUTABLE` 이다 (Config 규칙 `ecr-private-tag-immutability-enabled`)
