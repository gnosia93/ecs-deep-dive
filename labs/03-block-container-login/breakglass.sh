#!/usr/bin/env bash
# Lab 03 - Part C: 비상 접속(break-glass) 절차. "막는다"와 "필요할 때 통제된 방식으로 연다"는 한 세트입니다.
#   1) 장애 티켓 번호와 함께 MFA 로 break-glass 역할을 assume (1시간)
#   2) 대상 태스크에 breakglass=allowed 태그 + Exec 활성화된 "디버그용 태스크"를 별도로 띄움 (운영 서비스는 그대로)
#   3) 세션 내용은 KMS 로 암호화되어 /ecsdd/ecs-exec-audit 에 전부 기록 → 사후 검토
# 사용법: breakglass.sh <MFA_SERIAL_ARN> <MFA_CODE> <TICKET>
source "$(dirname "$0")/../../scripts/env.sh"
MFA="${1:?mfa serial arn}"; CODE="${2:?mfa code}"; TICKET="${3:?ticket id}"
ROLE=$(aws cloudformation describe-stacks --stack-name EcsDd-Compliance --query "Stacks[0].Outputs[?OutputKey=='BreakGlassRoleArn'].OutputValue" --output text)
CREDS=$(aws sts assume-role --role-arn "$ROLE" --role-session-name "bg-${TICKET}" --serial-number "$MFA" --token-code "$CODE" --duration-seconds 3600 --query Credentials --output json)
export AWS_ACCESS_KEY_ID=$(echo "$CREDS" | python3 -c 'import sys,json;print(json.load(sys.stdin)["AccessKeyId"])')
export AWS_SECRET_ACCESS_KEY=$(echo "$CREDS" | python3 -c 'import sys,json;print(json.load(sys.stdin)["SecretAccessKey"])')
export AWS_SESSION_TOKEN=$(echo "$CREDS" | python3 -c 'import sys,json;print(json.load(sys.stdin)["SessionToken"])')
echo "assumed $ROLE as bg-${TICKET} (세션 이름에 티켓 번호가 남습니다 → CloudTrail 에서 추적)"
echo "태그된 태스크에만 Exec 가 허용됩니다:"
echo "  aws ecs execute-command --cluster $CLUSTER --task <breakglass=allowed 태스크> --container app --interactive --command /bin/sh"
