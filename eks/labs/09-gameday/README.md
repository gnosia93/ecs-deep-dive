# Lab 09 — GameDay (EKS)

> ECS 판: [ecs/labs/09-gameday](../../../ecs/labs/09-gameday/README.md) — 실측: api 30% 종료 중 36,183 요청 오류 0

## 실험

| 템플릿 | 내용 | 확인할 것 |
|---|---|---|
| `DeleteApi30` | api 파드 30% 삭제 | PDB·preStop·ALB 등록 해제로 오류 0 인가 |
| `DeleteBackend50` | backend 파드 50% 삭제 | 엔드포인트 갱신까지 api→backend 오류가 얼마나 나는가(ECS 는 Service Connect 재시도가 흡수) |
| `AzNetworkDisrupt` | 첫 번째 AZ 사설 서브넷 5분 네트워크 차단 | 남은 2개 AZ 로 버티는가. **존 이동**으로 그 AZ 를 빼면 회복이 빨라지는가 |

중지 조건: shop 네임스페이스 접근 로그 5xx 가 1분 50건 이상(`eksdd-shop-5xx` 경보).

## 준비: FIS 가 클러스터 안에서 일하게 하기

ECS 의 FIS 는 AWS API(`ecs:StopTask`)만 부르면 됐습니다. EKS 의 파드 실험은 **FIS 가 클러스터 안에 오케스트레이션 파드를 띄웁니다.** 그래서

1. FIS 역할을 액세스 항목으로 등록(사용자 이름 `fis-experiment`, GameDayStack)
2. 그 사용자와 서비스 계정에 shop 네임스페이스 RBAC(`k8s/gameday/fis-rbac.yaml`, overlay 에 포함)
3. FIS 파드 이미지는 기본값이 퍼블릭 레지스트리 → NAT 없는 VPC 에서는 못 받는다. ECR 로 복사해 `-c fisPodImage=<ECR>@sha256:...` 로 다시 배포
4. FIS 파드도 PSA restricted·승인 정책을 통과해야 한다 → `fisPodSecurityPolicy=restricted`, 하드닝 정책은 FIS 전용 서비스 계정을 예외로 두고, 그 서비스 계정은 FIS 만 쓸 수 있게 묶음(`image-provenance` 정책의 세 번째 규칙)

## 보안 통제와 장애 실험의 충돌 (중요)

FIS 의 `pod-network-latency`, `pod-cpu-stress` 같은 실험은 대상 파드에 **임시 컨테이너를 주입**합니다. 이 워크샵은 Lab 03 에서 임시 컨테이너를 막았으므로 그 실험들은 거부됩니다. 이것은 버그가 아니라 **통제가 동작한다는 증거**입니다.

선택지:
- 삭제·네트워크(서브넷) 실험만 운영 네임스페이스에서 하고, 파드 내부 실험은 보호 라벨이 없는 시험 네임스페이스에서
- 실험 기간에만 FIS 사용자를 예외로 넣는 정책 변경 → 변경 승인 기록(2.8.x)과 함께

## 실행

```bash
labs/09-gameday/run-experiment.sh DeleteApi30
```

존 이동 연습(`AzNetworkDisrupt` 중에 다른 터미널에서):

```bash
CLUSTER_ARN=$(aws eks describe-cluster --name $CLUSTER --query cluster.arn --output text)
AZID=$(aws ec2 describe-availability-zones --zone-names ${AWS_REGION}a --query 'AvailabilityZones[0].ZoneId' --output text)
aws arc-zonal-shift start-zonal-shift --resource-identifier $CLUSTER_ARN --away-from $AZID --expires-in 10m --comment "gameday"
```

> 이 저장소에는 아직 EKS 실측값이 없습니다. 실행 결과는 `../../docs/measurements.md` 에 기록하세요.
