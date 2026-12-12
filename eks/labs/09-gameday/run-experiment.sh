#!/usr/bin/env bash
# Lab 09 - FIS 실험을 돌리면서 ALB 로 1초마다 요청을 보내 성공률·파드 수를 기록
#   사용법: run-experiment.sh <DeleteApi30|DeleteBackend50|AzNetworkDisrupt>
source "$(dirname "$0")/../../scripts/env.sh"
# 장애 중에는 kubectl·aws 호출 자체가 실패할 수 있다. 실패해도 측정을 멈추지 않는다(실측에서 set -e 때문에 중간에 멈췄음)
set +e
NAME="${1:?experiment name}"
ID=$(out EksDd-GameDay "Experiment$NAME")
[ -n "$ID" ] || { echo "실험 템플릿 없음: $NAME"; exit 1; }
URL=$(ingress_url)/api/chain
EXP=$(aws fis start-experiment --experiment-template-id "$ID" --query experiment.id --output text)
echo "experiment=$EXP  target=$URL"
ok=0; err=0; start=$(date +%s)
while :; do
  st=$(aws fis get-experiment --id "$EXP" --query experiment.state.status --output text 2>/dev/null || echo "?")
  code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "$URL")
  [ "$code" = 200 ] && ok=$((ok+1)) || err=$((err+1))
  ready=$(timeout 8 kubectl -n $NS get deploy api backend -o jsonpath='{range .items[*]}{.metadata.name}={.status.readyReplicas}/{.spec.replicas} {end}' 2>/dev/null || echo "kubectl-failed")
  printf '%4ss  %-10s http=%s  ok=%d err=%d  %s\n' $(( $(date +%s) - start )) "$st" "$code" $ok $err "$ready"
  case "$st" in completed|stopped|failed) break;; esac
  sleep 1
done
echo; echo "결과: 성공 $ok, 실패 $err ($(awk "BEGIN{printf \"%.2f\", $err*100/($ok+$err)}")%)"
aws fis get-experiment --id "$EXP" --query 'experiment.{status:state.status,reason:state.reason,actions:actions}' --output json
