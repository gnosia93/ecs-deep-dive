"""터미널 출력(ANSI 색 포함)을 PNG 로. 계정 ID 는 마스킹.
usage: some-command 2>&1 | python render_terminal.py <out.png> "<title>"
"""
import html, os, re, sys
from playwright.sync_api import sync_playwright

out, title = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "terminal")
raw = sys.stdin.read()
acct = os.environ.get("MASK_ACCOUNT", "")
if acct:
    raw = raw.replace(acct, "123456789012")
raw = re.sub(r"\b\d{12}\b", "123456789012", raw)
COLORS = {"31": "#f87171", "32": "#4ade80", "33": "#facc15", "34": "#60a5fa", "36": "#22d3ee", "1": None, "0": None}
def ansi(s):
    out, open_ = [], False
    for part in re.split(r"(\x1b\[[0-9;]*m)", s):
        m = re.match(r"\x1b\[([0-9;]*)m", part)
        if not m:
            out.append(html.escape(part)); continue
        if open_: out.append("</span>"); open_ = False
        codes = m.group(1).split(";")
        col = next((COLORS[c] for c in codes if COLORS.get(c)), None)
        bold = "1" in codes
        if col or bold:
            out.append(f'<span style="{"color:"+col+";" if col else ""}{"font-weight:700" if bold else ""}">'); open_ = True
    if open_: out.append("</span>")
    return "".join(out)
page = f"""<html><body style="margin:0;background:#0b1220">
<div style="margin:24px;border-radius:10px;overflow:hidden;box-shadow:0 10px 30px #0008;width:1240px">
<div style="background:#1f2937;padding:10px 14px;font:13px -apple-system,sans-serif;color:#9ca3af">
<span style="color:#ef4444">●</span> <span style="color:#f59e0b">●</span> <span style="color:#22c55e">●</span>&nbsp;&nbsp;{html.escape(title)}</div>
<pre style="margin:0;padding:18px 20px;background:#111827;color:#e5e7eb;font:14px/1.5 Menlo,monospace;white-space:pre-wrap">{ansi(raw)}</pre>
</div></body></html>"""
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1290, "height": 400}, device_scale_factor=2)
    pg.set_content(page); pg.screenshot(path=out, full_page=True); b.close()
print("saved", out)
