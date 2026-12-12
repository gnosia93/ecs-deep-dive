# Amazon EKS Deep Dive Workshop (Level 300–400) — ISMS-P 기준

> [ECS 워크샵](../ecs/README.md)과 **같은 앱, 같은 주제, 같은 Lab 번호**로 EKS 를 다룹니다.
> 목표는 두 가지입니다. ① EKS 가 ECS 보다 **더 주는 통제**를 쓰는 법, ② ECS 에는 있는데 EKS 에는 없는 기능을 **우회하는 법**. 모든 내용은 ISMS-P 인증기준에 맞춰 정리했습니다.

## 검증 상태 (정직하게)

| 무엇을 | 상태 |
|---|---|
| CDK 4개 스택 | `tsc`, `cdk synth`(cdk-nag 통과), jest **23개 통과** |
| 쿠버네티스 매니페스트 | `kubectl kustomize` 렌더링, kubeconform 스키마 검사 22개 통과, 린터 위반 0 |
| 승인 정책·PSA·RBAC | **로컬 kind 클러스터(쿠버네티스 1.37)에서 실제 시험 22개 통과** (`tools/local-policy-test/run.sh`) |
| 감사 로그 탐지 규칙 8개 | kind 의 **실제 감사 로그**를 CloudWatch 필터 시험 API 에 넣어 8개 모두 통과(오탐 0) |
| **EKS 실제 배포** | **2026-12-12 서울 리전에 배포 → 전 Lab 실행 → 삭제.** 처음 배포에서 드러난 문제 6건을 고치고 재확인 ([docs/measurements.md](docs/measurements.md)) |
| 실배포 결과 요약 | 로그인 경로 13개 중 12개 차단(1개는 의도된 IP 제한 공개), 감사 경보 8/8 동작, 네트워크 정책 강제 확인, 새 노드 포함 파드 기동 중앙값 31초, 증적 판정 18개 중 16 적합(2개 의도) |
| 실배포에서 안 된 것 | FIS 파드 실험(API 서버를 IP 제한으로 열어 두면 FIS 가 닿지 못함 — Lab 09), MFA 역할 실제 사용, Pod Identity 로 Secret 읽기 |
| `k8s/examples/` (KEDA, Argo Rollouts) | 예시. 시험하지 않음 |

## CDK 스택 (`cdk/`)

| 스택 | 내용 | Lab |
|---|---|---|
| `EksDd-Foundation` | NAT 없는 3AZ VPC, VPC 엔드포인트 12개(eks, eks-auth, ec2, ecr, sts, elb, logs…), 서브넷 ALB 태그, KMS, ECR(IMMUTABLE) | 00 |
| `EksDd-Cluster` | **Auto Mode** 클러스터, Secret 봉투 암호화(CMK), 컨트롤 플레인 로그 5종(로그 그룹 선생성·KMS·365일), 액세스 항목(관리자/배포/감사/break-glass, MFA), Pod Identity, metrics-server, CloudWatch Observability | 00, 02, 03, 08 |
| `EksDd-Compliance` | 감사 로그 지표 필터 8종 → 경보 → SNS(KMS), 액세스 항목 변경·break-glass 사용 EventBridge, GuardDuty EKS 발견사항, Config 규칙 4종 | 03, 10, 11 |
| `EksDd-GameDay` | FIS: 파드 삭제 2종 + AZ 네트워크 차단, FIS 액세스 항목, 5xx 중지 조건 | 09 |

## 쿠버네티스 매니페스트 (`k8s/`)

| 폴더 | 내용 |
|---|---|
| `platform/` | NodeClass(네트워크 정책 이벤트 로그)·NodePool(14일 수명), VPC CNI 네트워크 정책 켜기, IngressClass |
| `policies/` | ValidatingAdmissionPolicy 3종: **exec/attach/port-forward/debug/nodes-proxy 금지**(break-glass 제외), **승인 레지스트리+다이제스트**, **워크로드 하드닝** |
| `base/` | `shop` 네임스페이스(PSA restricted), 하드닝된 api/backend, Service, Ingress(ALB), PDB, HPA, NetworkPolicy(default deny), RBAC(exec 없는 배포 역할, break-glass) |
| `gameday/` | FIS 최소 RBAC |
| `examples/` | KEDA 요청 수 스케일링, Argo Rollouts 카나리 + CloudWatch 분석 |

