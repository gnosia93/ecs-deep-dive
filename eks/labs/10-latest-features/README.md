# Lab 10 — EKS·쿠버네티스 최신 기능 정리

> ECS 판: [ecs/labs/10-latest-features](../../../ecs/labs/10-latest-features/README.md)

"이 워크샵에서 실제로 씀" 표시가 없는 항목은 소개만 합니다. 리전 지원과 정확한 출시 상태는 적용 전에 AWS 문서로 확인하세요.

## EKS 플랫폼

| 기능 | 요점 | 보안·운영 의미 | 이 워크샵 |
|---|---|---|---|
| **EKS Auto Mode** | 노드·스토리지·로드밸런서·네트워크 애드온을 EKS 가 운영 | 노드 OS 패치 자동(최대 21일 교체), 노드 로그인 경로 없음 → ECS Fargate 수준의 책임 분담에 가까워짐 | 씀 |
| **액세스 항목(access entry)** | IAM 주체 → 쿠버네티스 권한을 EKS API 로 관리 | 변경이 CloudTrail 에 남는다. aws-auth ConfigMap 시절의 "누가 몰래 고쳤나 모름" 해결 | 씀 (`authenticationMode=API`) |
| **Pod Identity** | 서비스 계정마다 IAM 역할. 세션 태그(네임스페이스·서비스 계정 등) 자동 부착 | ECS 태스크 역할과 같은 수준. 세션 태그로 ABAC | 씀 |
| 클러스터 삭제 보호 | `deletionProtection` | 실수로 클러스터 삭제 방지 | 워크샵은 끔(정리 편의) |
| 존 이동 / 존 자동 이동(ARC) | 한 AZ 를 트래픽에서 뺀다 | AZ 회색 장애 대응 | 설정 켬, Lab 09 |
| Cluster Insights | 업그레이드 전 호환성 점검(지원 중단 API 사용 등) | ISMS-P 2.10.8 패치 관리 증적 | Lab 11 수집 |
| 노드 모니터링·자동 복구 | 노드 이상 감지 후 교체 | Auto Mode 에 포함 | 자동 |
| Hybrid Nodes | 온프레미스 서버를 EKS 노드로 | 망분리 환경에서 클러스터 일부를 사내에 | 소개 |
| Provisioned Control Plane | 컨트롤 플레인 용량 등급을 미리 확보 | 대규모 이벤트 대비(API 서버 스로틀 방지) | 소개 |
| EKS Capabilities(관리형 Argo CD·ACK·kro) | 플랫폼 도구를 EKS 가 운영 | GitOps(2.8.x 변경 통제)를 직접 운영하지 않아도 됨 | 소개 |

## 쿠버네티스 (1.30 이후)

| 기능 | 상태(대략) | 의미 | 이 워크샵 |
|---|---|---|---|
| **ValidatingAdmissionPolicy** | 1.30 GA | 웹훅 서버 없이 CEL 로 승인 정책 | 씀 (3종) |
| MutatingAdmissionPolicy | 베타 | 웹훅 없이 기본값 주입(예: securityContext 자동 채움) | 소개 |
| **preStop `sleep`** | 1.30 이후 기본 사용 가능 | 셸 없는 distroless 에서도 종료 지연 | 씀 |
| 네이티브 사이드카(`initContainers` + `restartPolicy: Always`) | 1.33 GA | 로그 수집·프록시 사이드카의 시작/종료 순서 보장 | 소개 |
| 파드 자원 즉시 변경(in-place resize) | 최근 GA | 재시작 없이 CPU/메모리 변경 | 소개 |
| `trafficDistribution: PreferSameZone` | 1.34 | 같은 AZ 우선 → 지연·AZ 간 비용 감소 (`PreferClose` 는 지원 중단 예정, kind 1.37 에서 경고 확인) | 씀 |
| 사용자 네임스페이스(`hostUsers: false`) | 베타 | 컨테이너 안 root ≠ 노드 root. 탈출 피해 축소 | 소개(노드 OS 지원 확인 필요) |
| 바인딩된 서비스 계정 토큰(만료·대상 지정) | GA | 오래된 영구 토큰 제거 | 기본 |

## ECS 에만 있는 최신 기능 (EKS 에서의 대안)

| ECS | EKS 대안 |
|---|---|
| 네이티브 Blue/Green·Canary·Linear + 라이프사이클 훅 | Argo Rollouts (Lab 07) |
| `versionConsistency` 다이제스트 자동 고정 | 매니페스트 다이제스트 + 승인 정책 |
| ECS Exec 감사 로깅(KMS, S3) 강제 | exec 자체를 승인 정책으로 금지 + 감사 로그 탐지 (Lab 03) |
| Fargate 임시 스토리지 고객 관리형 키 | NodeClass 의 임시 스토리지 암호화(EBS, KMS 키 지정 가능) |
| 컨테이너 재시작 정책 | 쿠버네티스는 기본이 재시작(`restartPolicy: Always`) |
| ECS Managed Instances | (EKS Auto Mode 가 같은 방향) |
