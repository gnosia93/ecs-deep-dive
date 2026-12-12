# Lab 02 — 하드닝된 파드 스펙과 "세 겹의 검사"

> ECS 판: [ecs/labs/02-hardened-taskdef](../../../ecs/labs/02-hardened-taskdef/README.md) (CDK Aspect · cdk-nag · 태스크 정의 린터 · Config)

## 배울 것

- 태스크 정의 필드 ↔ 파드 스펙 필드 대응표
- **Pod Security Admission(PSA)** 이 막는 것과 못 막는 것
- 못 막는 부분을 **ValidatingAdmissionPolicy(VAP, CEL 식)** 로 채우는 방법 — 웹훅 서버 없이
- 같은 규칙을 CI(린터), 클러스터 입구(승인 정책), 상시 점검(증적 수집)에서 세 번 검사하는 구조

## 1. 필드 대응표

| 위협 | ECS 태스크 정의 | 쿠버네티스 파드 스펙 | 누가 강제하나 |
|---|---|---|---|
| root 실행 | `user: "65532"` | `runAsNonRoot: true`, `runAsUser: 65532` | PSA restricted |
| 권한 상승 | (Fargate 는 기본 차단) | `allowPrivilegeEscalation: false` | PSA restricted |
| 커널 기능 | `linuxParameters.capabilities.drop` | `capabilities.drop: [ALL]` | PSA restricted |
| 시스템 콜 | (Fargate 기본 seccomp) | `seccompProfile: RuntimeDefault` | PSA restricted |
| 호스트 접근 | Fargate 는 불가 | `hostNetwork/hostPID/hostIPC`, `hostPath` | PSA restricted |
| 쓰기 가능한 루트 | `readonlyRootFilesystem: true` | `readOnlyRootFilesystem: true` | **VAP** (PSA 는 검사 안 함) |
| 클러스터 토큰 | (해당 없음) | `automountServiceAccountToken: false` | **VAP** |
| 자원 한도 | 태스크 CPU/메모리 필수 | `resources.requests/limits` | **VAP** |
| 이미지 출처 | 이미지 게이트 Lambda | `image: <ECR>@sha256:...` | **VAP** `eksdd-image-provenance` |
| AWS 권한 | 태스크 역할 | Pod Identity (서비스 계정별 역할) | ClusterStack |

`k8s/base/api-deployment.yaml` 의 주석 `[PSA]`, `[VAP]` 가 각 필드를 누가 강제하는지 표시합니다.

## 2. 로컬에서 먼저 시험 (AWS 비용 0)

승인 정책도 코드이므로 **올리기 전에 시험**합니다. kind(도커 안의 쿠버네티스)로 실제 API 서버에 넣어 봅니다.

```bash
brew install kind     # 한 번만
eks/tools/local-policy-test/run.sh
```

이 저장소에서 실제로 돌린 결과(쿠버네티스 1.37, 2026-12-12):

```
결과 | 시험                             | 기대  | 실제  | 근거
PASS | 하드닝된 Deployment 의 파드 생성 | ALLOW | ALLOW |
PASS | 태그 이미지(:v1)                 | DENY  | DENY  | ValidatingAdmissionPolicy 'eksdd-image-provenance'
PASS | 다른 레지스트리 이미지           | DENY  | DENY  | ValidatingAdmissionPolicy 'eksdd-image-provenance'
PASS | 쓰기 가능한 루트 파일시스템      | DENY  | DENY  | eksdd-workload-hardening
PASS | 서비스 계정 토큰 자동 마운트     | DENY  | DENY  | eksdd-workload-hardening
PASS | 메모리 한도 없음                 | DENY  | DENY  | eksdd-workload-hardening
PASS | FIS 전용 서비스 계정 도용        | DENY  | DENY  | ValidatingAdmissionPolicy 'eksdd-image-provenance'
PASS | root 로 실행 (PSA)               | DENY  | DENY  | violates PodSecurity
PASS | hostPath 마운트 (PSA)            | DENY  | DENY  | violates PodSecurity
PASS | hostNetwork (PSA)                | DENY  | DENY  | violates PodSecurity
PASS | capability 추가 (PSA)            | DENY  | DENY  | violates PodSecurity
... (Lab 03 항목 11개)
PASS=22 FAIL=0
```

## 3. 함정: PSA 는 Deployment 를 "경고만" 하고 통과시킨다

```bash
kubectl -n shop patch deploy api --type json -p '[{"op":"replace","path":"/spec/template/spec/securityContext/runAsUser","value":0}]'
# Warning: would violate PodSecurity "restricted:latest": runAsUser=0 ...
# deployment.apps/api patched          ← 성공!
kubectl -n shop get events --field-selector reason=FailedCreate
# Error creating: pods "api-..." is forbidden: violates PodSecurity "restricted:latest": runAsUser=0
```

PSA 는 **파드를 만들 때** 거부합니다. Deployment 는 받아들여지고, ReplicaSet 이 파드를 못 만드는 상태로 조용히 멈춥니다. `maxUnavailable: 0` 이라 기존 파드는 살아 있어서 장애로 이어지지는 않지만, 배포 파이프라인은 "성공"으로 보고합니다.

- 그래서 VAP(`workload-hardening`, `image-provenance`)는 **Deployment 단계에서도** 검사하도록 만들었습니다(`object.kind == 'Pod' ? object.spec : object.spec.template.spec`).
- 배포 후 `kubectl rollout status --timeout` 으로 "실제로 새 파드가 떴는지"를 확인하는 단계를 파이프라인에 넣으세요.

되돌리기: `kubectl -n shop rollout undo deploy/api`

## 4. CI 단계 린터

```bash
kubectl kustomize k8s/overlays/workshop | kubectl create --dry-run=client -o json -f - | eks/tools/podspec-lint.py -
# 검사 19개, ERROR 0건
```

ECS 의 `taskdef-lint.py` 와 같은 규칙에 쿠버네티스 전용 규칙(호스트 네임스페이스, hostPath, 토큰 마운트, default 서비스 계정)을 더했습니다. 각 위반에 ISMS-P 항목 번호가 붙어 있어서 그대로 증적(2.10.1)이 됩니다.

## 5. 왜 Kyverno/OPA 가 아니라 VAP 인가

| | VAP (내장) | Kyverno / OPA Gatekeeper |
|---|---|---|
| 설치 | 없음(API 서버 내장, 1.30 GA) | 웹훅 서버를 클러스터에 운영 |
| 장애 영향 | API 서버와 같이 산다 | 웹훅이 죽으면 `failurePolicy` 에 따라 배포 전체가 멈추거나 검사가 빠진다 |
| 할 수 있는 일 | 요청 내용 검사(CEL) | 검사 + 변형(mutate) + **이미지 서명 검증(외부 호출)** + 리소스 생성 |

검사만 필요하면 VAP 로 충분합니다. 이미지 **서명 검증**은 외부 호출이 필요하므로 Kyverno/Ratify 를 씁니다(Lab 04).

## 화면 (2026-12-12 재배포)

읽는 법은 [docs/images/README.md](../../docs/images/README.md) 에 있습니다.

![terminal-local-policy-test](../../docs/images/terminal-local-policy-test.png)
