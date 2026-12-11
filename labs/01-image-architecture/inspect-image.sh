#!/usr/bin/env bash
# Lab 01 - ECR 에 올라간 이미지를 "바이트 수준"에서 해부
source "$(dirname "$0")/../../scripts/env.sh"
TAG="${1:-v1}"
REPO="${PREFIX}/app"

echo "== 1. 태그가 가리키는 것은 manifest 가 아니라 image index (멀티 아키)"
aws ecr batch-get-image --repository-name "$REPO" --image-ids imageTag="$TAG" \
  --accepted-media-types application/vnd.oci.image.index.v1+json \
  --query 'images[0].imageManifest' --output text | python3 -m json.tool | head -60

echo "== 2. 플랫폼별 압축 크기 (ECR 이 보여주는 크기 = 실제 pull 바이트)"
aws ecr describe-images --repository-name "$REPO" \
  --query 'sort_by(imageDetails,&imagePushedAt)[-8:].{tags:join(`,`,imageTags||[`-`]),type:artifactMediaType||imageManifestMediaType,sizeMB:to_string(imageSizeInBytes)}' --output table

echo "== 3. 스캔 결과 (scan on push)"
aws ecr describe-image-scan-findings --repository-name "$REPO" --image-id imageTag="$TAG" \
  --query '{status:imageScanStatus.status,counts:imageScanFindings.findingSeverityCounts}' --output json 2>/dev/null || \
  echo "(index 태그는 스캔 대상이 아님 → 플랫폼 manifest 다이제스트로 조회하세요)"

echo "== 4. 실행 중 태스크가 실제로 쓰는 다이제스트 (version consistency)"
aws ecs list-tasks --cluster "$CLUSTER" --service-name "$API_SERVICE" --query 'taskArns' --output text | tr '\t' '\n' | head -3 | while read -r t; do
  [ -n "$t" ] && aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$t" --query 'tasks[0].containers[?name==`app`].{image:image,digest:imageDigest}' --output table
done
