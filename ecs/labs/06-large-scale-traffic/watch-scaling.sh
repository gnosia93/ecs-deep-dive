#!/usr/bin/env bash
# Lab 06 - 부하 중에 다른 터미널에서 실행: 스케일링 의사결정과 태스크 수를 10초 간격으로 출력
source "$(dirname "$0")/../../scripts/env.sh"
while true; do
  D=$(aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" --query 'services[0].[desiredCount,runningCount,pendingCount]' --output text)
  A=$(aws application-autoscaling describe-scaling-activities --service-namespace ecs --resource-id "service/${CLUSTER}/${API_SERVICE}" --max-items 1 --query 'ScalingActivities[0].[StatusCode,Description]' --output text 2>/dev/null | head -1)
  printf "%s  desired/running/pending=%s  last: %s\n" "$(date +%T)" "$(echo $D | tr ' ' '/')" "$A"
  sleep 10
done
