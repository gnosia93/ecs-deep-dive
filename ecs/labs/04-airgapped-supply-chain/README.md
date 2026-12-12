# Lab 04 — 망분리형 이미지 반입: 인터넷과 맞닿는 곳을 한 곳으로 모은다

**목표**
- 운영 VPC 에 인터넷 경로가 없어도 외부 이미지(Fluent Bit, 베이스 이미지 등)를 쓸 수 있는 **반입(ingest) → 검사 → 승인(approved)** 파이프라인을 이해하고 직접 돌려 봅니다.
- 워크로드가 승인된 이미지만 실행할 수 있도록 **실행 역할 권한으로 강제**합니다.
- 반입 승인 기록이 자동으로 남는 것을 확인합니다(ISMS-P 2.6.7 증적, 금융권 망분리 대체 통제).

**소요**: 35분 · **스택**: `EcsDd-SupplyChain`

---

## 1. 왜 필요한가

망분리 환경에는 대부분 "망간 자료 전송 승인" 절차가 있습니다. 컨테이너 환경에서는 노드가 인터넷 레지스트리에서 이미지를 직접 받기 때문에 이 절차가 그대로는 성립하지 않습니다. 이 Lab 은 그 절차를 **이미지 반입 승인**으로 바꿉니다.

```
 인터넷                반입 영역 (ingest/)                       승인 영역 (approved/)              운영 VPC (NAT 없음)
 public.ecr.aws ──▶  ingest/<원본>  ──scan──▶ 승격기 ──▶ approved/<원본> (IMMUTABLE, KMS) ──▶ 태스크 실행 역할은
                     (pull through cache,             (CodeBuild)                                     approved/* 와 앱 리포만 pull
                      MUTABLE, 30일 만료)                  │
                                                         ▼
                                               S3: 반입 승인 기록(JSON)
```

| 원칙 | 구현 |
|---|---|
| 인터넷과 맞닿는 곳은 하나 | 외부 레지스트리에 접근하는 것은 **ECR pull through cache** 뿐입니다. 운영 VPC 에서는 VPC 엔드포인트로 ECR 만 봅니다 |
| 반입 영역에서 직접 실행 금지 | 워크로드 실행 역할에는 `ingest/*` 권한이 없습니다 |
| 승인은 기준에 따라 자동, 기록은 반드시 | Critical 0개, High 기준 이하일 때만 승격합니다. 승인이든 반려든 판정 결과를 JSON 으로 남깁니다 |
| 승인된 것은 바뀌지 않음 | `approved/*` 는 IMMUTABLE + KMS 입니다. 같은 태그로 다른 다이제스트를 올리려 하면 `REJECTED_TAG_COLLISION` 으로 반려됩니다 |
| 이미지 내용을 그대로 보존 | `crane copy` 로 **멀티 아키 index 를 다이제스트 그대로** 복사합니다. `docker pull/tag/push` 를 쓰면 한 아키텍처만 남고 다이제스트가 바뀝니다 |

> **실제 금융권 구성**에서는 반입 계정과 운영 계정을 나누고 `approved/*` 만 ECR **계정 간 복제**로 운영 계정에 보냅니다. 이 워크샵은 한 계정 안에서 리포지토리 접두사로 같은 구조를 흉내 냅니다.

## 2. 구성 요소 상세

### 2.1 Pull through cache 규칙
```ts
new ecr.CfnPullThroughCacheRule(this, 'EcrPublicCache', {
  ecrRepositoryPrefix: 'ingest',
  upstreamRegistry: 'ecr-public',
  upstreamRegistryUrl: 'public.ecr.aws',
});
```
- `<acct>.dkr.ecr.<region>.amazonaws.com/ingest/aws-observability/aws-for-fluent-bit:stable` 을 처음 pull 하면 ECR 이 upstream 에서 받아 리포지토리를 **자동으로 만듭니다.**
- 이때 리포지토리 설정은 **리포지토리 생성 템플릿**(`appliedFor: PULL_THROUGH_CACHE`)을 따릅니다. 반입 영역은 upstream 태그가 갱신되어야 하므로 MUTABLE 이고, 수명주기 정책으로 30일 뒤 만료됩니다.
- **함정 (실측)**: 리포지토리 생성 템플릿에 `resourceTags` 를 넣고 `customRoleArn` 을 지정하지 않았더니, 규칙 생성과 `validate-pull-through-cache-rule` 은 성공했는데 실제 pull 은 `not found` 로 실패했습니다. 원인은 CloudTrail 에 있었습니다. 서비스 연결 역할 `AWSServiceRoleForECRTemplate` 에 `ecr:TagResource` 권한이 없어서 `CreateRepository` 가 **AccessDenied** 로 실패했습니다. 태그나 KMS(CMK) 암호화를 템플릿에 넣으려면 해당 권한을 가진 `customRoleArn` 을 지정하세요. PTC 가 `not found` 를 내면 먼저 `aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=CreateRepository` 로 확인하는 것이 빠릅니다.
- Docker Hub, GHCR, Quay 같은 다른 upstream 은 Secrets Manager 에 자격 증명(`credentialArn`)을 저장해야 합니다. Docker Hub 는 익명 pull 에 속도 제한이 있으므로 운영에서는 반드시 인증을 설정하세요.

