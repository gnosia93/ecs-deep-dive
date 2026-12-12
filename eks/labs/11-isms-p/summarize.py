#!/usr/bin/env python3
"""collect-evidence.sh 결과 디렉터리 → SUMMARY.md (수집 목록 + 판정표)"""
import datetime, json, os, re, sys

d = sys.argv[1]
def load(n):
    try:
        return json.load(open(os.path.join(d, n)))
    except Exception:
        return None
def items(n):
    v = load(n)
    return v.get("items", []) if isinstance(v, dict) else (v or [])

print(f"# ISMS-P 증적 수집 요약 (EKS)\n\n- 수집 시각(UTC): {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n"
      f"- 디렉터리: `{os.path.basename(d)}`\n\n| 항목 | 파일 | 상태 |\n|---|---|---|")
for f in sorted(os.listdir(d)):
    if f.endswith(".json"):
        v = load(f)
        ok = v is not None and not (isinstance(v, dict) and "error" in v)
        print(f"| {f.split('-')[0]} | `{f}` | {'수집됨' if ok else '실패'} |")

rows = []
def row(k, what, val, good, note=""):
    rows.append((k, what, val, good, note))

ep = load("2.6.2-endpoint-config.json") or {}
row("2.6.2", "API 서버 공개 주소", "꺼짐" if ep.get("public") is False else f"켜짐 {ep.get('cidrs')}", ep.get("public") is False,
    "워크샵은 접속 IP 만 열어 둠 → 운영은 끄고 VPN/배스천 경유")
row("2.5.1", "인증 방식", str(ep.get("auth")), ep.get("auth") == "API", "aws-auth ConfigMap 무시")

grants = load("2.5.6-interactive-access-grants.json") or []
# 쿠버네티스 내부 주체(system:, eks:, kube-system 서비스 계정)는 제외
sysname = re.compile(r"^(Group|User):(system:|eks:|eks-)|^ServiceAccount:kube-system/")
# AWS 관리형 애드온이 요구하는 권한. 없애면 애드온이 동작하지 않으므로 "예외 승인" 대상으로 따로 표시
ADDON_EXCEPTIONS = {"ServiceAccount:amazon-cloudwatch/cloudwatch-agent": "CloudWatch 에이전트가 kubelet 지표를 nodes/proxy 로 읽음"}
extra = [g for g in grants if any(not sysname.match(s) and s != "Group:eksdd:breakglass" and s not in ADDON_EXCEPTIONS for s in g["subjects"])]
exc = sorted({f"{s} ({ADDON_EXCEPTIONS[s]})" for g in grants for s in g["subjects"] if s in ADDON_EXCEPTIONS})
row("2.5.6", "exec/attach/port-forward/debug/nodes-proxy 권한을 받은 사람·그룹(break-glass 제외)",
    f"{len(extra)}건 " + ", ".join(g["binding"] for g in extra), not extra,
    ("애드온 예외(예외 대장에 기록): " + "; ".join(exc)) if exc else "")

att = load("2.6.2-interactive-access-attempts.json")
if isinstance(att, list):
    ok = [a for a in att if a.get("code") == "101"]
    not_bg = [a for a in ok if "breakglass" not in (a.get("user") or "")]
    row("2.6.2", "지난 30일 컨테이너 접속 시도 / 성공 / break-glass 외 성공",
        f"{len(att)} / {len(ok)} / {len(not_bg)}", not not_bg, "성공 건은 티켓 번호와 대조")

cni = load("2.6.1-vpc-cni-config.json") or {}
on = (cni.get("data") or {}).get("enable-network-policy-controller") == "true"
nps = items("2.6.1-networkpolicies.json")
guarded = [n["metadata"]["name"] for n in items("1.2.1-namespaces.json")
           if (n["metadata"].get("labels") or {}).get("eksdd.io/guarded") == "true"]
deny = {p["metadata"]["namespace"] for p in nps if p["spec"].get("podSelector") == {} and not p["spec"].get("ingress") and not p["spec"].get("egress")}
miss = [n for n in guarded if n not in deny]
row("2.6.1", "네트워크 정책 기능 켜짐 + 보호 네임스페이스마다 default-deny", f"기능 {'켜짐' if on else '꺼짐'}, 누락 {miss}", on and not miss)

rts = load("2.6.7-route-tables.json") or []
inet = [r["id"] for r in rts if any(x.get("DestinationCidrBlock") == "0.0.0.0/0" and (x.get("NatGatewayId") or "").startswith("nat-") for x in r.get("routes", []))]
row("2.6.7", "NAT 로 인터넷에 나가는 라우팅 테이블", f"{len(inet)}개", not inet)

