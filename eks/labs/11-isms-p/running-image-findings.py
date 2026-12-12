#!/usr/bin/env python3
"""실행 중인 파드의 이미지(다이제스트)별 ECR 스캔 결과. 멀티 아키 image index 는 플랫폼별 manifest 로 풀어서 조회한다
(ECS 판과 같은 함정: index 다이제스트 자체에는 스캔 결과가 없다)."""
import json, subprocess, sys

def ecr(*a):
    return json.loads(subprocess.check_output(["aws", "ecr", *a, "--output", "json"], stderr=subprocess.DEVNULL))

pods = json.load(open(sys.argv[1]))
# 내 계정 레지스트리 이미지만. AWS 관리형 애드온 이미지(AWS 계정의 ECR)는 내 계정에서 스캔 결과를 볼 수 없다
account = subprocess.check_output(["aws", "sts", "get-caller-identity", "--query", "Account", "--output", "text"]).decode().strip()
seen, out = set(), []
for p in pods:
    for c in p.get("images", []):
        ref = c.get("imageID") or ""
        if not ref.startswith(account + ".dkr.ecr.") or "@sha256:" not in ref:
            continue
        repo_ref, dig = ref.split("@", 1)
        if dig in seen:
            continue
        seen.add(dig)
        repo = repo_ref.split("/", 1)[1]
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