### 2.2 스캔 → 이벤트
레지스트리 스캔 구성에서 `ingest/*`, `approved/*`, `ecsdd/*` 를 대상으로 지정합니다. 스캔이 끝나면 이벤트가 나갑니다.

| 스캔 유형 | 이벤트 | 특징 |
|---|---|---|
| BASIC | `aws.ecr` / `ECR Image Scan` / `scan-status: COMPLETE` | OS 패키지 CVE. push 시 1회 |
| ENHANCED (Inspector) | `aws.inspector2` / `Inspector2 Scan` / `INITIAL_SCAN_COMPLETE` | OS + 언어 패키지(Go 모듈, npm, pip, jar). **새 CVE 가 나오면 지속적으로 재평가** |

> 운영 권장은 ENHANCED 입니다. 반입 때는 깨끗했던 이미지도 다음 주에 새 CVE 가 공개되면 취약해집니다. 지속 스캔이 있어야 2.11.2(취약점 점검)의 "주기적 점검"을 자동화할 수 있습니다.

### 2.3 승격기 (CodeBuild)
`cdk/lib/supply-chain-stack.ts` 의 buildspec 이 수행하는 순서는 다음과 같습니다.
1. 이벤트에서 받은 `REPO`, `DIGEST` 를 정규화합니다. Inspector 이벤트는 리포지토리 이름 대신 ARN 을 주기 때문입니다.
2. `describe-image-scan-findings` 로 심각도별 개수를 **다시 조회**합니다. 이벤트 값을 그대로 믿지 않고, 판정 시점의 최신 결과로 판단합니다.
3. `CRITICAL > MAX_CRITICAL` 또는 `HIGH > MAX_HIGH` 이면 반려합니다.
4. 승인되면 `approved/<원본>` 리포지토리를 만들고(IMMUTABLE, KMS, scan on push) `crane copy src@digest dst:tag` 를 실행합니다.
5. 판정 결과(시각, 원본, 다이제스트, 태그, 스캔 결과, 판정, 빌드 ARN)를 `s3://ecsdd-image-approvals-*/YYYY/MM/DD/*.json` 에 남깁니다.

승격기 역할의 권한은 `ingest/*` 읽기와 `approved/*` 쓰기뿐입니다. 앱 리포지토리에는 손댈 수 없습니다.

## 3. 실습

### 3.1 외부 이미지 반입
```bash
source scripts/env.sh
labs/04-airgapped-supply-chain/ingest-image.sh aws-observability/aws-for-fluent-bit:stable
```

기대 결과:
```
== 1. pull through cache 로 반입 ...
  ingest/aws-observability/aws-for-fluent-bit   MUTABLE
== 2. 스캔 완료 → 승격 빌드를 기다립니다
  build ecsdd-image-promoter:... → SUCCEEDED   (또는 FAILED = 반려)
== 3. 승인 영역 확인
  approved/aws-observability/aws-for-fluent-bit   stable   sha256:...
== 4. 반입 승인 기록
  { "verdict": "APPROVED", "scan": {"status":"COMPLETE","critical":0,"high":N}, "approver":"policy:auto", ... }
```

![promoter](../../docs/images/console-codebuild-promoter.png)

### 3.2 반려 체험
기준을 엄격하게 바꿔서 같은 이미지를 반려되게 만듭니다.
```bash
cd cdk && npx cdk deploy EcsDd-SupplyChain -c ingestMaxHigh=5 -c registryScanType=BASIC --require-approval never && cd ..
labs/04-airgapped-supply-chain/ingest-image.sh docker/library/python:3.12-slim
```
CodeBuild 로그에 `REJECTED: REJECTED_VULNERABLE` 가 나오고, S3 에도 반려 기록이 남습니다. *반려 기록도 증적입니다.*

### 3.3 승인된 이미지로 FireLens 켜기
```bash
cd cdk && npx cdk deploy EcsDd-Service -c useFireLens=true --require-approval never && cd ..
```
api/backend 태스크 정의에 `log-router` 컨테이너가 추가되고, 이미지는 `approved/aws-observability/aws-for-fluent-bit:stable` 에서 받습니다. NAT 없는 VPC 에서도 사이드카가 정상적으로 기동하는지 확인하세요.

