# Lab 07 — 무중단 배포: ECS 네이티브 Blue/Green · Canary · Linear

**목표**
- ECS 네이티브 배포의 **수명주기 단계**와, 단계마다 붙일 수 있는 **라이프사이클 훅**을 이해합니다.
- 배포 게이트(이미지 스캔 결과), 스모크 테스트(테스트 리스너), 알람 롤백을 함께 써서 **불량 릴리스가 운영 트래픽에 닿기 전에** 막습니다.
- Blue/Green, Canary, Linear, Rolling 을 실제로 바꿔 가며 트래픽 전환 모양을 대시보드로 확인합니다.

**소요**: 45분 · **스택**: `EcsDd-Service` (`-c deploymentStrategy=...`)

---

## 1. CodeDeploy 없이, ECS 가 직접

과거에는 ECS 블루/그린에 CodeDeploy 가 필요했습니다(배포 컨트롤러 `CODE_DEPLOY`, AppSpec, 별도 배포 그룹). 지금은 배포 컨트롤러 `ECS` 그대로 `deploymentConfiguration.strategy` 만 바꾸면 됩니다.

| 전략 | 트래픽 전환 | 이 워크샵 설정 |
|---|---|---|
| `ROLLING` | 태스크 단위 교체 (min/max healthy %) | 100% / 200%, circuit breaker |
| `BLUE_GREEN` | 테스트 리스너로 검증 → 운영 100% 한 번에 전환 → bake | bake 5분 |
| `CANARY` | 운영 N% → bake → 나머지 100% | 10% → 3분 → 100% |
| `LINEAR` | 운영 N% 씩 단계적으로 → 단계마다 bake | 25% 씩, 단계마다 2분 |

### 수명주기 단계와 훅

```
RECONCILE_SERVICE
PRE_SCALE_UP            ◀── [훅] image_gate.py : 배포할 다이제스트의 스캔 결과 확인 (Critical → FAILED)
SCALE_UP                    green 태스크 기동 (blue 와 같은 수)
POST_SCALE_UP
TEST_TRAFFIC_SHIFT          테스트 리스너(:8080) → green 100%
POST_TEST_TRAFFIC_SHIFT ◀── [훅] smoke_test.py : :8080 으로 30회 호출, 오류 0 이어야 SUCCEEDED
PRODUCTION_TRAFFIC_SHIFT    운영 리스너(:80) → green (전략에 따라 한 번에 / 10% / 25% 씩)
POST_PRODUCTION_TRAFFIC_SHIFT
BAKE_TIME                   알람(5xx 비율 > 5%) 감시. 울리면 즉시 blue 로 되돌림
CLEAN_UP                    blue 태스크 종료
```

훅 Lambda 는 `{"hookStatus": "SUCCEEDED" | "FAILED" | "IN_PROGRESS"}` 를 돌려줍니다. `IN_PROGRESS` 와 `callBackDelay` 를 쓰면 몇 분짜리 검증(예: 합성 트랜잭션)도 넣을 수 있습니다.

### 롤백 경로가 세 개
| 트리거 | 언제 | 롤백 속도 |
|---|---|---|
| 훅 FAILED | 운영 트래픽 전환 **전** | 운영 영향 0 |
| CloudWatch 알람 (`deploymentAlarms`) | 운영 전환 후 bake 중 | blue 태스크가 아직 떠 있으므로 리스너 규칙만 되돌림 → **수 초** |
| circuit breaker | 태스크가 계속 못 뜰 때 | — |

> 블루/그린의 핵심은 **bake 동안 blue 태스크를 지우지 않는 것**입니다. 롤링 배포의 롤백이 "이전 버전 태스크를 다시 띄우는" 것인 반면, 블루/그린 롤백은 리스너 가중치만 되돌리면 끝납니다.

## 2. 이 워크샵의 구성

