"""ECS native blue/green lifecycle hook: PRE_SCALE_UP  (배포 게이트)

새 리비전 태스크를 하나라도 띄우기 전에, 배포하려는 "이미지 다이제스트"의
취약점 스캔 결과를 확인합니다.

왜 태그가 아니라 다이제스트인가
  ECS 는 배포 시점에 태그를 다이제스트로 고정(version consistency)하므로
  실제로 실행될 바이트는 다이제스트로만 식별됩니다.

함정: 멀티 아키 이미지 (실측)
  ECS 가 기록하는 다이제스트는 OCI image *index* 의 다이제스트입니다.
  ECR 스캔은 index 가 아니라 플랫폼별 manifest 단위로 수행되므로
  index 다이제스트로 DescribeImageScanFindings 를 호출하면 ScanNotFoundException 이 납니다.
  → index 를 풀어서 실제 플랫폼 manifest(attestation 제외)를 각각 확인합니다.

ISMS-P 2.10.8(패치관리) / 2.11.2(취약점 점검) 의 "Critical 은 배포 차단" 대체 통제 구현 예.
반환: {"hookStatus": "SUCCEEDED" | "FAILED" | "IN_PROGRESS", "callBackDelay": N}
"""
import json
import os
import re

import boto3

ecs = boto3.client("ecs")
ecr = boto3.client("ecr")
MAX_CRITICAL = int(os.environ.get("MAX_CRITICAL", "0"))
MAX_HIGH = int(os.environ.get("MAX_HIGH", "10"))
ECR_IMAGE = re.compile(r"^(?P<registry>\d+)\.dkr\.ecr\.[^/]+\.amazonaws\.com/(?P<repo>[^:@]+)")
INDEX_TYPES = ("application/vnd.oci.image.index.v1+json", "application/vnd.docker.distribution.manifest.list.v2+json")
MANIFEST_TYPES = ("application/vnd.oci.image.manifest.v1+json", "application/vnd.docker.distribution.manifest.v2+json")


def _target_revision_arn(event):
    details = event.get("executionDetails") or {}
    arn = details.get("targetServiceRevisionArn")
    if arn:
        return arn
    dep_arn = event.get("resourceArn") or details.get("serviceDeploymentArn")
    if dep_arn:
        deps = ecs.describe_service_deployments(serviceDeploymentArns=[dep_arn])["serviceDeployments"]
        if deps:
            return deps[0]["targetServiceRevision"]["arn"]
    raise ValueError("target service revision 을 찾을 수 없습니다")


def _platform_digests(repo, digest):
    """index 면 플랫폼 manifest 다이제스트 목록, 단일 manifest 면 [digest]"""
    r = ecr.batch_get_image(repositoryName=repo, imageIds=[{"imageDigest": digest}],
                            acceptedMediaTypes=list(INDEX_TYPES + MANIFEST_TYPES))
    if not r["images"]:
        raise ValueError(f"image not found: {repo}@{digest}")
    doc = json.loads(r["images"][0]["imageManifest"])
    if doc.get("mediaType") in INDEX_TYPES or "manifests" in doc:
        out = []
        for m in doc["manifests"]:
            # buildx attestation(SBOM/provenance) manifest 는 platform 이 unknown/unknown
            if (m.get("annotations") or {}).get("vnd.docker.reference.type") == "attestation-manifest":
                continue
            if (m.get("platform") or {}).get("architecture") in (None, "unknown"):
                continue
            out.append((m["digest"], f'{m["platform"]["os"]}/{m["platform"]["architecture"]}'))
        return out
    return [(digest, "single")]


def _images(rev):
    """리비전의 컨테이너 이미지와 다이제스트 목록.

    실측 함정: PRE_SCALE_UP 시점에는 아직 태그→다이제스트 해석 전이라
    serviceRevision.containerImages 가 null 입니다. 이때는 태스크 정의의 이미지를 읽고
    ECR 에서 태그를 다이제스트로 직접 해석합니다 (ECS 가 곧 해석할 것과 같은 값).
    """
    if rev.get("containerImages"):
        return rev["containerImages"]
    td = ecs.describe_task_definition(taskDefinition=rev["taskDefinition"])["taskDefinition"]
    out = []
    for c in td["containerDefinitions"]:
        image = c["image"]
        digest = None
        m = ECR_IMAGE.match(image)
        if "@sha256:" in image:
            digest = image.split("@", 1)[1]
        elif m:
            tag = image[m.end():].lstrip(":") or "latest"
            d = ecr.describe_images(repositoryName=m["repo"], imageIds=[{"imageTag": tag}])["imageDetails"]
            digest = d[0]["imageDigest"] if d else None
        out.append({"containerName": c["name"], "image": image, "imageDigest": digest})
    return out


def _check(repo, digest):
    try:
        r = ecr.describe_image_scan_findings(repositoryName=repo, imageId={"imageDigest": digest})
    except ecr.exceptions.ScanNotFoundException:
        return "NOT_SCANNED", {}
    return r["imageScanStatus"]["status"], r.get("imageScanFindings", {}).get("findingSeverityCounts", {})


def handler(event, context):
    print(json.dumps({"msg": "hook invoked", "event": event}, default=str))
    try:
        rev_arn = _target_revision_arn(event)
        rev = ecs.describe_service_revisions(serviceRevisionArns=[rev_arn])["serviceRevisions"][0]
        verdicts = []
        for img in _images(rev):
            m = ECR_IMAGE.match(img.get("image", ""))
            if not m:
                verdicts.append({"image": img.get("image"), "result": "FAILED", "reason": "허용되지 않은 레지스트리"})
                continue
            if not img.get("imageDigest"):
                verdicts.append({"image": img["image"], "result": "FAILED", "reason": "다이제스트를 확인할 수 없음"})
                continue
            for pdigest, platform in _platform_digests(m["repo"], img["imageDigest"]):
                status, counts = _check(m["repo"], pdigest)
                if status in ("IN_PROGRESS", "PENDING"):
                    print(json.dumps({"msg": "scan in progress", "repo": m["repo"], "digest": pdigest}))
                    return {"hookStatus": "IN_PROGRESS", "callBackDelay": 30}
                crit, high = counts.get("CRITICAL", 0), counts.get("HIGH", 0)
                ok = status in ("COMPLETE", "ACTIVE") and crit <= MAX_CRITICAL and high <= MAX_HIGH
                verdicts.append({"container": img.get("containerName"), "repo": m["repo"], "index": img["imageDigest"],
                                 "platform": platform, "digest": pdigest, "scan_status": status, "counts": counts,
                                 "result": "SUCCEEDED" if ok else "FAILED"})
        result = "SUCCEEDED" if verdicts and all(v["result"] == "SUCCEEDED" for v in verdicts) else "FAILED"
        # 이 로그 한 줄이 "배포 허용/차단 기록" 증적이 됩니다
        print(json.dumps({"msg": "image gate verdict", "revision": rev_arn, "verdicts": verdicts, "hookStatus": result}, ensure_ascii=False))
        return {"hookStatus": result}
    except Exception as e:  # 게이트가 판단하지 못하면 "안전하게 실패" (fail closed)
        print(json.dumps({"msg": "image gate error", "error": repr(e), "hookStatus": "FAILED"}))
        return {"hookStatus": "FAILED"}
