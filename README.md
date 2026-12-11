# Amazon ECS Deep Dive Workshop (Level 300–400)

> **보안, 대규모 트래픽, 최신 기능**을 "왜 그렇게 동작하는가"까지 파고드는 Amazon ECS 심화 워크샵입니다.
> 모든 인프라는 **AWS CDK(TypeScript)** 로 만들고, 각 Lab 은 CDK context 값 하나를 바꿔 다시 배포하며 진행합니다.

![dashboard](docs/images/app-dashboard.png)

---

## 이 워크샵이 다른 점

| 일반적인 ECS 워크샵 | 이 워크샵 |
|---|---|
| 콘솔에서 서비스 생성 | 보안 기본값이 켜진 서비스를 CDK Construct 로 만들고, **그 기본값 하나하나를 해부** |
| "ECS Exec 로 접속해 보세요" | **ECS Exec 를 포함한 컨테이너 로그인 경로를 전부 닫고**, 닫혔음을 증명하고, 비상 시에만 통제된 방식으로 여는 절차까지 |
| 오토스케일링 켜기 | 태스크 기동 시간을 **ENI/이미지 pull/시작/헬스체크 단계로 분해**하고, 블루/그린에서 `ALBRequestCountPerTarget` 이 왜 깨지는지까지 |
| CodeDeploy 블루/그린 | **ECS 네이티브 Blue/Green · Canary · Linear** + 라이프사이클 훅(배포 게이트, 스모크 테스트) + 알람 자동 롤백 |
| 퍼블릭 이미지 사용 | **NAT 없는 VPC**, pull-through cache → 스캔 → 승인(`approved/`) 경로로만 이미지 반입 |
| 보안은 별도 챕터 | ISMS-P 항목별로 **대체 통제와 증적을 CDK 스택과 스크립트로 구현** |

## 대상

- ECS 를 운영 중이거나 도입을 결정한 엔지니어, SRE, 보안 엔지니어, 솔루션 아키텍트
- 전제 지식: ECS 기본 개념(클러스터/서비스/태스크 정의), VPC, IAM, 컨테이너 이미지 빌드 경험

## 아키텍처

```
                               ┌───────────────────────────────── VPC 10.40.0.0/16 (3 AZ, NAT 없음) ─────────────────────────────────┐
Internet ──▶ ALB :80 (prod) ───┼─▶ TG blue ─┐                                                                                      │
             ALB :8080 (test) ─┼─▶ TG green ┴─▶ api tasks (Fargate ARM64, distroless, RO rootfs, non-root, Exec OFF)              │
                               │                    │  Service Connect (Envoy)                                                    │
                               │                    ▼                                                                             │
                               │               backend tasks (동일 하드닝, api SG 에서만 8080 허용)                               │
                               │                                                                                                  │
                               │   VPC Endpoints: ECR api/dkr · S3(gw) · Logs · Monitoring · STS · Secrets Manager · KMS · SSM*   │
                               └──────────────────────────────────────────────────────────────────────────────────────────────────┘
 공급망:   public.ecr.aws ─(pull through cache)─▶ ingest/* ─scan─▶ CodeBuild 승격기 ─▶ approved/* ─▶ 워크로드 실행 역할은 여기만 pull
 탐지:     CloudTrail(무결성 검증, Object Lock) · EventBridge(Exec 시도/권한 상승 태스크 정의) · Config 규칙 · GuardDuty Runtime
 배포:     ECS native Blue/Green(기본) | Canary | Linear | Rolling  +  PRE_SCALE_UP 이미지 게이트 · POST_TEST_TRAFFIC_SHIFT 스모크 테스트
```

CDK 스택 구성 (`cdk/`)