```ts
// cdk/lib/service-stack.ts
const target = this.api.service.loadBalancerTarget({
  containerName: 'app', containerPort: 8080,
  alternateTarget: new ecs.AlternateTarget('Green', {
    alternateTargetGroup: green,
    productionListener: ecs.ListenerRuleConfiguration.applicationListenerRule(prodRule),
    testListener:       ecs.ListenerRuleConfiguration.applicationListenerRule(testRule),
  }),
});
this.api.service.addLifecycleHook(new ecs.DeploymentLifecycleLambdaTarget(gate,  'ImageGate', { lifecycleStages: [PRE_SCALE_UP] }));
this.api.service.addLifecycleHook(new ecs.DeploymentLifecycleLambdaTarget(smoke, 'SmokeTest', { lifecycleStages: [POST_TEST_TRAFFIC_SHIFT] }));
this.api.service.enableDeploymentAlarms(['ecsdd-api-5xx-rate'], { behavior: ROLLBACK_ON_ALARM });
```

### 실측 함정

1. **멀티 아키 이미지와 스캔 결과.** ECS 가 서비스 리비전에 기록하는 다이제스트는 *image index* 의 다이제스트입니다. ECR 스캔은 플랫폼별 manifest 단위로 하기 때문에, index 다이제스트로 `DescribeImageScanFindings` 를 호출하면 `ScanNotFoundException` 이 납니다. `image_gate.py` 는 index 를 풀어 플랫폼마다 확인하고, 판단할 수 없으면 **fail closed**(FAILED)로 처리합니다.
2. **PRE_SCALE_UP 에는 아직 다이제스트가 없다.** 이 단계에서 `describe-service-revisions` 의 `containerImages` 는 `null` 입니다(태그→다이제스트 해석은 태스크를 띄울 때 일어남). 처음 만든 게이트는 확인할 이미지가 0개여서 fail closed 로 모든 배포를 막았습니다. 지금은 `containerImages` 가 비어 있으면 태스크 정의의 이미지를 읽고 ECR `DescribeImages` 로 태그를 다이제스트로 직접 해석합니다. IMMUTABLE 저장소이므로 ECS 가 잠시 뒤 해석할 값과 같습니다.
3. **실행 역할 정책과 첫 태스크의 경합.** 태스크 정의는 실행 역할 ARN 만 참조하므로, CloudFormation 이 역할의 DefaultPolicy(시크릿 읽기 권한)를 만들기 전에 서비스가 첫 태스크를 띄울 수 있습니다. 결과는 `ResourceInitializationError: ... AccessDeniedException ... secretsmanager:GetSecretValue` 입니다. BLUE_GREEN 으로 **처음 생성**할 때는 롤백할 이전 리비전이 없어 스택이 `No rollback candidate was found` 로 실패합니다. Construct 에서 `service.node.addDependency(executionRole)` 로 막았고, `cdk/test` 에 회귀 테스트가 있습니다. **훅 호출 역할도 같은 함정이 있습니다.** `DeploymentLifecycleLambdaTarget` 은 ECS 가 Lambda 를 호출할 역할을 합성 직전에 지연 생성하므로 서비스와의 의존성이 없습니다. 정책이 늦게 만들어지면 첫 PRE_SCALE_UP 훅 호출이 거부되어 똑같이 `No rollback candidate` 가 납니다. 역할을 직접 만들어 `role:` 로 넘기고 서비스가 그 역할에 의존하게 했습니다(`hookInvokeRole`).
4. **CloudFormation 은 ECS 롤백을 실패로 본다.** 훅이 FAILED 를 돌려주면 ECS 배포는 `ROLLBACK_SUCCESSFUL` 이지만, CloudFormation 스택 업데이트는 `ECS Deployment hook execution failure(s) detected` 로 `UPDATE_FAILED` 가 되고 스택 전체가 롤백됩니다. 파이프라인에서 "배포 실패"로 보이는 것이 정상 동작입니다. 원인은 `describe-service-deployments` 의 `statusReason` 에서 확인합니다.
5. **실패한 BG 업데이트 + 스택 롤백 = 고아 인프라 역할.** 처음으로 BLUE_GREEN 으로 바꾸는 업데이트가 실패하면, CloudFormation 은 롤백하면서 그 업데이트에서 새로 만든 **ECS 인프라 역할**(`AlternateTarget` 의 리스너 조작용, `...GreenRole...`)을 지웁니다. 그런데 ECS 가 롤백해 둔 서비스 리비전은 그 역할 ARN 을 계속 참조합니다. 다음 업데이트는 `IAM trust relationship has been misconfigured or changed` 와 `The security token included in the request is invalid` 이벤트를 내며 멈춥니다. 복구는 업데이트 취소 → 스택 삭제 → 재생성이 가장 확실합니다. 처음부터 BLUE_GREEN 으로 만들면(함정 3을 고친 뒤) 이 상황을 피할 수 있습니다.
6. **테스트 리스너 오류도 "운영" 5xx 지표에 섞인다.** 알람과 대시보드의 5xx 비율은 ALB 전체(`LoadBalancer` 차원) 지표입니다. 3.2 의 불량 릴리스는 운영 트래픽을 한 번도 받지 않았는데도, 스모크 테스트가 테스트 리스너에서 만든 오류 9건 때문에 그 분의 5xx 비율이 약 28% 로 튀었습니다(아래 대시보드 19:35). 알람은 2개 데이터포인트 연속 조건이라 울리지 않았습니다. 하지만 테스트 트래픽이 많거나 길면 **배포 중이 아닌 다른 서비스의 배포 알람**까지 오탐할 수 있습니다. 대안: 테스트 리스너를 별도 내부 ALB 에 두기, 스모크 요청 수를 작게 유지하기, 알람에 `req > N` 하한 두기(이 워크샵은 20).
7. **알람 이름은 리터럴로.** `enableDeploymentAlarms([alarm.alarmName])` 처럼 토큰을 넘기면 서비스와 알람 사이에 순환 참조가 생길 수 있습니다. 이름을 고정 문자열로 정하고 그 문자열을 넘깁니다.

