#!/usr/bin/env bash
# Lab 07 - 진행 중인 서비스 배포의 수명주기 단계/트래픽 가중치/롤백 여부를 실시간 출력
source "$(dirname "$0")/../../scripts/env.sh"
SVC_ARN=$(aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" --query 'services[0].serviceArn' --output text)
while true; do
  DEP=$(aws ecs list-service-deployments --cluster "$CLUSTER" --service "$API_SERVICE" --max-results 1 --query 'serviceDeployments[0].serviceDeploymentArn' --output text)
  aws ecs describe-service-deployments --service-deployment-arns "$DEP" --query 'serviceDeployments[0].{status:status,stage:lifecycleStage,reason:statusReason,rollback:rollback.reason,target:targetServiceRevision.arn}' --output json | python3 -c '
import json,sys,time;d=json.load(sys.stdin);print(time.strftime("%T"),d.get("status"),d.get("stage"),"|",(d.get("reason") or "")[:90],"| rollback:",d.get("rollback"))'
  RULE_W=$(aws elbv2 describe-rules --listener-arn "$(aws elbv2 describe-listeners --load-balancer-arn "$(aws elbv2 describe-load-balancers --names ${PREFIX}-alb --query 'LoadBalancers[0].LoadBalancerArn' --output text)" --query 'Listeners[?Port==`80`].ListenerArn' --output text)" \
    --query 'Rules[?Priority==`10`].Actions[0].ForwardConfig.TargetGroups[].[TargetGroupArn,Weight]' --output text | awk -F'/' '{print $2, $NF}' | awk '{print $1"="$3}' | paste -sd' ' -)
  # lifecycleStage 필드는 CLI/API 버전에 따라 비어 있을 수 있다 → 리스너가 실제로 어떤 버전을 돌려주는지가 가장 확실한 신호
  P=$(curl -s -m 3 "$ALB_URL/api/info" | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["version"],d["color"])' 2>/dev/null)
  T=$(curl -s -m 3 "$ALB_TEST_URL/api/info" | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["version"],d["color"])' 2>/dev/null)
  echo "          prod weights: $RULE_W | prod(:80)=[$P] test(:8080)=[$T]"
  case "$(aws ecs describe-service-deployments --service-deployment-arns "$DEP" --query 'serviceDeployments[0].status' --output text)" in
    SUCCESSFUL|ROLLBACK_SUCCESSFUL|ROLLBACK_FAILED|STOPPED) break;;
  esac
  sleep 10
done