## 아젠다

| # | Lab | 주제 | ECS 와 비교해 핵심 |
|---|---|---|---|
| 00 | [기반](labs/00-setup/README.md) | Auto Mode, 비공개 네트워크, 액세스 항목 | 관리 화면(API 서버)이 하나 더 |
| 01 | [이미지](labs/01-image/README.md) | ECS Lab 01 공유 | 다이제스트 고정을 직접 |
| 02 | [하드닝된 파드 스펙](labs/02-hardened-podspec/README.md) | PSA + VAP + 린터 | PSA 는 Deployment 를 경고만 하고 통과 |
| 03 | [컨테이너 로그인 차단](labs/03-block-container-login/README.md) | 13가지 경로, 두 겹 차단, 탐지, break-glass | 경로가 1개 → 13개 |
| 04 | [이미지 반입](labs/04-supply-chain/README.md) | ECS 반입 파이프라인 공유 + 실행 시점 통제 | 노드 역할이 pull 한다 |
| 05 | [네트워크](labs/05-networking/README.md) | NetworkPolicy, Pod Identity 이그레스 | 기본 허용 → default-deny 필수 |
| 06 | [대규모 트래픽](labs/06-large-scale-traffic/README.md) | 파드·노드 2단 확장, KEDA, PDB | 노드가 수시로 바뀐다 |
| 07 | [무중단 배포](labs/07-deployments/README.md) | 롤링의 한계, Argo Rollouts | 네이티브 블루/그린·훅 없음 |
| 08 | [관측성](labs/08-observability/README.md) | 감사 로그, Fluent Bit | 앱 로그 수집기를 직접 |
| 09 | [GameDay](labs/09-gameday/README.md) | FIS 파드 실험, 존 이동 | 보안 통제와 장애 실험의 충돌 |
| 10 | [최신 기능](labs/10-latest-features/README.md) | EKS·쿠버네티스 최신 기능 | |
| 11 | [ISMS-P 증적](labs/11-isms-p/README.md) | AWS + 쿠버네티스 증적 18개 판정 | 증적 출처가 둘 |

## 빠른 시작

```bash
git clone https://github.com/gnosia93/zero-trust-containers.git && cd zero-trust-containers/eks
export WORKSHOP_REGION=ap-northeast-2
source scripts/env.sh
# 먼저 로컬에서 정책 시험 (AWS 비용 0, Docker + kind 필요)
tools/local-policy-test/run.sh
# 배포는 labs/00-setup/README.md
```

## 강의 자료와 화면

- [docs/slides/eks-deep-dive.pptx](docs/slides/eks-deep-dive.pptx) — 47장, 발표자 노트에 강의 대본을 자세히 넣었습니다. 슬라이드의 숫자는 모두 실측값([docs/measurements.md](docs/measurements.md))입니다.
- 화면 모음: [docs/images/](docs/images/README.md) — 콘솔·터미널·앱 화면 14장과 읽는 법
- 다시 만들기(저장소 루트에서): `python3 -m venv .venv && .venv/bin/pip install python-pptx && .venv/bin/python eks/docs/slides/build_deck.py`

## 비용과 정리

- EKS 클러스터 시간당 요금 + Auto Mode 노드(EC2 요금 + Auto Mode 관리 요금) + 인터페이스 엔드포인트 11개 × 3AZ + ALB. NAT 는 없습니다.
- 정리: [docs/cleanup.md](docs/cleanup.md)

## 계정 단위 설정

ECS 워크샵과 같은 원칙입니다. Config 기록기·CloudTrail 추적·GuardDuty detector 는 **만들지 않고** 계정에 있는 것을 씁니다(`-c enableGuardDuty=true` 는 detector 가 없을 때만).