## 3. 실습

브라우저로 `$ALB_URL` 대시보드를 열어 둡니다. "실시간 트래픽 분포" 바가 배포 중에 어떻게 바뀌는지가 이 Lab 의 핵심 화면입니다.

![dashboard-bluegreen](../../docs/images/app-dashboard-bluegreen.png)

위 화면은 CANARY 배포 중 bake 단계에서 찍은 것입니다. 운영 트래픽의 약 10%(9%)가 새 리비전으로 가고, 오류는 0 입니다.

![ecs-deployments](../../docs/images/console-ecs-deployments.png)

ECS 콘솔의 "배포" 탭에는 배포 시작 → 그린 태스크 확장 → 테스트 트래픽 이동 → 프로덕션 트래픽 이동 → 베이크 → 블루 종료 타임라인과 알람 상태가 표시됩니다.

### 3.1 정상 릴리스: Blue/Green
```bash
source scripts/env.sh
# 터미널 1
labs/07-deployments/watch-deployment.sh
# 터미널 2 (v2 이미지, 색상 green)
labs/07-deployments/deploy.sh good v2 green
```
실측 타임라인(서울, v1 blue → v2 green):

| 시각 (UTC) | 운영 :80 | 테스트 :8080 | 의미 |
|---|---|---|---|
| 19:12:48 | v1 blue | v1 blue | 배포 시작 → PRE_SCALE_UP 게이트 SUCCEEDED (arm64/amd64 모두 스캔 COMPLETE, 0건) → green 태스크 기동 |
| 19:15:14 | v1 blue | **v2 green** | TEST_TRAFFIC_SHIFT. 운영 트래픽은 아직 blue |
| 19:15:41 | **v2 green** | v2 green | 스모크 테스트 30회 성공(27초) → PRODUCTION_TRAFFIC_SHIFT |
| 19:20:59 | v2 green | v2 green | bake 5분 무사 → SUCCESSFUL, blue 정리 |

> CLI 버전에 따라 `lifecycleStage` 가 비어 나올 수 있습니다(aws-cli 2.22 에서 확인). `watch-deployment.sh` 는 그래서 두 리스너가 돌려주는 버전도 함께 보여 줍니다.

`watch-deployment.sh` 출력에서 단계가 `PRE_SCALE_UP → SCALE_UP → TEST_TRAFFIC_SHIFT → POST_TEST_TRAFFIC_SHIFT → PRODUCTION_TRAFFIC_SHIFT → BAKE_TIME → CLEAN_UP` 순서로 지나가는지 확인합니다.

테스트 리스너로 새 버전을 직접 확인할 수도 있습니다(운영 트래픽은 아직 blue).
```bash
curl -s $ALB_TEST_URL/api/info | python3 -m json.tool | grep -E 'version|color'
curl -s $ALB_URL/api/info      | python3 -m json.tool | grep -E 'version|color'
```

