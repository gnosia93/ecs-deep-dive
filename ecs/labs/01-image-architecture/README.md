# Lab 01 — 컨테이너 이미지 최신 아키텍처

**목표**
- 같은 앱을 *나쁜 이미지*와 *좋은 이미지*로 만들어 크기, 공격 표면, pull 시간을 숫자로 비교합니다.
- 태그 하나가 실제로는 **OCI image index**(여러 아키텍처 + SBOM + provenance)라는 것을 ECR 에서 직접 확인합니다.
- 압축 방식(gzip/zstd), SOCI lazy loading, 태그를 다이제스트로 고정하는 동작의 트레이드오프를 설명할 수 있게 됩니다.

**소요**: 45분 · **파일**: `app/Dockerfile`, `app/Dockerfile.bad`, `build-push.sh`, `inspect-image.sh`

---

## 1. 두 이미지 비교

| | `Dockerfile.bad` | `Dockerfile` |
|---|---|---|
| 베이스 | `golang:1.25-bookworm` (SDK 포함) | 빌드: golang / 런타임: `distroless/static-debian12:nonroot` |
| 크기 (압축, arm64) | 약 **300MB 이상** | 약 **5–8MB** |
| 셸 / 패키지 매니저 | `/bin/sh`, `apt`, `curl` 있음 | **없음** |
| 실행 사용자 | root (UID 0) | 65532 |
| 소스 코드 포함 | 예 | 아니오 |
| 아키텍처 | arm64 하나 | **arm64 + amd64** (하나의 태그) |
| 증명(attestation) | 없음 | SBOM(SPDX) + SLSA provenance |

