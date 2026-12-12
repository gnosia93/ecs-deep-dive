#!/usr/bin/env bash
# 모든 EKS Lab 스크립트가 공유하는 환경 변수. `source scripts/env.sh`
set -euo pipefail
export AWS_REGION="${WORKSHOP_REGION:-ap-northeast-2}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export CDK_DEFAULT_REGION="$AWS_REGION"
export WORKSHOP_REGION="$AWS_REGION"
export PREFIX="${PREFIX:-eksdd}"
export ACCOUNT_ID="$(aws sts get-caller-identity --query Account --output text)"
export REGISTRY="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
export APP_REPO="${REGISTRY}/${PREFIX}/app"
export CLUSTER="${PREFIX}-cluster"
export NS=shop
out() { aws cloudformation describe-stacks --stack-name "$1" --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue" --output text 2>/dev/null; }
# 워크샵 전용 kubeconfig: 평소 쓰는 ~/.kube/config 를 건드리지 않는다
export KUBECONFIG="${EKSDD_KUBECONFIG:-$HOME/.kube/eksdd}"
ingress_url() { local h; h=$(kubectl -n "$NS" get ingress api -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true); [ -n "$h" ] && echo "http://$h"; }
echo "region=$AWS_REGION account=$ACCOUNT_ID cluster=$CLUSTER kubeconfig=$KUBECONFIG" >&2
