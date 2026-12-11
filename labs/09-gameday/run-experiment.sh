#!/usr/bin/env bash
# Lab 09 - FIS 실험 실행 + 관찰
#   run-experiment.sh StopApi30 | StopBackend50 | StopApiMass
source "$(dirname "$0")/../../scripts/env.sh"
NAME="${1:-StopApi30}"
ID=$(aws cloudformation describe-stacks --stack-name EcsDd-GameDay --query "Stacks[0].Outputs[?OutputKey=='Experiment${NAME}'].OutputValue" --output text)
echo "template: $ID ($NAME)"
EXP=$(aws fis start-experiment --experiment-template-id "$ID" --tags Name="${PREFIX}-${NAME}" --query 'experiment.id' --output text)
echo "experiment: $EXP"
for i in $(seq 1 40); do
  S=$(aws fis get-experiment --id "$EXP" --query 'experiment.state.status' --output text)
  R=$(aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" "$BACKEND_SERVICE" --query 'services[].[serviceName,runningCount,desiredCount]' --output text | tr '\n' ' ')
  C=$(curl -s -o /dev/null -w "%{http_code}" "${ALB_URL}/api/chain")
  printf "%s fis=%-10s %s  probe=%s\n" "$(date +%T)" "$S" "$R" "$C"
  sleep 5
done
