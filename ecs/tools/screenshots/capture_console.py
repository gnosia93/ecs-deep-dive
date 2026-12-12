"""AWS 콘솔 화면 캡처 (워크샵 교재용).

동작
  1. 현재 IAM 사용자 자격 증명으로 sts:GetFederationToken (ReadOnlyAccess 로 범위 축소, 1시간)
  2. signin.aws.amazon.com/federation 으로 콘솔 로그인 URL 생성
  3. Playwright(headless Chromium)로 페이지를 열고, 모든 frame 의 텍스트에서 계정 ID 를 마스킹한 뒤 캡처

주의
  - IAM 사용자(장기 자격 증명)에서만 동작합니다. 역할 세션이면 GetFederationToken 대신 AssumeRole 세션으로 바꾸세요.
  - 생성된 세션은 읽기 전용이며 1시간 뒤 만료됩니다. 자격 증명은 디스크에 쓰지 않습니다.

usage: python capture_console.py <name>=<console-path-or-url> [...]
  예) python capture_console.py console-ecs-cluster.png='/ecs/v2/clusters/ecsdd-cluster/services?region=ap-northeast-2'
환경변수: AWS_REGION (기본 ap-northeast-2), OUT_DIR (기본 docs/images), WAIT (초, 기본 12)
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

REGION = os.environ.get("AWS_REGION", "ap-northeast-2")
OUT = Path(os.environ.get("OUT_DIR", Path(__file__).resolve().parents[2] / "docs" / "images"))
WAIT = float(os.environ.get("WAIT", "12"))


def aws(*args):
    return json.loads(subprocess.check_output(["aws", *args, "--output", "json"], text=True))


def signin_url():
    ident = aws("sts", "get-caller-identity")
    acct = ident["Account"]
    # 콘솔 우상단에는 계정 별칭(사람 이름일 수 있음)과 IAM 사용자 이름도 보인다 → 같이 마스킹
    secrets = [a for a in aws("iam", "list-account-aliases")["AccountAliases"]]
    secrets.append(ident["Arn"].rsplit("/", 1)[-1])
    cred = aws("sts", "get-federation-token", "--name", "ecsdd-screenshot", "--duration-seconds", "3600",
               "--policy-arns", "arn=arn:aws:iam::aws:policy/ReadOnlyAccess")["Credentials"]
    session = json.dumps({"sessionId": cred["AccessKeyId"], "sessionKey": cred["SecretAccessKey"],
                          "sessionToken": cred["SessionToken"]})
    q = urllib.parse.urlencode({"Action": "getSigninToken", "Session": session})
    with urllib.request.urlopen(f"https://signin.aws.amazon.com/federation?{q}", timeout=20) as r:
        token = json.load(r)["SigninToken"]
    return acct, token, secrets


MASK_JS = r"""
([acct, dashed, names]) => {
  const esc = x => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const pats = [[new RegExp(acct, 'g'), '123456789012'], [new RegExp(dashed, 'g'), '1234-5678-9012'],
                ...names.filter(Boolean).map(n => [new RegExp(esc(n), 'gi'), 'workshop'])];
  const fix = s => pats.reduce((a, [p, r]) => a.replace(p, r), s);
  // 온보딩 팝오버·툴팁 제거
  document.querySelectorAll('[role="dialog"], [class*="popover"], [class*="Popover"], [class*="tooltip"], [class*="tutorial"]').forEach(e => e.remove());
  const walk = root => {
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n; while ((n = w.nextNode())) { const v = fix(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; }
    root.querySelectorAll('*').forEach(el => {
      if (el.shadowRoot) walk(el.shadowRoot);
      for (const a of ['title', 'value', 'placeholder', 'aria-label']) {
        const v = el.getAttribute && el.getAttribute(a); if (v && fix(v) !== v) el.setAttribute(a, fix(v));
      }
    });
  };
  walk(document);
}
"""


def main():
    targets = [a.split("=", 1) for a in sys.argv[1:]]
    if not targets:
        sys.exit(__doc__)
    acct, token, names = signin_url()
    dashed = f"{acct[:4]}-{acct[4:8]}-{acct[8:]}"
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1600, "height": 1000}, device_scale_factor=2, locale="ko-KR")
        pg = ctx.new_page()
        for name, path in targets:
            path = path.replace("{account}", acct)
            dest = path if path.startswith("http") else f"https://{REGION}.console.aws.amazon.com{path}"
            login = "https://signin.aws.amazon.com/federation?" + urllib.parse.urlencode(
                {"Action": "login", "Issuer": "ecs-deep-dive", "Destination": dest, "SigninToken": token})
            pg.goto(login, wait_until="domcontentloaded", timeout=90000)
            time.sleep(WAIT)
            for fr in pg.frames:
                try:
                    fr.evaluate(MASK_JS, [acct, dashed, names])
                except Exception:
                    pass
            texts = []
            for fr in pg.frames:
                try:
                    texts.append((fr.evaluate("() => document.body ? document.body.innerText : ''") or "").lower())
                except Exception:
                    pass
            leaked = any(x.lower() in t for t in texts for x in [acct, dashed, *names] if x)
            out = OUT / name
            # 우상단 계정 메뉴에는 계정 "이름"(별칭과 다름, 사람 이름일 수 있음)이 보인다.
            # 텍스트 치환으로는 놓칠 수 있으므로 영역 전체를 덮는다.
            pg.evaluate("""() => {
              const d = document.createElement('div');
              d.style.cssText = 'position:fixed;top:0;right:0;width:330px;height:62px;background:#232f3e;z-index:2147483647;' +
                'color:#fff;font:600 13px sans-serif;display:flex;align-items:center;justify-content:center';
              d.textContent = 'workshop-account · ap-northeast-2';
              document.body.appendChild(d);
            }""")
            if leaked:  # 마스킹이 안 된 화면은 저장하지 않는다
                print("SKIP (identifier still visible) " + str(out))
                continue
            pg.screenshot(path=str(out))
            print("saved " + str(out))
        b.close()


if __name__ == "__main__":
    main()
