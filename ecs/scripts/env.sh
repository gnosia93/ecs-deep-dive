#!/usr/bin/env bash
# 모든 Lab 스크립트가 공유하는 환경 변수. `source scripts/env.sh`
set -euo pipefail
export AWS_REGION="${WORKSHOP_REGION:-ap-northeast-2}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export CDK_DEFAULT_REGION="$AWS_REGION"
export WORKSHOP_REGION="$AWS_REGION"
export PREFIX="${PREFIX:-ecsdd}"
export ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export REGISTRY="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
export APP_REPO="${REGISTRY}/${PREFIX}/app"
export CLUSTER="${PREFIX}-cluster"
export API_SERVICE="${PREFIX}-api"
export BACKEND_SERVICE="${PREFIX}-backend"
out() { aws cloudformation describe-stacks --stack-name "$1" --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text 2>/dev/null; }
export ALB_URL="$(out EcsDd-Foundation AlbUrl || true)"
export ALB_TEST_URL="$(out EcsDd-Foundation AlbTestUrl || true)"
echo "region=$AWS_REGION account=$ACCOUNT_ID cluster=$CLUSTER alb=${ALB_URL:-<not deployed>}" >&2
