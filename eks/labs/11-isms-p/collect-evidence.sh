#!/usr/bin/env bash
# Lab 11 - EKS 의 ISMS-P 증적 자동 수집 (ECS 판은 ecs/labs/11-isms-p/collect-evidence.sh)
# 결과: evidence/<YYYYMMDD-HHMMSS>/ 아래 항목 번호별 JSON + SUMMARY.md(판정표)
# EKS 는 증적이 두 곳에 있다: AWS API(클러스터·IAM·로그) + 쿠버네티스 API(RBAC·정책·파드).
# 둘 다 읽기 전용으로만 조회한다(감사 담당 역할 eksdd-auditor 로 실행 가능하도록 Secret 은 읽지 않음).
source "$(dirname "$0")/../../scripts/env.sh"
TS=$(date +%Y%m%d-%H%M%S)
OUT="$(dirname "$0")/evidence/${TS}"
mkdir -p "$OUT"
j() { local f="$OUT/$1.json"; shift; "$@" --output json > "$f" 2>/dev/null || echo '{"error":"collection failed"}' > "$f"; echo "  - $(basename "$f")"; }
k() { local f="$OUT/$1.json"; shift; kubectl "$@" -o json > "$f" 2>/dev/null || echo '{"error":"collection failed"}' > "$f"; echo "  - $(basename "$f")"; }
echo "collecting → $OUT"

echo "[1.2.1] 자산: 클러스터, 노드, 실행 중인 파드와 이미지 다이제스트"
j 1.2.1-eks-cluster aws eks describe-cluster --name "$CLUSTER"
k 1.2.1-nodes get nodes
kubectl get pods -A -o json 2>/dev/null | jq '[.items[] | {ns:.metadata.namespace, pod:.metadata.name, node:.spec.nodeName, sa:.spec.serviceAccountName,
  started:.status.startTime, images:[.status.containerStatuses[]? | {name, image, imageID}]}]' > "$OUT/1.2.1-running-pods.json"; echo "  - 1.2.1-running-pods.json"
k 1.2.1-namespaces get namespaces

echo "[2.5.x] 권한: 액세스 항목(IAM→쿠버네티스), RBAC, exec 가능한 주체"
aws eks list-access-entries --cluster-name "$CLUSTER" --query accessEntries --output text | tr '\t' '\n' | while read -r arn; do
  [ -z "$arn" ] && continue
  e=$(aws eks describe-access-entry --cluster-name "$CLUSTER" --principal-arn "$arn" --query accessEntry --output json)
  p=$(aws eks list-associated-access-policies --cluster-name "$CLUSTER" --principal-arn "$arn" --query associatedAccessPolicies --output json)
  jq -n --argjson e "$e" --argjson p "$p" '$e + {associatedPolicies:$p}'
done | jq -s . > "$OUT/2.5.1-access-entries.json"; echo "  - 2.5.1-access-entries.json"
k 2.5.1-clusterrolebindings get clusterrolebindings
k 2.5.1-rolebindings get rolebindings -A
# pods/exec·attach·portforward·ephemeralcontainers·nodes/proxy 를 주는 역할과 그 역할을 받은 주체
python3 - "$OUT" <<'PY'
import json, subprocess, sys, os
def kj(*a): return json.loads(subprocess.check_output(["kubectl", *a, "-o", "json"]))
risky = {"pods/exec", "pods/attach", "pods/portforward", "pods/ephemeralcontainers", "nodes/proxy", "*"}
roles = {}
for kind, items in (("ClusterRole", kj("get", "clusterroles")["items"]), ("Role", kj("get", "roles", "-A")["items"])):
    for r in items:
        hit = sorted({res for rule in r.get("rules") or [] for res in rule.get("resources", []) if res in risky
                      and set(rule.get("verbs", [])) & {"create", "get", "update", "patch", "*"}})
        if hit: roles[(kind, r["metadata"].get("namespace", ""), r["metadata"]["name"])] = hit
