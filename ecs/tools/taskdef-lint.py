#!/usr/bin/env python3
"""ECS 태스크 정의 보안 린터 (의존성 없음, Python 3.9+)

세 군데에서 같은 규칙을 씁니다:
  1) CDK 합성 시점   : cdk/lib/aspects/ecs-security-guard.ts  (IaC 로 만든 것)
  2) CI / 배포 직전  : 이 스크립트                          (IaC 밖에서 만든 JSON 포함)
  3) 상시 탐지       : AWS Config 관리형 규칙                (누군가 콘솔에서 직접 등록한 것)

사용법:
  taskdef-lint.py taskdef.json [...]              # 로컬 JSON (register-task-definition 입력 형식 또는 describe 출력)
  taskdef-lint.py --family ecsdd-api              # 계정에 등록된 최신 리비전 (aws cli 필요)
  taskdef-lint.py --all-active                    # 계정의 ACTIVE 패밀리 전체 → 증적 리포트
  --format json                                   # 기계 판독용 출력
종료 코드: 위반(ERROR)이 있으면 1
"""
import argparse
import json
import re
import subprocess
import sys

SECRET_NAME = re.compile(r"(PASSWORD|PASSWD|SECRET|TOKEN|PRIVATE_KEY|ACCESS_KEY|API_KEY|CREDENTIAL)", re.I)
SECRET_VALUE = re.compile(r"(AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|ghp_[A-Za-z0-9]{36}|xox[bp]-[A-Za-z0-9-]+)")
ALLOWED_REGISTRY = re.compile(r"^\d{12}\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/")

RULES = {
    "READONLY_ROOT": ("ERROR", "readonlyRootFilesystem=true 필요"),
    "NON_ROOT_USER": ("ERROR", "user 를 0/root 가 아닌 UID 로 지정"),
    "NO_PRIVILEGED": ("ERROR", "privileged 금지"),
    "DROP_ALL_CAPS": ("ERROR", "capabilities.drop 에 ALL"),
    "NO_ADD_CAPS": ("WARN", "capabilities.add 사용 (사유 검토 필요)"),
    "NO_PLAINTEXT_SECRET_ENV": ("ERROR", "environment 에 시크릿으로 보이는 키/값"),
    "LOGGING_REQUIRED": ("ERROR", "logConfiguration 필수"),
    "NO_LATEST_TAG": ("ERROR", "latest/무태그 이미지 금지"),
    "PIN_BY_DIGEST": ("INFO", "운영 권장: @sha256 다이제스트 고정 (ECS versionConsistency 가 배포 시점 고정은 해줌)"),
    "ALLOWED_REGISTRY": ("ERROR", "사내 ECR 외 레지스트리 금지 (망분리/반입 통제)"),
    "AWSVPC_ONLY": ("ERROR", "networkMode=awsvpc 만 허용"),
    "NO_HOST_NAMESPACES": ("ERROR", "pidMode/ipcMode=host 금지"),
    "HEALTHCHECK": ("WARN", "컨테이너 healthCheck 권장 (essential 컨테이너)"),
    "VERSION_CONSISTENCY": ("WARN", "versionConsistency=disabled 는 태그 드리프트 허용"),
    "INIT_PROCESS": ("WARN", "initProcessEnabled=true 권장 (좀비 프로세스, 시그널 전달)"),
}


def load(args):
    docs = []
    for path in args.files:
        with open(path) as f:
            d = json.load(f)
        docs.append((path, d.get("taskDefinition", d)))
    fams = []
    if args.family:
        fams = args.family
    if args.all_active:
        out = subprocess.check_output(["aws", "ecs", "list-task-definition-families", "--status", "ACTIVE", "--output", "json"])
        fams = json.loads(out)["families"]
    for fam in fams:
        out = subprocess.check_output(["aws", "ecs", "describe-task-definition", "--task-definition", fam, "--output", "json"])
        td = json.loads(out)["taskDefinition"]
        docs.append((f"{td['family']}:{td['revision']}", td))
    return docs


def lint(td, exempt):
    findings = []

    def add(rule, container, detail=""):
        if rule in exempt.get(container, set()) or rule in exempt.get("*", set()):
            return
        sev, msg = RULES[rule]
        findings.append({"rule": rule, "severity": sev, "container": container, "message": msg, "detail": detail})

    if td.get("networkMode", "awsvpc") != "awsvpc":
        add("AWSVPC_ONLY", "*", td.get("networkMode"))
    if td.get("pidMode") == "host" or td.get("ipcMode") == "host":
        add("NO_HOST_NAMESPACES", "*")

    for c in td.get("containerDefinitions", []):
        n = c.get("name", "?")
        if c.get("readonlyRootFilesystem") is not True:
            add("READONLY_ROOT", n)
        user = str(c.get("user", ""))
        if not user or re.match(r"^(0|root)(:|$)", user):
            add("NON_ROOT_USER", n, user or "(미지정=root)")
        if c.get("privileged"):
            add("NO_PRIVILEGED", n)
        caps = (c.get("linuxParameters") or {}).get("capabilities") or {}
        if "ALL" not in (caps.get("drop") or []):
            add("DROP_ALL_CAPS", n)
        if caps.get("add"):
            add("NO_ADD_CAPS", n, ",".join(caps["add"]))
        if not (c.get("linuxParameters") or {}).get("initProcessEnabled"):
            add("INIT_PROCESS", n)
        for e in c.get("environment", []):
            if SECRET_NAME.search(e.get("name", "")) or SECRET_VALUE.search(str(e.get("value", ""))):
                add("NO_PLAINTEXT_SECRET_ENV", n, e.get("name"))
        if not c.get("logConfiguration"):
            add("LOGGING_REQUIRED", n)
        img = c.get("image", "")
        last = img.split("/")[-1]
        if img.endswith(":latest") or (":" not in last and "@" not in last):
            add("NO_LATEST_TAG", n, img)
        if "@sha256:" not in img:
            add("PIN_BY_DIGEST", n, img)
        if not ALLOWED_REGISTRY.match(img):
            add("ALLOWED_REGISTRY", n, img)
        if c.get("essential", True) and not c.get("healthCheck"):
            add("HEALTHCHECK", n)
        if c.get("versionConsistency") == "disabled":
            add("VERSION_CONSISTENCY", n)
    return findings


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="*")
    ap.add_argument("--family", action="append")
    ap.add_argument("--all-active", action="store_true")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--exempt", action="append", default=[],
                    help="container:RULE (예: log-router:READONLY_ROOT). 사유는 PR 설명에 남기세요")
    args = ap.parse_args()
    if not (args.files or args.family or args.all_active):
        ap.error("입력이 없습니다")

    exempt = {}
    for e in args.exempt:
        c, r = e.split(":", 1)
        exempt.setdefault(c, set()).add(r)

    report, errors = [], 0
    for name, td in load(args):
        fs = lint(td, exempt)
        errors += sum(1 for f in fs if f["severity"] == "ERROR")
        report.append({"taskDefinition": name, "findings": fs})

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        icon = {"ERROR": "✗", "WARN": "!", "INFO": "·"}
        for r in report:
            fs = r["findings"]
            bad = sum(1 for f in fs if f["severity"] == "ERROR")
            print(f"\n{'FAIL' if bad else 'PASS'}  {r['taskDefinition']}  (error {bad}, total {len(fs)})")
            for f in fs:
                d = f" [{f['detail']}]" if f["detail"] else ""
                print(f"  {icon[f['severity']]} {f['severity']:<5} {f['rule']:<24} {f['container']:<12} {f['message']}{d}")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