훅 로그:
```bash
aws logs tail /aws/lambda/ecsdd-bg-image-gate --since 15m | grep verdict
aws logs tail /aws/lambda/ecsdd-bg-smoke-test --since 15m | grep result
```

### 3.2 불량 릴리스: 운영 전환 전에 막힘
요청의 30% 를 실패시키는 릴리스를 배포합니다.
```bash
labs/07-deployments/deploy.sh bad v1 blue 0.3
```
- 스모크 테스트가 테스트 리스너에서 오류를 발견하고 `FAILED` 를 돌려줍니다.
- 배포 상태가 `ROLLBACK_IN_PROGRESS → ROLLBACK_SUCCESSFUL` 이 됩니다. **운영 리스너 가중치는 한 번도 바뀌지 않습니다.**
- 대시보드의 오류 수가 늘지 않는 것을 확인하세요.

### 3.3 Canary 와 알람 롤백
스모크 테스트는 통과하지만 운영에서만 드러나는 문제를 흉내 내려면, 오류율을 낮게 잡아 스모크 테스트(30회)를 통과할 가능성을 만든 뒤 Canary 로 배포합니다.
```bash
STRATEGY=CANARY labs/07-deployments/deploy.sh bad v2 green 0.08
# 부하가 있어야 알람이 평가됩니다
k6 run -e BASE_URL=$ALB_URL -e PEAK_RPS=50 labs/06-large-scale-traffic/k6/spike.js
```
- 운영 트래픽의 10% 가 green 으로 갑니다. 대시보드 분포 바가 약 90:10 으로 바뀝니다.
- 5xx 비율 알람이 울리면 bake 도중 자동으로 롤백됩니다.

> 스모크 테스트가 30번 모두 성공할 확률은 0.92^30 ≈ 8% 입니다. 대부분은 3.2 처럼 스모크 테스트에서 막힙니다. 이것도 의미 있는 관찰입니다. 통과하는 경우가 나올 때까지 몇 번 반복해 보세요.

### 3.4 Linear
```bash
STRATEGY=LINEAR labs/07-deployments/deploy.sh good v1 blue
```
대시보드 분포가 25% → 50% → 75% → 100% 로 2분마다 바뀌는 것을 확인합니다.

## 4. 운영 설계 포인트
| 주제 | 권장 |
|---|---|
| 전략 선택 | 상태 없는 API: Canary 또는 Linear. DB 스키마 변경이 함께 가는 배포: 확장-축소(expand/contract) 마이그레이션 + Blue/Green |
| 비용 | 배포 중에는 태스크가 두 배가 됩니다. Fargate vCPU 할당량과 서브넷 IP 를 이 기준으로 잡으세요 |
| 오토스케일링과의 관계 | 배포 중에 스케일링이 일어나면 green 쪽 desired 가 따라갑니다. 요청 수 정책은 ALB 전체 지표를 써야 합니다(Lab 06) |
| 테스트 리스너 보호 | `-c testListenerCidr=<사내 대역>` 으로 외부 접근을 막으세요 |
| 증적 | `list-service-deployments`, 훅 Lambda 로그(판정 결과), 알람 이력 → 변경관리(2.9.1) 증적 |

## 5. 토론 질문
1. 훅이 Lambda 를 호출하지 못하면(권한 오류, 타임아웃) 어떻게 되나요? → 배포가 실패하고 롤백됩니다. 게이트는 fail closed 가 원칙입니다.
2. 큐 컨슈머(SQS 워커)처럼 로드밸런서가 없는 서비스는 어떻게 점진 배포하나요? → 로드밸런서가 없으면 트래픽 전환이 없으므로 Rolling + 훅(`POST_SCALE_UP` 에서 지표 확인)이나 서비스 분리(카나리용 소규모 서비스)를 씁니다. Perry Street 사례가 그 패턴입니다.

> **현장 사례**: TVING(K3)은 블루/그린 전환으로 롤백을 1시간에서 1~2분으로 줄였습니다. Perry Street(G6)는 네이티브 카나리가 없던 시절 "용량 1짜리 카나리 서비스"로 우회했는데, 지금은 `CANARY` 전략과 훅으로 대체할 수 있습니다. GOV.UK Notify(G2)는 0.1% 부터 전환했습니다. [docs/case-studies.md](../../docs/case-studies.md)