out = []
for kind, items in (("ClusterRoleBinding", kj("get", "clusterrolebindings")["items"]), ("RoleBinding", kj("get", "rolebindings", "-A")["items"])):
    for b in items:
        ref = b["roleRef"]; ns = b["metadata"].get("namespace", "")
        key = (ref["kind"], ns if ref["kind"] == "Role" else "", ref["name"])
        if key in roles:
            out.append({"binding": f'{kind}/{ns + "/" if ns else ""}{b["metadata"]["name"]}', "role": f'{ref["kind"]}/{ref["name"]}',
                        "resources": roles[key],
                        "subjects": [f'{s["kind"]}:{s["namespace"] + "/" if s.get("namespace") else ""}{s["name"]}' for s in b.get("subjects") or []]})
json.dump(out, open(os.path.join(sys.argv[1], "2.5.6-interactive-access-grants.json"), "w"), indent=2, ensure_ascii=False)
PY
echo "  - 2.5.6-interactive-access-grants.json"
j 2.5.5-breakglass-role aws iam get-role --role-name "${PREFIX}-breakglass"

echo "[2.6.1] 네트워크 분리: NetworkPolicy, 네트워크 정책 기능 켜짐 여부"
k 2.6.1-networkpolicies get networkpolicies -A
k 2.6.1-vpc-cni-config get configmap amazon-vpc-cni -n kube-system
k 2.6.1-nodeclasses get nodeclasses.eks.amazonaws.com

echo "[2.6.2] 시스템 접근: API 서버 주소 설정, 지난 30일 exec/attach/port-forward/debug 시도"
j 2.6.2-endpoint-config aws eks describe-cluster --name "$CLUSTER" --query 'cluster.{private:resourcesVpcConfig.endpointPrivateAccess,public:resourcesVpcConfig.endpointPublicAccess,cidrs:resourcesVpcConfig.publicAccessCidrs,auth:accessConfig.authenticationMode}'
LG="/aws/eks/$CLUSTER/cluster"
Q='fields @timestamp, user.username as user, objectRef.namespace as ns, objectRef.name as pod, objectRef.subresource as sub, responseStatus.code as code
| filter @logStream like /kube-apiserver-audit/ and stage = "ResponseComplete"
| filter objectRef.subresource in ["exec","attach","portforward","ephemeralcontainers"] or (objectRef.resource = "nodes" and objectRef.subresource = "proxy")
| sort @timestamp desc | limit 500'
qid=$(aws logs start-query --log-group-name "$LG" --start-time $(( $(date +%s) - 30*86400 )) --end-time "$(date +%s)" --query-string "$Q" --query queryId --output text 2>/dev/null)
for _ in $(seq 30); do
  r=$(aws logs get-query-results --query-id "$qid" --output json 2>/dev/null); s=$(echo "$r" | jq -r .status)
  [ "$s" = Complete ] && break; sleep 2
done
echo "$r" | jq '[.results[] | map({(.field): .value}) | add | del(."@ptr")]' > "$OUT/2.6.2-interactive-access-attempts.json" 2>/dev/null || echo '{"error":"query failed"}' > "$OUT/2.6.2-interactive-access-attempts.json"
echo "  - 2.6.2-interactive-access-attempts.json"

echo "[2.6.7] 인터넷 차단: 라우팅, VPC 엔드포인트"
VPC=$(aws eks describe-cluster --name "$CLUSTER" --query cluster.resourcesVpcConfig.vpcId --output text)
j 2.6.7-route-tables aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC" --query 'RouteTables[].{id:RouteTableId,subnets:Associations[].SubnetId,routes:Routes}'
j 2.6.7-vpc-endpoints aws ec2 describe-vpc-endpoints --filters "Name=vpc-id,Values=$VPC" --query 'VpcEndpoints[].{service:ServiceName,type:VpcEndpointType,state:State}'

echo "[2.7.x] 암호화: Secret 봉투 암호화, KMS 키 회전"
j 2.7.1-secrets-encryption aws eks describe-cluster --name "$CLUSTER" --query cluster.encryptionConfig
KEY=$(aws eks describe-cluster --name "$CLUSTER" --query 'cluster.encryptionConfig[0].provider.keyArn' --output text)
j 2.7.2-kms-rotation aws kms get-key-rotation-status --key-id "$KEY"

