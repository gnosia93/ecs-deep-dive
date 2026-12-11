#!/usr/bin/env bash
# Lab 01 - 멀티 아키텍처 이미지 빌드 + SBOM/Provenance 증명 + ECR push
#
# 사용법: labs/01-image-architecture/build-push.sh <tag> [Dockerfile] [--zstd]
#   예)  build-push.sh v1
#        build-push.sh insecure Dockerfile.bad
#        build-push.sh v1-zstd Dockerfile --zstd
#
# 결과물 (ECR 의 하나의 태그 아래):
#   OCI image index
#    ├─ linux/arm64 manifest  (Graviton)
#    ├─ linux/amd64 manifest  (x86)
#    └─ attestation manifests (SBOM: SPDX, Provenance: SLSA)  ← buildx 가 자동 첨부
source "$(dirname "$0")/../../scripts/env.sh"
TAG="${1:?tag required}"
DOCKERFILE="${2:-Dockerfile}"
COMPRESSION="gzip"
[[ "${3:-}" == "--zstd" ]] && COMPRESSION="zstd"
cd "$(dirname "$0")/../../app"

aws ecr get-login-password | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

# docker-container 드라이버: 멀티 플랫폼 + 증명(attestation) + 압축 옵션 지원
docker buildx inspect ecsdd-builder >/dev/null 2>&1 || docker buildx create --name ecsdd-builder --driver docker-container >/dev/null
PLATFORMS="linux/arm64,linux/amd64"
[[ "$DOCKERFILE" == "Dockerfile.bad" ]] && PLATFORMS="linux/arm64"   # 나쁜 예는 한 아키텍처만

time docker buildx build \
  --builder ecsdd-builder \
  --platform "$PLATFORMS" \
  --file "$DOCKERFILE" \
  --build-arg VERSION="$TAG" \
  --provenance=mode=max \
  --sbom=true \
  --output "type=image,name=${APP_REPO}:${TAG},push=true,compression=${COMPRESSION},force-compression=true,oci-mediatypes=true" \
  .

echo
echo "== pushed ${APP_REPO}:${TAG}"
docker buildx imagetools inspect "${APP_REPO}:${TAG}" | head -40
