#!/usr/bin/env bash
# Lab 07 - 배포 실습 도우미
#   deploy.sh good v2 green            # 정상 릴리스 (이미지 v2, 색상 green)
#   deploy.sh bad  v2 green 0.3        # 30% 요청을 실패시키는 불량 릴리스 → 자동 롤백 관찰
#   STRATEGY=CANARY deploy.sh good v2 green
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../../scripts/env.sh"
KIND="${1:?good|bad}"; TAG="${2:?image tag}"; COLOR="${3:-green}"; FAIL="${4:-0}"
[ "$KIND" = "good" ] && FAIL=0
STRATEGY="${STRATEGY:-BLUE_GREEN}"
cd "$HERE/../../cdk"
echo "deploying: tag=$TAG color=$COLOR failRate=$FAIL strategy=$STRATEGY"
npx cdk deploy EcsDd-Service --require-approval never --exclusively \
  -c imageTag="$TAG" -c color="$COLOR" -c failRate="$FAIL" -c deploymentStrategy="$STRATEGY" ${CDK_EXTRA:-} &
CDK_PID=$!
sleep 20
"$HERE/watch-deployment.sh" 2>/dev/null || true
wait $CDK_PID
