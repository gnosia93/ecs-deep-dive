#!/usr/bin/env bash
# Lab 03 - Part B: 하드닝된 서비스(ecsdd-api)에 대해 "들어갈 수 있는 모든 길"이 막혔는지 검증
source "$(dirname "$0")/../../scripts/env.sh"
pass() { printf "  \033[32mBLOCKED\033[0m %s\n" "$1"; }
fail() { printf "  \033[31mOPEN   \033[0m %s\n" "$1"; }
TASK=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$API_SERVICE" --desired-status RUNNING --query 'taskArns[0]' --output text)
echo "target: $TASK"

echo "[1] 서비스/태스크 수준 Exec 플래그"
EN=$(aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" --query 'services[0].enableExecuteCommand' --output text)
[ "$EN" = "False" ] && pass "service.enableExecuteCommand=false" || fail "service.enableExecuteCommand=$EN"
AG=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" --query 'tasks[0].containers[0].managedAgents[?name==`ExecuteCommandAgent`].lastStatus' --output text)
{ [ -z "$AG" ] || [ "$AG" = "None" ]; } && pass "SSM ExecuteCommandAgent 가 태스크에 주입되지 않음" || fail "ExecuteCommandAgent=$AG"

echo "[2] 실제 Exec 시도"
OUT=$(aws ecs execute-command --cluster "$CLUSTER" --task "$TASK" --container app --interactive --command "/bin/sh" 2>&1 || true)
echo "$OUT" | grep -q -E "InvalidParameterException|AccessDenied|not enabled|TargetNotConnected" && pass "execute-command 거부: $(echo "$OUT" | tail -1 | cut -c1-120)" || fail "$OUT"

echo "[3] 이미지에 셸이 있는가 (ECR 의 이미지 config 로 확인)"
TAG=$(aws ecs describe-tasks --cluster "$CLUSTER" --tasks "$TASK" --query 'tasks[0].containers[?name==`app`].image' --output text | sed 's/.*://')
if ! docker pull -q "${APP_REPO}:${TAG}" >/dev/null 2>&1; then
  printf "  SKIP    이미지 pull 실패 (docker login 필요: aws ecr get-login-password | docker login --username AWS --password-stdin %s)\n" "$REGISTRY"
elif docker run --rm --entrypoint /bin/sh "${APP_REPO}:${TAG}" -c true >/dev/null 2>&1; then fail "/bin/sh 존재"
else pass "/bin/sh 없음 (distroless)"; fi

echo "[4] 태스크 정의 하드닝"
python3 "$(dirname "$0")/../../tools/taskdef-lint.py" --family "$API_SERVICE" | sed 's/^/  /'

echo "[5] 사람 역할에 Exec 금지 정책이 붙어 있는가 (현재 호출자 기준 시뮬레이션)"
ME=$(aws sts get-caller-identity --query Arn --output text)
ME_ARN=$(echo "$ME" | sed -E 's#:sts::([0-9]+):assumed-role/([^/]+)/.*#:iam::\1:role/\2#')
DEC=$(aws iam simulate-principal-policy --policy-source-arn "$ME_ARN" --action-names ecs:ExecuteCommand --resource-arns "$TASK" --query 'EvaluationResults[0].EvalDecision' --output text 2>/dev/null || echo "n/a")
[ "$DEC" != "allowed" ] && pass "ecs:ExecuteCommand 평가 결과=$DEC" || fail "ecs:ExecuteCommand 허용됨 → ${PREFIX}-deny-ecs-exec 정책을 붙이세요"
