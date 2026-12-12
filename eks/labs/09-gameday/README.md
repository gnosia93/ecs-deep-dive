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

## 실측 (2026-12-12)

| 실험 | 결과 |
|---|---|
| `DeleteApi30` 1차 | 시작 거부 — 중지 조건 경보가 ALARM(직전 Lab 07 의 5xx). FIS 는 중지 조건이 OK 일 때만 시작한다 |
| `DeleteApi30` 2차 | **실패 "Target resolution returned empty set"**. 감사 로그에 FIS 의 요청이 0건 = FIS 가 API 서버에 닿지 못함 |
| `AzNetworkDisrupt` | 측정 134 요청 중 502 2건(다른 AZ 의 api → 차단된 AZ 의 backend), 이후 정상 |

### FIS 파드 실험과 "비공개 API 서버"의 충돌

FIS 는 VPC 밖(AWS 쪽)에서 쿠버네티스 API 를 부릅니다. 이 워크샵은 API 서버 공개 주소를 **접속자 IP 하나**에만 열었기 때문에 FIS 가 대상 파드를 조회하지 못한 것으로 보입니다(0.0.0.0/0 으로 열어 보는 시험은 보안상 하지 않았습니다). 운영 권장대로 공개 주소를 끄면 같은 결과가 됩니다.

선택지
- 파드 실험 대신 **AWS 수준 실험**(서브넷 차단, 노드 종료)과 쿠버네티스 안에서 도는 카오스 도구(예: 클러스터 안 컨트롤러 방식)를 쓴다
- 실험 기간에만 공개 주소 허용 대역을 넓히는 것은 2.6.2 통제를 약화시키므로 변경 승인·기간 한정·사후 원복 기록이 필요

### 측정 스크립트 함정 (실측)

장애 중에는 kubectl 호출 자체가 실패할 수 있습니다. 처음 버전은 `set -e` 때문에 첫 실패에서 측정을 멈춰 초반 70초를 놓쳤습니다 → `set +e` + 호출마다 timeout 으로 수정.

또, 차단할 AZ 에 대상 파드가 실제로 있는지 먼저 확인하세요. 첫 AZ 실험은 2a 에 api 가 하나도 없어서(Lab 06 의 축소 함정) "오류 0"이라는 가짜 결과가 나왔습니다.

## 화면 (2026-12-12 재배포)

읽는 법은 [docs/images/README.md](../../docs/images/README.md) 에 있습니다.

![console-fis-templates](../../docs/images/console-fis-templates.png)
