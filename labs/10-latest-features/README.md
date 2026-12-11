# Lab 10 — 최신 기능 총정리: 무엇이 바뀌었고, 언제 쓰는가

**목표**
- 최근 2년 사이 ECS 에 추가된 기능을 "어떤 문제를 풀어 주는가" 기준으로 정리합니다.
- 이 워크샵 코드 어디에서 그 기능을 쓰는지 연결하고, 운영 도입 때 확인할 점을 짚습니다.

**소요**: 30분 (설명 중심, 선택 실습 포함)

---

## 1. 한눈에 보기

| 기능 | 풀어 주는 문제 | 이 워크샵 위치 | 상태 |
|---|---|---|---|
| **네이티브 Blue/Green · Canary · Linear + 라이프사이클 훅** | CodeDeploy 없이 점진 배포, 단계별 검증 | Lab 07, `service-stack.ts` | 사용 |
| **ECS Managed Instances** | EC2 의 유연성(GPU, 큰 인스턴스, 특정 패밀리) + Fargate 수준의 운영 부담 | `-c managedInstances=true` | 선택 |
| **ECS Express Mode** | 컨테이너 이미지 하나로 ALB·도메인·오토스케일링까지 한 번에 | 비교 설명만 | 설명 |
| **Container Insights enhanced** | 태스크·컨테이너 단위 지표, 재시작·스토리지 지표 | `containerInsightsV2: ENHANCED` | 사용 |
| **컨테이너 재시작 정책** | 사이드카 하나가 죽어도 태스크 전체가 재시작되지 않게 | FireLens 사이드카 | 사용 |
| **AZ 리밸런싱** | AZ 장애 뒤 태스크가 한 AZ 에 몰린 상태로 남는 문제 | `availabilityZoneRebalancing` | 사용 |
| **버전 일관성 (version consistency)** | 같은 태그가 다른 이미지를 가리켜 태스크마다 버전이 달라지는 문제 | `versionConsistency: ENABLED` | 사용 |
| **Fargate 임시 스토리지 CMK 암호화** | 임시 스토리지를 고객 관리 키로 | `managedStorageConfiguration` | 사용 |
| **ECS Exec 감사 로깅 + KMS** | Exec 세션의 명령·출력 기록 | 클러스터 exec 설정 (`OVERRIDE`) | 사용 |
| **EBS 볼륨 연결 (Fargate/EC2)** | 태스크별 큰 블록 스토리지, 스냅샷에서 복원 | 설명 | 설명 |
| **장애 주입 (`enableFaultInjection`)** | FIS 로 네트워크 지연·CPU 부하 주입 | Lab 09 | 사용 |
| **ECR 풀스루 캐시 + 생성 템플릿** | 외부 이미지 반입 경로 통제 | Lab 04 | 사용 |
| **ECR 관리형 서명 (Signer 연동)** | 푸시 시점에 자동 서명 | `-c enableManagedSigning=true` | 선택 |
| **Service Connect TLS · 타임아웃** | 내부 구간 암호화, 긴 요청 504 | Lab 05 | 일부 사용 |
| **예측 스케일링 (ECS)** | 반복 피크를 미리 준비 | Lab 06 | 사용 (ForecastOnly) |

## 2. ECS Managed Instances
AWS 가 EC2 인스턴스의 프로비저닝, 패치, 교체를 맡고, 사용자는 인스턴스 요구사항(vCPU, 메모리, 가속기, 인스턴스 패밀리)만 정합니다.

| 관점 | Fargate | Managed Instances | EC2 (자체 관리) |
|---|---|---|---|
| OS 패치·AMI 교체 | AWS | **AWS** (주기적 교체) | 사용자 |
| GPU, 대형 인스턴스, 특정 패밀리 | 불가·제한 | **가능** | 가능 |
| 태스크 밀도 (한 호스트에 여러 태스크) | 해당 없음 | 가능 | 가능 |
| 호스트 접근 (SSH/SSM) | 없음 | **기본적으로 없음** | 사용자 책임 |
| 요금 | 태스크 단위 | EC2 요금 + 관리 요금 | EC2 요금 |