enc = load("2.7.1-secrets-encryption.json") or []
row("2.7.1", "쿠버네티스 Secret 고객 관리형 키 봉투 암호화", "설정됨" if enc else "없음", bool(enc))
rot = load("2.7.2-kms-rotation.json") or {}
row("2.7.2", "KMS 자동 키 회전", str(rot.get("KeyRotationEnabled")), rot.get("KeyRotationEnabled") is True)

binds = items("2.8.6-admission-bindings.json")
need = {"eksdd-deny-interactive-access", "eksdd-image-provenance", "eksdd-workload-hardening"}
have = {b["metadata"]["name"] for b in binds if "Deny" in b["spec"].get("validationActions", [])}
row("2.8.6", "승인 정책(Deny) 3종 적용", f"누락 {sorted(need - have)}", need <= have)

reg = ((load("2.10.9-image-policy-config.json") or {}).get("data") or {}).get("registry", "")
pods = [p for p in (load("1.2.1-running-pods.json") or []) if p["ns"] in guarded]
# status.image 는 때때로 "sha256:..." 만 남으므로 실제로 받은 이미지(imageID)로 판정
badimg = sorted({c.get("imageID") or c["image"] for p in pods for c in p["images"]
                 if not ((c.get("imageID") or c["image"]).startswith(reg + "/") and "@sha256:" in (c.get("imageID") or c["image"]))})
row("2.10.9", "보호 네임스페이스에서 승인 레지스트리·다이제스트가 아닌 이미지", f"{len(badimg)}개 {badimg[:3]}", not badimg)

lg = load("2.9.4-cluster-logging.json") or []
types = {t for x in lg if x.get("enabled") for t in x.get("types", [])}
row("2.9.4", "컨트롤 플레인 로그 5종", ",".join(sorted(types)), {"api", "audit", "authenticator", "controllerManager", "scheduler"} <= types)
groups = load("2.9.4-log-groups.json") or []
nok = [g["name"] for g in groups if not g.get("kms") or not g.get("retentionDays")]
row("2.9.4", "KMS·보관 기간 없는 클러스터 로그 그룹", f"{len(nok)}개 {nok}", not nok)

ages = load("2.10.8-node-age.json") or []
old = [a["node"] for a in ages if a.get("ageDays", 0) > 21]
row("2.10.8", "21일 넘은 노드(패치 안 된 OS 가능성)", f"{len(old)}개 / 전체 {len(ages)}", not old, "Auto Mode 는 최대 21일 안에 교체")
ins = (load("2.10.8-cluster-insights.json") or {}).get("insights", [])
warn = [i["name"] for i in ins if (i.get("insightStatus") or {}).get("status") in ("ERROR", "WARNING")]
row("2.10.8", "EKS 업그레이드 점검(Cluster Insights) 경고", f"{len(warn)}개 {warn[:3]}", not warn)

cfg = load("2.10.1-config-compliance.json") or []
nc = [x["rule"] for x in cfg if x.get("compliance") == "NON_COMPLIANT"]
row("2.10.1", "NON_COMPLIANT Config 규칙", f"{len(nc)}개 {nc}", not nc, "공개 주소를 열어 두면 endpoint 규칙이 의도적으로 부적합")
lint = load("2.10.1-podspec-lint.json") or {}
row("2.10.1", "배포 매니페스트 린트 위반", f"{lint.get('violations', '?')}건", lint.get("violations") == 0)

img = load("2.11.2-running-image-findings.json") or []
crit = [f'{x["repo"]} {x["platform"]}' for x in img if (x.get("counts") or {}).get("CRITICAL", 0) > 0]
uns = [f'{x["repo"]} {x["platform"]}' for x in img if x.get("status") not in ("COMPLETE", "ACTIVE")]
row("2.11.2", "Critical 취약점이 있는 실행 중 이미지(플랫폼)", f"{len(crit)}개 / 스캔 결과 없음 {len(uns)}개", not crit and not uns)

al = load("2.11.5-audit-alarms.json") or []
row("2.11.5", "감사 로그 경보 개수 / 지금 ALARM 상태", f"{len(al)} / {sum(a['state'] == 'ALARM' for a in al)}", len(al) >= 8,
    "ALARM 이면 원인(누가·언제)을 감사 로그로 확인해 기록")

print("\n## 판정\n\n| 항목 | 점검 | 결과 | 판정 | 비고 |\n|---|---|---|---|---|")
for k, what, val, good, note in rows:
    print(f"| {k} | {what} | {val} | {'✅ 적합' if good else '⚠️ 확인 필요'} | {note} |")
print("\n> '확인 필요'가 곧 부적합은 아닙니다. 원본 JSON 으로 사유를 확인하고 조치하거나 예외 사유를 기록하세요.")
