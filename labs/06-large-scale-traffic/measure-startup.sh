#!/usr/bin/env bash
# Lab 06 - 태스크 기동 시간 분해: "스케일아웃이 왜 느린가"를 숫자로
#   createdAt → pullStartedAt → pullStoppedAt → startedAt
#   사용법: measure-startup.sh [서비스이름] [RUNNING|STOPPED]
source "$(dirname "$0")/../../scripts/env.sh"
SVC="${1:-$API_SERVICE}"
STATUS="${2:-RUNNING}"
TASKS=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SVC" --desired-status "$STATUS" --query 'taskArns[:20]' --output text)
[ -z "$TASKS" ] || [ "$TASKS" = "None" ] && { echo "no tasks"; exit 0; }
aws ecs describe-tasks --cluster "$CLUSTER" --tasks $TASKS --output json | python3 -c '
import json, sys
from datetime import datetime
def t(x): return datetime.fromisoformat(x) if x else None
hdr = ("task", "capacity", "az", "provision+ENI", "image pull", "start", "total")
print("%-10s %-13s %-16s %13s %10s %7s %7s" % hdr)
for k in json.load(sys.stdin)["tasks"]:
    c, ps, pe, st = (t(k.get(f)) for f in ("createdAt", "pullStartedAt", "pullStoppedAt", "startedAt"))
    if not all([c, ps, pe, st]):
        continue
    print("%-10s %-13s %-16s %12.1fs %9.1fs %6.1fs %6.1fs" % (
        k["taskArn"].split("/")[-1][:10], k.get("capacityProviderName", "-"), k["availabilityZone"],
        (ps - c).total_seconds(), (pe - ps).total_seconds(), (st - pe).total_seconds(), (st - c).total_seconds()))
'
