#!/usr/bin/env bash
# Lab 04 - "인터넷 경로가 정말 없는가"를 설정으로 증명 (ISMS-P 2.6.7 증적)
source "$(dirname "$0")/../../scripts/env.sh"
VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=${PREFIX}-vpc" --query 'Vpcs[0].VpcId' --output text)
echo "VPC: $VPC"
echo "== 앱 서브넷 라우팅 테이블 (0.0.0.0/0 이 없어야 함)"
aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC" "Name=tag:aws-cdk:subnet-name,Values=app" \
  --query 'RouteTables[].{rt:RouteTableId,routes:Routes[].[DestinationCidrBlock||DestinationPrefixListId,GatewayId||NatGatewayId||`local`]}' --output json
echo "== NAT 게이트웨이 수"
aws ec2 describe-nat-gateways --filter "Name=vpc-id,Values=$VPC" "Name=state,Values=available" --query 'length(NatGateways)'
echo "== VPC 엔드포인트 (태스크가 AWS API 에 닿는 유일한 경로)"
aws ec2 describe-vpc-endpoints --filters "Name=vpc-id,Values=$VPC" --query 'VpcEndpoints[].[ServiceName,VpcEndpointType,State]' --output table
echo "== 워크로드 실행 역할이 pull 할 수 있는 리포지토리"
ROLE=$(aws ecs describe-task-definition --task-definition "$API_SERVICE" --query 'taskDefinition.executionRoleArn' --output text | awk -F/ '{print $NF}')
for P in $(aws iam list-role-policies --role-name "$ROLE" --query 'PolicyNames' --output text); do
  aws iam get-role-policy --role-name "$ROLE" --policy-name "$P" --query 'PolicyDocument.Statement[?contains(to_string(Action),`BatchGetImage`)].Resource' --output json
done
echo "== 시도: 승인되지 않은 ingest/ 이미지로 태스크 실행 → 실행 역할 권한 부족으로 실패해야 함"
echo "  (README 의 '반입 우회 시도' 실습 참고)"
