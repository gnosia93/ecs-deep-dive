# Lab 04 — 망분리형 이미지 반입 (EKS)

> ECS 판(본문): [ecs/labs/04-airgapped-supply-chain](../../../ecs/labs/04-airgapped-supply-chain/README.md) — pull through cache → 스캔 → 승인(`approved/`) 승격 파이프라인

## ECS 와 같은 것

반입 경로는 **레지스트리(ECR) 쪽 설정**이라 오케스트레이터와 무관합니다. ECS 워크샵의 `EcsDd-SupplyChain` 스택(pull through cache, 리포지토리 생성 템플릿, CodeBuild 승격기, 승인 기록 버킷)을 그대로 씁니다.

## EKS 에서 달라지는 것: "실행 시점" 통제가 쿠버네티스 안으로 들어온다

| 통제 | ECS | EKS |
|---|---|---|
| 승인된 레지스트리만 | 실행 역할의 `ecr:BatchGetImage` 리소스 범위 + 이미지 게이트 Lambda | **노드 역할**이 pull 한다(`AmazonEC2ContainerRegistryPullOnly` = 계정 전체 ECR). 그래서 범위 제한은 **승인 정책**으로 |
| 태그 금지 | 이미지 게이트 | VAP `eksdd-image-provenance` 의 `@sha256:` 검사 |
| 취약점 차단 | 블루/그린 PRE_SCALE_UP 훅에서 스캔 결과 확인 | 쿠버네티스에는 배포 훅이 없다 → **승격 단계(approved/ 로 옮길 때)** 에서 막는 것이 기본. 실행 시점 확인이 꼭 필요하면 Kyverno 의 이미지 검증이나 Argo Rollouts 의 분석 단계(Lab 07) |
| 서명 검증 | ECR managed signing + 게이트에서 확인 | VAP 는 외부 호출을 못 한다 → **Kyverno `verifyImages`** 또는 **Ratify + Gatekeeper** 로 Notation 서명(AWS Signer) 검증 |

### 승인 영역만 허용하도록 좁히기

`kube-system/eksdd-image-policy` 의 `registry` 값을 `…amazonaws.com/approved` 로 바꾸면 `approved/*` 리포지토리 이미지만 실행됩니다(정책은 `registry + '/'` 로 시작하는지 본다).

```bash
kubectl -n kube-system patch cm eksdd-image-policy --type merge -p "{\"data\":{\"registry\":\"$REGISTRY/approved\"}}"
kubectl -n shop rollout restart deploy/api       # eksdd/app 이미지라서 새 파드가 거부된다 → 반입 절차를 거쳐야 함
kubectl -n shop get events --field-selector reason=FailedCreate | tail -2
```

### 노드 역할이 pull 한다는 것의 의미

ECS 는 서비스마다 실행 역할이 달라서 "이 서비스는 이 리포지토리만" 을 IAM 으로 강제할 수 있었습니다. EKS 노드는 여러 서비스의 파드를 함께 돌리므로 노드 역할 하나가 모든 이미지를 받습니다. 그래서

1. 레지스트리 정책(리포지토리 정책)으로 **노드 역할이 받을 수 있는 리포지토리를 제한**하거나,
2. 승인 정책으로 **파드가 요청할 수 있는 이미지**를 제한합니다(이 워크샵).

둘 다 하면 가장 좋습니다. 2번은 감사 로그에 거부 이력이 남는 장점이 있습니다.

### 서명 검증 예시 (Kyverno, 미검증 예시)

```yaml
apiVersion: kyverno.io/v1
kind: ClusterPolicy
metadata: { name: verify-signed-images }
spec:
  validationFailureAction: Enforce
  webhookTimeoutSeconds: 15
  rules:
    - name: notation-aws-signer
      match: { any: [ { resources: { kinds: [Pod], namespaceSelector: { matchLabels: { eksdd.io/guarded: "true" } } } } ] }
      verifyImages:
        - type: Notary
          imageReferences: ["*.dkr.ecr.*.amazonaws.com/approved/*"]
          attestors:
            - entries:
                - certificates:
                    cert: |-
                      # AWS Signer 서명 프로필의 루트 인증서
```

Kyverno 는 웹훅 서버라서 장애 시 영향(`failurePolicy`), 웹훅 자체의 권한, 노드 그룹 분리까지 설계해야 합니다. 서명 검증이 ISMS-P 상 필수는 아니므로 "승격 단계 서명 + 실행 시점 다이제스트 고정"으로 대체하는 것도 합리적인 선택입니다.
