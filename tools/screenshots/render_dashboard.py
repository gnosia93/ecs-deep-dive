"""CloudWatch 대시보드의 지표 위젯을 GetMetricWidgetImage 로 렌더링해 한 장으로 합친다.
(헤드리스 브라우저에서는 콘솔 그래프가 그려지지 않는 경우가 있어 API 렌더링을 쓴다. 계정 정보가 이미지에 없다.)
usage: python render_dashboard.py <dashboard-name> <out.png> [start=-PT1H]
"""
import base64, io, json, subprocess, sys
from PIL import Image

name, out = sys.argv[1], sys.argv[2]
start = sys.argv[3] if len(sys.argv) > 3 else "-PT1H"
body = json.loads(subprocess.check_output(["aws", "cloudwatch", "get-dashboard", "--dashboard-name", name,
                                           "--query", "DashboardBody", "--output", "text"], text=True))
tiles = []
for w in body["widgets"]:
    if w.get("type") != "metric":
        continue
    p = dict(w["properties"]); p.update({"width": 640, "height": 320, "start": start, "end": "PT0H", "theme": "light"})
    b64 = subprocess.check_output(["aws", "cloudwatch", "get-metric-widget-image", "--metric-widget", json.dumps(p),
                                   "--output-format", "png", "--query", "MetricWidgetImage", "--output", "text"], text=True)
    tiles.append(Image.open(io.BytesIO(base64.b64decode(b64))).convert("RGB"))
cols = 3
rows = (len(tiles) + cols - 1) // cols
grid = Image.new("RGB", (cols * 650 + 10, rows * 330 + 10), "white")
for i, t in enumerate(tiles):
    grid.paste(t, (10 + (i % cols) * 650, 10 + (i // cols) * 330))
grid.save(out)
print("saved", out, len(tiles), "widgets")
