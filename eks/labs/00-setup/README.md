# Lab 00 — 기반: Auto Mode 클러스터, 비공개 네트워크, 누가 kubectl 을 쓰는가

> ECS 판: [ecs/labs/00-foundation](../../../ecs/labs/00-foundation/README.md)

## 배울 것

- ECS 에 없던 **"쿠버네티스 API 서버"라는 관리 화면**이 하나 더 생긴다는 의미
- EKS Auto Mode 가 대신 해 주는 것과 여전히 내가 해야 하는 것
- NAT 없는 VPC 에서 노드가 클러스터에 붙으려면 필요한 VPC 엔드포인트
- 액세스 항목(access entry)으로 "IAM 주체 → 쿠버네티스 권한"을 잇는 방법

## 1. ECS 와 EKS, 보안 경계가 어디서 달라지나

| | ECS (Fargate) | EKS (Auto Mode) |
|---|---|---|
| 관리 화면 | AWS API 하나 (IAM 으로 통제) | AWS API **+ 쿠버네티스 API 서버** (IAM 으로 들어와서 RBAC 로 통제) |
| 사람의 권한 | IAM 정책 | IAM → 액세스 항목 → 쿠버네티스 그룹 → RBAC |
| 컨테이너 접속 | ECS Exec(SSM) 한 가지 | exec, attach, port-forward, debug(임시 컨테이너), nodes/proxy, 노드 접속 … |
| 노드 | 없음(Fargate) | 내 계정 EC2. Auto Mode 가 패치·교체(최대 21일)하고 SSH/SSM 접속이 없다 |
| 비밀값 | Secrets Manager 를 태스크 정의에서 참조 | 쿠버네티스 Secret(etcd) — **KMS 봉투 암호화 필수** — 또는 Secrets Manager 를 CSI 드라이버로 |
| 감사 로그 | CloudTrail | CloudTrail **+ 쿠버네티스 감사 로그(audit)** |

ISMS-P 관점에서 보면 EKS 는 "통제할 대상이 하나 더 있는" 플랫폼입니다. 대신 승인 정책(admission), 네트워크 정책 같은 **더 세밀한 통제 도구**를 기본으로 줍니다.
자세한 비교: [isms-p/ecs-vs-eks.md](../../../isms-p/ecs-vs-eks.md)

## 2. Auto Mode 가 해 주는 것

`cdk/lib/cluster-stack.ts` 의 `computeConfig`, `storageConfig`, `kubernetesNetworkConfig.elasticLoadBalancing` 세 줄이 Auto Mode 를 켭니다.

- 노드 생성·축소(Karpenter 기반), OS 패치(노드를 새 이미지로 교체), CoreDNS·kube-proxy·VPC CNI·Pod Identity 에이전트·EBS CSI·ALB 컨트롤러 관리
- 노드는 Bottlerocket 기반 불변 이미지. **SSH 키도 SSM 에이전트도 없다** → "노드 로그인 차단"이 기본값
- IMDS 는 IMDSv2 필수, 홉 제한 1 → 파드가 노드 역할 자격 증명을 빌릴 수 없다

여전히 내가 해야 하는 것: 접근 통제(액세스 항목·RBAC), 승인 정책, 네트워크 정책, 로그 수집, 이미지 반입, 앱 하드닝.

## 3. 배포

```bash
cd eks
export WORKSHOP_REGION=ap-northeast-2
source scripts/env.sh

cd cdk && npm ci
# 클러스터 관리자로 등록할 내 IAM 역할(콘솔에 로그인한 역할 등). 비워 두면 아무도 관리자가 아니다
ADMIN_ARN=$(aws sts get-caller-identity --query Arn --output text | sed -E 's#:sts::([0-9]+):assumed-role/([^/]+)/.*#:iam::\1:role/\2#')
MYIP=$(curl -s https://checkip.amazonaws.com)/32     # 노트북에서 kubectl 을 쓰려면 API 서버 공개 주소를 내 IP 에만 연다

npx cdk deploy EksDd-Foundation EksDd-Cluster EksDd-Compliance EksDd-GameDay \
  -c adminPrincipalArn=$ADMIN_ARN -c publicAccessCidrs=$MYIP --require-approval never
cd ..
aws eks update-kubeconfig --name $CLUSTER --kubeconfig $KUBECONFIG
kubectl get nodes      # 아직 0 개가 정상. 파드가 생겨야 노드가 생긴다
```

> **공개 주소를 여는 것은 워크샵 편의**입니다. Config 규칙 `eksdd-eks-endpoint-no-public-access` 가 일부러 NON_COMPLIANT 로 뜹니다. 운영에서는 `publicAccessCidrs` 를 비우고 VPN·배스천·CodeBuild(VPC 안)에서만 kubectl 을 쓰세요(ISMS-P 2.6.2).

