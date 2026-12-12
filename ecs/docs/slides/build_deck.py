"""ECS Deep Dive 강의 슬라이드 생성기.

usage:
  python3 -m venv .venv && .venv/bin/pip install python-pptx
  .venv/bin/python docs/slides/build_deck.py          # → docs/slides/ecs-deep-dive.pptx

슬라이드 본문은 짧게, 강사가 말할 내용은 '발표자 노트'에 자세히 넣었습니다.
스크린샷은 docs/images/*.png 가 있으면 자동으로 넣고, 없으면 자리 표시 상자를 그립니다.
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[2]
IMG = ROOT / "docs" / "images"
OUT = ROOT / "docs" / "slides" / "ecs-deep-dive.pptx"

FONT = "Apple SD Gothic Neo"      # Windows 에서는 PowerPoint 가 맑은 고딕으로 대체
MONO = "Menlo"
NAVY = RGBColor(0x0F, 0x17, 0x2A)
INK = RGBColor(0x1E, 0x29, 0x3B)
MUTED = RGBColor(0x64, 0x74, 0x8B)
ORANGE = RGBColor(0xFF, 0x99, 0x00)
BLUE = RGBColor(0x25, 0x63, 0xEB)
GREEN = RGBColor(0x16, 0xA3, 0x4A)
RED = RGBColor(0xDC, 0x26, 0x26)
LIGHT = RGBColor(0xF1, 0xF5, 0xF9)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
ISMS = RGBColor(0x7C, 0x3A, 0xED)  # ISMS-P 배지 색

prs = Presentation()
prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
BLANK = prs.slide_layouts[6]
W, H = prs.slide_width, prs.slide_height


# ---------------------------------------------------------------- helpers
def _font(run, size, color=INK, bold=False, mono=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    name = MONO if mono else FONT
    run.font.name = name
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = rpr.makeelement(qn(tag), {})
            rpr.append(el)
        el.set("typeface", FONT)  # 한글은 코드 블록에서도 고딕으로


def text(slide, x, y, w, h, lines, size=18, color=INK, bold=False, mono=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, spacing=1.15):
    """lines: str 또는 list. 항목이 ('  ', ...) 로 시작하면 들여쓰기, '**' 로 시작하면 굵게."""
    tb = slide.shapes.add_textbox(x, y, w, h)
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = Inches(0.05)
    if isinstance(lines, str):
        lines = [lines]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        lvl = 0
        if mono:  # 코드 블록은 들여쓰기·불릿 해석 없이 그대로
            r = p.add_run()
            r.text = line if line else " "
            _font(r, size, color, bold, True)
            continue
        while line.startswith("  "):
            lvl += 1
            line = line[2:]
        b = bold
        if line.startswith("**"):
            b, line = True, line[2:]
        bullet = line.startswith("- ")
        if bullet:
            line = ("• " if lvl == 0 else "– ") + line[2:]
        r = p.add_run()
        r.text = ("    " * lvl) + line
        _font(r, size - 2 * lvl, color if lvl == 0 else MUTED, b, mono)
        p.space_after = Pt(6)
    return tb


def rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
    s = slide.shapes.add_shape(shape, x, y, w, h)
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
    s.shadow.inherit = False
    return s


def badge(slide, x, y, label, fill=ISMS, w=None):
    w = w or Inches(0.18 * len(label) + 0.4)
    s = rect(slide, x, y, w, Inches(0.38), fill, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
    tf = s.text_frame
    tf.margin_top = tf.margin_bottom = 0
    r = tf.paragraphs[0].add_run()
    r.text = label
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER
    _font(r, 12, WHITE, True)
    return w


def notes(slide, body):
    slide.notes_slide.notes_text_frame.text = body.strip()


def header(slide, title, kicker=None, isms=None):
    rect(slide, 0, 0, W, Inches(0.12), ORANGE)
    if kicker:
        text(slide, Inches(0.6), Inches(0.35), Inches(9), Inches(0.4), kicker, 13, MUTED, True)
    text(slide, Inches(0.6), Inches(0.62), Inches(11.5), Inches(0.9), title, 30, NAVY, True)
    if isms:
        x = W - Inches(0.6)
        for label in reversed(isms):
            w = Inches(0.13 * len(label) + 0.5)
            x -= w + Inches(0.1)
            badge(slide, x, Inches(0.38), label, w=w)
    text(slide, Inches(0.6), H - Inches(0.45), Inches(8), Inches(0.3), "ECS Deep Dive · 300–400", 10, MUTED)


def table(slide, x, y, w, rows, col_w=None, size=13, header_fill=NAVY, row_h=0.42):
    nrows, ncols = len(rows), len(rows[0])
    shp = slide.shapes.add_table(nrows, ncols, x, y, w, Inches(row_h * nrows))
    t = shp.table
    if col_w:
        total = sum(col_w)
        for i, cw in enumerate(col_w):
            t.columns[i].width = Emu(int(w * cw / total))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            cell = t.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.08)
            cell.margin_top = cell.margin_bottom = Inches(0.04)
            cell.fill.solid()
            cell.fill.fore_color.rgb = header_fill if r == 0 else (LIGHT if r % 2 else WHITE)
            tf = cell.text_frame
            tf.word_wrap = True
            tf.paragraphs[0].text = ""
            run = tf.paragraphs[0].add_run()
            run.text = str(val)
            _font(run, size, WHITE if r == 0 else INK, r == 0)
    return shp


def code(slide, x, y, w, h, src, size=12):
    rect(slide, x, y, w, h, NAVY)
    text(slide, x + Inches(0.15), y + Inches(0.1), w - Inches(0.3), h - Inches(0.2),
         src.strip("\n").split("\n"), size, RGBColor(0xE2, 0xE8, 0xF0), mono=True, spacing=1.0)


def image(slide, name, x, y, w=None, h=None):
    p = IMG / name
    if p.exists():
        return slide.shapes.add_picture(str(p), x, y, width=w, height=h)
    box = rect(slide, x, y, w or Inches(5), h or Inches(3), LIGHT, line=MUTED)
    tf = box.text_frame
    r = tf.paragraphs[0].add_run()
    r.text = f"[스크린샷] docs/images/{name}"
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER
    _font(r, 14, MUTED)
    return box


def callout(slide, x, y, w, h, title, body, color=ORANGE):
    rect(slide, x, y, Inches(0.08), h, color)
    rect(slide, x + Inches(0.08), y, w - Inches(0.08), h, LIGHT)
    text(slide, x + Inches(0.25), y + Inches(0.1), w - Inches(0.4), Inches(0.4), title, 15, color, True)
    text(slide, x + Inches(0.25), y + Inches(0.5), w - Inches(0.4), h - Inches(0.6), body, 13, INK)


def new(title, kicker=None, isms=None):
    s = prs.slides.add_slide(BLANK)
    header(s, title, kicker, isms)
    return s


def section(num, title, subtitle, note):
    s = prs.slides.add_slide(BLANK)
    rect(s, 0, 0, W, H, NAVY)
    rect(s, Inches(0.6), Inches(2.9), Inches(1.2), Inches(0.08), ORANGE)
    text(s, Inches(0.6), Inches(1.7), Inches(4), Inches(1.0), num, 54, ORANGE, True)
    text(s, Inches(0.6), Inches(3.1), Inches(12), Inches(1.0), title, 40, WHITE, True)
    text(s, Inches(0.6), Inches(4.2), Inches(12), Inches(1.4), subtitle, 18, RGBColor(0xCB, 0xD5, 0xE1))
    notes(s, note)
    return s


L, T = Inches(0.6), Inches(1.6)           # 본문 시작 좌표
CW = W - Inches(1.2)                       # 본문 폭

# ====================================================================== 1. 표지
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, W, H, NAVY)
rect(s, 0, Inches(5.9), W, Inches(0.1), ORANGE)
text(s, Inches(0.8), Inches(1.6), Inches(11), Inches(1.2), "Amazon ECS Deep Dive", 54, WHITE, True)
text(s, Inches(0.8), Inches(2.8), Inches(11.5), Inches(1.0),
     "보안 · 대규모 트래픽 · 최신 기능 · 이미지 아키텍처 · 컨테이너 로그인 차단 · ISMS-P", 22, RGBColor(0xCB, 0xD5, 0xE1))
text(s, Inches(0.8), Inches(4.2), Inches(11), Inches(1.0),
     ["Level 300–400 · Hands-on Workshop (CDK v2 / TypeScript)", "github.com/gnosia93/zero-trust-containers"], 16, ORANGE)
notes(s, """
[인사·도입 — 2분]
오늘 워크샵은 "ECS 로 서비스를 띄우는 방법"이 아니라, 이미 ECS 를 운영하고 있거나 운영할 분들이
보안 심사와 트래픽 피크와 배포 사고를 실제로 견디는 구성을 직접 만들어 보는 시간입니다.

레벨은 300–400 입니다. 태스크 정의, 서비스, ALB 연결, IAM 역할 같은 기본 개념은 안다고 가정합니다.
대신 오늘은 다음과 같은 질문에 답하는 것을 목표로 합니다.
 - 컨테이너에 '로그인'하는 길은 몇 개이고, 전부 막았다는 것을 어떻게 증명하나?
 - 인터넷이 없는 VPC 에서 외부 이미지를 어떻게 '반입'하나?
 - 트래픽이 10배 튈 때 스케일아웃은 실제로 몇 초 걸리고, 어디가 느린가?
 - 불량 릴리스가 운영 트래픽에 닿기 전에 어떻게 자동으로 막나?
 - 이 모든 것을 ISMS-P 심사에서 어떤 증적으로 보여 주나?

모든 실습은 CDK 로 배포되고, 슬라이드의 숫자들은 실제로 서울 리전에 배포해서 측정한 값입니다.
측정값을 말할 때마다 "직접 재 보세요"라고 할 테니, 각자 환경에서 숫자가 어떻게 다른지도 관찰해 보세요.
""")

# ====================================================================== 2. 대상과 전제
s = new("오늘 다루는 것과 다루지 않는 것", "INTRO")
text(s, L, T, Inches(5.9), Inches(5), [
    "**다루는 것",
    "- 이그레스 없는 VPC 위의 하드닝된 Fargate 서비스",
    "- 멀티 아키 · distroless · SBOM/provenance 이미지",
    "- 컨테이너 로그인 경로 4개 차단과 탐지, break-glass",
    "- 풀스루 캐시 → 스캔 → 승인 저장소 반입 파이프라인",
    "- Service Connect, 3단 오토스케일링, 그레이스풀 셧다운",
    "- 네이티브 Blue/Green · Canary · Linear + 훅",
    "- FIS GameDay, ISMS-P 증적 자동화",
], 17)
text(s, Inches(6.9), T, Inches(5.8), Inches(5), [
    "**다루지 않는 것",
    "- ECS 기본 개념 (태스크 정의, 서비스, 클러스터)",
    "- CI/CD 도구 선택 (GitHub Actions vs CodePipeline)",
    "- 데이터베이스 설계",
    "",
    "**준비물",
    "- AWS 계정 (Admin), 서울 리전",
    "- Node 20+, Docker buildx, AWS CLI v2",
    "- 선택: k6, crane, cosign",
], 17)
notes(s, """
[범위 맞추기 — 2분]
시작 전에 기대치를 맞춥니다. 오늘은 기본 개념 설명을 거의 하지 않습니다.
"태스크 정의의 cpu/memory 는 무엇인가" 같은 질문이 있다면 휴식 시간에 따로 답하겠습니다.

