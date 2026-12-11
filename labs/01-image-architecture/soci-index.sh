#!/usr/bin/env bash
# Lab 01 (선택) - SOCI(Seekable OCI) index v2 생성
#
# SOCI 는 이미지를 바꾸지 않고 "레이어 안 파일 위치 목차(zTOC)"를 별도 아티팩트로 붙여
# Fargate 가 전체 레이어를 받기 전에 컨테이너를 시작(lazy loading)하게 합니다.
# 효과는 "큰 이미지"(> 250MB, ML/JVM 등)에서 큽니다. 이 워크샵 앱(수 MB)에서는 효과가 거의 없으므로
# Dockerfile.bad 이미지(수백 MB)로 비교해 보세요.
#
# 요구사항: Linux + containerd + soci CLI (https://github.com/awslabs/soci-snapshotter)
#   Mac 에서는 Finch / Linux VM / CodeBuild 에서 실행하세요.
# 주의: SOCI 는 gzip 레이어만 지원 → zstd 압축과 동시에 쓸 수 없습니다 (트레이드오프는 README 참고).
source "$(dirname "$0")/../../scripts/env.sh"
TAG="${1:-insecure}"
SRC="${APP_REPO}:${TAG}"
DST="${APP_REPO}:${TAG}-soci"
PASS="$(aws ecr get-login-password)"

sudo nerdctl pull --platform linux/arm64 "$SRC" -u AWS -p "$PASS" 2>/dev/null || sudo ctr image pull --platform linux/arm64 --user "AWS:${PASS}" "$SRC"
# v2: SOCI index 를 image index 안에 묶어 "새 태그"로 만듦 → 태그만 바꾸면 SOCI 사용 여부가 결정됨
sudo soci convert --min-layer-size 10485760 "$SRC" "$DST"
sudo ctr image push --platform linux/arm64 --user "AWS:${PASS}" "$DST"
echo "pushed $DST  → -c imageTag=${TAG}-soci 로 배포 후 태스크 시작 시간을 비교하세요"
