# ISMS-P 자료

ECS·EKS 워크샵을 ISMS-P 인증기준에 맞춰 정리한 문서 모음입니다.

| 문서 | 내용 |
|---|---|
| [background.md](background.md) | 보안 배경: 공동 책임, 컨테이너 격리, 위협 모델, 로그인 차단의 의미, 공급망 용어, 대체 통제 양식, 증적 원칙 |
| [ecs-mapping.md](ecs-mapping.md) | **ECS** 대응표 30개 항목 (2026-12-12 실제 배포로 확인한 결과 포함) |
| [eks-mapping.md](eks-mapping.md) | **EKS** 대응표 30개 항목 (2026-12-12 실제 배포로 확인한 결과 + 로컬 kind 시험) |
| [ecs-vs-eks.md](ecs-vs-eks.md) | ECS↔EKS 비교: EKS 가 더 주는 통제, ECS 에만 있는 기능과 우회 방법, EKS 에서 새로 생기는 위험, 항목별 한 줄 비교 |

## 읽는 순서

1. 처음이라면 `background.md` 의 1~4장
2. 쓰는 플랫폼의 대응표(`ecs-mapping.md` 또는 `eks-mapping.md`)
3. 플랫폼을 고르거나 옮기는 중이라면 `ecs-vs-eks.md`

## 증적 스크립트

| 플랫폼 | 스크립트 | 결과 |
|---|---|---|
| ECS | `ecs/labs/11-isms-p/collect-evidence.sh` | `evidence/<날짜>/` JSON + SUMMARY.md(판정 8개) |
| EKS | `eks/labs/11-isms-p/collect-evidence.sh` | `evidence/<날짜>/` JSON + SUMMARY.md(판정 18개) |

> 실무 참고 자료이며 법률·인증 자문이 아닙니다. 최종 판단은 인증기관과 심사원의 권한입니다. 법령 해석은 최신 고시와 법무 검토를 기준으로 하세요.