준비물 확인:
 - CDK 부트스트랩이 서울 리전에 되어 있어야 합니다. (cdk bootstrap aws://<account>/ap-northeast-2)
 - Docker buildx 가 있어야 멀티 아키 이미지를 만들 수 있습니다. Docker Desktop 이면 기본 포함입니다.
 - k6 는 Lab 06 부하 실험에만 필요합니다. 없으면 강사 화면으로 관찰해도 됩니다.

비용: 전체 스택을 4시간 띄워 두면 대략 수 달러 수준입니다(인터페이스 엔드포인트 9개 × 3AZ 가 가장 큰 항목).
워크샵이 끝나면 반드시 docs/cleanup.md 순서대로 지우세요. 감사 로그 버킷은 Object Lock 때문에 보존 기간이 지나야 지워집니다.
""")

# ====================================================================== 3. 아키텍처
s = new("전체 아키텍처", "ARCHITECTURE")
code(s, L, T, CW, Inches(4.6), r"""
 Internet ──▶ ALB :80 (prod) / :8080 (test)            ┌──────── EcsDd-Compliance ─────────┐
               │  weighted rules: blue ⇄ green           │ CloudTrail(무결성) → S3 Object Lock │
               ▼                                         │ EventBridge 탐지 → SNS(KMS)        │
 ┌─ VPC 10.40.0.0/16 · 3 AZ · NAT 없음 ───────────────┐  │ Deny-Exec 정책 · Break-glass 역할  │
 │  app subnets (/19, PRIVATE_ISOLATED)               │  │ AWS Config 규칙                   │
 │   api (Fargate, ARM64) ──Service Connect──▶ backend│  └───────────────────────────────────┘
 │     read-only · uid 65532 · caps drop ALL          │  ┌──────── EcsDd-SupplyChain ────────┐
 │     no exec · no public IP · SG 참조                │  │ PTC ingest/* → scan → CodeBuild   │
 │  VPC endpoints: ecr.api ecr.dkr logs monitoring    │  │   → approved/* (IMMUTABLE, KMS)   │
 │    sts secretsmanager kms ssm ssmmessages + S3 GW  │  │ 승인 기록 S3                      │
 └────────────────────────────────────────────────────┘  └───────────────────────────────────┘
   EcsDd-Service: 훅 Lambda(image gate, smoke test) · 알람 롤백 · 3단 오토스케일링 · 대시보드
   EcsDd-GameDay: FIS 실험 템플릿 3종 (중지 조건 = 5xx 알람)
""", 12)
text(s, L, Inches(6.35), CW, Inches(0.5),
     "스택 5개: Foundation → SupplyChain → Compliance → Service → GameDay  (+ 선택: InsecureDemo)", 15, MUTED)
notes(s, """
[아키텍처 — 4분]
그림을 왼쪽 위부터 따라가 봅니다.

1) 인터넷 → ALB. 리스너가 두 개입니다. :80 이 운영, :8080 이 테스트 리스너입니다.
   네이티브 블루/그린에서 새 버전은 먼저 테스트 리스너로만 노출되고, 스모크 테스트를 통과해야 운영 리스너로 넘어갑니다.
   테스트 리스너는 운영에서는 사내 대역으로만 열어야 합니다(-c testListenerCidr).

2) VPC 에는 NAT 게이트웨이가 없습니다. 앱 서브넷은 PRIVATE_ISOLATED 로, 0.0.0.0/0 경로가 아예 없습니다.
   그래서 ECR, CloudWatch Logs, Secrets Manager 등 태스크가 필요한 AWS API 는 전부 VPC 엔드포인트로 갑니다.
   이게 오늘 보안 설계의 바닥입니다. "악성 코드가 들어와도 밖으로 나갈 길이 없다"는 것.
   ssmmessages 엔드포인트가 있는 이유는 호스트 관리(Managed Instances 등)를 위한 것이고,
   태스크에서는 IAM 으로 ssmmessages 를 명시적으로 Deny 합니다. Lab 03 에서 다룹니다.

3) api → backend 는 Service Connect 로 통신합니다. 보안 그룹은 IP 가 아니라 SG ID 를 참조합니다.

4) 오른쪽 두 스택은 '관리 체계'입니다. Compliance 는 감사 추적과 탐지, SupplyChain 은 외부 이미지 반입 통제.
   ISMS-P 관점에서 '대체 통제'의 실체가 이 두 스택입니다.

스택을 나눈 이유: 수명 주기가 다르기 때문입니다. Foundation(VPC, ECR, KMS)은 거의 안 바뀌고,
Service 는 하루에도 여러 번 배포됩니다. Compliance 는 보안팀 소유일 수 있습니다.
교차 스택 참조에서 생기는 순환 참조 문제(KMS grant, SG egress)도 실제로 겪었는데, 코드의 allowKey 헬퍼와
L1 SG egress 가 그 해결책입니다. 궁금하면 cdk/lib/util/kms.ts 주석을 보세요.
""")

# ====================================================================== 4. 아젠다
s = new("아젠다", "AGENDA")
table(s, L, T, CW, [
    ["Lab", "주제", "핵심 질문", "시간"],
    ["00", "Foundation", "egress 없는 VPC 에서 무엇이 필요한가", "20분"],
    ["01", "이미지 아키텍처", "이미지 크기가 보안과 스케일아웃 속도를 어떻게 바꾸나", "40분"],
    ["02", "하드닝된 태스크 정의", "컨테이너가 할 수 있는 일을 어디까지 줄일 수 있나", "30분"],
    ["03", "컨테이너 로그인 차단", "들어가는 길은 몇 개이고 전부 막았다는 증거는?", "40분"],
    ["04", "에어갭 공급망", "인터넷 없이 외부 이미지를 어떻게 반입하나", "40분"],
    ["05", "서비스 간 통신", "Service Connect 는 내부에서 무엇을 하나", "30분"],
    ["06", "대규모 트래픽", "스케일아웃은 몇 초 걸리고 어디가 느린가", "60분"],
    ["07", "무중단 배포", "불량 릴리스를 운영 전에 어떻게 막나", "45분"],
    ["08–09", "관측성 · GameDay", "들어가지 않고 진단하고, 정말 버티는지 실험", "55분"],
    ["10–11", "최신 기능 · ISMS-P", "무엇이 새로 생겼고, 심사에서 무엇을 보여 주나", "60분"],
], col_w=[1, 2.4, 6, 1], size=14, row_h=0.43)
notes(s, """
[아젠다 — 1분]
하루 과정 기준입니다. 반나절이면 00 → 02 → 03 → 06 → 07 → 11 만 해도 흐름이 이어집니다.

순서에는 이유가 있습니다.
 - 01(이미지)에서 만든 작은 이미지가 06(스케일아웃 속도)의 측정 결과를 바꿉니다.
 - 02(하드닝)와 03(로그인 차단)에서 컨테이너에 들어갈 수 없게 만들었기 때문에, 08(관측성)이 '필수'가 됩니다.
 - 04(반입)에서 승인한 Fluent Bit 이미지를 08 의 FireLens 사이드카로 씁니다.
 - 07(배포)의 이미지 게이트는 04 의 스캔 결과를 읽습니다.
 - 11(ISMS-P)은 앞의 모든 Lab 의 결과물을 증적으로 모읍니다.
각 Lab 의 README 끝에는 토론 질문과 현장 사례가 있습니다. 시간이 남으면 토론 질문을 꼭 다뤄 보세요.
""")

# ====================================================================== Lab 00
section("00", "Foundation", "NAT 없는 VPC · VPC 엔드포인트 · KMS 하나로 전부 암호화 · IMMUTABLE ECR", """
[Lab 00 섹션 — 20분]
기반 스택을 배포하는 동안(약 8~10분) 다음 슬라이드로 설계 이유를 설명합니다.
cd cdk && npm ci && npx cdk deploy EcsDd-Foundation
배포가 오래 걸리는 부분은 인터페이스 엔드포인트와 ALB 입니다.
""")

s = new("인터넷 경로가 없는 VPC: 무엇이 필요한가", "LAB 00", isms=["2.6.7"])
table(s, L, T, Inches(7.4), [
    ["태스크가 하는 일", "필요한 엔드포인트"],
    ["이미지 pull (manifest / layer)", "ecr.api, ecr.dkr, S3 Gateway"],
    ["로그 전송 (awslogs)", "logs"],
    ["시크릿 주입", "secretsmanager (+kms)"],
    ["Container Insights / 지표", "monitoring"],
    ["역할 자격 증명", "sts"],
    ["SSM 파라미터", "ssm"],
    ["(호스트 관리용)", "ssmmessages"],
], col_w=[3, 3], size=14)
callout(s, Inches(8.3), T, Inches(4.4), Inches(2.4), "자주 겪는 실패",
        ["- S3 Gateway 를 빼면 layer 다운로드가 멈춤 (ECR 레이어는 S3 에 있음)",
         "- 엔드포인트 SG 가 443 을 VPC 에 안 열면 'CannotPullContainerError'",
         "- 프라이빗 DNS 미사용 시 SDK 가 퍼블릭 엔드포인트로 감"])
callout(s, Inches(8.3), Inches(4.2), Inches(4.4), Inches(1.7), "비용",
        ["인터페이스 엔드포인트 9개 × 3 AZ = 27 ENI. 시간당 과금되므로 실습 후 꼭 삭제"], BLUE)
notes(s, """
[엔드포인트 — 5분]
NAT 를 없애면 "인터넷이 안 된다"가 아니라 "AWS API 도 안 된다"가 됩니다. 그래서 태스크 수명 주기의 각 단계가
어떤 API 를 부르는지 알아야 합니다. 표가 그 목록입니다.

가장 많이 틀리는 것: S3 Gateway 엔드포인트. ECR 은 manifest 는 ecr.dkr 로, 실제 레이어 바이트는 S3 에서 받습니다.
ecr.dkr 만 만들면 manifest 까지는 되고 레이어에서 멈춥니다. 에러 메시지만 보면 원인을 찾기 어렵습니다.

S3 Gateway 엔드포인트 정책을 걸 때는 ECR 레이어 버킷(prod-ap-northeast-2-starport-layer-bucket)을 허용해야 합니다.
태스크 SG egress 에는 S3 프리픽스 리스트를 넣었습니다(PrefixList.fromLookup). 0.0.0.0/0 egress 는 없습니다.

ISMS-P 2.6.7 (인터넷 접속 통제): 기존 심사는 "망 분리"를 봅니다. 여기서는 라우팅 테이블에 0.0.0.0/0 이 없다는 것 자체가 증적입니다.
Lab 11 의 수집 스크립트가 라우팅 테이블과 엔드포인트 목록을 JSON 으로 뽑습니다.

KMS: 키 하나로 로그 그룹, ECR, SNS, Fargate 임시 스토리지, Exec 감사 로그를 암호화합니다.
키 정책에 서비스별 조건을 넣었습니다. 예를 들어 Fargate 는 kms:EncryptionContext:aws:ecs:clusterName 조건으로
이 클러스터의 임시 스토리지에만 키를 쓸 수 있습니다.
""")

# ====================================================================== Lab 01
section("01", "컨테이너 이미지 아키텍처", "distroless · 멀티 아키(ARM64) · SBOM/provenance · SOCI · 서명", """
[Lab 01 섹션 — 40분]
"좋은 이미지"의 정의를 세 가지 축으로 봅니다: 공격 표면(무엇이 들어 있나), 출처(어디서 왔나), 속도(얼마나 빨리 뜨나).
""")

s = new("같은 앱, 두 개의 이미지", "LAB 01", isms=["2.10.8"])
table(s, L, T, Inches(7.6), [
    ["", "insecure (golang 전체)", "v1 (distroless/static)"],
    ["압축 크기 (ECR)", "≈ 310 MB", "≈ 4.4 MB (amd64) / 4.1 MB (arm64)"],
    ["셸 / 패키지 관리자", "bash, apt, curl, jq", "없음"],
    ["실행 사용자", "root", "65532 (nonroot)"],
    ["아키텍처", "arm64", "arm64 + amd64 (index)"],
    ["SBOM / provenance", "없음", "buildx attestation"],
    ["빌드 시간 (캐시 없음)", "44 s", "52 s"],
], col_w=[2.2, 2.6, 3.3], size=14)
text(s, Inches(8.5), T, Inches(4.3), Inches(4.8), [
    "**측정 (서울, Fargate ARM64)",
    "- 이미지 pull: 1.5–1.7 s (4 MB)",
    "- 약 70배 작은 이미지",
    "- 취약점 스캔: v1 = 0건",
    "",
    "**왜 ARM64 인가",
    "- Fargate Graviton 은 같은 vCPU 대비 약 20% 저렴",
    "- 멀티 아키 index 로 만들면 로컬(amd64)과 운영(arm64)이 같은 태그",
], 15)
notes(s, """
[이미지 비교 — 6분]
같은 Go 앱을 두 가지 방식으로 빌드했습니다. Dockerfile.bad 는 golang 전체 이미지에 curl/jq 를 깔고 root 로 실행합니다.
흔히 보는 "일단 돌아가게" 만든 이미지입니다.

숫자를 보세요. 310MB 대 4.4MB, 약 70배 차이입니다. 이 차이가 세 군데에서 효과를 냅니다.
 1) 공격 표면: 셸이 없으면 Lab 03 의 '로그인'이 원리적으로 불가능합니다. RCE 취약점이 있어도 공격자가 쓸 도구가 없습니다.
 2) 취약점 관리: OS 패키지가 없으니 스캐너가 찾을 것도 거의 없습니다. v1 은 스캔 결과 0건이었습니다.
    ISMS-P 2.10.8 패치 관리에서 "패치할 대상 자체를 줄였다"는 것이 가장 강한 통제입니다.
 3) 속도: Fargate 에서 이미지 pull 이 1.6초였습니다. Lab 06 에서 스케일아웃 시간을 분해할 때 다시 봅니다.

빌드 시간은 오히려 distroless 쪽이 조금 깁니다. 멀티 아키(두 플랫폼)를 크로스 컴파일하고 SBOM 을 만들기 때문입니다.
캐시가 있으면 6초 정도입니다.

ARM64: Go 는 GOARCH 만 바꾸면 크로스 컴파일이 됩니다(BUILDPLATFORM 사용 — QEMU 에뮬레이션 없이 네이티브 속도).
JVM, Node, Python 도 대부분 ARM64 이미지를 제공합니다. 네이티브 확장(C 라이브러리)만 확인하면 됩니다.

실습: labs/01-image-architecture/build-push.sh v1 && inspect-image.sh v1
inspect-image.sh 가 index 안에 플랫폼 manifest 2개와 attestation manifest 2개가 있는 것을 보여 줍니다.
""")

s = new("이미지 index 의 구조 — 실측 함정의 출발점", "LAB 01")
code(s, L, T, Inches(6.6), Inches(4.4), """
ecsdd/app:v1   (OCI image index)   sha256:16d7…4066
 ├─ linux/arm64   manifest         sha256:…  ← 스캔 대상
 ├─ linux/amd64   manifest         sha256:…  ← 스캔 대상
 ├─ unknown/unknown  attestation   (SBOM, provenance)
 └─ unknown/unknown  attestation
""", 12)
text(s, Inches(7.5), T, Inches(5.3), Inches(4.8), [
    "**ECS 가 기록하는 다이제스트 = index",
    "**ECR 스캔 결과가 붙는 곳 = 플랫폼 manifest",
    "",
    "- index 다이제스트로 DescribeImageScanFindings → ScanNotFoundException",
    "- 반입 파이프라인(Lab 04)과 배포 게이트(Lab 07) 둘 다 이것 때문에 처음엔 오판",
    "- 해결: index 를 풀어 플랫폼별로 확인, attestation 제외, 판단 불가면 fail closed",
], 15)
notes(s, """
[index 구조 — 4분]
이 슬라이드는 오늘 실측 함정 중 가장 중요한 것입니다. 뒤에서 두 번 다시 나옵니다.

buildx 로 멀티 아키 + attestation 이미지를 푸시하면, 태그가 가리키는 것은 'image index'(manifest list)입니다.
그 안에 플랫폼별 manifest 와 attestation manifest(SBOM/provenance, platform 이 unknown/unknown)가 들어 있습니다.

ECS 는 태스크를 띄울 때 태그를 index 다이제스트로 해석하고 기록합니다(version consistency).
그런데 ECR 기본 스캔은 플랫폼 manifest 단위로 돌고, 결과도 manifest 다이제스트에 붙습니다.
그래서 "ECS 가 실행 중인 이미지의 취약점"을 조회하려고 index 다이제스트를 넣으면 ScanNotFoundException 이 납니다.

이걸 몰라서 생긴 실제 버그:
 - Lab 04 승격기가 처음엔 플랫폼 manifest 하나만 보고 '이미지 전체'를 판단했습니다.
 - Lab 07 이미지 게이트가 index 다이제스트로 조회해서 "스캔 없음"으로 판단했습니다.
둘 다 index 를 풀어서 플랫폼별로 확인하도록 고쳤습니다. 그리고 판단할 수 없으면 FAILED, 즉 fail closed 입니다.

보안 게이트를 만들 때 원칙: "모르겠으면 막는다". 반대로 하면, 게이트가 고장 난 날 모든 것이 통과합니다.
""")

# ====================================================================== Lab 02
section("02", "하드닝된 태스크 정의", "read-only rootfs · non-root · drop ALL caps · init · 시크릿 · policy-as-code", """
[Lab 02 섹션 — 30분]
태스크 정의 하나로 컨테이너가 할 수 있는 일을 최소화합니다. 그리고 그것을 사람이 아니라 코드(CDK Aspect, CI 린터)가 강제합니다.
""")

s = new("태스크 정의 하드닝 체크리스트", "LAB 02", isms=["2.6.2", "2.10.1"])
table(s, L, T, Inches(7.8), [
    ["설정", "값", "막는 것"],
    ["readonlyRootFilesystem", "true (+ /tmp 볼륨)", "웹셸·바이너리 드롭"],
    ["user", "65532", "root 권한 악용"],
    ["linuxParameters.capabilities.drop", "ALL", "raw socket, chown 등"],
    ["initProcessEnabled", "true", "좀비 프로세스, 시그널 누락"],
    ["secrets (Secrets Manager)", "valueFrom", "환경변수 평문 노출"],
    ["healthCheck", "/app -healthcheck", "셸 없는 이미지의 헬스체크"],
    ["logConfiguration", "awslogs non-blocking 25MiB", "로그 때문에 앱 정지"],
    ["stopTimeout", "45s", "진행 중 요청 유실"],
], col_w=[3.2, 2.5, 2.6], size=13)
code(s, Inches(8.7), T, Inches(4.0), Inches(2.4), """
# 셸 없는 헬스체크
"healthCheck": {
  "command": ["CMD",
     "/app", "-healthcheck"]
}
""", 13)
callout(s, Inches(8.7), Inches(4.2), Inches(4.0), Inches(1.8), "흔한 실수",
        ['["CMD-SHELL", "curl -f ..."] → 셸도 curl 도 없어서 항상 unhealthy'], RED)
notes(s, """
[체크리스트 — 6분]
표의 각 줄을 '무엇을 막는가'로 설명합니다.

readonlyRootFilesystem: 공격자가 RCE 를 얻어도 파일을 쓸 수 없습니다. 웹셸을 떨굴 수 없고, 다운로드한 도구를 저장할 수 없습니다.
앱이 임시 파일을 써야 하면 /tmp 만 볼륨으로 따로 줍니다. Go 앱의 rootWritable() 이 실제로 루트에 쓰기를 시도해서
대시보드에 '읽기 전용' 표시를 띄웁니다.

user 65532: distroless 의 nonroot 사용자입니다. 이미지에서 지정하고, 태스크 정의에서도 다시 지정합니다(이중 방어).
Fargate 는 privileged 를 아예 지원하지 않지만, EC2 에서는 가능하므로 Config 규칙과 Aspect 로 막습니다.

drop ALL: Fargate 에서 add 할 수 있는 capability 는 SYS_PTRACE 뿐입니다. drop ALL 은 기본 capability(NET_RAW, CHOWN 등)를 없앱니다.
NET_RAW 가 없으면 ping, ARP 스푸핑 같은 공격 도구가 동작하지 않습니다.

헬스체크: 셸 없는 이미지에서 CMD-SHELL 을 쓰면 컨테이너가 영원히 unhealthy 입니다. 앱 바이너리에 -healthcheck 플래그를 넣어
자기 자신의 /livez 를 호출하게 했습니다. 이 방식이 distroless 에서 표준입니다.

로그 드라이버 non-blocking: CloudWatch Logs API 가 느려지면 blocking 모드에서는 앱의 stdout write 가 막혀 앱이 멈춥니다.
대규모 트래픽에서 실제로 일어나는 장애입니다. Lab 08 에서 자세히 다룹니다.
""")

s = new("Policy-as-code: 사람이 아니라 코드가 막는다", "LAB 02")
code(s, L, T, Inches(6.3), Inches(4.3), """
// cdk/lib/aspects/ecs-security-guard.ts
Aspects.of(stack).add(new EcsSecurityGuard('error'));

// 위반 → cdk synth 실패
[EcsSecurityGuard] READONLY_ROOT  app
[EcsSecurityGuard] NON_ROOT_USER  app
[EcsSecurityGuard] NO_EXEC        service

// 예외는 사유와 함께 코드에 남김
EcsSecurityGuard.exempt(td, 'app',
  ['READONLY_ROOT'], 'legacy: JIRA-1234, 2026-03 까지');
""", 12)
text(s, Inches(7.2), T, Inches(5.6), Inches(4.8), [
    "**3겹의 강제",
    "- 합성 시: CDK Aspect (11개 규칙, error/warn)",
    "- CI: tools/taskdef-lint.py (CDK 밖에서 만든 태스크 정의도)",
    "- 런타임: AWS Config 관리형 규칙",
    "",
    "**검증 결과",
    "- 불량 예제 → 오류 10건, exit 1",
    "- 정상 예제 → PASS",
    "- InsecureDemo 스택 → warn 5건 (의도적)",
], 15)
notes(s, """
[policy-as-code — 5분]
체크리스트는 문서로 두면 지켜지지 않습니다. 세 단계에서 자동으로 강제합니다.

1) CDK Aspect: 스택 합성 시 모든 태스크 정의와 서비스를 방문해서 규칙을 검사합니다. error 모드면 synth 가 실패합니다.
   예외는 EcsSecurityGuard.exempt() 로 사유와 함께 등록합니다. 예외가 코드 리뷰를 거치고 git 이력에 남습니다.
   ISMS-P 심사에서 "예외 관리 대장"을 요구하면 grep 한 번으로 뽑을 수 있습니다.

2) taskdef-lint.py: Terraform, 콘솔, 다른 팀 파이프라인으로 만든 태스크 정의도 있습니다. 이건 JSON 을 검사합니다.
   --all-active 로 계정의 활성 태스크 정의 전체를 점검할 수도 있습니다.
   Aspect 에 없는 규칙도 있습니다: 허용 레지스트리, 시크릿처럼 보이는 환경변수 값 패턴, 다이제스트 고정 권장 등.

3) AWS Config: 누군가 콘솔에서 직접 등록한 태스크 정의까지 잡습니다. 사후 탐지입니다.

데모: labs/02-hardened-taskdef/examples/bad-taskdef.json 에 린터를 돌리면 오류 10건이 나옵니다.
-c insecureDemo=true 로 InsecureDemo 스택을 합성하면 경고 5건이 나옵니다(warn 모드라 배포는 됨 — Lab 03 공격 데모용).
""")

# ====================================================================== Lab 03
section("03", "컨테이너 로그인 차단", "들어가는 길 4개 · 예방 + 탐지 + break-glass · 증거로 검증", """
[Lab 03 섹션 — 40분]
오늘의 핵심 Lab 중 하나입니다. "로그인을 막았다"는 주장은 경로를 전부 나열하고 각각을 검증해야 의미가 있습니다.
""")

s = new("컨테이너에 들어가는 길은 4개다", "LAB 03", isms=["2.6.2", "2.5.5"])
table(s, L, T, CW, [
    ["경로", "메커니즘", "예방 통제", "탐지"],
    ["① ECS Exec", "ExecuteCommand → SSM 에이전트(태스크 내 주입)", "서비스 enableExecuteCommand=false + IAM Deny + SCP",
     "CloudTrail ExecuteCommand → EventBridge → SNS"],
    ["② SSM 채널 직접", "태스크 역할로 ssmmessages:* 호출", "태스크 역할에 ssmmessages:* 명시적 Deny", "—"],
    ["③ 호스트 경유 (EC2)", "호스트 SSH/SSM → docker exec", "Fargate / Managed Instances, EC2 는 하드닝 문서", "SSM StartSession 탐지"],
    ["④ 명령 재정의", "RunTask --overrides command=sh", "IAM 조건, 셸 없는 이미지", "RunTask overrides 탐지"],
], col_w=[1.6, 3.2, 3.6, 3.2], size=13, row_h=0.7)
callout(s, L, Inches(5.3), CW, Inches(1.0), "그리고 가장 강한 통제",
        ["이미지에 셸이 없다. 길이 열려 있어도 들어가서 쓸 것이 없다 (distroless)"], GREEN)
notes(s, """
[로그인 경로 — 8분]
"ECS Exec 를 껐으니 로그인은 막혔다"는 흔한 오해입니다. 경로를 전부 나열합니다.

① ECS Exec: 서비스에 enableExecuteCommand 가 켜져 있으면 ECS 가 태스크에 SSM 에이전트를 주입합니다.
   예방은 세 겹입니다. 서비스 플래그를 끄고, 사람 역할에 deny-ecs-exec 정책을 붙이고, 조직이면 SCP 로 막습니다.
   deny 정책에는 ecs:ExecuteCommand 뿐 아니라 ecs:enable-execute-command 조건 키로
   "Exec 를 켠 채로 서비스를 만들거나 수정하는 것"도 막습니다. 이게 없으면 누군가 플래그를 켜고 들어옵니다.

② SSM 채널: Exec 의 실체는 태스크 역할 자격 증명으로 ssmmessages 채널을 여는 것입니다.
   태스크 역할에 ssmmessages:* Deny 를 넣으면 플래그가 어떻게 되든 채널이 열리지 않습니다.
   명시적 Deny 는 어떤 Allow 보다 우선합니다.

③ 호스트: EC2 시작 유형이면 호스트에 들어가서 docker exec 하면 됩니다. Fargate 와 Managed Instances 는 호스트 접근이 없습니다.
   EC2 를 써야 한다면 policies/ec2-container-instance-hardening.md 의 체크리스트(SSH 키 없음, SSM 세션 제한 등)를 보세요.

④ 명령 재정의: RunTask 로 같은 태스크 정의를 command=["sh"] 로 띄우면 셸을 가진 컨테이너가 생깁니다(이미지에 셸이 있다면).
   그래서 RunTask 의 overrides 사용을 탐지 규칙으로 감시합니다.

마지막 줄이 중요합니다. 모든 IAM 통제가 실수로 풀려도, 셸이 없는 이미지는 '들어가서 할 것'이 없습니다.
""")

s = new("검증: 막혔다는 증거", "LAB 03")
p = IMG / "terminal-verify-blocked.png"
if p.exists():
    image(s, "terminal-verify-blocked.png", L, T, w=Inches(7.4))
else:
    code(s, L, T, Inches(7.4), Inches(4.2), """
$ labs/03-block-container-login/verify-blocked.sh
[1] 서비스/태스크 수준 Exec 플래그
  BLOCKED service.enableExecuteCommand=false
  BLOCKED SSM ExecuteCommandAgent 가 태스크에 주입되지 않음
[2] 실제 Exec 시도
  BLOCKED execute-command 거부: InvalidParameterException
[3] 이미지에 셸이 있는가
  BLOCKED /bin/sh 없음 (distroless)
[4] 태스크 정의 하드닝
  PASS  ecsdd-api:5  (error 0)
[5] 사람 역할에 Exec 금지 정책
  OPEN    ecs:ExecuteCommand 허용됨 → 정책을 붙이세요
""", 12)
text(s, Inches(8.3), T, Inches(4.5), Inches(4.8), [
    "**실측 결과 (서울)",
    "- [1]–[4] 모두 BLOCKED",
    "- [5] OPEN: 관리자 IAM 사용자에 Deny 정책이 없음",
    "",
    "**[5] 가 OPEN 인 것이 교육 포인트",
    "- 서비스는 막혀 있어도 '사람'은 아직 Exec 를 켤 수 있음",
    "- ecsdd-deny-ecs-exec 를 그룹/역할에 붙이면 BLOCKED",
], 15)
notes(s, """
[검증 — 6분]
실제 서울 리전에서 돌린 결과입니다. 1~4번은 모두 막혔고, 5번은 OPEN 입니다.

5번이 OPEN 인 이유: 스크립트를 실행한 주체가 AdministratorAccess 를 가진 IAM 사용자이고, deny-ecs-exec 정책이 붙어 있지 않습니다.
즉, 지금 이 사람은 서비스 플래그를 켜고(update-service --enable-execute-command) 새 배포를 하면 들어갈 수 있습니다.
서비스 설정만 보고 "막았다"고 하면 안 되는 이유가 이것입니다. 통제는 '대상'과 '주체' 양쪽에 있어야 합니다.

실습: aws iam attach-user-policy (또는 group/role) 로 ecsdd-deny-ecs-exec 를 붙인 뒤 다시 실행해 보세요. 5번이 BLOCKED 로 바뀝니다.
주의: 강사 계정에 붙이면 break-glass 실습 전에 떼야 합니다. 그래서 운영에서는 사람 역할 전체에 붙이고, break-glass 역할에만 예외를 둡니다.

attack-demo.sh 는 반대쪽입니다. InsecureDemo 스택(root, 쓰기 가능, Exec 켜짐, ReadOnlyAccess 역할)에 들어가서
환경변수의 DB_PASSWORD 를 읽고, 태스크 역할 자격 증명으로 계정 전체를 조회하는 것을 보여 줍니다.
그 순간 SNS 로 ExecuteCommand 탐지 알림이 오는 것도 같이 보여 주세요.
""")

s = new("Break-glass: 막되, 비상구는 감사되게", "LAB 03", isms=["2.5.5", "2.9.4"])
code(s, L, T, Inches(6.4), Inches(3.6), """
ecsdd-breakglass-exec  (IAM Role)
  AssumeRole 조건: aws:MultiFactorAuthPresent = true
  세션 최대: 1시간
  허용: ecs:ExecuteCommand
    조건: aws:ResourceTag/breakglass = "allowed"
  기록: CloudTrail + Exec 세션 로그
        → /ecsdd/ecs-exec-audit (KMS)
""", 13)
text(s, Inches(7.3), T, Inches(5.5), Inches(4.8), [
    "**절차",
    "- 1. 장애 티켓 + 승인",
    "- 2. 대상 서비스에 breakglass=allowed 태그 + Exec 활성 (변경 이력)",
    "- 3. MFA 로 역할 전환 (1시간)",
    "- 4. 세션 명령·출력이 로그 그룹에 기록",
    "- 5. 종료 후 태그 제거, Exec 비활성, 사후 검토",
    "",
    "**사용 0건도 증적이다",
], 15)
notes(s, """
[break-glass — 5분]
완전히 막으면 운영팀이 반발합니다. "장애 때 들어가서 봐야 한다." 그 요구를 '감사되는 비상구'로 받아 줍니다.

조건이 세 겹입니다. MFA 필수, 세션 1시간, 그리고 breakglass=allowed 태그가 붙은 리소스에만 Exec 허용.
태그를 붙이는 행위 자체가 CloudTrail 에 남고, 탐지 규칙(Exec 활성화)이 알림을 보냅니다.
ECS Exec 세션 로그는 클러스터 설정(logging OVERRIDE)으로 KMS 암호화된 로그 그룹에 명령과 출력이 남습니다.

단, 이 워크샵의 하드닝된 이미지는 셸이 없어서 break-glass 로 들어가도 할 수 있는 게 거의 없습니다.
현실적인 패턴: 비상시에는 디버그 사이드카(셸 있는 이미지)를 포함한 '디버그용 태스크 정의 리비전'을 배포합니다.
이것도 변경관리 기록이 남습니다.

ISMS-P 2.5.5(특수 권한 관리): 특수 권한을 '상시 보유'하지 않고 '필요할 때 승인받아 일시적으로' 쓰는 구조입니다.
심사에서 "지난 분기 break-glass 사용 내역"을 물으면 CloudTrail AssumeRole 이벤트를 보여 줍니다. 0건이면 0건이 증적입니다.
""")

# ====================================================================== Lab 04
section("04", "에어갭 공급망", "Pull through cache → 스캔 → 자동 승격 → 승인 저장소 · 반입 기록", """
[Lab 04 섹션 — 40분]
NAT 가 없으니 Docker Hub 나 public.ecr.aws 에서 직접 받을 수 없습니다. 그렇다면 Fluent Bit 같은 외부 이미지는 어떻게 쓸까요?
""")

s = new("외부 이미지 반입 파이프라인", "LAB 04", isms=["2.6.7", "2.11.2"])
code(s, L, T, CW, Inches(2.5), """
 public.ecr.aws/aws-observability/aws-for-fluent-bit:stable
     │  (1) Pull through cache: ingest/aws-observability/aws-for-fluent-bit   [MUTABLE, 30일 lifecycle]
     ▼
 (2) ECR 스캔 (BASIC: on push / ENHANCED: Inspector)  ──▶  EventBridge "Scan COMPLETE"
     ▼
 (3) CodeBuild promoter: index 의 플랫폼별 CRITICAL/HIGH 최대값 ≤ 한도?
     ├─ yes → crane copy (index 전체) → approved/aws-observability/aws-for-fluent-bit:stable [IMMUTABLE, KMS]
     └─ no  → REJECTED 기록
 (4) 승인/거부 기록 JSON → S3 (누가, 언제, 어떤 다이제스트, 취약점 수)
""", 12)
table(s, L, Inches(4.35), CW, [
    ["실측", "결과"],
    ["fluent-bit:stable (한도 HIGH 5)", "REJECTED — 플랫폼당 HIGH 10"],
    ["fluent-bit:stable (한도 HIGH 10, 기본)", "APPROVED — approved/ 에 manifest list + 2 플랫폼"],
], col_w=[4, 7], size=14)
notes(s, """
[반입 파이프라인 — 8분]
기존 망분리 환경의 '반입 절차'(USB, 반입 승인서)를 자동화한 것입니다.

(1) 풀스루 캐시: 앱이 ingest/... 경로로 pull 하면 ECR 이 대신 public.ecr.aws 에서 받아 옵니다.
    VPC 에는 인터넷이 없지만, ECR 서비스가 받아 오는 것이므로 동작합니다.
    여기서 생기는 저장소는 '반입 대기실'입니다. 앱은 이 경로를 직접 쓰면 안 됩니다(실행 역할에 ingest/ 권한 없음).

(2) 스캔: 레지스트리 스캔 규칙을 ingest/*, approved/*, ecsdd/* 에 걸었습니다. 기본은 BASIC 입니다(계정 전체 설정이라 최소 변경).

(3) 승격기: 스캔 완료 이벤트로 CodeBuild 가 돕니다. 멀티 아키라서 index 를 풀고, 플랫폼별 최대값으로 판단합니다.
    처음엔 플랫폼 수치를 '합산'해서 HIGH 20 으로 거부했는데, 한 번 실행되는 것은 플랫폼 하나이므로 최대값이 맞습니다.
    승인되면 crane 으로 index 전체(attestation 포함)를 approved/ 로 복사합니다. 다이제스트가 그대로 보존됩니다.

(4) 기록: S3 에 JSON 으로 남습니다. ISMS-P 2.6.7 의 '반입 승인 기록'이 됩니다.

실측: 실제 fluent-bit:stable 은 플랫폼당 HIGH 10 건이 있었습니다. 한도를 5로 두면 거부되고(-c ingestMaxHigh=5),
기본 10이면 승인됩니다. 한도를 얼마로 할지는 조직의 위험 수용 결정입니다. 이 숫자를 정하는 회의록이 위험평가 증적입니다.
""")

s = new("반입 파이프라인에서 실제로 겪은 함정", "LAB 04")
table(s, L, T, CW, [
    ["증상", "실제 원인", "해결"],
    ["PTC pull 이 'not found'", "생성 템플릿에 resourceTags 를 넣었는데 customRoleArn 없음 → 서비스 역할이 CreateRepository 태깅 AccessDenied",
     "resourceTags 제거 (또는 커스텀 역할). CloudTrail 에서 진짜 오류 확인"],
    ["CodeBuild 의 if 문이 문법 오류", "buildspec 의 commands 는 줄마다 별도 셸", "여러 줄 스크립트를 하나의 command 로"],
    ["이미지 전체를 한 플랫폼으로 판단", "index 대신 manifest 이벤트만 봄", "이벤트 다이제스트의 부모 index 를 찾아 플랫폼별 판단"],
    ["플랫폼 하나만 스캔 완료 상태에서 승격", "스캔은 플랫폼별로 따로 끝남", "미완료 플랫폼이 있으면 다음 이벤트까지 대기"],
], col_w=[2.6, 5, 4], size=13, row_h=0.8)
notes(s, """
[함정 — 5분]
이 표는 직접 배포하면서 겪은 것들입니다. 특히 첫 줄은 꼭 기억하세요.

풀스루 캐시가 "이미지를 찾을 수 없다"고 하는데, 실제 원인은 저장소 생성 템플릿의 resourceTags 였습니다.
템플릿에 태그를 넣으면 ECR 이 저장소를 만들 때 태그도 붙여야 하는데, 기본 서비스 역할(AWSServiceRoleForECRTemplate)은
태깅 권한이 없어서 CreateRepository 가 AccessDenied 로 실패합니다. 그런데 클라이언트에는 'not found'로 보입니다.
CloudTrail 에서 CreateRepository 이벤트의 errorCode 를 봐야 진짜 원인이 보입니다.
교훈: 관리형 서비스가 내부에서 부르는 API 의 실패는 CloudTrail 에 있습니다.

CodeBuild buildspec: phases.build.commands 의 각 항목은 별도 셸에서 실행됩니다(변수도 이어지지 않는 경우가 있음).
if/then/fi 를 여러 줄 항목으로 나누면 문법 오류가 납니다. 하나의 블록 스칼라로 합쳤습니다.

나머지 두 줄은 앞에서 본 image index 문제의 변형입니다. 스캔 완료 이벤트는 플랫폼 manifest 마다 따로 옵니다.
첫 이벤트에서 바로 승격하면 아직 스캔 안 된 플랫폼이 섞입니다. 모든 플랫폼이 COMPLETE 일 때만 판단합니다.
""")

s = new("실측 화면: 승인 저장소와 승격 이력", "LAB 04")
image(s, "console-ecr-images.png", L, T, w=Inches(6.0))
image(s, "console-codebuild-promoter.png", Inches(6.8), T, w=Inches(6.0))
text(s, L, Inches(5.6), CW, Inches(0.8), [
    "왼쪽: approved/aws-observability/aws-for-fluent-bit — Image Index(stable) + 플랫폼 이미지 2개, IMMUTABLE·KMS",
    "오른쪽: 승격기 빌드 이력 — 실패 2건(한도 5, 스크립트 버그) 뒤 성공. 실패도 기록으로 남는다",
], 13, MUTED)
notes(s, """
[실측 화면 — 2분]
왼쪽은 승인 저장소입니다. 태그 stable 은 Image Index 를 가리키고, 그 아래 플랫폼 manifest 두 개가 태그 없이 있습니다.
crane 으로 index 전체를 복사했기 때문에 원본과 다이제스트가 같습니다. 서명이나 SBOM 검증을 원본 기준으로 그대로 할 수 있다는 뜻입니다.

오른쪽은 승격기 CodeBuild 빌드 이력입니다. 실패한 빌드가 보이는데, 하나는 한도를 HIGH 5 로 낮춰 일부러 거부시킨 것이고
하나는 buildspec 의 여러 줄 if 문 버그였습니다. 거부도 S3 에 REJECTED 기록으로 남습니다.
"반입 거부 이력"도 심사에서는 통제가 동작한다는 증거입니다.

스크린샷의 계정 번호와 계정 이름은 마스킹했습니다(tools/screenshots/capture_console.py).
""")

# ====================================================================== Lab 05
section("05", "서비스 간 통신", "Service Connect 내부 · SG 참조로 기본 차단 · Lattice / ALB / NLB 선택", """
[Lab 05 섹션 — 30분]
""")

s = new("Service Connect: 태스크 안에서 일어나는 일", "LAB 05", isms=["2.6.1", "2.6.4"])
code(s, L, T, Inches(7.2), Inches(3.0), """
 api 태스크                              backend 태스크
 app → http://backend:8080              Envoy ──▶ app:8080
   │  /etc/hosts: backend=127.255.0.x     ▲
   ▼                                      │
 Envoy (ecs-service-connect-agent) ──────┘
   outlier detection · 재시도 · 지표
""", 13)
table(s, L, Inches(4.8), Inches(7.2), [
    ["실측 (api → backend 10회)", "값"],
    ["분산", "backend 태스크 2개 (2b, 2c) 에 교대로"],
    ["지연", "첫 호출 37–39 ms, 이후 2–5 ms"],
], col_w=[3, 4], size=13)
text(s, Inches(8.1), T, Inches(4.7), Inches(5), [
    "**SG 로 east-west 기본 차단",
    "- backend 인바운드: api SG 만 (IP 아님)",
    "- ALB → backend 직접 경로 없음",
    "- 태스크 egress: VPC 443 / VPC 8080 / S3 PL 만",
    "",
    "**선택 기준",
    "- ECS 끼리: Service Connect",
    "- 이기종·다계정: VPC Lattice",
    "- App Mesh: 2026-09-30 지원 종료",
], 15)
notes(s, """
[Service Connect — 7분]
Service Connect 를 켜면 ECS 가 태스크에 Envoy 프록시 컨테이너를 넣고, /etc/hosts 에 backend 를 루프백 주소로 등록합니다.
앱은 http://backend:8080 을 부르지만 실제로는 같은 태스크의 Envoy 가 받아서 backend 태스크 중 하나로 보냅니다.
엔드포인트 목록은 DNS 가 아니라 ECS 가 프록시에 직접 밀어 넣습니다. DNS TTL 때문에 죽은 IP 로 보내는 문제가 없습니다.

실측: 10번 호출하니 backend 태스크 두 개(서로 다른 AZ)로 교대로 갔습니다. 첫 호출만 37ms(연결 수립), 이후 2~5ms.

보안 그룹: awsvpc 에서는 태스크마다 ENI 와 SG 가 있습니다. backend SG 는 api SG 에서 오는 8080 만 허용합니다.
IP 가 아니라 SG ID 참조이므로 태스크가 몇 개든, IP 가 어떻게 바뀌든 규칙이 유지됩니다.
ISMS-P 2.6.4 DB 접근 통제의 "접근 가능한 IP 제한"을 컨테이너 환경에서 그대로 만족시키는 방법입니다.

주의: Envoy 컨테이너도 태스크 CPU/메모리를 씁니다. Lab 06 측정에서 컨테이너 시작 구간이 24~38초였는데, 상당 부분이
Service Connect 프록시가 준비되기를 기다리는 시간입니다. 작은 태스크에서는 비중이 큽니다.

App Mesh 는 2026년 9월 30일에 지원이 종료되었습니다. 아직 쓰는 조직은 Service Connect 나 VPC Lattice 로 옮겨야 합니다.
""")

# ====================================================================== Lab 06
section("06", "대규모 트래픽", "스케일아웃 지연 분해 · 3단 오토스케일링 · 그레이스풀 셧다운 · 한도", """
[Lab 06 섹션 — 60분]
가장 긴 Lab 입니다. 부하 테스트 시간을 넉넉히 잡으세요.
""")

s = new("태스크 하나가 트래픽을 받기까지 — 실측", "LAB 06")
table(s, L, T, CW, [
    ["task", "AZ", "provision + ENI", "image pull", "container start", "total"],
    ["api 1547…", "2b", "24.5 s", "1.6 s", "38.7 s", "64.8 s"],
    ["api 50ba…", "2c", "23.3 s", "1.7 s", "24.0 s", "49.0 s"],
    ["api e5b8…", "2a", "25.8 s", "1.6 s", "30.5 s", "57.8 s"],
    ["backend 3c6f…", "2c", "25.4 s", "1.5 s", "28.2 s", "55.2 s"],
    ["backend 945e…", "2b", "29.9 s", "1.5 s", "35.0 s", "66.4 s"],
], col_w=[2, 1, 2, 1.6, 2, 1.4], size=14)
callout(s, L, Inches(4.6), Inches(5.8), Inches(1.7), "이미지는 이미 충분히 작다",
        ["4 MB 이미지의 pull 은 1.6 s. 남은 시간은 ENI(≈25 s)와 컨테이너 시작(Service Connect 프록시 준비 포함)"], GREEN)
callout(s, Inches(6.7), Inches(4.6), Inches(6.0), Inches(1.7), "+ 지표·알람 지연",
        ["타깃 추적 scale-out 알람 = 3 데이터포인트 ≈ 3분. 그다음에 이 표의 1분이 더해진다 → 예측/스케줄 스케일링"], ORANGE)
notes(s, """
[스케일아웃 분해 — 8분]
measure-startup.sh 의 실측입니다. 태스크의 createdAt, pullStartedAt, pullStoppedAt, startedAt 타임스탬프 차이입니다.

provision + ENI 약 25초: Fargate 용량 확보와 ENI 생성·연결입니다. 사용자가 줄일 수 있는 여지는 거의 없습니다.
image pull 1.6초: 4MB 이미지라서 거의 무시할 수준입니다. 310MB 이미지로 같은 측정을 해 보면 이 구간이 크게 늘어납니다.
  (각자 해 보세요: -c imageTag=insecure 로 배포하거나 InsecureDemo 서비스의 태스크로 측정)
container start 24~38초: pullStoppedAt 부터 startedAt 까지. Service Connect 프록시 컨테이너가 먼저 healthy 가 되어야 앱이 시작합니다.

여기에 ALB 헬스체크(10초 × 2 = 20초)가 더해져야 실제로 트래픽을 받습니다. 그리고 그 전에 알람 평가가 약 3분.
즉, 트래픽이 튄 순간부터 새 태스크가 요청을 받기까지 4~5분입니다.

결론: 스케일아웃은 '반응'으로는 늦습니다. 그래서
 1) minCapacity 를 '평균'이 아니라 '반응 시간 동안의 순간 피크'로 잡고,
 2) 예정된 피크는 스케줄 스케일링,
 3) 반복되는 피크는 예측 스케일링으로 '미리' 늘립니다.
OrderServ 사례는 대형 이미지로 healthy 까지 5~7분이 걸려서 EC2 Warm Pool 로 옮겼습니다. 이미지 크기가 아키텍처 결정을 바꾼 예입니다.
""")

s = new("오토스케일링 3단 설계", "LAB 06")
table(s, L, T, Inches(7.4), [
    ["단", "정책", "역할"],
    ["①", "타깃 추적 CPU 55%", "모든 부하 패턴의 안전망"],
    ["②", "타깃 추적: ALB 요청 수 ÷ 실행 태스크 수 (metric math)", "요청 증가에 CPU 보다 먼저 반응"],
    ["③", "예측 스케일링 (ForecastOnly → ForecastAndScale)", "매일 반복 피크를 미리"],
], col_w=[0.6, 4.2, 2.6], size=13, row_h=0.6)
code(s, L, Inches(4.3), Inches(7.4), Inches(1.9), """
{ id: 'req',   ... RequestCount (LoadBalancer 차원) Sum },
{ id: 'tasks', ... RunningTaskCount (Cluster, Service) },
{ id: 'rpt',   expression: 'IF(tasks > 0, req / tasks, req)' }
// ✗ 'req / MAX([tasks, 1])'  → 배포 시 Unsupported operand
""", 12)
callout(s, Inches(8.3), T, Inches(4.4), Inches(2.6), "타깃 그룹 차원 지표의 함정",
        ["타깃 그룹 차원 지표. 블루/그린이 끝나면 트래픽이 green TG 로 가는데 정책은 blue TG 를 봄 → 지표 0 → 스케일인"], RED)
callout(s, Inches(8.3), Inches(4.3), Inches(4.4), Inches(1.9), "실측: 3 → 7 → 17",
        ["첫 반응 6분. 이후 분모(태스크 수) 지연으로 과잉 확장 → scale-out 쿨다운 240s"], BLUE)
notes(s, """
[3단 오토스케일링 — 7분]
① CPU 는 안전망입니다. 55% 는 낮아 보이지만, 반응 시간(약 4분) 동안 늘어날 부하를 받을 여유입니다.

② 요청 수 기반이 핵심입니다. I/O 대기가 많은 API 는 요청이 두 배가 돼도 CPU 는 조금만 오릅니다. 요청 수가 더 빠른 신호입니다.
   그런데 미리 정의된 ALBRequestCountPerTarget 은 타깃 그룹 차원이라 블루/그린과 충돌합니다.
   배포가 끝나면 트래픽은 green TG 로 가는데 정책은 처음 지정한 blue TG 를 보고 있으므로, 지표가 0 이 되어 스케일인됩니다.
   피크 중에 배포하면 사고가 납니다.
   그래서 ALB 전체 RequestCount 를 Container Insights 의 RunningTaskCount 로 나눈 값을 metric math 로 직접 계산합니다.

   실측 함정: 0으로 나누기를 피하려고 MAX([tasks, 1]) 을 썼는데 배포 시점에 실패했습니다.
   타깃 추적의 metric math 는 일부 함수만 지원합니다. IF 같은 스칼라 연산을 쓰세요. 합성 시점에 잡는 테스트를 넣었습니다.

실측(서울, 약 343 rps): 부하 시작 후 첫 스케일아웃까지 6분 7초 (3 → 7, 정확한 값).
   그런데 3분 뒤 7 → 17 로 과잉 확장했습니다. 분모인 Container Insights RunningTaskCount 가 1~3분 늦게 따라와서,
   타깃 추적이 "이미 늘린 용량 7 × 옛 태스크 수 3 으로 나눈 지표"로 다시 계산했기 때문입니다.
   조치: 이 정책의 scale-out 쿨다운을 30초 → 240초. 쿨다운 동안은 직전에 늘린 용량이 다음 계산에 포함됩니다.
   교훈: 직접 만든 비율 지표는 분자와 분모의 지연이 다르면 이중 계산이 생깁니다.

③ 예측 스케일링은 최소 24시간 이력이 필요합니다. 처음엔 ForecastOnly 로 두고 예측과 실제를 비교한 뒤에 켭니다.

실습: watch-scaling.sh 와 k6 spike.js 를 동시에 돌리고, describe-scaling-activities 의 Description 에서
어느 정책이 먼저 발동했는지 확인합니다.
""")

s = new("그레이스풀 셧다운과 502", "LAB 06")
code(s, L, T, Inches(6.6), Inches(3.3), """
1. ECS: 태스크 DEACTIVATING → ALB deregister 시작
2. ALB: 새 요청 중단, 진행 중 연결 30s 유지
3. ECS: SIGTERM
4. 앱: /healthz 503 → 5s 대기 → 진행 중 요청 완료
5. ECS: stopTimeout(45s) 넘으면 SIGKILL
""", 14)
table(s, Inches(7.5), T, Inches(5.2), [
    ["설정", "값", "관계"],
    ["deregistration_delay", "30s", "최장 요청보다 길게"],
    ["PRE_STOP_DELAY", "5s", "엔드포인트 갱신 시간"],
    ["SHUTDOWN_TIMEOUT", "30s", "< stopTimeout"],
    ["stopTimeout", "45s", "Fargate 최대 120s"],
    ["HTTP IdleTimeout", "75s", "> ALB idle 60s"],
], col_w=[2.2, 0.9, 2.1], size=13)
callout(s, L, Inches(5.1), CW, Inches(1.2), "502 의 가장 흔한 원인: keep-alive 역전",
        ["앱 keep-alive < ALB idle timeout(60s) 이면 앱이 막 닫은 연결로 ALB 가 요청 → 502. Node 기본 5s, Gunicorn 기본 2s"], RED)
notes(s, """
[그레이스풀 셧다운 — 7분]
태스크가 내려가는 순간은 많습니다: 스케일인, 배포, Spot 회수, AZ 리밸런싱, FIS 실험.
이 순간에 요청을 잃지 않으려면 표의 다섯 값이 서로 맞아야 합니다.

로컬에서 검증한 내용: docker stop 을 보내면 /healthz 가 즉시 503 으로 바뀌고 5초 뒤에 깔끔하게 종료됩니다.

deregistration_delay 기본값 300초는 배포와 스케일인을 5분씩 늦춥니다. 최장 정상 요청 시간보다 조금 길게 잡으세요.

502 의 가장 흔한 원인은 keep-alive 타임아웃 역전입니다. ALB 는 타깃과의 연결을 재사용하는데, 앱이 먼저 연결을 닫으면
ALB 가 막 닫힌 연결에 요청을 보내고 502 를 받습니다. 트래픽이 많을수록 자주 납니다.
Node.js 의 server.keepAliveTimeout 기본값은 5초, Gunicorn --keep-alive 는 2초입니다. 둘 다 ALB 60초보다 짧습니다.
"간헐적 502" 문의의 대부분이 이것입니다. 앱의 idle timeout 을 ALB 보다 길게(이 앱은 75초) 두세요.

확인 실험: 부하를 거는 중에 backend 를 force-new-deployment 하고 오류가 0 인지 봅니다.
""")

# ====================================================================== Lab 07
section("07", "무중단 배포", "ECS 네이티브 Blue/Green · Canary · Linear · 라이프사이클 훅 · 알람 롤백", """
[Lab 07 섹션 — 45분]
""")

s = new("ECS 네이티브 Blue/Green 수명주기와 훅", "LAB 07", isms=["2.9.1"])
code(s, L, T, Inches(7.4), Inches(4.7), """
RECONCILE_SERVICE
PRE_SCALE_UP            ◀ 훅: image_gate  (스캔 결과, Critical → FAILED)
SCALE_UP                  green 태스크 기동
POST_SCALE_UP
TEST_TRAFFIC_SHIFT        :8080 → green
POST_TEST_TRAFFIC_SHIFT ◀ 훅: smoke_test  (:8080 30회, 오류 0)
PRODUCTION_TRAFFIC_SHIFT  :80 → green (전체 / 10% / 25%씩)
POST_PRODUCTION_TRAFFIC_SHIFT
BAKE_TIME                 알람 감시 (5xx > 5%) → 즉시 롤백
CLEAN_UP                  blue 종료
""", 11)
table(s, Inches(8.3), T, Inches(4.4), [
    ["롤백 트리거", "운영 영향"],
    ["훅 FAILED", "0 (운영 전환 전)"],
    ["배포 알람 (bake)", "수 초 (리스너만 되돌림)"],
    ["circuit breaker", "태스크가 못 뜰 때"],
], col_w=[2, 2.4], size=13)
text(s, Inches(8.3), Inches(3.6), Inches(4.4), Inches(2.6), [
    "**CodeDeploy 불필요",
    "- deploymentController = ECS 그대로",
    "- strategy 만 BLUE_GREEN / CANARY / LINEAR",
    "- bake 동안 blue 가 살아 있음 → 롤백이 즉시",
], 14)
notes(s, """
[네이티브 BG — 8분]
예전에는 ECS 블루/그린에 CodeDeploy 가 필요했습니다. 지금은 ECS 배포 컨트롤러 그대로 전략만 바꾸면 됩니다.

수명주기를 위에서부터 따라갑니다. 훅은 원하는 단계에 Lambda 를 붙이는 것이고, SUCCEEDED/FAILED/IN_PROGRESS 를 돌려줍니다.
IN_PROGRESS + callBackDelay 를 쓰면 몇 분짜리 검증도 할 수 있습니다(스캔이 아직 진행 중일 때 게이트가 이렇게 기다립니다).

이 워크샵의 훅 두 개:
 - PRE_SCALE_UP image_gate: green 태스크를 하나도 띄우기 전에, 배포할 이미지 다이제스트의 스캔 결과를 봅니다.
 - POST_TEST_TRAFFIC_SHIFT smoke_test: 테스트 리스너로 30번 호출해서 오류가 하나라도 있으면 FAILED.

롤백 경로가 세 개입니다. 훅에서 막히면 운영 트래픽은 한 번도 green 을 보지 않습니다.
bake 중 알람이 울리면 blue 태스크가 아직 살아 있으므로 리스너 가중치만 되돌립니다. 수 초입니다.
롤링 배포의 롤백이 "이전 버전 태스크를 다시 띄우는 것(수 분)"인 것과 대비됩니다.

TVING 사례: 블루/그린 전환으로 롤백 시간을 1시간에서 1~2분으로 줄였습니다.
""")

s = new("실측 함정: 배포가 계속 실패했던 이유", "LAB 07")
table(s, L, T, CW, [
    ["증상", "원인", "해결"],
    ["BLUE_GREEN 첫 생성 시 'No rollback candidate was found'",
     "태스크 정의는 실행 역할 ARN 만 참조 → 역할 DefaultPolicy(시크릿 권한) 생성 전에 첫 태스크 기동 → AccessDenied. 롤백할 이전 리비전 없음",
     "service.node.addDependency(executionRole) + 회귀 테스트"],
    ["1을 고쳐도 같은 오류, api 태스크 0개", "훅 호출 역할(CDK 지연 생성)의 Invoke 정책이 서비스보다 늦게 생성 + 게이트 권한 누락",
     "훅 역할을 직접 만들어 role: 로 전달, 서비스가 의존"],
    ["모든 배포가 PRE_SCALE_UP 에서 FAILED", "PRE_SCALE_UP 시점엔 serviceRevision.containerImages = null (다이제스트 해석 전) → 확인할 이미지 0개 → fail closed",
     "태스크 정의 이미지를 읽어 ECR 에서 태그→다이제스트 직접 해석"],
    ["index 다이제스트 → ScanNotFoundException", "스캔은 플랫폼 manifest 단위", "index 를 풀어 플랫폼별 확인"],
    ["훅 롤백인데 CloudFormation 은 UPDATE_FAILED", "CFN 은 ECS 롤백을 실패로 봄 → 스택도 롤백", "정상 동작. statusReason 으로 원인 확인"],
    ["다음 업데이트가 'IAM trust relationship misconfigured' 로 멈춤", "스택 롤백이 새로 만든 ECS 인프라 역할(GreenRole)을 삭제, 서비스 리비전은 그 ARN 참조",
     "업데이트 취소 → 스택 삭제 → BLUE_GREEN 으로 재생성"],
], col_w=[3, 5.4, 3.4], size=11, row_h=0.62)
notes(s, """
[실측 함정 — 8분]
솔직하게 말씀드리면, 이 워크샵을 만들면서 블루/그린 스택 생성이 여러 번 실패했습니다. 그 원인들이 이 표입니다.
운영에서 똑같이 겪을 수 있는 것들이라 그대로 교재에 넣었습니다.

1) 첫 생성 실패: 에러 메시지는 "No rollback candidate was found to run the rollback" 뿐이었습니다.
   스택이 롤백되면서 훅 Lambda 로그까지 지워져서 원인을 찾기 어려웠습니다.
   그래서 ROLLING 으로 먼저 만들고 중지된 태스크를 봤더니 stoppedReason 에 secretsmanager:GetSecretValue AccessDenied 가 있었습니다.
   CloudFormation 은 태스크 정의 → 실행 역할(Role) 의존성은 알지만, 역할에 붙는 DefaultPolicy(별도 리소스)는 모릅니다.
   그래서 서비스가 정책보다 먼저 만들어질 수 있습니다. ROLLING 에서는 재시도로 결국 성공하지만,
   BLUE_GREEN 은 첫 배포가 실패하면 되돌릴 리비전이 없어서 스택이 실패합니다.
   교훈: 훅 Lambda 로그 그룹은 이름을 고정하고 스택 밖에서도 남게 두세요. 디버깅의 시작이 로그입니다.
   1을 고친 뒤에도 같은 오류가 났습니다. 이번에는 api 태스크가 하나도 뜨지 않았습니다 = 스케일업 전, PRE_SCALE_UP 훅에서 실패.
   CDK 의 DeploymentLifecycleLambdaTarget 은 ECS 가 Lambda 를 호출할 역할을 합성 직전에 만들고 서비스와 의존성을 걸지 않습니다.
   같은 종류의 경합입니다. 역할을 직접 만들어 넘기고 서비스가 그 역할에 의존하게 했습니다.
   "역할 ARN 은 참조하지만 그 역할의 정책은 모른다"는 CloudFormation 의 성질이 세 번 반복된 셈입니다.

2) 게이트가 모든 배포를 막음: PRE_SCALE_UP 에서는 ECS 가 아직 태그를 다이제스트로 해석하기 전이라 containerImages 가 null 입니다.
   게이트는 "확인할 것이 없음 → 판단 불가 → FAILED" 로 정확히 설계대로 동작했습니다. fail closed 가 일한 것입니다.
   해결은 태스크 정의의 이미지를 읽고 ECR DescribeImages 로 직접 해석하는 것입니다. 저장소가 IMMUTABLE 이므로 같은 값입니다.

3) 앞에서 본 image index 문제입니다.

4) 훅이 FAILED 를 돌려 ECS 는 깔끔하게 롤백했는데 CloudFormation 은 UPDATE_FAILED 가 됩니다. 파이프라인에서 빨간불이 정상입니다.

5) 4번의 후폭풍입니다. ROLLING 서비스를 BLUE_GREEN 으로 바꾸는 첫 업데이트에서 CDK 는 ECS 인프라 역할(리스너 규칙을 바꾸는 역할)을 새로 만듭니다.
   업데이트가 실패해 스택이 롤백되면 이 역할이 삭제되는데, ECS 가 롤백해 둔 서비스 리비전은 여전히 그 역할 ARN 을 가리킵니다.
   다음 업데이트는 "IAM trust relationship has been misconfigured" 이벤트를 내며 멈춥니다.
   가장 확실한 복구는 업데이트 취소 → 스택 삭제 → 처음부터 BLUE_GREEN 으로 생성입니다.
   교훈: 배포 전략 전환 같은 큰 변경은 실패했을 때의 롤백 경로까지 스테이징에서 먼저 연습하세요.
""")

s = new("실습: 트래픽 분포를 눈으로 본다", "LAB 07")
image(s, "app-dashboard-bluegreen.png" if (IMG / "app-dashboard-bluegreen.png").exists() else "app-dashboard.png",
      L, T, w=Inches(7.6))
text(s, Inches(8.5), T, Inches(4.3), Inches(5), [
    "**시나리오",
    "- 3.1 정상 v2/green — BG 전 단계 통과",
    "- 3.2 불량 (30% 실패) — 스모크 테스트에서 차단, 운영 영향 0",
    "- 3.3 Canary + 8% 실패 — bake 중 알람 롤백",
    "- 3.4 Linear — 25% 씩 2분마다",
    "",
    "**관찰",
    "- 대시보드 분포 바 (250ms 폴링)",
    "- watch-deployment.sh 의 단계",
    "- 훅 Lambda 로그의 verdict",
], 15)
notes(s, """
[실습 안내 — 실습 시간 25분]
브라우저로 ALB 주소를 열면 앱 대시보드가 나옵니다. 250ms 마다 /api/chain 을 호출해서 어떤 버전·색상이 응답했는지 분포 바로 보여 줍니다.
외부 CDN 을 쓰지 않는 단일 HTML 이라 egress 없는 환경에서도 동작합니다.

3.1 정상 릴리스: deploy.sh good v2 green. watch-deployment.sh 로 단계가 순서대로 지나가는지 봅니다.
    BLUE_GREEN 은 운영 전환이 한 번에 일어나므로 분포 바가 blue → green 으로 한 번에 바뀝니다.
    테스트 리스너(:8080)를 curl 하면 운영보다 먼저 green 이 보입니다.

3.2 불량 릴리스: deploy.sh bad v1 blue 0.3. 스모크 테스트가 30번 중 오류를 찾아 FAILED. 운영 분포 바는 한 번도 바뀌지 않습니다.
    이게 "운영 영향 0인 롤백"입니다.

3.3 Canary + 낮은 실패율: 8% 실패면 스모크 30회를 모두 통과할 확률이 0.92^30 ≈ 8% 입니다. 대부분은 3.2처럼 스모크에서 막힙니다.
    통과하는 경우 운영 10% 가 green 으로 가고, 부하를 걸어야 5xx 알람이 평가되어 bake 중 자동 롤백됩니다.
    "스모크 테스트는 확률적 필터"라는 것, 그래서 알람 롤백이 2차 방어선이라는 점을 강조하세요.

3.4 Linear: 25%씩 2분마다. 대시보드에서 계단 모양을 봅니다.
""")

s = new("실측 화면: ECS 콘솔의 배포 타임라인", "LAB 07")
image(s, "console-ecs-deployments.png", L, T, w=Inches(8.2))
text(s, Inches(9.0), T, Inches(3.8), Inches(5), [
    "**실측 (BLUE_GREEN v1 → v2)",
    "- 19:12:48 시작, 게이트 SUCCEEDED",
    "- 19:15:14 테스트 리스너 → green",
    "- 19:15:41 스모크 통과 → 운영 전환",
    "- 19:20:59 bake 5분 → 완료",
    "",
    "**불량 릴리스 (30% 실패)",
    "- 스모크 9/30 오류 → FAILED",
    "- 운영은 한 번도 불량 버전을 받지 않음",
], 14)
notes(s, """
[배포 타임라인 — 3분]
ECS 콘솔의 서비스 → 배포 탭입니다. 그린 태스크 확장, 테스트 트래픽 이동, 프로덕션 트래픽 이동, 베이크, 블루 종료가 단계별로 보입니다.
오른쪽 모니터링에는 회로 차단기와 배포 알람 상태가 같이 나옵니다.

오른쪽 숫자는 실제 배포 기록입니다. 테스트 리스너가 먼저 green 으로 바뀌고, 27초 뒤(스모크 테스트 30회) 운영이 바뀌었습니다.
불량 릴리스(요청 30% 실패)는 스모크 테스트에서 9건 오류로 FAILED 가 되어 롤백됐고, 그동안 운영 리스너는 한 번도 불량 버전을 돌려주지 않았습니다.
단, 대시보드의 ALB 5xx 비율은 그 분에 28% 로 튀었습니다. ALB 전체 지표라 테스트 리스너 오류가 섞이기 때문입니다(Lab 07 함정 6).
""")

# ====================================================================== Lab 08–09
section("08–09", "관측성 · GameDay", "들어가지 않고 진단한다 · FIS 로 정말 버티는지 확인한다", """
[Lab 08–09 섹션 — 55분]
""")

s = new("관측성: 로그인을 막았으니 밖에서 본다", "LAB 08", isms=["2.9.4", "2.9.5"])
table(s, L, T, Inches(6.6), [
    ["신호", "구현"],
    ["지표", "ALB, Container Insights enhanced, Service Connect 프록시"],
    ["로그", "JSON 접속 로그: user, client_ip, path, status, duration, version, color, task_id, az"],
    ["이벤트", "서비스 이벤트, 태스크 상태 변경, 배포 수명주기"],
], col_w=[1.2, 5.4], size=13, row_h=0.7)
code(s, L, Inches(4.5), Inches(6.6), Inches(1.8), """
filter msg = "access" and status >= 500
| stats count(*) as errors by task_id, version, az
| sort errors desc
""", 13)
image(s, "console-cloudwatch-dashboard.png", Inches(7.5), T, w=Inches(5.2))
notes(s, """
[관측성 — 8분]
Lab 03 에서 컨테이너에 들어가는 길을 막았습니다. 대가는 "들어가서 보는" 디버깅을 못 한다는 것입니다.
그래서 관측성이 선택이 아니라 필수가 됩니다.

핵심은 로그 한 줄에 version, color, task_id, az 를 넣는 것입니다. 그래야 "새 버전에서만", "특정 AZ 에서만" 같은 질문에
쿼리 하나로 답할 수 있습니다. 화면의 쿼리가 CDK 가 만든 저장된 쿼리 ecsdd/5xx-by-task 입니다.

접속기록(ISMS-P 2.9.4): 저장된 쿼리 ecsdd/접속기록-ISMS-P-2.9.4 가 누가/언제/어디서/무엇을 을 뽑습니다.
단, '처리한 정보주체'와 '수행 업무'는 앱만 알 수 있습니다. 플랫폼이 대신 채워 줄 수 없으므로 앱 로깅 요구사항에 명시해야 합니다.

로그 드라이버: non-blocking + 25MiB 버퍼. 가용성을 우선합니다. 버퍼가 넘치면 로그를 버립니다.
유실되면 안 되는 로그(접속기록)는 FireLens + 파일 버퍼, 또는 앱이 직접 Firehose 로 보내는 방식을 씁니다.
FireLens 사이드카 이미지는 Lab 04 에서 승인한 approved/aws-observability/aws-for-fluent-bit:stable 입니다.

중지된 태스크 정보는 약 1시간 뒤 API 에서 사라집니다. 태스크 상태 변경 이벤트를 EventBridge 로 받아 보관하세요.
""")

s = new("GameDay: 가설 → 실험 → 관찰 → 조치", "LAB 09", isms=["2.11.5", "2.12"])
table(s, L, T, CW, [
    ["실험", "대상", "가설", "중지 조건"],
    ["StopApi30", "api 태스크 30% 종료", "5xx ≤ 1%, 2분 안에 desired 회복", "5xx 알람"],
    ["StopBackend50", "backend 50% 종료", "Service Connect 재시도·outlier 로 api 오류 거의 없음", "5xx 알람"],
    ["StopApiMass", "api 90% 종료", "스케일아웃이 따라잡음. 회복 시간 = 기동 시간 (Lab 06)", "5xx 알람"],
], col_w=[2, 2.4, 5.6, 1.6], size=13, row_h=0.6)
callout(s, L, Inches(4.3), Inches(8.1), Inches(1.9), "보안과 복원력의 긴장",
        ["네트워크 지연·CPU 부하 주입(aws:ecs:task-*)은 태스크에 SSM 에이전트 사이드카와 SSM 권한이 필요 → Lab 03 의 ssmmessages Deny 와 충돌.",
         "권장: 운영에서는 태스크 종료 실험만, 네트워크/CPU 실험은 스테이징 전용 태스크 정의에서. 결정은 위험평가로."], ISMS)
image(s, "console-fis-experiment.png", Inches(8.9), Inches(4.3), w=Inches(3.8))
notes(s, """
[GameDay — 8분]
지금까지 만든 장치들이 실제 장애에서 동작하는지 확인합니다. GameDay 의 형식이 중요합니다.
실험마다 가설을 먼저 적고, 중지 조건을 정하고, 결과가 가설과 달랐던 점과 조치 항목을 기록합니다.
이 기록이 ISMS-P 2.11.5(사고 대응 훈련)와 2.12(재해 복구 훈련)의 증적입니다.

중지 조건은 5xx 비율 알람입니다. 알람이 ALARM 이 되면 FIS 가 실험을 즉시 멈춥니다. 운영에서 실험하려면 필수입니다.

실측: StopApi30 을 ab 부하(약 240 rps) 중에 실행했고, 150초 동안 36,183 요청 중 연결 오류·비-2xx 가 0 이었습니다. p99 59ms.
오른쪽 아래가 그 실험의 FIS 콘솔 화면입니다. 중지 조건으로 ecsdd-api-5xx-rate 알람이 연결된 것을 보여 주세요.

StopApiMass 의 회복 시간은 Lab 06 에서 잰 기동 시간(약 1분) + ALB 헬스체크(20초) 근처가 나와야 합니다.
훨씬 길다면 어디서 막혔는지 measure-startup.sh 로 다시 분해합니다.

보안과 복원력이 부딪히는 지점: FIS 의 네트워크/CPU 장애 주입은 태스크 안에서 SSM 에이전트가 돌아야 합니다.
우리는 Lab 03 에서 태스크 역할의 ssmmessages 를 Deny 했습니다. 둘 다 가질 수는 없습니다.
이런 충돌을 문서로 남기고 위험평가에서 결정하는 것이 400 레벨의 답입니다.
""")

# ====================================================================== Lab 10
section("10", "최신 기능 총정리", "무엇이 바뀌었고, 언제 쓰는가", """
[Lab 10 섹션 — 30분, 설명 중심]
""")

s = new("최근 추가된 ECS 기능 — 문제 중심으로", "LAB 10")
table(s, L, T, CW, [
    ["기능", "풀어 주는 문제", "워크샵"],
    ["네이티브 BG / Canary / Linear + 훅", "CodeDeploy 없이 점진 배포·단계별 검증", "Lab 07"],
    ["ECS Managed Instances", "GPU·대형 인스턴스 + AWS 가 패치·교체, 호스트 접근 없음", "-c managedInstances=true"],
    ["ECS Express Mode", "이미지 하나로 ALB·도메인·스케일링까지", "설명"],
    ["Container Insights enhanced", "태스크·컨테이너 단위 지표, 재시작 횟수", "사용"],
    ["컨테이너 재시작 정책", "사이드카 하나 때문에 태스크 전체 재시작", "FireLens"],
    ["AZ 리밸런싱", "AZ 장애 후 태스크 쏠림", "사용"],
    ["version consistency", "같은 태그 → 다른 이미지가 섞임", "사용"],
    ["Fargate 스토리지 CMK · Exec 감사 로깅", "임시 스토리지·세션 기록 암호화", "사용"],
    ["EBS 볼륨 연결", "태스크별 대용량 블록 스토리지, 스냅샷 복원", "설명"],
    ["ECR 풀스루 캐시 · 생성 템플릿 · 관리형 서명", "외부 반입 통제, 푸시 시 자동 서명", "Lab 04"],
], col_w=[3.8, 5.6, 2.2], size=13, row_h=0.42)
notes(s, """
[최신 기능 — 10분]
기능 목록을 외우는 것보다 "어떤 문제를 풀어 주는가"로 기억하세요.

Managed Instances: Fargate 는 운영 부담이 없지만 GPU, 특정 인스턴스 패밀리, 높은 태스크 밀도가 안 됩니다.
EC2 는 다 되지만 AMI 패치와 호스트 접근 통제가 사용자 책임입니다. Managed Instances 는 그 중간으로,
AWS 가 인스턴스를 주기적으로 교체·패치하고 호스트 접근을 기본으로 막습니다. Lab 03 의 경로 ③(호스트 경유)이 사라집니다.
Ramp 는 GPU 추론을 여기로 옮겼고, 단일 AZ GPU 용량 부족 경험 때문에 다중 AZ + 유연한 인스턴스 요구사항을 씁니다.

Express Mode: 프로토타입이나 내부 도구에 좋습니다. 하지만 egress 없는 VPC, 하드닝된 태스크 정의, 배포 게이트가 필요하면
직접 구성하는 편이 맞습니다. Express Mode 가 만든 리소스도 일반 ECS 리소스이므로 린터와 증적 수집은 그대로 적용됩니다.

version consistency: 배포 시작 시 태그를 다이제스트로 한 번 고정합니다. IMMUTABLE ECR 과 함께 쓰면
"운영에서 정확히 무엇이 실행 중인가"에 다이제스트로 답할 수 있습니다. ISMS-P 자산 목록(1.2.1)의 기준이 됩니다.

도입 체크리스트: CloudFormation/CDK 지원(L2 인지 L1 인지), 리전 지원, CloudTrail 이벤트 이름, 그리고
Config 규칙이나 우리 EcsSecurityGuard 같은 정책이 새 필드를 이해하는지.
""")

# ====================================================================== Lab 11
section("11", "ISMS-P 매핑과 증적 자동화", "기존 심사 / 컨테이너에서 / 대체 통제 / 증적", """
[Lab 11 섹션 — 30분]
이 Lab 은 실무 참고 자료이며 법률·인증 자문이 아닙니다. 최종 판단은 인증기관과 내부 기준을 따르세요.
""")

s = new("기존 심사가 컨테이너에서 깨지는 지점", "LAB 11", isms=["ISMS-P"])
table(s, L, T, CW, [
    ["항목", "기존 심사", "컨테이너에서", "대체 통제 (이 워크샵)"],
    ["1.2.1 자산", "서버 목록", "태스크가 계속 바뀜", "서비스 + 태스크 정의 리비전 + 이미지 다이제스트"],
    ["2.6.2 시스템 접근", "서버 접속 통제·기록", "exec/SSM 으로 통제 밖 진입", "로그인 경로 4개 차단 + 탐지 + break-glass"],
    ["2.6.4 DB 접근", "IP 기반 방화벽", "IP 가 계속 바뀜", "SG 참조"],
    ["2.6.7 인터넷 통제", "망분리·반입 절차", "pull = 외부 코드 반입", "NAT 없음 + PTC → 스캔 → 승인 저장소"],
    ["2.9.1 변경관리", "변경 요청서", "하루 수십 번 배포", "IaC + 훅 게이트 + 알람 롤백"],
    ["2.9.4 로그", "서버 로그 보관", "태스크와 함께 사라짐", "CloudWatch Logs(KMS) + CloudTrail 무결성 + Object Lock"],
    ["2.10.9 악성코드", "백신 설치", "셸 없는 읽기 전용 컨테이너", "이미지 스캔 + GuardDuty 런타임 + read-only"],
    ["2.10.8 패치", "서버 패치 현황", "실행 중 컨테이너는 패치 안 함", "재빌드·재배포, 실행 중 이미지 기준 취약점"],
], col_w=[1.8, 2.2, 3, 4.8], size=12, row_h=0.5)
notes(s, """
[ISMS-P 매핑 — 10분]
기존 심사는 '서버'를 전제로 합니다. 서버 목록, 서버 계정, 서버 접속 기록, 서버 백신, 서버 패치.
컨테이너에서는 이 전제가 깨집니다. 그래서 통제의 '목적'은 그대로 두고 '수단'을 바꿔서 보여 줘야 합니다.

몇 개만 짚습니다.

1.2.1 자산: "서버 목록 주세요"에 엑셀을 내면 그 순간 틀린 목록입니다. 태스크는 몇 분마다 바뀝니다.
대신 서비스, 태스크 정의 리비전, 실행 중 이미지 다이제스트 목록을 냅니다. 그리고 "자산은 정의(IaC)와 실행 이력으로 관리한다"는 정책 문서.

2.6.2 접근: 운영자가 컨테이너에 들어가지 않는다는 원칙 자체가 통제입니다. 막은 경로 4개와 검증 스크립트 결과, break-glass 사용 기록을 냅니다.

2.10.9 악성코드: 가장 자주 나오는 질문입니다. "백신 어디 깔았어요?"
셸 없는 읽기 전용 컨테이너에는 백신을 설치할 수도 없고, 설치할 이유도 줄었습니다.
목적(감염 방지와 탐지)을 기준으로 이미지 스캔, GuardDuty 런타임 모니터링, 읽기 전용 루트로 대체했다는 '위험평가 결과'를 냅니다.
대체 통제는 위험평가 문서로 뒷받침될 때 인정받습니다. 이 점을 꼭 강조하세요.
""")

s = new("증적은 캡처가 아니라 날짜가 찍힌 자동 추출본", "LAB 11")
code(s, L, T, Inches(6.6), Inches(4.6), """
$ labs/11-isms-p/collect-evidence.sh
collecting → evidence/20261212-031500
[1.2.1] 자산: 클러스터·서비스·이미지(digest)
[2.5.x] 권한: 태스크/실행 역할, break-glass
[2.6.1] 네트워크: 서비스별 SG 규칙
[2.6.2] Exec 비활성 + 최근 Exec 시도
[2.6.7] 라우팅·엔드포인트·반입 승인 기록
[2.7.x] KMS 회전·키 정책
[2.9.1] 서비스 배포 이력
[2.9.4] 로그 보존·CloudTrail 무결성
[2.11.2] 실행 중 이미지의 스캔 결과
done → SUMMARY.md
""", 13)
text(s, Inches(7.5), T, Inches(5.3), Inches(5), [
    "**운영에서는",
    "- EventBridge Scheduler → CodeBuild 로 월 1회 실행",
    "- 결과를 Object Lock 버킷에 저장 → 위·변조 불가 근거",
    "- 조직: Config Aggregator, Security Hub, 조직 트레일",
    "",
    "**예외 관리",
    "- EcsSecurityGuard.exempt / lint --exempt 의 사유가 코드에 남음",
    "- 예외 목록을 분기마다 검토한 기록",
], 15)
notes(s, """
[증적 자동화 — 8분]
심사 준비 기간에 콘솔 화면을 캡처하는 데 몇 주씩 쓰는 경우가 많습니다. 캡처는 언제 찍었는지, 조작되지 않았는지 증명하기 어렵습니다.
collect-evidence.sh 는 항목 번호별로 JSON 을 뽑고 SUMMARY.md 에 판정(예: Exec 활성 서비스 0개, Critical 취약점이 있는 실행 중 이미지 0개)을 씁니다.

운영에서는 이 스크립트를 월 1회 CodeBuild 로 돌리고 결과를 Object Lock 버킷에 저장합니다.
그러면 "매월 같은 방식으로 자동 점검했고, 결과는 고칠 수 없는 저장소에 있다"가 됩니다. 캡처보다 훨씬 강한 증적입니다.

예외 관리: 하드닝 규칙의 예외는 코드에 사유와 함께 남습니다. 분기마다 예외 목록을 검토하고 그 기록을 남기면
'예외 관리 대장'이 됩니다.

질문 받기 좋은 지점입니다. "우리 조직 체크리스트에서 컨테이너 때문에 '해당 없음'이 되는 항목은?"을 토론해 보세요.
""")

# ====================================================================== 사례
s = new("현장 사례: 같은 문제를 먼저 겪은 팀들", "CASE STUDIES")
table(s, L, T, CW, [
    ["사례", "핵심", "관련 Lab"],
    ["TVING", "jlink 경량화로 투입 속도 65% 개선, 블루/그린으로 롤백 1시간 → 1~2분", "01, 06, 07"],
    ["아임웹", "서비스당 타깃 그룹 5개 한도 → VPC Lattice 로 east-west 재설계", "05"],
    ["삼성전자 SECOG", "Fargate + ECR 로 보안 요구사항 충족, 비용 44.5% 절감", "02, 11"],
    ["AB180", "EC2 클러스터 컴팩션, scale-in 지연", "06"],
    ["Smartsheet", "Fargate + Graviton, 셀 기반 아키텍처, 셀 한계 부하 테스트", "01, 06, 09"],
    ["Perry Street", "용량 1 카나리 서비스 → 지금은 네이티브 CANARY + 훅으로 대체 가능", "07"],
    ["OrderServ", "대형 이미지 콜드스타트 5~7분 → EC2 Warm Pool, FireLens 크래시 파이프라인", "01, 06, 08"],
    ["Ramp", "GPU 추론을 ECS Managed Instances 로, 다중 AZ 용량", "10"],
    ["Figma", "ECS → EKS 이전 이유 (NLB 타깃 등록 지연 등) — 반대 사례", "05, 06"],
], col_w=[2.2, 7.8, 1.6], size=13, row_h=0.46)
text(s, L, Inches(6.35), CW, Inches(0.4), "출처와 상세: docs/case-studies.md (국내 8건, 해외 11건)", 13, MUTED)
notes(s, """
[사례 — 6분]
오늘 다룬 문제들은 이론이 아니라 실제 팀들이 겪은 것입니다. docs/case-studies.md 에 출처 링크와 함께 정리했습니다.

TVING: JVM 이미지를 jlink 로 줄여 태스크 투입 속도를 65% 개선했습니다. Lab 01 → Lab 06 의 연결을 보여 주는 사례입니다.
아임웹: 서비스당 타깃 그룹 5개 한도(상향 불가)에 걸려 VPC Lattice 로 재설계했습니다. 한도는 설계 단계에서 봐야 합니다.
OrderServ: 이미지가 커서 Fargate 태스크가 healthy 까지 5~7분 걸렸고, EC2 Warm Pool 로 옮겼습니다.
  같은 문제를 이미지 경량화로 풀 수 있었는지 토론해 보세요.
Figma: 반대 사례입니다. ECS 를 떠나 EKS 로 갔습니다. 이유를 읽어 보면 ECS 의 한계(당시 기준)를 정직하게 알 수 있습니다.
  일부는 이후 기능(Service Connect, 네이티브 BG)으로 해소되었습니다.

사례를 인용할 때는 원문 날짜를 확인하세요. 몇 년 된 글은 지금은 해결된 한계를 이야기할 수 있습니다.
""")

# ====================================================================== 정리
s = new("정리: 내일 운영 환경에서 확인할 10가지", "WRAP-UP")
text(s, L, T, Inches(6.0), Inches(5), [
    "- 1. 태스크 서브넷에 0.0.0.0/0 경로가 있는가",
    "- 2. 운영 이미지에 셸이 있는가",
    "- 3. readonlyRootFilesystem / non-root / drop ALL",
    "- 4. 사람 역할에 ExecuteCommand Deny 가 있는가",
    "- 5. 태스크 역할에 ssmmessages Deny 가 있는가",
], 17)
text(s, Inches(6.8), T, Inches(6.0), Inches(5), [
    "- 6. 외부 이미지가 승인 저장소를 거치는가",
    "- 7. 앱 keep-alive > ALB idle timeout",
    "- 8. deregistration_delay 가 300s 기본값인가",
    "- 9. 블루/그린에서 TG 차원 스케일링 지표를 쓰는가",
    "- 10. 증적을 캡처로 만들고 있는가",
], 17)
callout(s, L, Inches(5.0), CW, Inches(1.3), "정리 (중요)",
        ["cdk destroy --all → docs/cleanup.md. 승격기가 만든 ingest/*, approved/* 저장소와 Object Lock 감사 버킷은 별도로 정리"], RED)
notes(s, """
[정리 — 5분]
오늘 내용을 내일 각자 운영 환경에서 바로 확인할 수 있는 질문 10개로 줄였습니다.
하나씩 읽고, 손을 들어 "우리 환경은 이미 된다" / "확인해 봐야 한다"를 물어보면 참여도가 올라갑니다.

특히 7, 8, 9번은 보안과 무관하게 대부분 조직에서 지금 바로 장애를 줄일 수 있는 항목입니다.
 - 7: 간헐적 502 의 가장 흔한 원인
 - 8: 배포·스케일인이 5분씩 늦어지는 원인
 - 9: 블루/그린 배포 직후 스케일인되는 사고의 원인

정리: 실습 계정의 비용을 막기 위해 반드시 삭제합니다.
 - cdk destroy --all
 - 승격기가 CloudFormation 밖에서 만든 ingest/*, approved/* ECR 저장소 삭제
 - 레지스트리 스캔 설정은 SupplyChain 스택 삭제로 원래대로 돌아갑니다
 - 감사 버킷은 Object Lock GOVERNANCE 라 보존 기간이 지난 뒤 삭제
""")

s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, W, H, NAVY)
text(s, Inches(0.8), Inches(2.6), Inches(11), Inches(1.2), "Q & A", 60, WHITE, True)
text(s, Inches(0.8), Inches(3.9), Inches(11), Inches(1), "github.com/gnosia93/zero-trust-containers", 20, ORANGE)
notes(s, """
[Q&A]
자주 나오는 질문과 짧은 답:
 Q. EKS 와 비교하면? → 오늘의 통제 대부분(이미지, 반입, 네트워크, 증적)은 EKS 에도 그대로 적용됩니다.
    차이는 '로그인 경로'(kubectl exec, 노드 접근)와 정책 엔진(Kyverno/OPA vs CDK Aspect + Config)입니다.
 Q. Fargate 가 비싸지 않나? → Graviton + Spot(base 2 On-Demand) 조합과 정확한 태스크 크기 조정이 먼저입니다.
    밀도가 중요하면 Managed Instances 를 검토하세요.
 Q. ENHANCED 스캔(Inspector)을 써야 하나? → 운영 이미지는 지속 스캔(새 CVE 가 나오면 기존 이미지도 재평가)이 필요하므로 권장합니다.
    워크샵에서는 계정 전체 설정 변경을 최소화하려고 BASIC 을 썼습니다.
""")

prs.save(OUT)
print(f"saved {OUT} ({len(prs.slides)} slides)")
