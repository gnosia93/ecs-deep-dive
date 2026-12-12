#!/usr/bin/env python3
"""쿠버네티스 워크로드 보안 린터 (의존성 없음, Python 3.9+) — ECS 판 tools/taskdef-lint.py 의 EKS 버전

같은 규칙을 세 군데에서 쓴다:
  1) CI / 배포 직전 : 이 스크립트 (클러스터 없이 렌더링된 매니페스트로)
  2) 클러스터 입구 : PSA restricted + policies/*.yaml (ValidatingAdmissionPolicy)
  3) 상시 점검     : labs/11-isms-p/collect-evidence.sh 가 실행 중인 Deployment 에 다시 돌림

사용법 (입력은 JSON: 단일 오브젝트 또는 List):
  kubectl kustomize k8s/overlays/workshop | kubectl create --dry-run=client -o json -f - | tools/podspec-lint.py -
  kubectl -n shop get deploy -o json | tools/podspec-lint.py --format json -
종료 코드: ERROR 가 있으면 1
"""
import argparse, json, re, sys

SECRET_NAME = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE_KEY|ACCESS_KEY|API_KEY|CREDENTIAL)", re.I)
SECRET_VALUE = re.compile(r"(AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{36}|xox[bp]-[A-Za-z0-9-]+)")
ECR = re.compile(r"^\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/.+@sha256:[a-f0-9]{64}$")
RULES = {
    "HOST_NAMESPACE":   ("ERROR", "2.6.1", "hostNetwork/hostPID/hostIPC 금지"),
    "HOST_PATH":        ("ERROR", "2.10.1", "hostPath 볼륨 금지(노드 파일시스템 노출)"),
    "HOST_PORT":        ("ERROR", "2.6.1", "hostPort 금지"),
    "PRIVILEGED":       ("ERROR", "2.10.1", "privileged 금지"),
    "PRIV_ESCALATION":  ("ERROR", "2.10.1", "allowPrivilegeEscalation: false 필요"),
    "NON_ROOT":         ("ERROR", "2.10.1", "runAsNonRoot: true 필요, runAsUser 0 금지"),
    "READONLY_ROOT":    ("ERROR", "2.10.1", "readOnlyRootFilesystem: true 필요"),
    "DROP_ALL_CAPS":    ("ERROR", "2.10.1", "capabilities.drop: [ALL] 필요, add 금지"),
    "SECCOMP":          ("ERROR", "2.10.1", "seccompProfile RuntimeDefault 필요"),
    "SA_TOKEN":         ("ERROR", "2.5.6", "automountServiceAccountToken: false 필요"),
    "DEFAULT_SA":       ("WARN",  "2.5.1", "default 서비스 계정 대신 워크로드 전용 계정 사용"),
    "IMAGE_PROVENANCE": ("ERROR", "2.10.9", "ECR 이미지 + @sha256 다이제스트 고정 필요"),
    "RESOURCES":        ("ERROR", "2.9.2", "requests.cpu 와 limits.memory 필요"),
    "PROBES":           ("WARN",  "2.12.1", "readinessProbe 와 livenessProbe 권장"),
    "PLAINTEXT_SECRET": ("ERROR", "2.7.1", "비밀로 보이는 값을 env 평문으로 넣지 말 것(Secret/ASCP 사용)"),
}

def pod_spec(o):
    k = o.get("kind")
    if k == "Pod":
        return o.get("spec", {})
    if k == "CronJob":
        return o.get("spec", {}).get("jobTemplate", {}).get("spec", {}).get("template", {}).get("spec", {})
    if k in ("Deployment", "StatefulSet", "DaemonSet", "ReplicaSet", "Job"):
        return o.get("spec", {}).get("template", {}).get("spec", {})
    return None

def lint(o):
    s = pod_spec(o)
    if s is None:
        return []
    name = f'{o["kind"]}/{o.get("metadata", {}).get("namespace", "-")}/{o.get("metadata", {}).get("name", "?")}'
    f = []
    def bad(rule, where=""):
        sev, isms, msg = RULES[rule]
        f.append({"object": name, "container": where, "rule": rule, "severity": sev, "isms": isms, "message": msg})
    psc = s.get("securityContext") or {}
    if s.get("hostNetwork") or s.get("hostPID") or s.get("hostIPC"): bad("HOST_NAMESPACE")
    if any("hostPath" in v for v in s.get("volumes") or []): bad("HOST_PATH")
    if s.get("automountServiceAccountToken") is not False: bad("SA_TOKEN")
    if s.get("serviceAccountName", "default") == "default": bad("DEFAULT_SA")
    for c in (s.get("initContainers") or []) + (s.get("containers") or []):
        n, sc = c.get("name", "?"), c.get("securityContext") or {}
        if sc.get("privileged"): bad("PRIVILEGED", n)
        if sc.get("allowPrivilegeEscalation") is not False: bad("PRIV_ESCALATION", n)
        nonroot = sc.get("runAsNonRoot", psc.get("runAsNonRoot"))
        uid = sc.get("runAsUser", psc.get("runAsUser"))
        if nonroot is not True or uid == 0: bad("NON_ROOT", n)
        if sc.get("readOnlyRootFilesystem") is not True: bad("READONLY_ROOT", n)
        caps = sc.get("capabilities") or {}
        if "ALL" not in (caps.get("drop") or []) or caps.get("add"): bad("DROP_ALL_CAPS", n)
        seccomp = (sc.get("seccompProfile") or psc.get("seccompProfile") or {}).get("type")
        if seccomp not in ("RuntimeDefault", "Localhost"): bad("SECCOMP", n)
        if not ECR.match(c.get("image", "")): bad("IMAGE_PROVENANCE", n)
        r = c.get("resources") or {}
        if "cpu" not in (r.get("requests") or {}) or "memory" not in (r.get("limits") or {}): bad("RESOURCES", n)
        if any(p.get("hostPort") for p in c.get("ports") or []): bad("HOST_PORT", n)
        if c in (s.get("containers") or []) and not (c.get("readinessProbe") and c.get("livenessProbe")): bad("PROBES", n)
        for e in c.get("env") or []:
            v = e.get("value")
            if isinstance(v, str) and v and (SECRET_VALUE.search(v) or (SECRET_NAME.search(e.get("name", "")) and len(v) >= 8)):
                bad("PLAINTEXT_SECRET", f'{n}:{e.get("name")}')
    return f

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file", help="JSON 파일, - 는 표준 입력")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args()
    text = (sys.stdin if a.file == "-" else open(a.file)).read()
    # kubectl create --dry-run -o json 은 오브젝트 여러 개를 이어 붙여 출력한다 → 차례로 읽는다
    dec, i, docs = json.JSONDecoder(), 0, []
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        d, i = dec.raw_decode(text, i)
        docs.append(d)
    objs = [o for d in docs for o in (d.get("items", []) if d.get("kind", "").endswith("List") else [d])]
    findings = [x for o in objs for x in lint(o)]
    errors = sum(x["severity"] == "ERROR" for x in findings)
    if a.format == "json":
        print(json.dumps({"checked": len(objs), "violations": errors, "findings": findings}, ensure_ascii=False, indent=2))
    else:
        for x in findings:
            print(f'{x["severity"]:5} {x["rule"]:17} [{x["isms"]}] {x["object"]} {x["container"]}: {x["message"]}')
        print(f"검사 {len(objs)}개, ERROR {errors}건")
    sys.exit(1 if errors else 0)

if __name__ == "__main__":
    main()
