# Amazon ECS 현장 사례 모음

ECS(Fargate, EC2, Managed Instances, Anywhere)를 프로덕션에서 운영하는 국내외 기업의 엔지니어링 블로그, AWS 고객 공동 집필 글, re:Invent 고객 세션을 이 워크샵의 Lab(01~11) 기준으로 정리했습니다.

- **조사 기준일**: 2026-12-12. 모든 URL 은 직접 열어 응답과 ECS 관련 본문을 확인했습니다. 열리지 않거나 리다이렉트되거나 ECS 내용이 실질적으로 없는 글은 뺐습니다(맨 끝 "검증 메모").
- 수치와 설정값은 원문에 적힌 그대로 옮겼습니다. 원문으로 확인하지 못한 내용에는 **(미확인)**, **(추정)** 을 표시했습니다.
- re:Invent 영상 3건은 **YouTube 영상 설명만 보고** 정리했습니다. 강연 내용을 인용하려면 본편으로 확인하세요.
- 각 Lab README 의 "현장 사례" 박스가 이 문서의 해당 항목을 가리킵니다.

---

## 요약 표

| # | 회사 | 주제 | Lab | 링크 |
|---|---|---|---|---|
| K1 | AB180 (에어브릿지) | ECS on EC2 클러스터 컴팩션, binpack, scale-in 지연 | 06, 10 | [블로그](https://engineering.ab180.co/stories/aws-ecs-task-rebalancing-ec2-cost-optimization) |
| K2 | AB180 (AWS Korea 영상) | Fargate vs EC2 선택 기준, EC2 비용 최적화 | 06 | [YouTube](https://www.youtube.com/watch?v=-3YgdBpCN60) |
| K3 | TVING | Fargate, jlink 경량화, ulimit/sysctl, 블루/그린, 스케줄 스케일링 | 01, 02, 06, 07, 08 | [AWS 기술 블로그](https://aws.amazon.com/ko/blogs/tech/part-1-global-infrastructure-to-scale-with-the-tving-story/) |
| K4 | 에잇퍼센트 | EC2→Fargate, Graviton, Circuit Breaker, 금융권 시크릿 정리 | 01, 02, 07, 08, 10, 11 | [AWS 기술 블로그](https://aws.amazon.com/ko/blogs/tech/mod-accelerate-using-kiro/) |
| K5 | 두올테크 | Windows EC2→ECS, Capacity Provider + binpack, ENI Trunking, S3 핸드오프 CI/CD | 04, 05, 06, 07, 11 | [AWS 기술 블로그](https://aws.amazon.com/ko/blogs/tech/doalltech-saas/) |
| K6 | 아임웹 | 서비스당 Target Group 5개 한도, VPC Lattice 재설계 | 05, 06, 10 | [AWS 기술 블로그](https://aws.amazon.com/ko/blogs/tech/aws-imweb-vpclattice-tech-blog/) |
| K7 | 팀프레시 | ECS Anywhere + ALB 연동, EventBridge + Lambda 자동화 | 04, 05, 07 | [AWS 기술 블로그](https://aws.amazon.com/ko/blogs/tech/configuring-the-deployment-process-with-amazon-eventbridge-and-aws-lambda-in-amazon-ecs-anywhere/) |
| K8 | 삼성전자 (SECOG) | ECS→Fargate 이전, 보안 요구사항, 비용 44.5% 절감 | 02, 11 | [AWS 한국 블로그](https://aws.amazon.com/ko/blogs/korea/samsung-builds-a-secure-developer-portal-with-fargate-and-ecr/) |
| G1 | Figma | ECS→EKS 이전 이유 | 이전, 05, 06 | [블로그](https://www.figma.com/blog/migrating-onto-kubernetes/) |
| G2 | GOV.UK Notify (GDS) | PaaS→ECS 무중단 이전, 비율 기반 트래픽 전환 | 07, 09 | [블로그](https://gds.blog.gov.uk/2024/08/14/how-we-migrated-gov-uk-notify-to-aws-elastic-container-service/) |
| G3 | GDS Reliability Eng. | Fargate 위 Alertmanager, 다중 포트/설정 파일 우회 | 05, 02 | [블로그](https://technology.blog.gov.uk/2019/05/16/challenges-of-implementing-alerts-on-a-managed-container-service/) |
| G4 | Smartsheet | Fargate + Graviton 70% 절감, 셀 기반 아키텍처 | 01, 06, 07, 09 | [AWS 블로그](https://aws.amazon.com/blogs/containers/how-smartsheet-optimized-cost-and-performance-with-aws-graviton-and-aws-fargate/) |
| G5 | (Smartsheet 추정) re:Invent CON318 | 1,000→50,000 RPS, 70% 절감 | 06 | [YouTube](https://www.youtube.com/watch?v=WVGxnUEr1OU) |
| G6 | Perry Street Software | 용량 1 카나리 서비스, 태그 불변성, `ECS_IMAGE_PULL_BEHAVIOR` | 01, 07 | [AWS 블로그](https://aws.amazon.com/blogs/containers/how-perry-street-software-implemented-resilient-deployment-strategies-with-amazon-ecs/) |
| G7 | Ramp | GPU 추론을 ECS Managed Instances 로 이전 | 06, 09, 10 | [AWS 블로그](https://aws.amazon.com/blogs/containers/how-ramp-runs-gpu-ai-workloads-at-scale-with-ecs-managed-instances/) |
| G8 | Cognizant OrderServ | Fargate 콜드스타트→EC2 Warm Pool, 5단 스케일링, FireLens 크래시 파이프라인 | 01, 02, 06, 08, 11 | [AWS 블로그](https://aws.amazon.com/blogs/architecture/how-orderserv-achieved-up-to-64-cost-savings-with-multi-tenant-ecs/) |
| G9 | Vanguard | ECS/Fargate 관측성(X-Ray, CloudWatch, SLO) | 08 | [AWS 블로그](https://aws.amazon.com/blogs/containers/vanguard-uses-x-ray-cloudwatch-to-improve-observability-ecs-applications/) |
| G10 | Vanguard re:Invent CON322-R1 | 고보안 워크로드를 Fargate 에 "All in" | 02, 11 | [YouTube](https://www.youtube.com/watch?v=gNDi6l2tIws) |
| G11 | Disney+ re:Invent 2020 | 글로벌 배포, ECS 위 내부 추상화 계층 | 06, 07 | [YouTube](https://www.youtube.com/watch?v=qgxxtmNijlg) |

---

## 국내 사례

### K1. AB180 (에어브릿지) — ECS Task Rebalancing 을 이용한 EC2 비용 최적화
- URL: https://engineering.ab180.co/stories/aws-ecs-task-rebalancing-ec2-cost-optimization
- 게시일: 본문에 날짜 없음. 페이지 메타데이터상 2022-07 **(추정)**
- 핵심 교훈
  - Managed Cluster Auto Scaling(Capacity Provider + `CapacityProviderReservation` 타깃 트래킹)은 **태스크가 하나라도 남아 있는 인스턴스를 종료하지 않습니다.** 서비스마다 scale-in/out 이 따로 일어나면, 인스턴스 1대면 충분한 상황에서도 3대가 남을 수 있습니다.
  - 타깃 트래킹의 scale-in 은 기본으로 **15분**을 기다립니다. 알람을 직접 수정해 5분으로 줄일 수 있습니다. 저자 경험으로는 빨리 줄여도 안정성 문제는 거의 없었고 비용 면에서 훨씬 나았습니다.
  - Lambda 기반 supervisor 가 "cluster compaction"을 합니다. 가장 덜 쓰인 인스턴스의 태스크를 다른 곳으로 옮길 수 있으면 그 인스턴스를 DRAINING 으로 바꿉니다. `ECS Container Instance State Change` 이벤트로 태스크 0개 + DRAINING/INACTIVE 상태를 확인하면 ASG desired 값을 낮추고 즉시 종료합니다.
  - 배치 전략은 `spread(attribute:ecs.availability-zone)` + `binpack(cpu)` 조합을 추천합니다. 단, 배치 전략은 이미 떠 있는 태스크를 재배치하지 않으므로 컴팩션이 따로 필요합니다. 적용 범위는 `ECSCostOptimizerEnabled` 태그가 있는 클러스터로 한정했습니다.
  - 결과: CPUReservation 이 100% 가까이 유지됐고 **EC2 비용이 약 20% 줄었습니다.** Lambda 운영 비용은 월 $1 미만입니다. 운영 여력이 없으면 Fargate 가 나을 수 있다는 단서도 붙였습니다.
- 매핑: Lab 06, Lab 10 (Managed Instances 의 자동 통합 기능과 비교해 보기 좋습니다)

### K2. AB180 (AWS Korea Show Me Your Startup) — ECS Fargate vs EC2 선택 기준과 EC2 비용 최적화
- URL: https://www.youtube.com/watch?v=-3YgdBpCN60 · 게시일: 2023-05-16
- 핵심 교훈 (**영상 설명 기준, 본편 미확인**)
  - Fargate 와 EC2 를 각각 어떤 상황에 쓰는지 판단 기준을 공유합니다.
  - EC2 는 리소스 파편화 때문에 오히려 비용이 늘 수 있습니다. 간단한 리밸런싱 알고리즘으로 이를 줄이는 내용으로, K1 블로그와 같은 주제로 보입니다 **(추정)**.
- 매핑: Lab 06

### K3. TVING — TVING 사례로 본 AWS 인프라를 이용한 글로벌 비즈니스 확장 기반 마련하기
- URL: https://aws.amazon.com/ko/blogs/tech/part-1-global-infrastructure-to-scale-with-the-tving-story/ · 게시일: 2023-12-01
- 핵심 교훈
  - 내부 서비스는 ECS + Fargate 로 구성했습니다. Fargate 에는 이미지 캐싱이 없어서 Java 이미지를 **jdeps/jlink 로 경량화**했고, 서비스 투입 속도가 **65% 개선**됐습니다. 구체적인 방법은 AWS 의 [Corretto 컨테이너 경량화 글](https://aws.amazon.com/ko/blogs/tech/amazon-corretto-base-container-diet/)과 같은 기법으로 보입니다 **(추정)**.
  - 태스크 정의에서 open files 와 프로세스 **ulimit 을 조정**했습니다. 2023년 8월부터 Fargate 에서도 네트워크 커널 파라미터(sysctl)를 바꿀 수 있게 되어, 기존 OS 튜닝값을 그대로 옮겼습니다.
  - 설정과 시크릿은 SSM Parameter Store 와 Secrets Manager 로 관리합니다. 관측성은 ADOT→AMP(메트릭), Fluent Bit→Datadog/Elasticsearch(로그), Datadog 사이드카(APM), AMG 대시보드로 구성했습니다.
  - 롤링 업데이트에서 **블루/그린**으로 바꿨습니다. 배포 시간은 최대 1시간에서 5분 이내로, 롤백은 1시간에서 **1~2분**으로 줄었습니다.
  - 매일 22시 이후 트래픽이 몰리는 패턴에 맞춰 **스케줄 기반 scale-out/in** 을 메트릭 기반 스케일링과 함께 씁니다. 대형 이벤트(UFC 경기)도 지연 없이 소화했습니다.
- 매핑: Lab 01, 02, 06, 07, 08

### K4. 에잇퍼센트 — Kiro CLI 기반 Amazon ECS 현대화 여정
- URL: https://aws.amazon.com/ko/blogs/tech/mod-accelerate-using-kiro/ · 게시일: 2026-06-16
- 핵심 교훈
  - P2P 금융사가 EC2 단일 인스턴스(SPOF, 평균 CPU 10% 미만)를 **ECS Fargate** 로 Replatform 했습니다. 데이터 계층(Aurora, ElastiCache, S3)은 그대로 유지했습니다.
  - 네이티브 바이너리가 x86-64 전용인 서비스는 **amd64 로 고정**하고, 나머지는 **Graviton(ARM64) Fargate** 로 옮겨 단가를 약 20% 낮췄습니다. 멀티 아키로 전환하기 전에 `ldd` 로 의존성을 점검해야 하는 이유를 보여 주는 사례입니다.
  - Rolling Update + **Deployment Circuit Breaker 자동 롤백**, Target Tracking + Scheduled Scaling, Container Insights 태스크 단위 지표를 씁니다.
  - 하드코딩된 자격 증명을 Secrets Manager 로 옮기고, **태스크 역할 기반 임시 자격 증명**으로 단계적으로 전환했습니다. 현대화를 보안·거버넌스 개선 기회로 삼은 사례입니다.
  - 결과: 2차 대상 기준 **월 비용 약 76% 절감**, 시간대 제약 없는 무중단 배포.
- 매핑: Lab 01, 02, 07, 08, 10, 11

### K5. 두올테크 — 건설 솔루션 기업의 Amazon ECS 기반 SaaS 플랫폼 전환 여정
- URL: https://aws.amazon.com/ko/blogs/tech/doalltech-saas/ · 게시일: 2025-12-23
- 핵심 교훈
  - Windows EC2(ASP.NET)에서 Windows 컨테이너 PoC 를 거쳐 Linux 컨테이너로 단계적으로 옮겼습니다. EKS 대신 **ECS 를 고른 이유**는 Kubernetes 운영 부담이 없고 블루/그린 같은 핵심 기능은 같다는 점입니다.
  - "이중 스케일링" 구조입니다. 서비스 오토스케일링에 **Capacity Provider Reservation** 기반 클러스터 스케일링과 **binpack** 배치를 함께 써서 자원 파편화를 막습니다. 트래픽 급증 시 인프라가 대응하는 데 **3~4분**이 걸립니다.
  - **m7i-flex + ENI Trunking** 으로 인스턴스당 최대 10개 컨테이너를 돌립니다. awsvpc 모드의 ENI 부족 대응책이 있다고 하지만 본문 설명은 짧습니다 **(상세 미확인)**.
  - CI/CD 보안 경계로 **GitHub Actions(빌드) → S3 아티팩트(핸드오프) → CodePipeline → CodeDeploy 블루/그린** 을 씁니다. 외부 CI 에는 프로덕션 배포 권한이 없습니다.
  - Stage 는 단일 AZ 에 야간·주말 자동 축소, Prod 는 2 AZ 입니다. 백엔드는 Private Subnet 에 두고 서비스 간 통신은 **Internal NLB** 로 합니다. 개발 환경에는 Spot 을 씁니다.
- 매핑: Lab 04(S3 핸드오프 반입 경계), 05, 06, 07, 11

### K6. 아임웹 — Amazon VPC Lattice 기반 서비스 네트워크 재설계와 비용 최적화
- URL: https://aws.amazon.com/ko/blogs/tech/aws-imweb-vpclattice-tech-blog/ · 게시일: 2026-08-31
- 핵심 교훈
  - EC2, ECS, EKS 세 세대의 컴퓨팅을 함께 운영합니다. 평시 피크는 약 3,000 RPS, 단일 고객 이벤트 때는 12,000 RPS 이상입니다. 고객 티어별로 ALB 6개를 둡니다.
  - **"ECS 서비스당 Target Group 5개"는 상향할 수 없는 한도**입니다. Target Group 은 ALB 하나에만 연결되므로, 모든 ALB 에서 서빙해야 하는 공용 앱을 6번째 ALB 에 연결할 수 없었습니다. 이것이 재설계의 직접적인 계기였습니다.
  - ALB 리스너 규칙(상향 후 200개)이나 2단 ALB 체인으로는 앱 수에 비례해 늘어나는 구조를 해결할 수 없었습니다. ALB 는 다른 ALB 를 타깃으로 받을 수 없습니다.
  - 실측해 보니 VPC Lattice 는 ALB 타깃, ELB TG `target-type`, CloudFront VPC Origin 어디에도 직접 지정할 수 없었습니다. 그래서 **North-South(CloudFront/WAF/ALB→NLB→Kong)와 East-West(Lattice)를 분리**했습니다.
  - 참고: 신규 워크로드는 EKS 로 갑니다. ECS 한도가 아키텍처 재설계를 촉발한 사례로 읽으면 됩니다.
- 매핑: Lab 05, 06, 10

### K7. 팀프레시 — ECS Anywhere 에서 EventBridge 와 Lambda 를 활용한 배포 프로세스
- URL: https://aws.amazon.com/ko/blogs/tech/configuring-the-deployment-process-with-amazon-eventbridge-and-aws-lambda-in-amazon-ecs-anywhere/ · 게시일: 2024-03-28
- 핵심 교훈
  - 유휴 온프레미스 자원을 쓰기 위해 서비스 대부분을 **ECS Anywhere**(Direct Connect)로 운영합니다.
  - ECS Anywhere 의 제약: **ELB 로드밸런싱과 서비스 검색을 지원하지 않습니다.** 네트워크 모드는 bridge/host/none 만 가능하고 **awsvpc 는 쓸 수 없습니다.** 리전별 ECS 서비스 도메인으로 나가는 통신을 허용해야 합니다.
  - 처음에는 entrypoint 에서 `aws elbv2 register/deregister-targets` 를 호출했습니다. 그런데 `$ECS_CONTAINER_METADATA_URI_V4` 로는 호스트 IP 를 얻을 수 없었고, deregister 후 `sleep 30` 을 넣어도 **타깃이 남는 문제**가 있었습니다.
  - 개선안에서는 EventBridge(`ECS Task State Change`, RUNNING)가 Lambda 를 호출하고, Lambda 가 `networkBindings.hostPort` 와 SSM 인스턴스 정보로 타깃 그룹 등록과 해제를 자동화합니다.
- 매핑: Lab 04(폐쇄망·하이브리드 고려사항), 05, 07

### K8. 삼성전자 (SECOG) — AWS Fargate 와 Amazon ECR 을 통한 삼성 개발자 포탈 구축
- URL: https://aws.amazon.com/ko/blogs/korea/samsung-builds-a-secure-developer-portal-with-fargate-and-ecr/ · 게시일: 2019-04-01 (AWS Architecture Blog 원문 번역)
- 핵심 교훈
  - SmartThings 포털은 ECS on EC2 에서 Fargate 로 옮겼고, Bixby 와 RCS 포털은 처음부터 Fargate 로 만들었습니다. Fargate 는 ECS 와 API 가 같아서 이전이 매끄러웠습니다.
  - 사내 InfoSec 표준(보안, 확장성, 손쉬운 배포, 컨테이너 옵션 제어)을 Fargate 로 모두 충족한다고 판단했습니다.
  - ECR 이미지 푸시 → ALB + Fargate + Route 53 구조로, 웹 인프라 전담 관리자 역할이 없어졌고 **컴퓨팅 비용이 월 약 44.5% 줄었습니다.**
  - 오래된 글이라 최신 보안 기능(ECS Exec 제어, GuardDuty Runtime 등)은 다루지 않습니다.
- 매핑: Lab 02, 11

---

## 해외 사례

### G1. Figma — How We Migrated onto K8s in Less Than 12 months
- URL: https://www.figma.com/blog/migrating-onto-kubernetes/ · 게시일: 2024-08-08
- 핵심 교훈 (**ECS 에서 EKS 로 옮긴 이유**)
  - ECS 에 **StatefulSet 같은 기능이 없어서** etcd 를 운영하려면 시작할 때 클러스터 멤버십을 동적으로 갱신하는 커스텀 코드가 필요했습니다. 이 코드는 깨지기 쉬웠습니다.
  - Helm 차트 같은 OSS 배포 수단이 없어 모든 것을 Terraform 으로 직접 옮겨야 했습니다. ECS on EC2 에서는 문제 있는 노드를 graceful 하게 빼내는 일(cordon/drain)도 번거로웠습니다.
  - 당시에는 **오토스케일링을 하지 않고** 피크 기준으로 과다 프로비저닝했습니다.
  - ALB/NLB 기반 서비스 간 라우팅에도 한계가 있었습니다. **NLB 타깃 등록·해제에 몇 분이 걸려** 긴급 배포의 MTTR 이 늘어났습니다.
  - 마이그레이션 원칙은 "ECS 를 EKS 로 바꾸는 것 외에는 아무것도 바꾸지 않는다"였습니다.
- 매핑: 이전(ECS→EKS), Lab 05, 06. 이후에 나온 Service Connect, Managed Instances, 네이티브 블루/그린과 비교하는 토론 소재로 쓰기 좋습니다.

### G2. GOV.UK Notify (GDS) — How we migrated GOV.UK Notify to AWS ECS
- URL: https://gds.blog.gov.uk/2024/08/14/how-we-migrated-gov-uk-notify-to-aws-elastic-container-service/ · 게시일: 2024-08-14
- 핵심 교훈
  - Cloud Foundry PaaS 에서 앱 약 25개 × 3개 환경을 ECS 로 옮겼습니다. 7명이 18개월 동안 진행했고 **다운타임은 0** 이었습니다.
  - 진입점 7곳을 각각 따로 이전했습니다. CloudFront 에서 **Lambda@Edge 로 비율 기반 오리진 전환**을 했고, API 는 **0.1% 부터** 시작했습니다.
  - 비율 값을 DynamoDB 로 옮기자 롤백이 10분에서 수 초로 줄었습니다. 테스트용 헤더 기반 강제 라우팅도 넣었습니다.
  - 싱글톤 스케줄러(celery beat)는 중복 실행 위험이 있어서 "PaaS 를 끄고 ECS 를 켜는" 순서로 조용한 시간대에 전환했습니다.
- 매핑: Lab 07, 09

### G3. GDS Reliability Engineering — Challenges of implementing alerts on a managed container service
- URL: https://technology.blog.gov.uk/2019/05/16/challenges-of-implementing-alerts-on-a-managed-container-service/ · 게시일: 2019-05-16
- 핵심 교훈
  - Alertmanager 3대 클러스터를 Fargate 에 올렸습니다. 당시 LB 는 태스크 포트 1개만 타깃으로 잡을 수 있어서 **ECS 서비스 디스커버리(Route 53 A 레코드)** 로 피어를 찾았습니다.
  - ECS 는 설정을 환경변수로 넘기는데 Alertmanager 는 파일 설정을 씁니다. 그래서 entrypoint 셸 스크립트로 환경변수를 파일로 바꿨습니다.
  - 2019년 기준 제약 사항입니다. 이후 EFS/EBS 연동과 Service Connect 가 나와 상황이 달라졌습니다.
- 매핑: Lab 05, 02

### G4. Smartsheet — How Smartsheet optimized cost and performance with AWS Graviton and AWS Fargate
- URL: https://aws.amazon.com/blogs/containers/how-smartsheet-optimized-cost-and-performance-with-aws-graviton-and-aws-fargate/ · 게시일: 2023-11-28
- 핵심 교훈
  - Fargate 와 Graviton 으로 **엔지니어링 비용 70% 절감**(CPO 인용). arm64 전환을 장애물로 여겼지만 **한 달 만에 바꿔 20% 를 절감**했고, "더 일찍 할 걸" 이라고 회고했습니다.
  - 주중 트래픽 패턴에 맞춰 주말에 scale-in 하고, Compute Savings Plans 와 Spot 도 함께 씁니다.
  - **셀 기반 아키텍처**: 셀 크기에 상한을 두고 **한계까지 부하 테스트**한 뒤, 용량이 더 필요하면 셀을 추가합니다. 킬스위치와 서킷브레이커로 장애 범위를 셀 안에 가둡니다.
- 매핑: Lab 01, 06, 07, 09

### G5. re:Invent 2023 CON318 — Boosting efficiency: How to realize 70% cost reduction with AWS Fargate
- URL: https://www.youtube.com/watch?v=WVGxnUEr1OU · 게시일: 2023-11-30
- 핵심 교훈 (**영상 설명 기준, 본편 미확인**). 회사명이 "선도적인 엔터프라이즈 SaaS 기업"으로만 나오며, 수치가 G4 와 일치해 Smartsheet 세션으로 **추정**합니다.
  - Fargate 와 Graviton 으로 데이터 집약적 서비스를 바꿔 **6개월 안에 70% 를 절감**했습니다. 피크는 **1,000 RPS 에서 50,000 RPS** 로 늘었습니다.
- 매핑: Lab 06

### G6. Perry Street Software — Resilient Deployment Strategies with Amazon ECS
- URL: https://aws.amazon.com/blogs/containers/how-perry-street-software-implemented-resilient-deployment-strategies-with-amazon-ecs/ · 게시일: 2024-02-07
- 핵심 교훈
  - Fargate 는 호스트 이미지 캐시가 없어 시작이 느렸습니다. 여기에 선결제 할인까지 고려해 **ECS on EC2** 를 골랐습니다.
  - 당시 ECS 에는 일시정지나 장기 카나리 기능이 없었습니다. 그래서 같은 ALB 타깃 그룹에 **용량 1짜리 카나리 ECS 서비스**를 함께 등록하는 방식으로 우회했습니다.
  - **이미지 태그 불변성**(latest 금지) 덕분에 `ECS_IMAGE_PULL_BEHAVIOR=once` 를 설정할 수 있었고, 태스크 시작이 빨라졌습니다.
  - 남은 문제: 롤백은 서비스 10개를 하나씩 수동으로 해야 했고, CodePipeline 이 태스크 정의를 바꾸면 Terraform state 와 어긋났습니다.
- 매핑: Lab 01, 07. 지금의 네이티브 Canary/Linear 와 라이프사이클 훅이 바로 이 우회책을 대체합니다.

### G7. Ramp — How Ramp runs GPU AI workloads at scale with ECS Managed Instances
- URL: https://aws.amazon.com/blogs/containers/how-ramp-runs-gpu-ai-workloads-at-scale-with-ecs-managed-instances/ · 게시일: 2026-09-21
- 핵심 교훈
  - 거의 모든 서비스를 ECS(대부분 Fargate)로 운영합니다. GPU 워크로드는 ECS on EC2(ASG, Launch Template, AMI 패치)에서 **ECS Managed Instances** 로 옮겼습니다.
  - **GPU 종류별, 워크로드 패밀리별로 Capacity Provider 를 분리**합니다. 배치 작업이 지연에 민감한 추론 용량을 빼앗는 문제가 실제로 있었기 때문입니다.
  - 평일 피크에 **단일 AZ 의 GPU 용량이 모자라** 태스크가 몇 분씩 pending 상태였습니다. 그 뒤 최소 2개 AZ 를 쓰고, 인스턴스 타입을 고정하지 않고 `instance_requirements` 로 유연하게 지정했습니다.
  - 내장 오토스케일러가 pending 태스크를 보고 프로비저닝하고, bin-packing 과 지속적 통합(consolidation)을 합니다. 커스텀 AMI 교체 스크립트가 없어졌습니다.
- 매핑: Lab 06, 09(AZ 용량 부족), 10

### G8. Cognizant OrderServ — How OrderServ achieved up to 64% cost savings with multi-tenant ECS
- URL: https://aws.amazon.com/blogs/architecture/how-orderserv-achieved-up-to-64-cost-savings-with-multi-tenant-ecs/ · 게시일: 2026-11
- 핵심 교훈
  - 브랜드별 Fargate 클러스터를 공유 클러스터로 합쳐 **ECS 서비스 105개를 21개로** 줄였습니다.
  - Fargate 에서 새 태스크가 healthy 가 되기까지 **5~7분**이 걸렸고, 가장 큰 원인은 **대형 이미지 다운로드와 압축 해제**였습니다. 수 분 안에 5~10배로 뛰는 트래픽을 버틸 수 없어서 **EC2 ASG Warm Pool + Bottlerocket**(이미지 사전 캐시)으로 바꿔 30~60초로 줄였습니다.
  - 5단 스케일링: 예측 스케일링, `ALBRequestCountPerTarget` 타깃 트래킹, ASG 헤드룸 80%, **Service Connect RequestCount** 기반 다운스트림 스케일링, API Gateway 테넌트별 쓰로틀링.
  - 태스크 역할은 태스크 단위라서 공유 클러스터에서는 테넌트를 구분할 수 없습니다. 그래서 테넌트 ID 를 **세션 태그로 붙여 `sts:AssumeRole`** 을 호출해 권한을 좁혔습니다.
  - 크래시 관측 문제: awslogs 버퍼 손실 가능성, 중지된 태스크 메타데이터는 **1시간**만 보존, 임시 스토리지 소실. 해결책은 **FireLens 사이드카**, EventBridge 로 태스크 중지 이벤트를 90일 보존, 크래시 덤프용 EFS 입니다.
- 매핑: Lab 01, 02, 06, 08, 11

### G9. Vanguard — X-Ray 와 CloudWatch 로 ECS 앱 관측성 개선
- URL: https://aws.amazon.com/blogs/containers/vanguard-uses-x-ray-cloudwatch-to-improve-observability-ecs-applications/ · 게시일: 2021-03-30
- 핵심 교훈
  - 서드파티 도구에 의존했을 때는 로그를 외부로 보낸 뒤에야 문제를 감지해서 **알람이 늦었습니다.**
  - X-Ray **커스텀 어노테이션** 하나로 실패한 입력을 바로 필터링할 수 있게 되어, 로그를 몇 시간씩 뒤지는 일이 없어졌습니다.
  - 로그 메트릭 필터로 상태 코드를 집계하고, **P50/P95 백분위로 SLI/SLO 대시보드**를 만들었습니다.
- 매핑: Lab 08

### G10. re:Invent 2019 CON322-R1 — All in on AWS Fargate for high-security workloads
- URL: https://www.youtube.com/watch?v=gNDi6l2tIws · 게시일: 2019-12-06
- 핵심 교훈 (**영상 설명 기준, 본편 미확인**): Vanguard 가 고강도 보안 통제가 필요한 미션 크리티컬 앱을 Fargate 에 "All in" 한 과정을 다룹니다.
- 매핑: Lab 02, 11

### G11. re:Invent 2020 — How Disney+ deploys globally with Amazon ECS
- URL: https://www.youtube.com/watch?v=qgxxtmNijlg · 게시일: 2021-02-05
- 핵심 교훈 (**영상 설명 기준, 본편 미확인**): ALB, 클러스터·애플리케이션 스케일링, 헬스체크를 묶은 내부 추상화 계층을 ECS 위에 만들어, 개발자는 "어디에 푸시할지"만 신경 쓰게 했습니다.
- 매핑: Lab 06, 07

---

## 부록: 실습 설계에 바로 쓸 AWS 공식 기술 글 (고객 사례 아님)

| 주제 | 링크 | Lab |
|---|---|---|
| Corretto jdeps/jlink 경량화 (JRE 299MB→48MB) | https://aws.amazon.com/ko/blogs/tech/amazon-corretto-base-container-diet/ | 01 |
| SOCI 지연 로딩과 Fargate | https://aws.amazon.com/ko/blogs/tech/under-the-hood-lazy-loading-container-images-with-seekable-oci-and-aws-fargate/ | 01 |
| GuardDuty ECS 런타임 모니터링 | https://aws.amazon.com/ko/blogs/tech/guardduty-ecs-runtime-monitoring/ | 03, 11 |
| awslogs non-blocking 모드 | https://aws.amazon.com/ko/blogs/tech/preventing-log-loss-with-non-blocking-mode-in-the-awslogs-container-log-driver/ | 08 |
| 단일 클러스터 15,000+ 태스크 | https://aws.amazon.com/ko/blogs/tech/scale-to-15000-tasks-in-a-single-amazon-elastic-container-service-ecs-cluster/ | 06 |
| App Mesh → Service Connect 이전 | https://aws.amazon.com/blogs/containers/migrating-from-aws-app-mesh-to-amazon-ecs-service-connect/ | 05 |
| CodeDeploy → ECS 네이티브 블루/그린 이전 | https://aws.amazon.com/blogs/containers/migrating-from-aws-codedeploy-to-amazon-ecs-for-blue-green-deployments/ | 07, 10 |
| ECS 실행 구조와 선택 기준 2부 | https://aws.amazon.com/ko/blogs/tech/ecs-design-02/ | 05~07 |

---

## 공통 패턴

1. **이미지 크기가 곧 스케일아웃 속도입니다.** Fargate 는 호스트 이미지 캐시가 없습니다. TVING 은 jlink 로 투입 속도를 65% 개선했고, OrderServ 는 대형 이미지 때문에 5~7분이 걸려 EC2 Warm Pool 로 옮겼으며, Perry Street 는 캐시가 안 된다는 이유로 EC2 를 골랐습니다. → Lab 01, Lab 06 `measure-startup.sh`
2. **Graviton 전환은 생각보다 쉽지만, 네이티브 의존성을 먼저 확인합니다.** Smartsheet 는 한 달 만에 20% 를 절감했고, 에잇퍼센트는 x86 전용 바이너리가 있는 서비스만 amd64 로 남겼습니다. → Lab 01 멀티 아키 빌드
3. **"오토스케일링이 있다"와 "제대로 줄어든다"는 다른 문제입니다.** AB180 의 scale-in 15분 대기, 두올테크의 binpack, OrderServ 의 다단 스케일링, Ramp 의 Managed Instances 자동 통합이 그 예입니다. 스케줄 스케일링을 함께 쓰는 곳이 많습니다(TVING, 에잇퍼센트). → Lab 06
4. **Capacity Provider 는 격리 단위로 설계합니다.** Ramp 는 GPU 종류와 워크로드별로 나누고 다중 AZ 를 썼습니다. → Lab 06, 09
5. **배포는 점진적으로, 롤백은 수 초 안에.** GOV.UK 는 0.1% 부터 전환했고, Perry Street 는 용량 1 카나리를 썼고, TVING 은 블루/그린 롤백을 1~2분으로 줄였습니다. 이 우회책 상당수를 지금은 ECS 네이티브 Blue/Green, Canary/Linear, 라이프사이클 훅이 대신합니다. → Lab 07
6. **ECS 고유 한도가 아키텍처를 결정합니다.** 서비스당 타깃 그룹 5개(아임웹), NLB 타깃 등록 지연(Figma), Anywhere 의 awsvpc 미지원(팀프레시), ENI 밀도(두올테크). → Lab 05, 06 한도 표
7. **보안 경계는 "권한을 어디에 두느냐"입니다.** Secrets Manager 와 태스크 역할(에잇퍼센트, TVING), 외부 CI 에 배포 권한을 주지 않는 S3 핸드오프(두올테크), 세션 태그 AssumeRole 로 테넌트 격리(OrderServ). → Lab 02, 04, 11
8. **크래시 순간의 증거를 남겨야 합니다.** 중지된 태스크 정보는 1시간만 보존되고, awslogs 는 버퍼 손실이 가능하며, 임시 스토리지는 사라집니다. FireLens 와 EventBridge 보존이 표준 패턴입니다(OrderServ). → Lab 08
9. **ECS 를 떠나는 이유도 알아 둡니다.** Figma 는 StatefulSet, Helm/CNCF 생태계, 노드 drain, KEDA, 메시 때문에 EKS 로 갔습니다. 반대로 두올테크와 Perry Street 는 Kubernetes 운영 부담 때문에 ECS 를 골랐습니다.

---

## 검증 메모

- **제외(접속 불가/리다이렉트)**: Prime Video 비용 90% 절감 글(원문 삭제), Segment "Rebuilding our infrastructure with Docker, ECS, and Terraform"(블로그 메인으로 리다이렉트)
- **제외(ECS 아님)**: CJ올리브네트웍스 LLM Gateway(EKS + Fargate)
- **ECS 언급이 얕아 제외**: W컨셉 .NET 현대화, 실리콘투 배포 파이프라인
- **ECS 글을 찾지 못한 국내 블로그**: 쏘카, 하이퍼커넥트, 화해, G마켓, 카카오, 데브시스터즈, 우아한형제들(EKS 글만 있음). 컬리 블로그는 403 응답으로 확인하지 못했습니다.
- **공백**: Lab 03(컨테이너 로그인 차단)과 Lab 04(폐쇄망 이미지 반입)를 직접 다룬 고객 사례는 찾지 못했습니다. 부록의 GuardDuty 글, K5 의 S3 핸드오프, K7 의 ECS Anywhere 고려사항을 근거 자료로 쓰세요.