| 스택 | 내용 | 관련 Lab |
|---|---|---|
| `EcsDd-Foundation` | VPC(egress-less), VPC 엔드포인트, KMS, ECR(IMMUTABLE), ECS 클러스터(Container Insights enhanced, Exec 감사 강제, Fargate 스토리지 CMK), ALB | 00 |
| `EcsDd-SupplyChain` | 레지스트리 스캔, pull through cache, 리포지토리 생성 템플릿, 이미지 승격 파이프라인, (선택) ECR managed signing | 01, 04 |
| `EcsDd-Compliance` | CloudTrail + Object Lock, 탐지 규칙(EventBridge→SNS), Exec 금지 정책, break-glass 역할, Config 규칙, (선택) GuardDuty | 03, 11 |
| `EcsDd-Service` | `HardenedFargateService` ×2(api/backend), Blue/Green + 훅, 오토스케일링(CPU·요청수·예측), 대시보드 | 02, 05–08 |
| `EcsDd-GameDay` | AWS FIS 실험 템플릿 3종 | 09 |
| `EcsDd-InsecureDemo` | (선택, `-c insecureDemo=true`) 일부러 취약하게 만든 서비스 | 03 |

## 아젠다 (풀데이 약 7시간, 하프데이는 ★ 표시만)

| # | Lab | 주제 | 시간 |
|---|---|---|---|
| 00 | [Foundation](labs/00-foundation/README.md) ★ | Fargate 내부 구조, awsvpc/ENI, egress-less VPC, 엔드포인트, 클러스터 보안 설정 | 30분 |
| 01 | [컨테이너 이미지 최신 아키텍처](labs/01-image-architecture/README.md) ★ | 멀티 스테이지·멀티 아키(Graviton)·distroless, OCI index/attestation(SBOM·provenance), zstd vs SOCI, 태그→다이제스트 고정, 서명 | 45분 |
| 02 | [하드닝된 태스크 정의와 Policy as Code](labs/02-hardened-taskdef/README.md) ★ | 태스크 정의 필드별 위협 모델, 실행 역할 vs 태스크 역할, CDK Aspect·cdk-nag·린터·Config 의 3중 가드 | 40분 |
| 03 | [컨테이너 로그인 차단](labs/03-block-container-login/README.md) ★ | ECS Exec 내부 동작, 공격 시연, 6가지 경로 차단, 탐지, break-glass | 50분 |
| 04 | [망분리형 이미지 반입](labs/04-airgapped-supply-chain/README.md) | pull through cache → 스캔 → 승인, 반입 승인 기록, 우회 시도 | 35분 |
| 05 | [서비스 간 통신](labs/05-service-networking/README.md) | Service Connect(Envoy) 내부, SG 기반 east-west 통제, TLS, VPC Lattice 비교 | 30분 |
| 06 | [대규모 트래픽](labs/06-large-scale-traffic/README.md) ★ | 스케일아웃 지연 분해, 3단 오토스케일링, Fargate Spot, 그레이스풀 셧다운, 502 의 원인, 한도와 서브넷 설계 | 60분 |
| 07 | [무중단 배포](labs/07-deployments/README.md) ★ | 네이티브 Blue/Green·Canary·Linear, 라이프사이클 훅, 알람 롤백, 불량 릴리스 자동 롤백 | 45분 |
| 08 | [관측성](labs/08-observability/README.md) | Container Insights enhanced, 구조화 로그, 접속기록, FireLens, non-blocking 로그 | 25분 |
| 09 | [GameDay](labs/09-gameday/README.md) | AWS FIS 로 태스크 대량 종료, 중지 조건, 회복 시간 측정 | 30분 |
| 10 | [최신 기능 총정리](labs/10-latest-features/README.md) | ECS Managed Instances, Express Mode, EBS 볼륨, 컨테이너 재시작 정책, AZ 리밸런싱 등 | 30분 |
| 11 | [ISMS-P 매핑과 증적 자동화](labs/11-isms-p/README.md) | 항목별 "기존 심사 / 컨테이너에서 / 대체 통제 / 증적" 과 수집 스크립트 | 30분 |
| - | [ISMS-P 대응표](docs/isms-p-mapping.md) | 인증기준 30개 항목별 기존 심사 / 컨테이너에서 / 대체 통제 / 증적 / 실측 결과 | 참고 |
| - | [현장 사례](docs/case-studies.md) | ECS 를 대규모로 쓰는 회사들의 엔지니어링 블로그 정리 | 참고 |