echo "[2.8.6 / 2.10.9] 변경·반입 통제: 승인 정책, PSA 라벨"
k 2.8.6-admission-policies get validatingadmissionpolicies
k 2.8.6-admission-bindings get validatingadmissionpolicybindings
k 2.10.9-image-policy-config get configmap eksdd-image-policy -n kube-system

echo "[2.9.4] 로그: 컨트롤 플레인 로그 종류, 로그 그룹 KMS·보관 기간"
j 2.9.4-cluster-logging aws eks describe-cluster --name "$CLUSTER" --query 'cluster.logging.clusterLogging'
j 2.9.4-log-groups aws logs describe-log-groups --log-group-name-prefix "/aws/" --query "logGroups[?contains(logGroupName, '$CLUSTER')].{name:logGroupName,retentionDays:retentionInDays,kms:kmsKeyId}"

echo "[2.10.8] 패치: 클러스터 버전·지원 상태, 업그레이드 점검(Cluster Insights), 노드 나이"
j 2.10.8-version aws eks describe-cluster --name "$CLUSTER" --query 'cluster.{version:version,platform:platformVersion,upgradePolicy:upgradePolicy}'
j 2.10.8-cluster-insights aws eks list-insights --cluster-name "$CLUSTER"
kubectl get nodes -o json 2>/dev/null | jq '[.items[] | {node:.metadata.name, created:.metadata.creationTimestamp, os:.status.nodeInfo.osImage, kubelet:.status.nodeInfo.kubeletVersion,
  ageDays:((now - (.metadata.creationTimestamp | fromdateiso8601)) / 86400 | floor)}]' > "$OUT/2.10.8-node-age.json"; echo "  - 2.10.8-node-age.json"

echo "[2.10.1] 보안 설정 상시 점검: Config 규칙, 매니페스트 린트"
# 계정 전체 결과가 아니라 "이 클러스터"의 평가만 남긴다(같은 계정의 다른 클러스터가 섞이지 않게 — 실측에서 섞였음)
for r in $(aws configservice describe-config-rules --query "ConfigRules[?starts_with(ConfigRuleName, '${PREFIX}-')].ConfigRuleName" --output text); do
  aws configservice get-compliance-details-by-config-rule --config-rule-name "$r" --output json \
    | jq --arg r "$r" --arg c "$CLUSTER" '[.EvaluationResults[] | select(.EvaluationResultIdentifier.EvaluationResultQualifier.ResourceId == $c)
        | {rule:$r, resource:$c, compliance:.ComplianceType, annotation:.Annotation, evaluated:.ResultRecordedTime}]'
done | jq -s 'add // []' > "$OUT/2.10.1-config-compliance.json"; echo "  - 2.10.1-config-compliance.json"
kubectl -n "$NS" get deploy -o json | python3 "$(dirname "$0")/../../tools/podspec-lint.py" --format json - > "$OUT/2.10.1-podspec-lint.json" || true
echo "  - 2.10.1-podspec-lint.json"

echo "[2.11.2] 취약점: 실행 중인 이미지(플랫폼별)의 스캔 결과"
python3 "$(dirname "$0")/running-image-findings.py" "$OUT/1.2.1-running-pods.json" > "$OUT/2.11.2-running-image-findings.json" || echo '{"error":"collection failed"}' > "$OUT/2.11.2-running-image-findings.json"
echo "  - 2.11.2-running-image-findings.json"

echo "[2.11.5] 탐지: 감사 로그 경보 상태"
j 2.11.5-audit-alarms aws cloudwatch describe-alarms --alarm-name-prefix "${PREFIX}-audit-" --query 'MetricAlarms[].{name:AlarmName,state:StateValue,desc:AlarmDescription,updated:StateUpdatedTimestamp}'

python3 "$(dirname "$0")/summarize.py" "$OUT" > "$OUT/SUMMARY.md"
echo; echo "done → $OUT/SUMMARY.md"
