# 측정 기록 (EKS)

## 로컬 kind 시험 — 2026-12-12, 쿠버네티스 1.37.0 (kindest/node v1.37.0)

`tools/local-policy-test/run.sh` (`CHECK_FILTERS=1`)

### 승인 정책·PSA·RBAC: 22/22 통과

| 시험 | 기대 | 결과 | 거부한 주체 |
|---|---|---|---|
| 하드닝된 Deployment 의 파드 생성 | 허용 | 허용 | — |
| 태그 이미지 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| 다른 레지스트리 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| 쓰기 가능한 루트 파일시스템 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| 토큰 자동 마운트 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| 메모리 한도 없음 | 거부 | 거부 | VAP `eksdd-workload-hardening` |
| FIS 서비스 계정 도용 | 거부 | 거부 | VAP `eksdd-image-provenance` |
| root / hostPath / hostNetwork / capability 추가 | 거부 | 거부 | PSA restricted (파드 단계) |
| 관리자 exec / attach / port-forward / debug / nodes-proxy | 거부 | 거부 | VAP `eksdd-deny-interactive-access` |
| 배포 담당 exec / Secret 조회 / NetworkPolicy 삭제 | 거부 | 거부 | RBAC |
| 배포 담당 Deployment 수정 | 허용 | 허용 | — |
| break-glass exec | 정책 통과 | 통과 (pause 이미지라 실행만 실패) | — |
| break-glass 다른 네임스페이스 | 거부 | 거부 | RBAC |

추가로 확인한 동작: PSA 는 `runAsUser: 0` Deployment 를 **경고만 하고 받아들인 뒤** ReplicaSet 의 파드 생성을 거부했다(`FailedCreate` 이벤트).

### 감사 로그 → CloudWatch 지표 필터: 8/8 통과

| 탐지 | 잡음 | 오탐 | 실제 응답 코드 |
|---|---|---|---|
| PodExec | 6/6 | 0/30 | 403, 101 |
| PodAttachOrPortForward | 4/4 | 0/30 | 403 |
| EphemeralContainer | 1/1 | 0/30 | 403 |
| NodesProxy | 1/1 | 0/30 | 403 |
| RbacChange | 20/20 | 0/30 | 201, 403 |
| GuardrailChange | 10/10 | 0/30 | 201 |
| SecretReadByHuman | 3/3 | 0/30 | 200, 403, 404 |
| AnonymousRequest | 1/1 | 0/30 | 403 |

고친 것: 첫 버전 `AnonymousRequest` 는 상태 확인(`/livez`, `/readyz`) 익명 요청까지 세서 19건 중 18건이 오탐이었다 → 리소스 접근만 세도록 수정.

## EKS 실측

아직 없음. Lab 06(기동 시간), 07(불량 릴리스), 09(FIS) 결과를 여기에 기록한다.
