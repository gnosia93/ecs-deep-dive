#!/usr/bin/env bash
# Lab 11 - ISMS-P 항목별 증적 자동 수집
# 결과: evidence/<YYYYMMDD-HHMMSS>/ 아래에 항목 번호별 JSON + SUMMARY.md
# "날짜가 찍힌 자동 추출 목록"이 곧 증적입니다. 월 1회 스케줄 실행(EventBridge Scheduler + CodeBuild)을 권장.
source "$(dirname "$0")/../../scripts/env.sh"
TS=$(date +%Y%m%d-%H%M%S)
OUT="$(dirname "$0")/evidence/${TS}"
mkdir -p "$OUT"
j() { local f="$OUT/$1.json"; shift; "$@" --output json > "$f" 2>/dev/null || echo '{"error":"collection failed"}' > "$f"; echo "  - $(basename "$f")"; }
echo "collecting → $OUT"

echo "[1.2.1 / 2.1.3] 자산: 클러스터·서비스·태스크정의·이미지(digest)"
j 1.2.1-ecs-clusters aws ecs describe-clusters --clusters "$CLUSTER" --include SETTINGS CONFIGURATIONS TAGS
j 1.2.1-ecs-services aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" "$BACKEND_SERVICE" --include TAGS
j 1.2.1-running-images aws ecs describe-tasks --cluster "$CLUSTER" --tasks $(aws ecs list-tasks --cluster "$CLUSTER" --query 'taskArns[:100]' --output text) --query 'tasks[].{task:taskArn,group:group,az:availabilityZone,started:startedAt,images:containers[].{name:name,image:image,digest:imageDigest}}'
j 1.2.1-ecr-repositories aws ecr describe-repositories --query 'repositories[].{name:repositoryName,mutability:imageTagMutability,encryption:encryptionConfiguration.encryptionType,created:createdAt}'

echo "[2.5.x] 권한: 태스크/실행 역할과 붙은 정책, Exec 가능 주체"
for TD in "$API_SERVICE" "$BACKEND_SERVICE"; do
  j "2.5-taskdef-roles-${TD}" aws ecs describe-task-definition --task-definition "$TD" --query 'taskDefinition.{family:family,revision:revision,taskRole:taskRoleArn,executionRole:executionRoleArn}'
done
j 2.5.5-breakglass-role aws iam get-role --role-name "${PREFIX}-breakglass-exec"
j 2.5.5-deny-exec-policy-attachments aws iam list-entities-for-policy --policy-arn "arn:aws:iam::${ACCOUNT_ID}:policy/${PREFIX}-deny-ecs-exec"

