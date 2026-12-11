"""앱 대시보드 캡처. 계정 ID(12자리)는 DOM 에서 마스킹한 뒤 찍는다.
usage: python capture_app.py <url> <out.png> [wait_seconds]
"""
import os, re, sys, time
from playwright.sync_api import sync_playwright

url, out = sys.argv[1], sys.argv[2]
wait = float(sys.argv[3]) if len(sys.argv) > 3 else 8
acct = os.environ.get("MASK_ACCOUNT", "")

MASK_JS = r"""
(acct) => {
  const re = acct ? new RegExp(acct, 'g') : /\b\d{12}\b/g;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n; while ((n = w.nextNode())) { if (re.test(n.nodeValue)) n.nodeValue = n.nodeValue.replace(re, '123456789012'); re.lastIndex = 0; }
}
"""
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    pg.goto(url, wait_until="domcontentloaded")
    time.sleep(wait)
    pg.evaluate("() => { window.__stop = true; }")
    pg.evaluate(MASK_JS, acct)
    html = pg.content()
    if acct and acct in html:
        print("WARN: account id still present in DOM attributes", file=sys.stderr)
    pg.screenshot(path=out, full_page=True)
    b.close()
print("saved", out)
