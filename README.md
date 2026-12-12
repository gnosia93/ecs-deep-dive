# Container Deep Dive Workshops — ECS · EKS · ISMS-P

AWS 컨테이너 플랫폼을 **보안(ISMS-P)·대규모 트래픽·최신 기능** 관점에서 300–400 수준으로 다루는 워크샵 모음입니다. 같은 샘플 앱을 ECS 와 EKS 에 같은 보안 수준으로 올리면서, 두 플랫폼이 무엇을 주고 무엇이 모자란지 비교합니다.

![ECS Deep Dive 아키텍처](ecs/labs/images/ecs-deepdive.jpg)

| 폴더 | 내용 | 검증 상태 |
|---|---|---|
| [**ecs/**](ecs/README.md) | Amazon ECS(Fargate) 심화 워크샵: CDK 6개 스택, Lab 00–11, 강의 자료(PPT), 현장 사례, 스크린샷 | 서울 리전에 실제 배포 → 전 Lab 실행 → 삭제 (2026-12-12) |
| [**eks/**](eks/README.md) | Amazon EKS(Auto Mode) 심화 워크샵: CDK 4개 스택, 쿠버네티스 매니페스트(승인 정책·네트워크 정책·RBAC), Lab 00–11, 강의 자료(PPT) | 서울 리전에 실제 배포 → 전 Lab 실행 → 삭제 (2026-12-12). 실배포에서 찾은 문제 6건 수정 |
| [**isms-p/**](isms-p/README.md) | 보안 배경 지식, ECS 대응표, EKS 대응표, **ECS↔EKS 기능 비교와 우회 방법** | — |

## 어디서 시작할까

- ISMS-P 대응이 목적 → [isms-p/background.md](isms-p/background.md) → 플랫폼별 대응표
- ECS 를 깊게 → [ecs/README.md](ecs/README.md)
- EKS 를 깊게, 또는 ECS 에서 옮기는 중 → [isms-p/ecs-vs-eks.md](isms-p/ecs-vs-eks.md) → [eks/README.md](eks/README.md)

## 공통

- 샘플 앱(`ecs/app/`, Go 표준 라이브러리만)은 두 워크샵이 같이 씁니다. ECS 메타데이터 엔드포인트가 없으면 쿠버네티스 Downward API 값을 씁니다.
- 기본 리전은 서울(`ap-northeast-2`), NAT 없는 VPC 가 기본입니다.
- 계정 단위 설정(Config 기록기, CloudTrail 추적, GuardDuty)은 만들지 않고 이미 있는 것을 씁니다.

## 면책

기술 구현을 위한 참고 자료입니다. ISMS-P 관련 내용은 통제를 구현하고 증적을 준비하는 방법을 다루며, 인증 결함 판단은 인증기관과 심사원의 권한입니다.