echo "[2.6.1 / 2.6.4] 네트워크 분리: 서비스별 SG 규칙"
SGS=$(aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" "$BACKEND_SERVICE" --query 'services[].networkConfiguration.awsvpcConfiguration.securityGroups[]' --output text)
j 2.6.1-task-security-groups aws ec2 describe-security-groups --group-ids $SGS --query 'SecurityGroups[].{id:GroupId,desc:Description,in:IpPermissions,out:IpPermissionsEgress}'

echo "[2.6.2] 시스템 접근: Exec 비활성 + 최근 Exec 시도 기록"
j 2.6.2-exec-flags aws ecs describe-services --cluster "$CLUSTER" --services "$API_SERVICE" "$BACKEND_SERVICE" --query 'services[].{service:serviceName,enableExecuteCommand:enableExecuteCommand}'
j 2.6.2-exec-attempts-cloudtrail aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=ExecuteCommand --max-results 50 --query 'Events[].{time:EventTime,user:Username,event:CloudTrailEvent}'

echo "[2.6.7] 인터넷 차단: 라우팅·엔드포인트·반입 승인 기록"
VPC=$(aws ec2 describe-vpcs --filters "Name=tag:Name,Values=${PREFIX}-vpc" --query 'Vpcs[0].VpcId' --output text)
j 2.6.7-route-tables aws ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC" --query 'RouteTables[].{id:RouteTableId,subnets:Associations[].SubnetId,routes:Routes}'
j 2.6.7-vpc-endpoints aws ec2 describe-vpc-endpoints --filters "Name=vpc-id,Values=$VPC" --query 'VpcEndpoints[].{service:ServiceName,type:VpcEndpointType,state:State}'
BUCKET=$(aws cloudformation describe-stacks --stack-name EcsDd-SupplyChain --query "Stacks[0].Outputs[?OutputKey=='ApprovalsBucket'].OutputValue" --output text 2>/dev/null || true)
[ -n "$BUCKET" ] && j 2.6.7-image-approval-records aws s3api list-objects-v2 --bucket "$BUCKET" --query 'Contents[].{key:Key,at:LastModified}'

echo "[2.7.x] 암호화: KMS 키 회전, 클러스터/로그/ECR 암호화"
KEY=$(aws kms describe-key --key-id "alias/${PREFIX}-workshop" --query 'KeyMetadata.KeyId' --output text)
j 2.7.2-kms-rotation aws kms get-key-rotation-status --key-id "$KEY"
j 2.7.2-kms-key-policy aws kms get-key-policy --key-id "$KEY" --policy-name default

echo "[2.8.6 / 2.9.1] 변경관리: 서비스 배포 이력(누가/언제/무엇을/롤백 여부)"
j 2.9.1-service-deployments aws ecs list-service-deployments --cluster "$CLUSTER" --service "$API_SERVICE"

echo "[2.9.4 / 2.9.5] 로그: 보존 기간·암호화·CloudTrail 무결성"
j 2.9.4-log-groups aws logs describe-log-groups --log-group-name-prefix /ecs/ --query 'logGroups[].{name:logGroupName,retentionDays:retentionInDays,kms:kmsKeyId}'
j 2.9.4-cloudtrail aws cloudtrail get-trail-status --name "${PREFIX}-audit-trail"
j 2.9.4-cloudtrail-config aws cloudtrail describe-trails --trail-name-list "${PREFIX}-audit-trail" --query 'trailList[].{name:Name,validation:LogFileValidationEnabled,bucket:S3BucketName,multiRegion:IsMultiRegionTrail}'

echo "[2.10.8 / 2.11.2] 취약점: 실행 중 이미지의 스캔 결과"
python3 - "$OUT/1.2.1-running-images.json" > "$OUT/2.11.2-running-image-findings.json" <<'PY'
import json, subprocess, sys
tasks = json.load(open(sys.argv[1]))
seen, out = set(), []
for t in tasks if isinstance(tasks, list) else []:
    for c in t.get("images", []):
        img, dig = c.get("image", ""), c.get("digest")
        if not dig or dig in seen or ".dkr.ecr." not in img: continue
        seen.add(dig)
        repo = img.split("/", 1)[1].split(":")[0].split("@")[0]
        def ecr(*a):
            return json.loads(subprocess.check_output(["aws", "ecr", *a, "--output", "json"], stderr=subprocess.DEVNULL))
        # ECS 가 기록한 다이제스트는 멀티 아키 image index 일 수 있다 → 플랫폼별 manifest 로 풀어서 조회 (Lab 07 함정과 같음)
        targets = [(dig, "single")]
        try:
            man = json.loads(ecr("batch-get-image", "--repository-name", repo, "--image-ids", f"imageDigest={dig}",
                                 "--accepted-media-types", "application/vnd.oci.image.index.v1+json",
                                 "application/vnd.docker.distribution.manifest.list.v2+json",
                                 "application/vnd.oci.image.manifest.v1+json")["images"][0]["imageManifest"])
            if "manifests" in man:
                targets = [(m["digest"], f'{m["platform"]["os"]}/{m["platform"]["architecture"]}') for m in man["manifests"]
                           if (m.get("platform") or {}).get("architecture") not in (None, "unknown")]
        except (subprocess.CalledProcessError, KeyError, IndexError):
            pass
        for pd, plat in targets:
            try:
                r = ecr("describe-image-scan-findings", "--repository-name", repo, "--image-id", f"imageDigest={pd}")
                out.append({"repo": repo, "index": dig, "platform": plat, "digest": pd, "status": r["imageScanStatus"]["status"],
                            "counts": r.get("imageScanFindings", {}).get("findingSeverityCounts", {})})
            except subprocess.CalledProcessError:
                out.append({"repo": repo, "index": dig, "platform": plat, "digest": pd, "status": "NOT_SCANNED"})
print(json.dumps(out, indent=2))
PY
echo "  - 2.11.2-running-image-findings.json"

echo "[2.10.1] 보안 설정 상시 점검: Config 규칙 준수 상태"
j 2.10.1-config-compliance aws configservice describe-compliance-by-config-rule --query "ComplianceByConfigRules[?starts_with(ConfigRuleName, '${PREFIX}-')]"
echo "[2.10.1] 태스크 정의 하드닝 린트"
python3 "$(dirname "$0")/../../tools/taskdef-lint.py" --family "$API_SERVICE" --family "$BACKEND_SERVICE" --format json > "$OUT/2.10.1-taskdef-lint.json" || true
echo "  - 2.10.1-taskdef-lint.json"

python3 - "$OUT" > "$OUT/SUMMARY.md" <<'PY'
import json, os, sys, datetime
d = sys.argv[1]
print(f"# ISMS-P 증적 수집 요약\n\n- 수집 시각(UTC): {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n- 디렉터리: `{os.path.basename(d)}`\n\n| 항목 | 파일 | 상태 |\n|---|---|---|")
for f in sorted(os.listdir(d)):
    if not f.endswith(".json"): continue
    try:
        v = json.load(open(os.path.join(d, f))); ok = not (isinstance(v, dict) and "error" in v)
    except Exception: ok = False
    print(f"| {f.split('-')[0]} | `{f}` | {'수집됨' if ok else '실패'} |")

def load(n):
    try: return json.load(open(os.path.join(d, n)))
    except Exception: return None
rows = []
ex = load("2.6.2-exec-flags.json") or []
on = [x["service"] for x in ex if x.get("enableExecuteCommand")]
rows.append(("2.6.2", "Exec 활성 서비스", f"{len(on)}개 {on if on else ''}", not on))
att = load("2.5.5-deny-exec-policy-attachments.json") or {}
n_att = sum(len(att.get(k, [])) for k in ("PolicyGroups", "PolicyUsers", "PolicyRoles"))
rows.append(("2.5.5", "Exec 금지 정책이 붙은 주체", f"{n_att}개", n_att > 0))
rts = load("2.6.7-route-tables.json") or []
inet = [r["id"] for r in rts if any(x.get("DestinationCidrBlock") == "0.0.0.0/0" and (x.get("NatGatewayId") or "").startswith("nat-") for x in r.get("routes", []))]
rows.append(("2.6.7", "NAT 로 인터넷에 나가는 라우팅 테이블", f"{len(inet)}개", not inet))
img = load("2.11.2-running-image-findings.json") or []
bad = [f'{x["repo"]} {x["platform"]}' for x in img if (x.get("counts") or {}).get("CRITICAL", 0) > 0]
uns = [f'{x["repo"]} {x["platform"]}' for x in img if x.get("status") not in ("COMPLETE", "ACTIVE")]
rows.append(("2.11.2", "Critical 취약점이 있는 실행 중 이미지(플랫폼)", f"{len(bad)}개 / 스캔 결과 없음 {len(uns)}개", not bad and not uns))
rot = load("2.7.2-kms-rotation.json") or {}
rows.append(("2.7.2", "KMS 자동 키 회전", str(rot.get("KeyRotationEnabled")), rot.get("KeyRotationEnabled") is True))
lg = load("2.9.4-log-groups.json") or []
nok = [x["name"] for x in lg if not x.get("kms") or not x.get("retentionDays")]
rows.append(("2.9.4", "KMS·보존기간 없는 /ecs 로그 그룹", f"{len(nok)}개", not nok))
ct = (load("2.9.4-cloudtrail-config.json") or [{}])[0]
rows.append(("2.9.4", "CloudTrail 로그 파일 무결성 검증", str(ct.get("validation")), ct.get("validation") is True))
cfg = load("2.10.1-config-compliance.json") or []
nc = [x["ConfigRuleName"] for x in cfg if (x.get("Compliance") or {}).get("ComplianceType") == "NON_COMPLIANT"]
rows.append(("2.10.1", "NON_COMPLIANT Config 규칙", f"{len(nc)}개 {nc if nc else ''}", not nc))
print("\n## 판정\n\n| 항목 | 점검 | 결과 | 판정 |\n|---|---|---|---|")
for k, what, val, good in rows:
    print(f"| {k} | {what} | {val} | {'✅ 적합' if good else '⚠️ 확인 필요'} |")
print("\n> '확인 필요'는 곧 부적합이 아닙니다. 계정 전체 대상 규칙(예: 다른 팀의 ECR 저장소)이나 워크샵 의도(관리자 계정에 Deny 미부착)일 수 있으니 원본 JSON 으로 사유를 확인하고 조치 또는 예외 사유를 기록하세요.")
PY
echo; echo "done → $OUT/SUMMARY.md"
