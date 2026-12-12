#!/usr/bin/env bash
# Lab 01 (선택) - 이미지 서명 확인
#   -c enableManagedSigning=true 로 SupplyChain 스택을 배포하면 ECR 이 push 시 자동 서명(AWS Signer, Notation)
#   서명은 OCI referrer 로 이미지 옆에 저장됩니다.
source "$(dirname "$0")/../../scripts/env.sh"
TAG="${1:-v1}"
DIGEST=$(aws ecr describe-images --repository-name "${PREFIX}/app" --image-ids imageTag="$TAG" --query 'imageDetails[0].imageDigest' --output text)
echo "== referrers of ${PREFIX}/app@${DIGEST}"
TOKEN=$(aws ecr get-authorization-token --query 'authorizationData[0].authorizationToken' --output text)
curl -s -H "Authorization: Basic ${TOKEN}" -H 'Accept: application/vnd.oci.image.index.v1+json' \
  "https://${REGISTRY}/v2/${PREFIX}/app/referrers/${DIGEST}" | python3 -m json.tool
echo
echo "== notation 으로 검증 (notation + AWS Signer 플러그인 설치 필요)"
echo "notation verify ${APP_REPO}@${DIGEST}"
