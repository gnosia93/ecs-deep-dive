# Lab 07 — 무중단 배포: ECS 네이티브 블루/그린이 없는 곳에서

> ECS 판: [ecs/labs/07-deployments](../../../ecs/labs/07-deployments/README.md) — 네이티브 Blue/Green·Canary·Linear + 라이프사이클 훅 + 알람 롤백(실측: 불량 릴리스 자동 롤백, 운영 트래픽 0 노출)

## 1. 기능 비교: EKS 에 없는 것과 우회 방법

| ECS 기능 | EKS 기본 | 우회 방법 |
|---|---|---|
| 롤링 + 배포 서킷 브레이커 | 롤링 업데이트(`maxUnavailable: 0`) + `progressDeadlineSeconds` | 자동 롤백은 없다 → 파이프라인에서 `kubectl rollout status` 실패 시 `rollout undo` |
| 네이티브 Blue/Green (테스트 리스너) | 없음 | **Argo Rollouts** `blueGreen` (preview 서비스 = 테스트 리스너) |
| Canary / Linear | 없음 | Argo Rollouts `canary` + ALB 가중치 라우팅(`trafficRouting.alb`) |
| 라이프사이클 훅(PRE_SCALE_UP 이미지 게이트, POST_TEST_TRAFFIC_SHIFT 스모크 테스트) | 없음 | Argo Rollouts `prePromotionAnalysis` / `AnalysisTemplate`(Job 으로 스모크 테스트) |
| CloudWatch 알람 롤백 | 없음 | AnalysisTemplate 의 `cloudWatch` 지표 공급자(5xx 비율이 기준 넘으면 중단·롤백) |
| `versionConsistency`(다이제스트 고정) | 없음 | 매니페스트에 다이제스트 + 승인 정책(Lab 01, 02) |

**정리**: ECS 는 "배포 안전장치"를 플랫폼이 줍니다. EKS 는 같은 것을 **Argo Rollouts 같은 도구로 조립**합니다. 대신 분석 단계를 원하는 만큼 자유롭게 만들 수 있습니다.

## 2. 기본 롤링 배포 + 실패 감지

```bash
# 불량 릴리스(요청의 30% 를 500 으로) — ECS Lab 07 과 같은 앱 옵션
kubectl -n shop set env deploy/api FAIL_RATE=0.3
kubectl -n shop rollout status deploy/api --timeout=120s   # 준비 상태만 보므로 "성공"한다!
curl -s -o /dev/null -w '%{http_code}\n' $(ingress_url)/api/info   # 섞여서 500 이 나온다
kubectl -n shop rollout undo deploy/api
```

실측(2026-12-12): `rollout status` 가 **10초 만에 성공**, 이후 요청 200개 중 **60개(30%) 오류**. `rollout undo` 직후에도 9개 오류 — 종료 중인 불량 파드가 preStop 15초 동안 계속 응답하기 때문입니다. 같은 시각 5xx 지표 필터가 73건을 세어 `eksdd-shop-5xx` 경보가 울렸습니다(감지는 되지만 되돌리지는 않음).

쿠버네티스 롤링 배포는 **readiness 만** 봅니다. 앱이 살아 있으면서 오류를 내는 불량 릴리스는 그대로 100% 나갑니다. ECS 에서는 POST_TEST_TRAFFIC_SHIFT 훅이 테스트 리스너로 스모크 테스트를 해서 운영 트래픽에 닿기 전에 막았습니다. 이 차이가 이 Lab 의 핵심입니다.

## 3. 우회: Argo Rollouts (예시, 미검증)

`k8s/examples/argo-rollout-canary.yaml` — Deployment 대신 Rollout 을 쓰고, 10% → 분석 → 50% → 분석 → 100%.

```yaml
strategy:
  canary:
    canaryService: api-canary
    stableService: api
    trafficRouting:
      alb: { ingress: api, servicePort: 8080 }
    steps:
      - setWeight: 10
      - analysis: { templates: [ { templateName: smoke-and-5xx } ] }
      - setWeight: 50
      - pause: { duration: 3m }
```

ISMS-P 2.8.x 관점: 분석 결과(성공/실패, 지표 값)가 `AnalysisRun` 오브젝트로 남으므로 **배포 승인·검증 증적**으로 쓸 수 있습니다. ECS 의 "서비스 배포 이력 + 훅 Lambda 로그"에 해당합니다.

> Argo Rollouts 의 ALB 가중치 라우팅은 AWS Load Balancer Controller 의 주석 기반 액션을 씁니다. EKS Auto Mode 내장 ALB 컨트롤러가 그 주석을 모두 지원하는지는 배포 전에 확인하세요. 지원하지 않으면 Auto Mode 의 로드밸런싱을 끄고 AWS Load Balancer Controller 를 직접 설치하거나, `blueGreen` 전략(서비스 셀렉터만 바꿈)을 쓰세요.

## 화면 (2026-12-12 재배포)

읽는 법은 [docs/images/README.md](../../docs/images/README.md) 에 있습니다.

![terminal-bad-release-rolling](../../docs/images/terminal-bad-release-rolling.png)
