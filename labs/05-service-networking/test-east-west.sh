#!/usr/bin/env bash
# Lab 05 - Service Connect 를 통한 api → backend 호출과 차단 확인
source "$(dirname "$0")/../../scripts/env.sh"
echo "== api → backend (Service Connect 경유) 10회: 응답한 backend 태스크가 분산되는지"
for i in $(seq 1 10); do curl -s "${ALB_URL}/api/chain" | python3 -c 'import sys,json;j=json.load(sys.stdin);u=j.get("upstream") or {};b=(u.get("body") or {}).get("task",{});print(j["task_id"][:8],"→",b.get("task_id","?")[:8],b.get("az","?"),str(u.get("latency_ms","?"))+"ms")'; done
echo
echo "== Service Connect 가 만든 Cloud Map 서비스와 엔드포인트"
NS=$(aws ecs describe-clusters --clusters "$CLUSTER" --query 'clusters[0].serviceConnectDefaults.namespace' --output text)
aws servicediscovery list-services --filters "Name=NAMESPACE_ID,Values=${NS##*/}" --query 'Services[].Name' --output text
echo
echo "== Service Connect 프록시 지표 (ECS/ContainerInsights 가 아닌 AWS/ECS 네임스페이스, 서비스 단위)"
aws cloudwatch list-metrics --namespace AWS/ECS --dimensions Name=DiscoveryName,Value=backend --query 'Metrics[].MetricName' --output text | tr '\t' '\n' | sort -u
