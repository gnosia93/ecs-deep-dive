# Lab 11 — ISMS-P 증적 자동화 (EKS)

> ECS 판: [ecs/labs/11-isms-p](../../../ecs/labs/11-isms-p/README.md) · 대응표: [isms-p/eks-mapping.md](../../../isms-p/eks-mapping.md) · 비교: [isms-p/ecs-vs-eks.md](../../../isms-p/ecs-vs-eks.md)

## 실행

```bash
source scripts/env.sh
labs/11-isms-p/collect-evidence.sh
open labs/11-isms-p/evidence/*/SUMMARY.md
```

감사 담당 역할(`eksdd-auditor`, 읽기 전용, Secret 못 읽음)로도 돌아가게 만들었습니다. 증적 수집 권한이 운영 권한보다 넓으면 안 되기 때문입니다.

## 수집 항목

| ISMS-P | 파일 | 출처 |
|---|---|---|
| 1.2.1 자산 | `1.2.1-eks-cluster`, `-nodes`, `-running-pods`(이미지 다이제스트), `-namespaces` | AWS + k8s |
| 2.5.1 계정 관리 | `2.5.1-access-entries`(IAM→쿠버네티스, 붙은 액세스 정책), `-clusterrolebindings`, `-rolebindings` | AWS + k8s |
| 2.5.6 접근권한 검토 | `2.5.6-interactive-access-grants` — **exec/attach/port-forward/debug/nodes-proxy 를 주는 역할과 받은 주체** | k8s RBAC 분석 |
| 2.6.1 네트워크 | `2.6.1-networkpolicies`, `-vpc-cni-config`(기능 켜짐), `-nodeclasses` | k8s |
| 2.6.2 시스템 접근 | `2.6.2-endpoint-config`, `-interactive-access-attempts`(지난 30일, 감사 로그 쿼리) | AWS + 감사 로그 |
| 2.6.7 인터넷 차단 | `2.6.7-route-tables`, `-vpc-endpoints` | AWS |
| 2.7.1/2.7.2 암호화 | `2.7.1-secrets-encryption`, `2.7.2-kms-rotation` | AWS |
| 2.8.6 / 2.10.9 변경·반입 | `2.8.6-admission-policies`, `-bindings`, `2.10.9-image-policy-config` | k8s |
| 2.9.4 로그 | `2.9.4-cluster-logging`, `-log-groups`(KMS·보관 기간) | AWS |
| 2.10.8 패치 | `2.10.8-version`, `-cluster-insights`, `-node-age` | AWS + k8s |
| 2.10.1 보안 설정 | `2.10.1-config-compliance`, `-podspec-lint` | AWS + 린터 |
| 2.11.2 취약점 | `2.11.2-running-image-findings`(index 를 플랫폼별로 풀어서) | ECR |
| 2.11.5 탐지 | `2.11.5-audit-alarms` | CloudWatch |

## 판정표 (SUMMARY.md)

`summarize.py` 가 아래 18가지를 자동 판정합니다. 공개 주소(워크샵 편의)와 Config endpoint 규칙은 **일부러 ⚠️** 가 뜹니다.

API 서버 공개 주소 · 인증 방식 API 전용 · exec 류 권한을 받은 사람(break-glass 제외) · 지난 30일 접속 성공 중 break-glass 외 · 네트워크 정책 켜짐+default-deny · NAT 라우팅 · Secret 봉투 암호화 · KMS 회전 · 승인 정책 3종 · 승인 레지스트리·다이제스트 외 이미지 · 컨트롤 플레인 로그 5종 · 로그 그룹 KMS·보관 · 21일 넘은 노드 · Cluster Insights 경고 · Config 부적합 · 매니페스트 린트 · Critical 취약점 · 감사 경보 8종

> 이 스크립트는 EKS 에 배포해서 돌린 결과가 아직 없습니다(문법·로직은 로컬에서 확인). 처음 돌릴 때 실패한 항목이 있으면 `SUMMARY.md` 의 "실패" 표시를 보고 고치세요.
