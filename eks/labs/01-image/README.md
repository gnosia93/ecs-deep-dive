# Lab 01 — 컨테이너 이미지: ECS 와 같은 것, EKS 에서 달라지는 것

> ECS 판(본문): [ecs/labs/01-image-architecture](../../../ecs/labs/01-image-architecture/README.md) — 멀티 스테이지, 멀티 아키, distroless, SBOM·provenance, zstd/SOCI, 다이제스트 고정, 서명

이미지 자체는 **오케스트레이터와 상관없이 똑같습니다.** 같은 `app/Dockerfile`, 같은 `build-push.sh` 를 씁니다.

```bash
PREFIX=eksdd ../ecs/labs/01-image-architecture/build-push.sh v1
```

## EKS 에서 달라지는 점

| 주제 | ECS | EKS |
|---|---|---|
| 다이제스트 고정 | 태스크 정의 + 서비스의 `versionConsistency` 가 태그를 다이제스트로 자동 고정 | 자동 고정 없음. **매니페스트에 `@sha256:` 를 직접** 쓰고(render.sh), 승인 정책 `eksdd-image-provenance` 가 태그를 거부 |
| 멀티 아키 | Fargate 의 `runtimePlatform` 으로 하나 고름 | NodePool 이 arm64·amd64 를 섞어 띄우고, 같은 index 다이제스트로 노드마다 맞는 플랫폼을 받음 |
| 셸 없는 이미지 | 셸이 없으면 ECS Exec 가 무의미 | 셸이 없어도 `kubectl debug` 로 **도구가 든 임시 컨테이너를 옆에 붙일 수 있다** → Lab 03 에서 막는다 |
| preStop | 앱이 SIGTERM 을 받고 대기 | 쿠버네티스 내장 `preStop.sleep` (셸 없이 동작) 으로 엔드포인트 해제 시간을 번다 |
| 파드 정보 | ECS 메타데이터 엔드포인트 v4 | Downward API 환경 변수(POD_NAME 등) — `app/main.go` 의 `loadTaskMeta` 가 둘 다 지원 |

## 실습

```bash
# index 다이제스트 하나로 두 플랫폼이 묶여 있는지
docker buildx imagetools inspect $APP_REPO:v1 | head -20
# 실제 노드에서 어떤 다이제스트로 돌고 있나 (containerd 가 기록한 값)
kubectl -n shop get pods -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.nodeName}{"\t"}{.status.containerStatuses[0].imageID}{"\n"}{end}'
kubectl get nodes -L kubernetes.io/arch
```

질문: 노드 아키텍처가 다른데 `imageID` 가 같은 이유는? → `imageID` 는 **index** 다이제스트입니다. 취약점 스캔 결과는 플랫폼별 manifest 에 붙어 있으므로, 증적을 낼 때는 index 를 플랫폼별로 풀어야 합니다(`labs/11-isms-p/running-image-findings.py`, ECS Lab 07 함정 4와 같은 이야기).