## 빠른 시작

```bash
# 0) 필요 도구: AWS CLI v2, Node.js 20+, Docker(buildx), Python 3.9+, (선택) k6
git clone https://github.com/gnosia93/ecs-deep-dive.git && cd ecs-deep-dive
export WORKSHOP_REGION=ap-northeast-2          # 셸의 AWS_REGION 과 무관하게 워크샵 리전 고정
source scripts/env.sh

# 1) CDK 준비
cd cdk && npm ci && npx cdk bootstrap aws://$ACCOUNT_ID/$AWS_REGION && cd ..

# 2) 계정 상태에 맞게 플래그 결정 (Lab 00 README 의 "계정 단위 설정" 참고)
#    이미 Config recorder 가 있으면 -c configRecorderExists=true
#    Inspector 를 쓰지 않으면 -c registryScanType=BASIC
cd cdk
npx cdk deploy EcsDd-Foundation --require-approval never

# 3) 이미지 빌드/푸시 (멀티 아키, SBOM, provenance)
../labs/01-image-architecture/build-push.sh v1

# 4) 나머지 스택
npx cdk deploy EcsDd-SupplyChain EcsDd-Compliance EcsDd-Service EcsDd-GameDay --require-approval never -c configRecorderExists=true

open "$ALB_URL"      # 대시보드
```

## 비용과 정리

- 시간당 대략 **US$1 내외**입니다. 인터페이스 엔드포인트 10개 × 3AZ, ALB, Fargate ARM 태스크 약 8개 기준입니다. NAT 게이트웨이는 기본으로 만들지 않습니다.
- 정리 방법: [docs/cleanup.md](docs/cleanup.md). 감사 버킷은 Object Lock 보존 기간이 지나야 삭제할 수 있습니다(기본 1일).

## 계정 단위 설정에 대한 주의

다음 리소스는 **계정(또는 리전)에 하나뿐인 설정**을 바꿉니다. 공용 계정에서는 담당자와 먼저 협의하세요.

| 설정 | 기본값 | 끄는 방법 |
|---|---|---|
| ECR 레지스트리 스캔 구성 | ENHANCED (Inspector) | `-c registryScanType=BASIC` 또는 `-c enableRegistryScanning=false` |
| ECR managed signing | 끔 | `-c enableManagedSigning=true` 로 켬 |
| Config recorder | 만들지 않음 | 없을 때만 `-c createConfigRecorder=true` |
| GuardDuty detector | 만들지 않음 | 없을 때만 `-c enableGuardDuty=true` (있으면 Lab 03 의 CLI 로 기능만 켬) |

## 저장소 구조

```
app/                    샘플 앱 (Go, 표준 라이브러리만) + Dockerfile(운영) + Dockerfile.bad(안티패턴)
cdk/                    CDK 앱 (lib/constructs/hardened-fargate-service.ts 가 핵심)
  lib/aspects/          EcsSecurityGuard — 합성 시점 보안 정책
  lambda/bg-hooks/      Blue/Green 라이프사이클 훅 (이미지 게이트, 스모크 테스트)
  test/                 jest 단위 테스트 (보안 기본값 회귀 방지)
labs/NN-*/              Lab 별 README + 스크립트
tools/taskdef-lint.py   태스크 정의 보안 린터 (CI/증적용)
docs/                   아키텍처, 사례 연구, 진행자 가이드, 정리, 스크린샷
```

## 면책

이 자료는 기술 구현을 위한 참고 자료입니다. ISMS-P 관련 내용은 통제를 구현하고 증적을 준비하는 방법을 다루며, 인증 결함 판단은 인증기관과 심사원의 권한입니다. 법령 해석은 최신 고시와 법무 검토를 기준으로 하세요.