## 4. 이미지와 매니페스트

```bash
# ECS 워크샵과 같은 앱·같은 빌드 스크립트. 리포지토리만 eksdd/app
PREFIX=eksdd ../ecs/labs/01-image-architecture/build-push.sh v1

labs/00-setup/render.sh v1          # 태그 → 다이제스트, 내 계정 레지스트리로 오버레이 생성(커밋 안 됨)
kubectl apply -k k8s/overlays/workshop-platform   # NodePool, IngressClass, 승인 정책
kubectl apply -k k8s/overlays/workshop            # shop 네임스페이스, 앱, 네트워크 정책, RBAC
kubectl -n shop get pods -w
kubectl -n shop get ingress api      # ADDRESS 가 ALB 주소. 1~2분 뒤 접속
```

순서가 중요합니다. 승인 정책이 먼저 들어가야 앱이 "검사를 받고" 들어갑니다. 반대로 하면 이미 떠 있는 파드는 검사를 받지 않습니다.

## 5. 관찰 포인트

1. `kubectl get nodeclaims -w` — 파드가 Pending 이 되면 Auto Mode 가 노드를 주문합니다(NodeClaim). 노드가 생기기까지 몇 초가 걸리는지 보세요(Lab 06).
2. `aws eks list-access-entries --cluster-name $CLUSTER` — 관리자, 배포 담당, 감사 담당, break-glass, FIS, 노드 역할. **이 목록이 "클러스터에 들어올 수 있는 IAM 주체의 전부"**입니다. aws-auth ConfigMap 은 `authenticationMode=API` 라서 무시됩니다.
3. `aws eks describe-cluster --name $CLUSTER --query cluster.encryptionConfig` — Secret 봉투 암호화 키.

## 함정

| 증상 | 원인 | 해결 |
|---|---|---|
| 노드가 생겼다가 `NotReady` 로 사라짐 | NAT 없는 VPC 에 `eks`·`ec2`·`sts` 엔드포인트 중 하나가 없음 | FoundationStack 의 엔드포인트 목록 확인 |
| Ingress 에 ADDRESS 가 안 생김 | 퍼블릭 서브넷에 `kubernetes.io/role/elb=1` 태그 없음 | FoundationStack 이 태그를 붙인다 |
| 클러스터 만든 사람이 kubectl 을 못 씀 | `bootstrapClusterCreatorAdminPermissions=false` (의도) | `-c adminPrincipalArn=...` 로 명시적으로 등록 |
| `/aws/eks/.../cluster` 로그 그룹이 암호화 안 됨 | 클러스터가 먼저 만들어지면 EKS 가 기본값으로 만든다 | 로그 그룹을 먼저 만들고 클러스터가 의존(코드에 반영) |
| **(실측)** `The NodeClass "hardened" is invalid: subnetSelectorTerms: Required` | 사용자 NodeClass 는 서브넷·보안 그룹 선택 조건이 필수(기본 NodeClass 에서는 안 보여서 놓침) | 태그로 선택(`platform/nodepool.yaml`) |
| **(실측)** 앱 파드가 하나도 안 뜸: `container "opentelemetry-auto-instrumentation-java" must set allowPrivilegeEscalation=false` | CloudWatch Observability 애드온의 Application Signals 자동 모니터가 **모든 파드에 계측 init 컨테이너를 주입** → PSA restricted 위반 | 애드온 설정 `autoMonitor.monitorAllServices=false` (ClusterStack). 남이 파드 스펙을 바꾸는 것 자체가 변경 통제 위반 소지 |
| **(실측)** Ingress 에 ADDRESS 가 안 생김: `Health check timeout '5' must be smaller than the interval '5'` | 상태 확인 간격만 5초로 줄임 | `healthcheck-timeout-seconds: "3"` |
| **(실측)** `adminPrincipalArn`·`publicAccessCidrs` 가 안 먹어서 완전 비공개 + 관리자 없는 클러스터가 생김 | zsh 는 `$CTX` 안의 공백을 나누지 않는다 | `-c "adminPrincipalArn=$ADMIN_ARN" -c "publicAccessCidrs=$MYIP"` 처럼 옵션마다 따옴표 |

## 화면 (2026-12-12 재배포)

읽는 법은 [docs/images/README.md](../../docs/images/README.md) 에 있습니다.

![console-eks-overview](../../docs/images/console-eks-overview.png)
![console-eks-access](../../docs/images/console-eks-access.png)
![console-eks-addons](../../docs/images/console-eks-addons.png)
![console-eks-compute-unauthorized](../../docs/images/console-eks-compute-unauthorized.png)
![terminal-cluster-status](../../docs/images/terminal-cluster-status.png)
![app-dashboard-eks](../../docs/images/app-dashboard-eks.png)
