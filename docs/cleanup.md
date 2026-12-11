# 정리 (비용 발생 방지)

워크샵이 끝나면 아래 순서로 지우세요. 인터페이스 엔드포인트(9개 × 3 AZ)와 ALB 는 사용하지 않아도 시간당 요금이 나갑니다.

## 1. CDK 스택 삭제
```bash
source scripts/env.sh
cd cdk
npx cdk destroy EcsDd-GameDay EcsDd-InsecureDemo EcsDd-Service --force
npx cdk destroy EcsDd-Compliance EcsDd-SupplyChain --force
npx cdk destroy EcsDd-Foundation --force
```
- Service 는 Foundation 의 ALB/클러스터를 참조하므로 먼저 지웁니다.
- `EcsDd-SupplyChain` 을 지우면 레지스트리 스캔 설정과 풀스루 캐시 규칙, 생성 템플릿도 함께 지워집니다(계정 설정이 워크샵 이전 상태로 돌아감). 스캔 설정이 원래 다른 값이었다면 직접 되돌리세요.
- `EcsDd-Foundation` 의 앱 ECR 저장소는 이미지가 남아 있으면 삭제가 실패할 수 있습니다. 아래 2단계를 먼저 하세요.

## 2. CloudFormation 밖에서 만들어진 리소스
| 리소스 | 만든 주체 | 삭제 |
|---|---|---|
| `ingest/*` ECR 저장소 | 풀스루 캐시 (첫 pull 때 자동 생성) | `aws ecr delete-repository --repository-name <name> --force` |
| `approved/*` ECR 저장소 | 승격기 CodeBuild | 같음 |
| `ecsdd/app` 이미지 | `build-push.sh` | 저장소 삭제 시 `--force` |
| `/aws/ecs/containerinsights/<cluster>/performance` 로그 그룹 | Container Insights (ECS 가 자동 생성) | `aws logs delete-log-group --log-group-name ...` |
| 로컬 buildx 빌더 `ecsdd-builder` | `build-push.sh` | `docker buildx rm ecsdd-builder` |
| 로컬 이미지 | 같음 | `docker image prune` |

```bash
for r in $(aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName,`ingest/`) || starts_with(repositoryName,`approved/`) || starts_with(repositoryName,`ecsdd/`)].repositoryName' --output text); do
  echo "delete $r"; aws ecr delete-repository --repository-name "$r" --force >/dev/null
done
```

## 3. 보존되는 리소스 (의도된 동작)
| 리소스 | 이유 | 삭제 방법 |
|---|---|---|
| 감사 로그 S3 버킷 (`EcsDd-Compliance-AuditBucket…`) | Object Lock GOVERNANCE + RETAIN. 감사 로그를 스택 삭제로 지울 수 없게 하는 것이 목적 | 보존 기간(`auditRetentionDays`, 워크샵 기본 1일)이 지난 뒤 객체 버전 삭제 → 버킷 삭제. `s3:BypassGovernanceRetention` 권한이 있으면 즉시 가능 |
| 이미지 승인 기록 버킷 | 반입 기록 보존 | 비운 뒤 삭제 |
| CloudWatch 로그 그룹 일부 | 보존 정책 RETAIN | `aws logs delete-log-group` |
| KMS 키 | 삭제 대기 기간(7~30일) | 스택 삭제 시 자동으로 삭제 예약 |

## 4. 확인
```bash
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE --query 'StackSummaries[?starts_with(StackName,`EcsDd-`)].StackName'
aws ec2 describe-vpc-endpoints --filters Name=tag:Project,Values=ecs-deep-dive --query 'VpcEndpoints[].VpcEndpointId'
aws ecr describe-registry --query 'replicationConfiguration' ; aws ecr get-registry-scanning-configuration
```
