# syntax=docker/dockerfile:1.10
# =============================================================================
# 운영용 이미지 — "최신 컨테이너 이미지 아키텍처" (Lab 01)
#
#  1. 멀티 스테이지: 빌드 도구(Go SDK ~800MB)는 최종 이미지에 들어가지 않음
#  2. 크로스 컴파일: --platform=$BUILDPLATFORM 으로 빌더는 "내 머신 아키텍처"에서 돌고
#     GOARCH=$TARGETARCH 로 amd64/arm64 바이너리를 만든다 → QEMU 에뮬레이션 없이 빠른 멀티아키 빌드
#  3. BuildKit 캐시 마운트: 모듈/빌드 캐시를 레이어에 남기지 않고 재사용
#  4. distroless/static:nonroot — 셸, 패키지 매니저, libc 없음. UID 65532
#     → "컨테이너에 로그인"해도 실행할 셸이 없음 (Lab 03)
#  5. 베이스 이미지는 ARG 로 주입: 망분리 환경에서는 사내 ECR approved/ 경로로 교체 (Lab 04)
#     운영에서는 태그 대신 @sha256 다이제스트로 고정할 것
# =============================================================================
ARG GO_IMAGE=public.ecr.aws/docker/library/golang:1.25-bookworm
ARG RUNTIME_IMAGE=gcr.io/distroless/static-debian12:nonroot

FROM --platform=$BUILDPLATFORM ${GO_IMAGE} AS build
ARG TARGETOS
ARG TARGETARCH
ARG VERSION=dev
WORKDIR /src
COPY go.mod ./
RUN --mount=type=cache,target=/go/pkg/mod go mod download
COPY *.go ./
RUN --mount=type=cache,target=/go/pkg/mod \
    --mount=type=cache,target=/root/.cache/go-build \
    CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH \
    go build -trimpath -buildvcs=false -ldflags="-s -w -X main.version=${VERSION}" -o /out/app .

FROM ${RUNTIME_IMAGE}
COPY --from=build --chown=65532:65532 /out/app /app
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/app"]