실습에서 측정한 값은 [아래 4절](#4-실측-결과-예시)을 보세요.

## 2. `Dockerfile` 한 줄씩 읽기

```dockerfile
FROM --platform=$BUILDPLATFORM ${GO_IMAGE} AS build      # (1)
ARG TARGETOS
ARG TARGETARCH
RUN --mount=type=cache,target=/go/pkg/mod go mod download # (2)
RUN ... CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH \
    go build -trimpath -ldflags="-s -w -X main.version=${VERSION}" -o /out/app .   # (3)
FROM ${RUNTIME_IMAGE}                                     # (4)
COPY --from=build --chown=65532:65532 /out/app /app
USER 65532:65532                                          # (5)
ENTRYPOINT ["/app"]                                       # (6)
```

1. **`--platform=$BUILDPLATFORM`**: 빌더 스테이지는 *내 머신의 아키텍처*로 실행합니다. Apple Silicon 에서 amd64 이미지를 만들 때 QEMU 에뮬레이션을 쓰지 않고 Go 크로스 컴파일을 하므로 몇 배 빠릅니다. 에뮬레이션 빌드는 느릴 뿐 아니라 가끔 미묘하게 다른 바이너리를 만듭니다.
2. **캐시 마운트**: 모듈 캐시는 이미지 레이어에 남지 않고 BuildKit 캐시에만 남습니다. CI 에서는 `--cache-to type=registry` 로 ECR 에 캐시를 저장할 수 있습니다.
3. **`CGO_ENABLED=0` + `-trimpath -s -w`**: libc 에 의존하지 않는 정적 바이너리를 만듭니다. `-trimpath` 는 빌드 머신 경로를 바이너리에서 지워 재현 가능한 빌드에 가깝게 합니다.
4. **distroless static**: CA 인증서, tzdata, `/etc/passwd` 의 nonroot 항목만 들어 있습니다. 셸이 없으니 RCE 를 당해도 `sh -c` 로 시작하는 대부분의 공격 페이로드가 실패합니다. ECS Exec 로 들어와도 실행할 프로그램이 없습니다(Lab 03).
5. **`USER 65532`**: 이미지에도 넣고 태스크 정의(`user`)에도 넣습니다. 이중으로 지정하는 이유는 이미지 쪽은 다른 오케스트레이터에서 실행될 때를 위한 기본값이고, 태스크 정의 쪽은 *플랫폼이 강제하는* 값이기 때문입니다.
6. **exec 형식 ENTRYPOINT**: 셸을 거치지 않으므로 앱이 PID 1 로 SIGTERM 을 직접 받습니다. 태스크 정의의 `initProcessEnabled` 를 켜면 tini 같은 init 이 PID 1 이 되어 시그널을 전달하고 좀비 프로세스를 회수합니다.

> **Chainguard / Wolfi, Amazon Linux 2023 minimal, scratch 는?** 모두 같은 원칙의 선택지입니다. 기준은 셸·패키지 매니저 유무, CVE 패치 주기, 서명/SBOM 제공 여부, 사내 반입 경로(Lab 04)로 가져올 수 있는지입니다. JVM, Python 처럼 런타임이 필요한 언어는 `distroless/java21`, `distroless/python3` 또는 AL2023 minimal 에 런타임만 얹는 방식이 현실적입니다.

## 3. 실습

### 3.1 두 이미지를 빌드하고 푸시
```bash
source scripts/env.sh
labs/01-image-architecture/build-push.sh v1                       # 좋은 이미지 (arm64 + amd64)
labs/01-image-architecture/build-push.sh insecure Dockerfile.bad  # 나쁜 이미지 (Lab 03 에서 사용)
```

`build-push.sh` 의 핵심 옵션:

| 옵션 | 의미 |
|---|---|
| `--platform linux/arm64,linux/amd64` | 하나의 태그 아래 두 아키텍처. 태스크 정의의 `runtimePlatform.cpuArchitecture` 에 맞는 manifest 를 Fargate 가 고릅니다 |
| `--provenance=mode=max` | 빌드 입력(베이스 이미지 다이제스트, 빌드 인자, Git 커밋)을 SLSA provenance 로 첨부합니다 |
| `--sbom=true` | 이미지 안 패키지 목록(SPDX)을 첨부합니다. 취약점이 새로 공개됐을 때 "어느 이미지가 영향을 받는가"를 바로 찾는 데 씁니다 |
| `oci-mediatypes=true` | Docker v2 대신 OCI 미디어 타입을 씁니다. ECR 은 OCI image index 와 referrers API 를 지원합니다 |
| `compression=zstd` (선택) | 아래 3.4 참고 |

### 3.2 ECR 에서 해부
```bash
labs/01-image-architecture/inspect-image.sh v1
```
첫 번째 출력은 **image index** 입니다. `manifests[]` 에 `linux/arm64`, `linux/amd64` 그리고 `vnd.docker.reference.type: attestation-manifest` 항목이 보여야 합니다.

```jsonc
{
  "mediaType": "application/vnd.oci.image.index.v1+json",
  "manifests": [
    { "digest": "sha256:aaa…", "platform": { "architecture": "arm64", "os": "linux" } },
    { "digest": "sha256:bbb…", "platform": { "architecture": "amd64", "os": "linux" } },
    { "digest": "sha256:ccc…", "platform": { "architecture": "unknown", "os": "unknown" },
      "annotations": { "vnd.docker.reference.type": "attestation-manifest", "vnd.docker.reference.digest": "sha256:aaa…" } }
  ]
}
```

![ecr images](../../docs/images/console-ecr-images.png)

### 3.3 태그 → 다이제스트 고정 (Software version consistency)
ECS 는 **배포를 시작할 때 컨테이너 이미지 태그를 다이제스트로 바꿔 고정합니다.** 같은 배포에 속한 태스크는 스케일아웃 중에 새로 뜬 것까지 모두 같은 바이트로 실행됩니다.

```bash
aws ecs describe-tasks --cluster $CLUSTER \
  --tasks $(aws ecs list-tasks --cluster $CLUSTER --service-name $API_SERVICE --query 'taskArns[0]' --output text) \
  --query 'tasks[0].containers[?name==`app`].{image:image,digest:imageDigest}'
```

- 이 동작은 컨테이너 정의의 `versionConsistency: enabled`(기본값) 입니다. CDK Construct 에서 명시적으로 켜 두었습니다.
- MUTABLE 태그를 쓰는 조직에서 "배포 도중 누가 `latest` 를 덮어써서 태스크마다 버전이 달라지는" 사고를 막아 줍니다.
- 그래도 **IMMUTABLE 태그가 정답**입니다. version consistency 는 *한 배포 안*의 일관성만 보장합니다. 다음 배포 때 같은 태그가 다른 바이트를 가리키는 것은 막지 못합니다.

### 3.4 (심화) 압축 방식과 SOCI — 기동 시간 최적화의 두 갈래

스케일아웃 지연에서 이미지 pull 이 차지하는 비중은 큽니다(Lab 06 `measure-startup.sh` 로 측정합니다). 줄이는 방법은 두 가지이고 **동시에 쓸 수 없습니다.**

| | zstd 압축 | SOCI (Seekable OCI) |
|---|---|---|
| 원리 | 압축 해제가 gzip 보다 수 배 빠름 → 레이어 풀기 시간 감소 | 레이어 안 파일 위치 목차(zTOC)를 별도 아티팩트로 두고, **필요한 파일만 먼저 받아** 컨테이너를 시작(lazy loading) |
| 효과가 큰 경우 | 레이어 수가 많고 크기가 중간 이상인 이미지 | **큰 이미지**(수백 MB~GB: ML, JVM, 데이터 도구)인데 시작 시 일부 파일만 읽는 경우 |
| 이미지 변경 | 다시 빌드(`compression=zstd,force-compression=true`) | 이미지는 그대로, index 만 추가 (v2: 새 태그로 묶음) |
| Fargate 지원 | 지원 | 지원 (플랫폼 1.4.0, SOCI index v2 권장) |
| 제약 | 오래된 런타임/도구 호환성 | **gzip 레이어만** 지원, 작은 레이어(기본 10MB 미만)는 인덱싱하지 않음 |

```bash
labs/01-image-architecture/build-push.sh v1-zstd Dockerfile --zstd
# SOCI 는 Linux + containerd 환경에서:
labs/01-image-architecture/soci-index.sh insecure
```

> **판단 기준**: 먼저 이미지를 작게 만드는 것(distroless, 멀티 스테이지)이 압도적으로 효과가 큽니다. 그래도 남는 큰 이미지에 SOCI 를 검토하고, SOCI 를 쓰지 않는 중간 크기 이미지에는 zstd 를 검토하세요.

### 3.5 (선택) 서명 — ECR managed signing
`-c enableManagedSigning=true` 로 `EcsDd-SupplyChain` 을 배포하면 ECR 이 push 시점에 AWS Signer(Notation) 로 이미지를 **자동 서명**합니다. 서명은 OCI referrer 로 이미지 옆에 저장됩니다.

```bash
labs/01-image-architecture/sign-verify.sh v1
```

**중요한 사실**: ECS 는 태스크를 시작할 때 서명을 검증하지 않습니다. 검증은 다음 중 한 곳에 직접 넣어야 합니다.
- CI 파이프라인의 배포 직전 단계 (`notation verify`)
- ECS 네이티브 배포의 **`PRE_SCALE_UP` 라이프사이클 훅** — 이 워크샵의 `image_gate.py` 가 스캔 결과를 확인하는 위치이며, 서명 검증도 같은 자리에 추가할 수 있습니다(Lab 07)

## 4. 실측 결과 예시

워크샵 계정(ap-northeast-2)에서 측정한 값입니다. 환경에 따라 다를 수 있습니다.

| 이미지 | 압축 크기(arm64) | 레이어 수 | 태스크 pull 시간 | 셸 |
|---|---|---|---|---|
| `insecure` (Dockerfile.bad) | (측정값은 docs/measurements.md) | | | 있음 |
| `v1` (Dockerfile) | | | | 없음 |

## 5. 토론 질문
1. 멀티 아키 이미지를 만들면 x86 태스크와 Graviton 태스크를 한 서비스에 섞을 수 있나요? → 한 태스크 정의에는 `runtimePlatform` 이 하나뿐이므로 서비스 하나는 아키텍처 하나입니다. 대신 *같은 태그*로 서비스마다 다른 아키텍처를 고를 수 있어 점진적 전환이 쉬워집니다.
2. 베이스 이미지를 다이제스트로 고정하면 보안 패치는 어떻게 받나요? → Renovate/Dependabot 이 다이제스트 갱신 PR 을 만들고, PR 머지 → 재빌드 → 재배포가 곧 "패치 적용"이 됩니다(ISMS-P 2.10.8 의 대체 통제).
3. SBOM 을 만들어 두면 Log4Shell 같은 사건 때 무엇이 달라지나요? → 실행 중인 다이제스트 목록(Lab 11 `collect-evidence.sh`)과 SBOM 을 조인하면 영향받는 서비스 목록이 몇 분 안에 나옵니다.

## 운영 체크리스트
- [ ] 런타임 이미지에 셸/패키지 매니저가 없다 (또는 없앨 수 없는 사유가 문서화돼 있다)
- [ ] 이미지 USER 가 non-root 다
- [ ] 멀티 아키(arm64 포함)로 빌드한다 → Graviton 전환 비용이 0 에 가까워진다
- [ ] SBOM 과 provenance 를 첨부한다
- [ ] 베이스 이미지는 다이제스트로 고정하고 자동 갱신 PR 을 쓴다
- [ ] ECR 태그는 IMMUTABLE 이다
