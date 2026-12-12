# ECS ↔ EKS 기능·통제 비교와 우회 방법 (ISMS-P 기준)

같은 앱을 같은 보안 수준으로 ECS 와 EKS 에 올리면서 정리한 비교입니다. 세 가지로 나눴습니다.

1. **EKS 가 더 주는 것** — ECS 에는 없거나 거친 통제
2. **ECS 에만 있는 것** — EKS 에서는 우회(도구 조립)가 필요
3. **EKS 에서 새로 생기는 위험** — 통제 대상이 늘어나는 부분

---

## 1. 책임 경계 한눈에

| 계층 | ECS Fargate | EKS Auto Mode |
|---|---|---|
| 하드웨어·하이퍼바이저 | AWS | AWS |
| 노드 OS 패치 | AWS (노드가 안 보임) | AWS (내 계정 EC2 이지만 Auto Mode 가 교체) |
| 오케스트레이터 | AWS (ECS API) | AWS 컨트롤 플레인 + **내가 설정하는 쿠버네티스(RBAC, 정책, 애드온)** |
| 클러스터 접근 통제 | IAM | IAM + 액세스 항목 + RBAC + 승인 정책 |
| 네트워크 분리 | 보안 그룹 | NetworkPolicy (+ 노드 단위 보안 그룹) |
| 로그 수집 | awslogs 기본 | 수집기 설치 필요 |
| 앱·이미지 | 나 | 나 |

---

## 2. EKS 가 더 주는 것

| 기능 | 무엇이 좋아지나 | ISMS-P | 이 워크샵 |
|---|---|---|---|
| **승인 정책(ValidatingAdmissionPolicy)** | 요청 내용을 보고 거부. "누가 권한을 가졌나"와 독립된 두 번째 방어선. 관리자 exec 도 막을 수 있음 | 2.5.5, 2.6.2, 2.8.1, 2.10.9 | `k8s/policies/` 3종 🧪 |
| **Pod Security Admission** | 내장 하드닝 기준(restricted)을 네임스페이스 라벨 하나로 | 2.10.1 | `shop` 네임스페이스 🧪 |
| **쿠버네티스 감사 로그** | 클러스터 안의 모든 API 요청(거부 포함)을 사용자·자원·결과로 기록. CloudTrail 보다 세밀 | 2.9.4, 2.9.5, 2.11.3 | 경보 8종 🧪 |
| **NetworkPolicy (라벨 기준)** | 같은 서브넷·같은 노드 안에서도 파드 단위 분리. 허용/거부 이벤트 로그 | 2.6.1 | default-deny |
| **네임스페이스 + RBAC 세분화** | "이 팀은 이 네임스페이스에서 배포만, exec·Secret 은 안 됨" 같은 동사 단위 권한 | 2.5.1, 2.5.6 | 배포 역할 🧪 |
| **같은 AZ 우선 라우팅** | `trafficDistribution` 으로 AZ 간 지연·비용 감소 | 2.9.2 | backend Service |
| **PDB / 토폴로지 분산** | 유지보수·장애 중 최소 가용 개수를 선언적으로 보장 | 2.12.1 | api, backend |
| **생태계** | Argo Rollouts, KEDA, Kyverno, 서비스 메시 등 선택지 | — | 예시 |
| **GuardDuty EKS 감사 로그 분석** | 쿠버네티스 API 수준 위협 탐지(익명 접근, 위험한 권한 부여 등) | 2.11.3 | 선택 |
| **Cluster Insights** | 업그레이드 전 지원 중단 API 사용 등을 자동 점검 | 2.10.8 | 증적 수집 |

## 3. ECS 에만 있는 것과 EKS 우회 방법

| ECS 기능 | EKS 에서 | 우회 방법 | 비용·주의 |
|---|---|---|---|
| **네이티브 Blue/Green·Canary·Linear** | 롤링 업데이트만 | Argo Rollouts(`blueGreen`/`canary`) + ALB 가중치 라우팅 | 컨트롤러 운영. Auto Mode ALB 의 주석 지원 범위 확인 |
| **라이프사이클 훅**(이미지 게이트, 스모크 테스트) | 없음 | Argo Rollouts `AnalysisTemplate`(Job·CloudWatch 지표), 이미지 게이트는 승인 정책 + 승격 단계 | 분석 결과가 `AnalysisRun` 으로 남아 증적으로 좋음 |
| **알람 기반 자동 롤백** | 없음 | AnalysisTemplate 의 CloudWatch 공급자 | 지표 지연을 고려한 interval |
| **`versionConsistency`**(태그→다이제스트 자동 고정) | 없음 | 매니페스트에 다이제스트(render.sh) + 승인 정책 | 이미지 갱신 자동화(Renovate 등) |
| **요청 수 대상 추적·예측 스케일링** | HPA 는 CPU/메모리 | KEDA aws-cloudwatch / cron 스케일러 | KEDA 오퍼레이터 권한(Pod Identity) |
| **awslogs 기본 로그** | 수집기 없음 | CloudWatch Observability 애드온(Fluent Bit) | 로그 그룹 선생성(KMS·보관) |
| **ECS Exec 감사 로깅 강제** | exec 기록은 감사 로그(명령 내용 없음) | exec 자체를 금지 + break-glass 만. 명령 기록이 필요하면 세션 녹화 도구 | 감사 로그에는 "들어간 사실"만 남음 |
| **태스크마다 보안 그룹** | 파드 단위 SG 는 Auto Mode 에서 제한적 | NetworkPolicy + 노드 단위 SG(NodeClass) + DB 는 IAM 인증 | DB 방화벽을 파드 단위로 걸기 어려움 |
| **실행 역할(서비스별 ECR 권한)** | 노드 역할이 모든 이미지를 받음 | 승인 정책으로 이미지 제한 + ECR 리포지토리 정책 | — |
| **Fargate 임시 스토리지 CMK** | NodeClass 임시 스토리지(EBS) | NodeClass 에 KMS 키 지정 | — |
| **Service Connect(재시도·이상치 제거)** | 없음 | 서비스 메시 또는 VPC Lattice, 앱 재시도 | 메시는 운영 부담 큼 |

