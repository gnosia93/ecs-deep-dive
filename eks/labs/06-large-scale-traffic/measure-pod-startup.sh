#!/usr/bin/env bash
# Lab 06 - 파드 기동 시간을 단계별로 분해 (ECS 판 measure-startup.sh 의 EKS 버전)
#   사용법: measure-pod-startup.sh [replicas]    # api 를 N 개로 늘리고 새로 생긴 파드만 분석
#   단계: 생성 → 스케줄(노드 배정) → [새 노드면 노드 준비] → 이미지 pull → 컨테이너 시작 → Ready
source "$(dirname "$0")/../../scripts/env.sh"
N="${1:-12}"
before=$(kubectl -n $NS get pods -l app=api -o jsonpath='{.items[*].metadata.name}')
nodes_before=$(kubectl get nodes -o jsonpath='{.items[*].metadata.name}')
t0=$(date -u +%s)
kubectl -n $NS scale deploy/api --replicas="$N"
kubectl -n $NS rollout status deploy/api --timeout=10m
python3 - "$NS" "$t0" "$before" "$nodes_before" <<'PY'
import json, subprocess, sys, re
from datetime import datetime
ns, t0, before, nodes_before = sys.argv[1], int(sys.argv[2]), set(sys.argv[3].split()), set(sys.argv[4].split())
k = lambda *a: json.loads(subprocess.check_output(["kubectl", *a, "-o", "json"]))
ts = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").timestamp() if s else None
pods = [p for p in k("-n", ns, "get", "pods", "-l", "app=api")["items"] if p["metadata"]["name"] not in before]
nodes = {n["metadata"]["name"]: n for n in k("get", "nodes")["items"]}
ev = k("-n", ns, "get", "events")["items"]
pull = {}
for e in ev:
    if e.get("reason") == "Pulled":
        m = re.search(r"in ([0-9.]+)(ms|s)", e.get("message", ""))
        if m: pull[e["involvedObject"]["name"]] = float(m.group(1)) / (1000 if m.group(2) == "ms" else 1)
        elif "already present" in e.get("message", ""): pull[e["involvedObject"]["name"]] = 0.0
def node_ready(n):
    for c in n["status"]["conditions"]:
        if c["type"] == "Ready": return ts(c["lastTransitionTime"])
print(f"\n{'파드':<28} {'노드':<22} {'새노드':>5} {'스케줄':>7} {'노드준비':>8} {'pull':>6} {'시작':>6} {'Ready':>7}")
rows = []
for p in sorted(pods, key=lambda p: p["metadata"]["creationTimestamp"]):
    c = {x["type"]: ts(x["lastTransitionTime"]) for x in p["status"].get("conditions", [])}
    created = ts(p["metadata"]["creationTimestamp"]); node = p["spec"].get("nodeName", "?")
    new = node not in nodes_before
    nr = node_ready(nodes[node]) if new and node in nodes else None
    started = ts(((p["status"].get("containerStatuses") or [{}])[0].get("state", {}).get("running") or {}).get("startedAt"))
    r = dict(sched=c.get("PodScheduled", 0) - created, node=(nr - created) if nr else None, pull=pull.get(p["metadata"]["name"]),
             start=(started - created) if started else None, ready=c.get("Ready", 0) - created)
    rows.append(r)
    f = lambda v: "-" if v is None else f"{v:.0f}s" if v >= 1 else f"{v:.1f}s"
    print(f"{p['metadata']['name']:<28} {node[:22]:<22} {'Y' if new else '':>5} {f(r['sched']):>7} {f(r['node']):>8} {f(r['pull']):>6} {f(r['start']):>6} {f(r['ready']):>7}")
if rows:
    rr = sorted(r["ready"] for r in rows)
    print(f"\n새 파드 {len(rows)}개, Ready 까지 중앙값 {rr[len(rr)//2]:.0f}s, 최대 {rr[-1]:.0f}s")
    print("새 노드가 필요했던 파드는 '노드준비' 시간이 대부분입니다. 기존 노드에 자리가 있으면 수 초 안에 Ready.")
PY
echo; echo "되돌리기: kubectl -n $NS scale deploy/api --replicas=3   (HPA 가 있으면 HPA 의 minReplicas 가 우선)"