### 3.4 반입 우회 시도
승인 단계를 건너뛰고 `ingest/` 이미지를 바로 실행해 봅니다. 실행 역할에 권한이 없으므로 실패해야 합니다.
```bash
TD=$(aws ecs describe-task-definition --task-definition ecsdd-backend --query taskDefinition --output json)
echo "$TD" | python3 -c '
import json,sys,os
td=json.load(sys.stdin)
for k in ["taskDefinitionArn","revision","status","requiresAttributes","compatibilities","registeredAt","registeredBy"]: td.pop(k,None)
td["family"]="ecsdd-bypass-test"
td["containerDefinitions"][0]["image"]=os.environ["REGISTRY"]+"/ingest/aws-observability/aws-for-fluent-bit:stable"
print(json.dumps(td))' > /tmp/bypass.json
aws ecs register-task-definition --cli-input-json file:///tmp/bypass.json --query 'taskDefinition.taskDefinitionArn'
SUBNET=$(aws ec2 describe-subnets --filters "Name=tag:aws-cdk:subnet-name,Values=app" --query 'Subnets[0].SubnetId' --output text)
SG=$(aws ecs describe-services --cluster $CLUSTER --services ecsdd-backend --query 'services[0].networkConfiguration.awsvpcConfiguration.securityGroups[0]' --output text)
T=$(aws ecs run-task --cluster $CLUSTER --task-definition ecsdd-bypass-test --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNET],securityGroups=[$SG]}" --query 'tasks[0].taskArn' --output text)
sleep 60; aws ecs describe-tasks --cluster $CLUSTER --tasks $T --query 'tasks[0].stoppedReason'
```
기대 결과: `CannotPullContainerError: ... not authorized to perform: ecr:BatchGetImage on resource: .../ingest/...`

정리:
```bash
aws ecs deregister-task-definition --task-definition ecsdd-bypass-test:1 >/dev/null
```

이 실패 메시지와 실행 역할 정책이 **"승인되지 않은 이미지는 실행되지 않는다"** 는 통제의 직접 증거입니다.

## 4. 인터넷 차단 증명
```bash
labs/04-airgapped-supply-chain/verify-egress.sh
```
- 앱 서브넷 라우팅 테이블: `local` 과 S3 프리픽스 리스트만 있습니다.
- NAT 게이트웨이: 0개
- VPC 엔드포인트 목록
- 실행 역할의 ECR pull 허용 범위: `ecsdd/app`, `approved/*`

## 5. 운영으로 확장할 때
| 주제 | 권장 |
|---|---|
| 계정 분리 | 반입 계정(인터넷 O) → 운영 계정(인터넷 X). `approved/*` 만 ECR 복제 규칙(필터: 접두사)으로 전달 |
| 사람의 승인 | 자동 판정 뒤에 수동 승인 단계를 추가(CodePipeline 수동 승인 또는 Step Functions + Slack). 승인자 ID 를 기록에 포함 |
| 서명 | 승인 시점에 서명(ECR managed signing 또는 Notation)하고, 배포 게이트(Lab 07 `PRE_SCALE_UP`)에서 검증 |
| 지속 재평가 | ENHANCED 스캔 + Inspector 발견 사항 이벤트 → 이미 승인된 이미지가 취약해지면 알림과 재빌드 티켓 |
| 앱 이미지 | 사내 CI 빌드 이미지도 같은 기준(스캔 + 서명 + 기록)을 거치게 하고, 베이스 이미지는 `approved/*` 에서만 가져옴 (`Dockerfile` 의 `ARG GO_IMAGE`, `ARG RUNTIME_IMAGE`) |

```bash
# 베이스 이미지까지 승인 경로에서 받는 빌드
labs/04-airgapped-supply-chain/ingest-image.sh docker/library/golang:1.25-bookworm
docker buildx build --build-arg GO_IMAGE=$REGISTRY/approved/docker/library/golang:1.25-bookworm ... app/
```

## 6. 토론 질문
1. 반입 영역 이미지를 MUTABLE 로 둔 이유는 무엇인가요? 승인 영역과 무엇이 다른가요?
2. Inspector 가 "승인 후" 새 Critical 을 찾으면, 실행 중인 서비스는 어떻게 해야 하나요? → 자동으로 중지하면 가용성 사고가 납니다. 알림 → 재빌드 → 배포 게이트 통과 → 교체의 SLA(예: Critical 7일)를 정하는 것이 일반적입니다.
3. pull through cache 가 upstream 장애 때 주는 이점은 무엇인가요? → 이미 캐시된 이미지는 upstream 이 내려가도 pull 할 수 있습니다. 대규모 스케일아웃 때 외부 레지스트리의 속도 제한도 피할 수 있습니다.

> **현장 사례**: 고객 사례 중 이 주제를 직접 다룬 글은 찾지 못했습니다. 두올테크(K5)의 "외부 CI → S3 핸드오프 → 사내 배포" 경계와 팀프레시(K7)의 하이브리드 환경 고려사항이 같은 원칙(경계를 한 곳으로 모은다)을 보여 줍니다. [docs/case-studies.md](../../docs/case-studies.md)