```bash
cd cdk && npx cdk deploy EcsDd-Foundation EcsDd-Service -c managedInstances=true --require-approval never
aws ecs describe-capacity-providers --query 'capacityProviders[?contains(name,`mi`)]'
```
보안 관점에서는 "호스트 로그인 차단"(Lab 03 의 EC2 하드닝 문서)을 AWS 가 기본으로 해 준다는 점이 큽니다. Ramp(G7)가 GPU 워크로드에서 겪은 단일 AZ 용량 문제는 여기서도 똑같이 생기므로, 인스턴스 요구사항을 넓게 잡고 다중 AZ 를 쓰세요.

## 3. ECS Express Mode
이미지 URI 하나로 서비스, ALB(공유), HTTPS 도메인, 오토스케일링, 로그를 한 번에 만들어 줍니다. 빠른 프로토타입이나 내부 도구에는 좋습니다.
이 워크샵처럼 **egress 없는 VPC, 하드닝된 태스크 정의, 배포 게이트**가 필요한 경우에는 직접 구성하는 편이 맞습니다. Express Mode 가 만든 리소스도 결국 일반 ECS 리소스이므로, Lab 02 의 `taskdef-lint.py` 와 Lab 11 의 증적 수집을 그대로 적용해 점검할 수 있습니다.

## 4. 버전 일관성 — 작지만 중요한 기능
`versionConsistency: ENABLED` 이면 ECS 는 배포를 시작할 때 태그(`:v1`)를 **다이제스트로 한 번 해석**하고, 그 배포의 모든 태스크가 같은 다이제스트를 씁니다. 배포 중에 누군가 같은 태그로 다른 이미지를 푸시해도 섞이지 않습니다.
```bash
aws ecs describe-service-revisions --service-revision-arns \
  $(aws ecs describe-services --cluster $CLUSTER --services $API_SERVICE --query 'services[0].deployments[0].serviceRevisionArn' --output text) \
  --query 'serviceRevisions[0].containerImages'
```
ECR 저장소를 IMMUTABLE 로 두는 것(Lab 00)과 함께 쓰면 "운영에서 실행 중인 것이 정확히 무엇인가"에 다이제스트로 답할 수 있습니다. 이것이 Lab 11 의 자산 목록 증적이 됩니다.

## 5. AZ 리밸런싱과 컨테이너 재시작 정책
- **AZ 리밸런싱**: AZ 하나가 잠시 문제를 일으키면 태스크가 다른 AZ 로 옮겨 가고, 문제가 끝나도 그대로 남는 일이 많았습니다. 지금은 ECS 가 고르지 않은 분포를 감지해 새 태스크를 먼저 띄우고 남는 태스크를 줄입니다.
- **재시작 정책**: `restartPolicy: { enabled, ignoredExitCodes, restartAttemptPeriod }`. essential 컨테이너도 태스크를 버리지 않고 그 자리에서 재시작할 수 있습니다. 상태 없는 웹 앱보다 **사이드카(로그, 프록시)** 에 더 유용합니다. 재시작 횟수는 Container Insights enhanced 의 `ContainerRestartCount` 로 봅니다.

## 6. EBS 볼륨
태스크를 시작할 때 EBS 볼륨을 만들어 붙이고(스냅샷에서 복원 가능), 태스크가 끝나면 지웁니다. 임시 스토리지(최대 200GiB)보다 크거나, 데이터셋을 스냅샷으로 빠르게 배포해야 할 때 씁니다. **서비스에서는 태스크마다 새 볼륨**이므로 상태 저장 DB 용도는 아닙니다. 암호화는 KMS 키를 지정할 수 있습니다.

## 7. 토론 질문
1. 우리 서비스 중 Fargate 에서 Managed Instances 로 옮길 이유가 있는 것은? → GPU, 메모리 대비 CPU 비율이 특이한 워크로드, 태스크 밀도로 비용을 줄일 수 있는 많은 소형 서비스.
2. 신기능을 운영에 들일 때 확인할 것은? → CloudFormation/CDK 지원 여부(L2 인지 L1 인지), 리전 지원, 감사 로그(CloudTrail 이벤트 이름), 그리고 Config 규칙이나 이 워크샵의 `EcsSecurityGuard` 같은 정책이 새 필드를 이해하는지.