## 4. EKS 에서 새로 생기는 위험과 통제

| 위험 | 왜 생기나 | 통제 (이 워크샵) | ISMS-P |
|---|---|---|---|
| API 서버 인터넷 노출 | 기본값이 공개 주소 켜짐 | 공개 주소 끄기(워크샵은 내 IP 만), Config 규칙 | 2.6.2 |
| 숨은 관리자 | 클러스터 생성자 자동 관리자, aws-auth ConfigMap | 자동 관리자 끔, `authenticationMode=API` | 2.5.1, 2.5.5 |
| 배포 권한 = 로그인 권한 | AWS 관리형 Edit/Admin 정책에 pods/exec 포함 | 쓰지 않음 + exec 금지 승인 정책 | 2.5.6 |
| kubelet 직접 호출 | `nodes/proxy` 권한이 있으면 API 서버를 거치지 않고 exec | 아무에게도 주지 않음, 시도 탐지 | 2.6.2 |
| 임시 컨테이너로 도구 반입 | `kubectl debug` 는 셸 없는 이미지 옆에 도구를 붙임 | 승인 정책으로 금지 | 2.6.2, 2.10.9 |
| 파드 안 쿠버네티스 토큰 | 기본값이 자동 마운트 | 자동 마운트 금지(정책 강제) | 2.5.6 |
| Secret 평문 저장 | etcd 기본 base64 | KMS 봉투 암호화 | 2.7.1 |
| 노드 자격 증명 탈취 | 파드가 IMDS 로 노드 역할을 빌림 | IMDSv2 + 홉 1(Auto Mode 기본) | 2.5.6 |
| 통제 장치 삭제 | 관리자가 승인 정책을 지우면 끝 | 정책 변경 경보, 정책 변경도 변경관리 | 2.10.1 |
| 앱 로그 소실 | 수집기가 없으면 노드 교체와 함께 사라짐 | 수집기 + 로그 그룹 선생성 | 2.9.4 |
| 버전 지원 종료 | 쿠버네티스 버전마다 지원 기간 | 버전 하한 Config 규칙, 업그레이드 계획 | 2.10.8 |

## 5. 항목별 한 줄 비교

| ISMS-P | ECS 의 핵심 통제 | EKS 의 핵심 통제 | 어느 쪽이 수월한가 |
|---|---|---|---|
| 1.2.1 자산 | 서비스 + 태스크 정의 + 다이제스트 | 네임스페이스 + Deployment + 다이제스트 | 비슷 |
| 2.5.1 계정 | IAM | IAM + 액세스 항목 + RBAC | ECS (단순) |
| 2.5.5 특수 권한 | Exec 거부 정책 + break-glass | 승인 정책(관리자도 거부) + break-glass | EKS (더 강하게 가능) |
| 2.5.6 권한 검토 | IAM 정책 검토 | IAM + RBAC 검토(자동 추출 스크립트) | ECS |
| 2.6.1 네트워크 | 태스크별 보안 그룹 | NetworkPolicy(켜야 함) | ECS (기본 거부) / EKS (더 세밀) |
| 2.6.2 시스템 접근 | 경로 4개 차단 | 경로 13개 차단 | ECS (경로가 적음) |
| 2.6.7 인터넷 | NAT 없음 + 반입 파이프라인 | 같음 + 실행 시점 레지스트리 제한 | 비슷 |
| 2.7.1 암호화 | KMS 일괄 | KMS + Secret 봉투 암호화 + 로그 그룹 선생성 | ECS |
| 2.8.1 보안 요구사항 | CDK Aspect + 린터 | PSA + 승인 정책 + 린터 | EKS (클러스터가 강제) |
| 2.8.6 / 2.9.1 변경 | 네이티브 블루/그린 + 훅 + 자동 롤백 | 롤링 + (우회) Argo Rollouts, 감사 로그 | ECS |
| 2.9.4 로그 | awslogs + CloudTrail | 수집기 + 감사 로그 + CloudTrail | ECS (단순) / EKS (더 세밀) |
| 2.10.8 패치 | 이미지 재배포 | 이미지 재배포 + 노드 교체 + 버전 업그레이드 | ECS |
| 2.11.3 탐지 | EventBridge(CloudTrail) | 감사 로그 경보 + EventBridge + GuardDuty EKS | EKS (신호가 많음) |
| 2.11.5 훈련 | FIS 태스크 종료 | FIS 파드 삭제·AZ 차단(정책과 충돌 주의) | ECS |

### 선택 가이드

- **통제할 대상을 줄이고 싶다**(심사 부담 최소) → ECS Fargate. 접속 경로·권한 체계·로그가 단순합니다.
- **세밀한 정책을 코드로 강제하고 싶다**, 여러 팀이 플랫폼을 공유한다, 쿠버네티스 생태계가 필요하다 → EKS. 다만 이 문서 4장의 위험을 **처음부터** 닫고 시작하세요. 이 워크샵의 `k8s/policies/` 와 `ClusterStack` 이 그 출발점입니다.
