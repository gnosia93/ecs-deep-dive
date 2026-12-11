"""ECS native blue/green lifecycle hook: POST_TEST_TRAFFIC_SHIFT

테스트 리스너(:8080)는 이 시점에 100% 새(green) 리비전으로 라우팅됩니다.
운영 트래픽을 옮기기 전에 새 리비전이 정말 정상인지 실제 HTTP 로 확인합니다.

반환값 계약:
  {"hookStatus": "SUCCEEDED"}                         -> 다음 단계로 진행
  {"hookStatus": "FAILED"}                            -> 배포 롤백
  {"hookStatus": "IN_PROGRESS", "callBackDelay": 30}  -> 30초 뒤 다시 호출 (장시간 검증용)
"""
import json
import os
import time
import urllib.request

TEST_URL = os.environ["TEST_URL"]
REQUESTS = int(os.environ.get("REQUESTS", "30"))
MAX_ERROR_RATE = float(os.environ.get("MAX_ERROR_RATE", "0.0"))


def _get(path: str):
    req = urllib.request.Request(TEST_URL + path, headers={"User-Agent": "ecsdd-smoke-test", "X-User": "bg-smoke-test"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:  # 4xx/5xx
        return e.code, ""
    except Exception as e:  # 연결 실패, 타임아웃
        return 0, str(e)


def handler(event, context):
    print(json.dumps({"msg": "hook invoked", "event": event}, default=str))
    errors, versions = 0, set()
    for _ in range(REQUESTS):
        status, body = _get("/api/chain")
        if status != 200:
            errors += 1
        else:
            try:
                versions.add(json.loads(body).get("version"))
            except ValueError:
                errors += 1
        time.sleep(0.1)

    rate = errors / REQUESTS
    result = "SUCCEEDED" if rate <= MAX_ERROR_RATE else "FAILED"
    print(json.dumps({"msg": "smoke test result", "errors": errors, "requests": REQUESTS,
                      "error_rate": rate, "versions_seen": sorted(v for v in versions if v), "hookStatus": result}))
    return {"hookStatus": result}
