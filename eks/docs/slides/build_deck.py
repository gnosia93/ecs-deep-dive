"""EKS Deep Dive 강의 슬라이드 생성기.

usage (저장소 루트에서):
  python3 -m venv .venv && .venv/bin/pip install python-pptx
  .venv/bin/python eks/docs/slides/build_deck.py      # → eks/docs/slides/eks-deep-dive.pptx

슬라이드 본문은 짧게, 강사가 말할 내용은 '발표자 노트'에 자세히 넣었습니다.
숫자는 모두 eks/docs/measurements.md 의 실측값(2026-12-12, 서울 리전)입니다.
디자인 도우미 함수는 ecs/docs/slides/build_deck.py 와 같습니다.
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
OUT = ROOT / "docs" / "slides" / "eks-deep-dive.pptx"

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
        bullet = line.startswith("- ")
        if bullet:
            line = ("• " if lvl == 0 else "– ") + line[2:]
        # '**굵게**' 는 줄 안 어디서나. 줄 머리의 '**' 만 있으면 줄 전체가 굵게
        for k, seg in enumerate((("    " * lvl) + line).split("**")):
            if not seg:
                continue
            r = p.add_run()
            r.text = seg
            _font(r, size - 2 * lvl, color if lvl == 0 else MUTED, bold or k % 2 == 1, mono)
        if not p.runs:
            r = p.add_run()
            r.text = " "
            _font(r, size - 2 * lvl, color, bold, mono)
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
    text(slide, Inches(0.6), H - Inches(0.45), Inches(8), Inches(0.3), "EKS Deep Dive · 300–400", 10, MUTED)


def table(slide, x, y, w, rows, col_w=None, size=13, header_fill=NAVY, row_h=0.42):
    nrows, ncols = len(rows), len(rows[0])
    shp = slide.shapes.add_table(nrows, ncols, x, y, w, Inches(row_h * nrows))
    t = shp.table
    t.rows[0].height = Inches(min(row_h, 0.45))   # 머리글 줄은 한 줄 높이로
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


def shot(title, kicker, isms, name, caption, note, h=4.3):
    """화면 한 장 + 아래 설명 한두 줄. 이미지는 가로세로 비율을 지키며 가운데 정렬."""
    s = new(title, kicker, isms)
    p = IMG / name
    cw_in = 13.333 - 1.2
    if p.exists():
        from PIL import Image as _I
        iw, ih = _I.open(p).size
        w_in = min(cw_in, h * iw / ih)
        h_in = w_in * ih / iw
        x = Inches(0.6 + (cw_in - w_in) / 2)
        pic = s.shapes.add_picture(str(p), x, Inches(1.5), width=Inches(w_in), height=Inches(h_in))
        pic.line.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)
        y = 1.5 + h_in + 0.12
    else:
        image(s, name, Inches(0.6), Inches(1.5), Inches(cw_in), Inches(h))
        y = 1.5 + h + 0.12
    text(s, Inches(0.6), Inches(y), Inches(cw_in), Inches(7.0 - y), caption, 13, INK)
    notes(s, note)
    return s
CW = W - Inches(1.2)                       # 본문 폭

# ====================================================================== 1. 표지
s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, W, H, NAVY)
rect(s, 0, Inches(5.9), W, Inches(0.1), ORANGE)
text(s, Inches(0.8), Inches(1.6), Inches(11), Inches(1.2), "Amazon EKS Deep Dive", 54, WHITE, True)
text(s, Inches(0.8), Inches(2.8), Inches(11.5), Inches(1.0),
     "Auto Mode · 승인 정책 · 컨테이너 로그인 차단 · 감사 로그 탐지 · ISMS-P", 22, RGBColor(0xCB, 0xD5, 0xE1))
text(s, Inches(0.8), Inches(4.2), Inches(11), Inches(1.0),
     ["Level 300–400 · Hands-on Workshop (CDK v2 + kustomize)", "github.com/gnosia93/zero-trust-containers  →  eks/"], 16, ORANGE)
notes(s, """
[인사·도입 — 2분]
이 과정은 ECS Deep Dive 와 짝을 이루는 EKS 판입니다. 같은 앱을, 같은 보안 수준으로, 이번에는 EKS 에 올립니다.

목표는 "EKS 로 서비스를 띄우는 법"이 아닙니다. 다음 질문에 답할 수 있게 되는 것입니다.
 - ECS 에서 하던 통제를 EKS 에서도 똑같이 할 수 있나? 안 되는 것은 무엇으로 대신하나?
 - 쿠버네티스가 생기면서 새로 생기는 위험은 무엇이고, 그걸 처음부터 닫으려면?
 - 컨테이너에 들어가는 길이 ECS 는 사실상 1개였는데 EKS 는 몇 개인가? 전부 막았다는 증거는?
 - ISMS-P 심사에서 무엇을 보여 주나?

오늘 슬라이드의 숫자는 전부 2026-12-12 서울 리전에 실제로 배포해서 잰 값입니다.
그리고 실제로 배포하면서 "문서대로 했는데 안 되는 것"을 여러 개 만났습니다. 그것도 숨기지 않고 보여 드립니다.
사실 그 실패들이 오늘 가장 값진 내용입니다.
""")

# ====================================================================== 2. 범위
s = new("오늘 다루는 것과 다루지 않는 것", "INTRO")
text(s, L, T, Inches(5.9), Inches(5), [
    "**다루는 것",
    "- NAT 없는 VPC 위의 EKS Auto Mode 클러스터",
    "- 액세스 항목 · RBAC · 승인 정책(VAP) 두 겹 통제",
    "- 컨테이너·노드에 들어가는 길 13개 차단과 탐지",
    "- 감사 로그 → 지표 필터 → 경보 (실측 튜닝)",
    "- NetworkPolicy, 스케일아웃, 롤링 배포의 한계",
    "- FIS GameDay, ISMS-P 증적 자동 판정",
    "- ECS 와 비교: 더 주는 것, 없는 것, 우회 방법",
], 17)
text(s, Inches(6.9), T, Inches(5.8), Inches(5), [
    "**다루지 않는 것",
    "- 쿠버네티스 기본 (파드, Deployment, Service)",
    "- 자체 관리 노드그룹, Karpenter 직접 설치",
    "- 서비스 메시 상세",
    "",
    "**준비물",
    "- AWS 계정 (Admin), 서울 리전, CDK bootstrap",
    "- Node 20+, Docker buildx, kubectl, AWS CLI v2",
    "- 선택: kind (로컬 정책 시험), kubeconform",
], 17)
notes(s, """
[범위 맞추기 — 2분]
파드, Deployment, Service 같은 쿠버네티스 기본 개념은 안다고 가정합니다.
ECS 과정을 들으신 분이면 더 좋습니다. 슬라이드 곳곳에 "ECS 에서는 이랬다"는 비교가 나옵니다.

준비물:
 - kind 는 선택이지만 강력히 권합니다. 승인 정책을 AWS 비용 없이 노트북에서 시험할 수 있습니다.
   이 저장소의 eks/tools/local-policy-test/run.sh 가 kind 클러스터를 만들고 22개 시험을 돌립니다.
 - kubectl 은 클러스터 버전(1.37)과 한 단계 이내로 맞추세요.

비용: Auto Mode 관리 요금 + 노드(c7g.large 몇 대) + 인터페이스 엔드포인트가 대부분입니다. 몇 시간 실습이면 수 달러~십여 달러 수준.
끝나면 eks/docs/cleanup.md 순서대로 반드시 지웁니다. 특히 Ingress 가 만든 ALB 는 kubectl 로 먼저 지워야 CloudFormation 삭제가 깔끔합니다.
""")

# ====================================================================== 3. ECS→EKS 경계
s = new("ECS 에서 EKS 로: 보안 경계가 어디서 달라지나", "WHY THIS MATTERS")
table(s, L, T, CW, [
    ["", "ECS Fargate", "EKS Auto Mode"],
    ["관리 화면", "AWS API 하나 (IAM)", "AWS API + 쿠버네티스 API 서버"],
    ["사람의 권한", "IAM 정책", "IAM → 액세스 항목 → 그룹 → RBAC"],
    ["컨테이너 접속", "ECS Exec 하나", "exec · attach · port-forward · debug · nodes/proxy …"],
    ["노드", "안 보임", "내 계정 EC2 (Auto Mode 가 패치·교체, 로그인 없음)"],
    ["비밀값", "Secrets Manager 참조", "쿠버네티스 Secret(etcd) → KMS 봉투 암호화 필수"],
    ["감사 로그", "CloudTrail", "CloudTrail + 쿠버네티스 감사 로그"],
    ["앱 로그", "awslogs 기본", "수집기를 깔아야 함"],
], col_w=[2, 4, 6], size=15, row_h=0.55)
callout(s, L, Inches(6.0), CW, Inches(1.0), "한 줄 요약",
        ["EKS 는 '통제할 대상이 하나 더 있는' 플랫폼. 대신 더 세밀한 통제 도구(승인 정책, NetworkPolicy, 감사 로그)를 준다."])
notes(s, """
[왜 EKS 는 다르게 봐야 하나 — 4분]
가장 중요한 차이는 첫 줄입니다. ECS 는 관리 화면이 AWS API 하나라서 IAM 만 잘 잠그면 됐습니다.
EKS 는 쿠버네티스 API 서버라는 관리 화면이 하나 더 생깁니다. IAM 으로 '들어오고', 들어온 뒤에는 RBAC 가 권한을 정합니다.
즉 IAM 검토만으로는 "누가 무엇을 할 수 있나"를 다 알 수 없습니다.

세 번째 줄, 컨테이너 접속. ECS 는 ECS Exec 하나만 막으면 됐습니다.
EKS 는 exec 말고도 attach, port-forward, debug(임시 컨테이너 주입), nodes/proxy(kubelet 직접 호출) 같은 길이 있습니다.
Lab 03 에서 13개 경로를 하나씩 닫습니다.

다섯 번째 줄, 비밀값. 쿠버네티스 Secret 은 기본으로 etcd 에 base64 로만 들어갑니다. 암호화가 아닙니다.
EKS 에서는 KMS 봉투 암호화를 클러스터 생성 때 켜야 합니다. 이 워크샵은 CDK 에서 켭니다.

마지막 줄, 앱 로그. ECS 는 awslogs 가 기본이라 신경 쓸 일이 없었는데, EKS 는 수집기를 깔지 않으면 로그가 노드에만 남습니다.
Auto Mode 는 노드를 최대 21일마다 교체하므로, 수집기가 없으면 접속기록이 21일 안에 사라집니다. ISMS-P 접속기록 보존(1년 이상)과 정면으로 충돌합니다.

이 표 전체는 isms-p/ecs-vs-eks.md 에 ISMS-P 항목 번호와 함께 정리해 두었습니다.
""")

# ====================================================================== 4. 아키텍처
s = new("전체 아키텍처", "ARCHITECTURE")
code(s, L, T, CW, Inches(4.6), r"""
 Internet ──▶ ALB (Ingress, target-type ip)            ┌──────── EksDd-Compliance ─────────┐
               │                                         │ 감사 로그 지표 필터 8 → 경보 → SNS │
               ▼                                         │ EventBridge: 액세스 항목 변경,     │
 ┌─ VPC 10.40.0.0/16 · 3 AZ · NAT 없음 ───────────────┐  │   break-glass AssumeRole          │
 │  EKS Auto Mode 1.37 (API 서버: 내 IP/32 만)        │  │ GuardDuty EKS · Config 규칙 4종    │
 │   ns shop (PSA restricted, default-deny)           │  └───────────────────────────────────┘
 │     api ──Service(PreferSameZone)──▶ backend      │  ┌──────── 클러스터 안 정책 ──────────┐
 │     distroless · uid 65532 · read-only · no token  │  │ VAP: deny-interactive-access      │
 │   NodePool shop: c7g/m7g arm64 · Bottlerocket      │  │      image-provenance             │
 │  VPC endpoints(11): eks eks-auth ec2 sts elb       │  │      workload-hardening           │
 │    ecr.api ecr.dkr logs monitoring kms secrets +S3 │  │ RBAC: deployer(exec 없음) · bg     │
 └────────────────────────────────────────────────────┘  └───────────────────────────────────┘
   EksDd-GameDay: FIS 실험 3종 (중지 조건 = shop 5xx 경보)
""", 12)
text(s, L, Inches(6.35), CW, Inches(0.5),
     "CDK 스택 4개: Foundation → Cluster → Compliance → GameDay   +   kustomize: platform → policies → base", 15, MUTED)
notes(s, """
[아키텍처 — 4분]
ECS 판과 같은 VPC 설계를 그대로 씁니다. NAT 게이트웨이가 없고, 앱 서브넷에는 0.0.0.0/0 경로가 없습니다.
"악성 코드가 들어와도 밖으로 나갈 길이 없다"가 바닥입니다.

ECS 와 다른 점은 VPC 엔드포인트 목록입니다. 노드가 클러스터에 붙으려면 eks, eks-auth, ec2, sts 엔드포인트가 필요합니다.
하나라도 빠지면 노드가 생겼다가 NotReady 로 사라지는 현상을 봅니다. 에러 메시지가 친절하지 않아서 찾기 어렵습니다.

API 서버 공개 주소는 워크샵 편의상 "내 IP/32" 하나에만 열었습니다. 운영에서는 공개 주소를 끄고 VPN 이나 VPC 안의 CodeBuild 에서 kubectl 을 씁니다.
이 결정이 나중에 Lab 09 에서 FIS 파드 실험과 충돌합니다. 기억해 두세요.

오른쪽 아래 상자가 ECS 에는 없던 부분입니다. 쿠버네티스 안에 들어가는 정책들입니다.
 - ValidatingAdmissionPolicy 3종: 로그인 차단, 이미지 출처, 워크로드 하드닝
 - RBAC: 배포 담당은 배포만 하고 exec·Secret 조회는 못 함

배포는 두 단계입니다. AWS 리소스는 CDK, 쿠버네티스 리소스는 kustomize.
순서가 중요합니다: platform(NodePool, IngressClass) → policies(승인 정책) → base(앱).
정책이 앱보다 먼저 들어가야 앱이 "검사를 받고" 들어갑니다.
""")

# ====================================================================== 5. 아젠다
s = new("아젠다", "AGENDA")
table(s, L, T, CW, [
    ["Lab", "주제", "핵심 질문", "시간"],
    ["00", "기반", "Auto Mode 가 해 주는 것과 내가 할 것, 누가 kubectl 을 쓰나", "30분"],
    ["01–02", "이미지 · 파드 하드닝", "PSA 가 못 막는 것을 무엇으로 막나", "40분"],
    ["03", "컨테이너 로그인 차단", "들어가는 길 13개, 막았다는 증거, 시도 탐지", "50분"],
    ["04", "이미지 반입", "노드 역할이 모든 이미지를 받는다면?", "20분"],
    ["05", "네트워크 분리", "NetworkPolicy 가 '정말' 강제되나", "30분"],
    ["06", "대규모 트래픽", "파드 → 노드 두 단계 확장은 몇 초인가", "40분"],
    ["07", "무중단 배포", "롤링 배포는 불량 릴리스를 막나", "30분"],
    ["08–09", "관측성 · GameDay", "로그 세 종류, 보안 통제와 장애 실험의 충돌", "45분"],
    ["10–11", "최신 기능 · ISMS-P", "무엇을 증적으로 내고 어떻게 판정하나", "45분"],
], col_w=[1, 2.6, 6.5, 0.9], size=14, row_h=0.47)
notes(s, """
[아젠다 — 1분]
하루 과정 기준입니다. 반나절이면 00 → 02 → 03 → 07 → 11 만 해도 이야기가 이어집니다.
03 이 가장 깁니다. EKS 보안의 핵심이 "들어가는 길"이기 때문입니다.

각 Lab 의 README 는 eks/labs/ 아래에 있고, 첫 줄에 대응하는 ECS 판 링크가 있습니다.
""")

# ====================================================================== Lab 00
section("00", "기반: Auto Mode 와 접근 주체",
        "NAT 없는 VPC · 액세스 항목 · authenticationMode=API · 실배포에서 만난 함정", """
[섹션 전환]
첫 Lab 은 클러스터를 만드는 것이지만, 진짜 주제는 "이 클러스터에 들어올 수 있는 사람이 누구인가"입니다.
EKS 의 옛 방식(aws-auth ConfigMap)에서는 이 질문에 답하기가 어려웠습니다. 오늘은 답할 수 있게 만듭니다.
""")

s = new("Auto Mode 가 해 주는 것, 여전히 내가 할 것", "LAB 00", ["2.10.8", "2.6.2"])
text(s, L, T, Inches(5.9), Inches(4.6), [
    "**EKS 가 해 주는 것",
    "- 노드 생성·축소 (Karpenter 기반)",
    "- OS 패치: 노드를 새 이미지로 교체 (최대 21일)",
    "- CoreDNS · kube-proxy · VPC CNI · Pod Identity · EBS CSI · ALB 컨트롤러",
    "- Bottlerocket 불변 이미지: SSH 키도 SSM 에이전트도 없음",
    "- IMDSv2 필수, 홉 제한 1",
], 16)
text(s, Inches(6.9), T, Inches(5.8), Inches(4.6), [
    "**여전히 내가 할 것",
    "- 접근 통제: 액세스 항목 · RBAC",
    "- 승인 정책 (PSA · VAP)",
    "- NetworkPolicy (기본 꺼짐!)",
    "- 로그 수집기와 로그 그룹 (KMS · 보관 기간)",
    "- 이미지 반입 · 앱 하드닝",
], 16)
code(s, L, Inches(5.3), CW, Inches(1.4), """
computeConfig:  { enabled: true, nodePools: ['system'], nodeRoleArn }
storageConfig:  { blockStorage: { enabled: true } }
kubernetesNetworkConfig: { elasticLoadBalancing: { enabled: true } }   # 이 세 줄이 Auto Mode
""", 13)
notes(s, """
[Auto Mode — 4분]
Auto Mode 는 EKS 를 ECS Fargate 쪽으로 한 걸음 옮긴 것이라고 보면 됩니다.
노드는 여전히 내 계정의 EC2 이지만, 노드에 들어가는 길(SSH, SSM)이 처음부터 없습니다.
"노드 로그인 차단"이 기본값이 된 것이 보안 관점에서 가장 큰 변화입니다.

패치도 EKS 가 합니다. 노드를 고치는 게 아니라 새 이미지로 '교체'합니다. 최대 21일.
ISMS-P 2.10.8 패치 관리 증적으로 "21일 넘은 노드 0대"를 Lab 11 에서 자동 판정합니다.

IMDS 홉 제한 1 은 파드가 노드의 메타데이터 서비스에 닿지 못하게 합니다.
그래서 파드가 노드 역할의 자격 증명을 빌려 쓰는 공격이 막힙니다. ECS Fargate 에는 원래 없던 위험입니다.

오른쪽이 중요합니다. Auto Mode 가 해 주지 않는 것.
특히 NetworkPolicy 는 Auto Mode 에서 기본으로 꺼져 있습니다. 켜는 방법은 Lab 05 에서 봅니다.
켜지 않으면 NetworkPolicy 오브젝트를 만들어도 아무 일도 안 일어나고, 에러도 안 납니다. 가장 위험한 종류의 실수입니다.

CDK 에서는 L1(CfnCluster)을 썼습니다. 아래 세 줄이 Auto Mode 를 켭니다.
bootstrapSelfManagedAddons 는 false 로 둡니다. Auto Mode 가 네트워크 애드온을 직접 관리하기 때문입니다.
""")

s = new("누가 kubectl 을 쓰는가: 액세스 항목", "LAB 00", ["2.5.1", "2.5.5"])
table(s, L, T, Inches(7.4), [
    ["IAM 주체", "쿠버네티스 권한", "비고"],
    ["admin (명시 등록)", "ClusterAdmin", "-c adminPrincipalArn"],
    ["eksdd-deployer", "그룹 eksdd:deployers → Role", "exec · Secret 없음"],
    ["eksdd-auditor", "AmazonEKSViewPolicy", "Secret 못 읽음"],
    ["eksdd-breakglass", "그룹 eksdd:breakglass", "MFA · 1시간 · 알림"],
    ["FIS 역할", "사용자 fis-experiment", "shop 만"],
    ["노드 역할", "Auto Mode 노드", "자동"],
], col_w=[2.3, 3, 2.1], size=13, row_h=0.5)
text(s, Inches(8.3), T, Inches(4.4), Inches(4.8), [
    "**두 가지 기본값을 끈다",
    "- bootstrapClusterCreatorAdminPermissions: false",
    "  → 만든 사람이 '숨은 관리자'가 되지 않음",
    "- authenticationMode: API",
    "  → aws-auth ConfigMap 무시",
    "",
    "**결과",
    "- list-access-entries 결과가 '들어올 수 있는 IAM 주체의 전부'",
    "- 모든 변경이 CloudTrail 에 남고 EventBridge 가 알림",
], 15)
notes(s, """
[액세스 항목 — 5분]
옛 EKS 에서는 kube-system 의 aws-auth ConfigMap 에 IAM 역할을 적어 권한을 줬습니다.
문제는 그 ConfigMap 을 고칠 권한이 있는 사람이 누구에게나 권한을 줄 수 있었고, 그 변경이 CloudTrail 에 남지 않았다는 것입니다.
"누가 언제 클러스터 관리자 권한을 받았나"에 답할 수 없었습니다.

액세스 항목은 이 연결을 EKS API 로 옮겼습니다. 그래서 모든 변경이 CloudTrail 에 남습니다.
authenticationMode=API 로 두면 aws-auth ConfigMap 은 아예 무시됩니다. 몰래 고칠 곳 자체가 없어집니다.

두 번째로 끈 기본값: 클러스터를 만든 IAM 주체가 자동으로 관리자가 되는 설정.
이것이 켜져 있으면, CI 파이프라인 역할이 클러스터를 만들었을 때 그 역할이 영원히 관리자로 남습니다. 목록에도 잘 안 보입니다.
꺼 두고, 관리자는 명시적으로 한 명(-c adminPrincipalArn)만 등록합니다.

표의 역할 구성:
 - 배포 담당: AWS 관리형 Edit 정책을 쓰지 않았습니다. 그 안에 pods/exec 가 들어 있기 때문입니다(Lab 03).
   대신 쿠버네티스 그룹 이름만 붙이고, 권한은 직접 만든 Role 로 줍니다.
 - 감사 담당: AmazonEKSViewPolicy. 비슷한 이름의 AdminViewPolicy 는 Secret 을 읽을 수 있어서 주지 않았습니다. 이름에 속지 마세요.
 - break-glass: MFA 필수, 세션 1시간, AssumeRole 하는 순간 SNS 알림.

ISMS-P 2.5.1 계정 관리 증적으로 list-access-entries 결과와 붙은 정책 목록을 그대로 냅니다.
""")

shot("콘솔: 액세스 항목은 7개 — 하나는 Auto Mode 가 만든다", "LAB 00 · 화면", ["2.5.1"],
     "console-eks-access.png",
     ["- 인증 모드 EKS API: aws-auth ConfigMap 을 보지 않는다 → 이 목록이 '들어올 수 있는 IAM 주체'의 전부",
      "- 코드로 만든 6개 + AWSServiceRoleForAmazonEKS (그룹 eks:managed) 1개. 지우지 말고 'AWS 관리 항목'으로 분류해 기록"], """
[콘솔 액세스 항목 — 2분]
재배포 때 찍은 실제 화면입니다(계정 ID, 사용자 이름은 가렸습니다).
맨 위 '인증 모드: EKS API' 가 authenticationMode=API 입니다. aws-auth ConfigMap 을 고쳐도 아무 효과가 없다는 뜻입니다.

개수를 보세요. 우리가 CDK 로 만든 것은 관리자, 배포, 감사, break-glass, FIS, 노드 이렇게 6개인데 7개입니다.
첫 줄의 AWSServiceRoleForAmazonEKS 는 Auto Mode 가 스스로 넣은 항목입니다. 노드, 스토리지, 로드밸런서를 관리하는 정책 10여 개가 붙어 있습니다.
권한 검토 때 "이건 누구냐"는 질문이 반드시 나옵니다. 지우면 Auto Mode 가 멈추므로, 지우지 말고 'AWS 관리 항목'으로 분류해서 기록해 두세요.

두 번째 줄 eksdd-auditor 에는 AmazonEKSViewPolicy 만 있습니다. 앞에서 말한 대로 AdminViewPolicy 는 Secret 을 읽을 수 있어서 쓰지 않았습니다.
""")

shot("IAM 읽기 권한만으로는 쿠버네티스가 안 보인다", "LAB 00 · 화면", ["2.5.6"],
     "console-eks-compute-unauthorized.png",
     ["- 계정 전체 ReadOnlyAccess 세션인데 노드 목록이 Unauthorized, 노드 풀은 '0개'로 보인다 (실제로는 3개가 돌고 있었다)",
      "- IAM 권한과 쿠버네티스 권한은 따로다 → IAM 정책 검토만으로는 '클러스터 안에서 누가 무엇을 하나'를 알 수 없다"], """
[Unauthorized 화면 — 3분. ECS 와의 차이를 한 장으로 보여 주는 슬라이드]
이 화면은 일부러 남겼습니다. 콘솔을 연 세션은 계정의 모든 것을 읽을 수 있는 ReadOnlyAccess 세션입니다.
그런데 컴퓨팅 탭에서 노드가 Unauthorized 로 나오고, 노드 풀은 "이 클러스터에는 노드 풀이 없습니다"라고 나옵니다. 실제로는 shop, system, general-purpose 세 개가 돌고 있었습니다.

이유: 쿠버네티스 안의 것을 보려면 그 IAM 주체에 액세스 항목과 액세스 정책이 있어야 합니다. IAM 권한과 쿠버네티스 권한은 별개입니다.

보안 관점에서 두 가지를 말해 줍니다.
 1) 좋은 점: AWS 계정을 읽을 수 있는 사람이라도 클러스터 안(Secret 등)은 따로 허락해야 볼 수 있습니다.
 2) 주의할 점: 반대로, IAM 정책만 검토해서는 "누가 클러스터 안에서 무엇을 할 수 있나"를 알 수 없습니다.
    ISMS-P 2.5.6 접근권한 검토에서 IAM 과 RBAC 를 함께 뽑아야 하는 이유입니다. Lab 11 스크립트가 그 일을 합니다.

또 하나: "콘솔에 노드 풀 0개"를 보고 "아무것도 없네"라고 판단하면 안 됩니다. 권한이 없어서 안 보이는 것과 진짜 없는 것을 구분하세요.
""")

s = new("배포: 실측 약 12분, 그리고 zsh 함정", "LAB 00")
code(s, L, T, CW, Inches(2.6), """
ADMIN_ARN=$(aws sts get-caller-identity --query Arn --output text | sed -E '...role/\\2#')
MYIP=$(curl -s https://checkip.amazonaws.com)/32

npx cdk deploy EksDd-Foundation EksDd-Cluster EksDd-Compliance EksDd-GameDay \\
  -c "adminPrincipalArn=$ADMIN_ARN" -c "publicAccessCidrs=$MYIP" --require-approval never

labs/00-setup/render.sh v1                         # 태그 → 다이제스트 오버레이 (커밋 안 함)
kubectl apply -k k8s/overlays/workshop-platform     # NodePool · IngressClass · 승인 정책
kubectl apply -k k8s/overlays/workshop              # 앱 · NetworkPolicy · RBAC
""", 13)
table(s, L, Inches(4.45), CW, [
    ["실측 (2026-12-12)", "결과"],
    ["클러스터 생성", "약 12분 (CloudFormation)"],
    ["NAT 없이 노드 등록 · 이미지 받기", "성공 — VPC 엔드포인트만으로"],
    ["앱 노드", "c7g.large (arm64) 4대, 3개 AZ"],
    ["api → backend", "200, 7ms"],
], col_w=[4, 8], size=14, row_h=0.42)
notes(s, """
[배포 — 3분, 실제 배포는 12분이 걸리므로 그동안 다음 슬라이드를 설명]
명령은 짧지만 함정이 하나 있었습니다. 실제로 겪은 일입니다.

처음에는 -c 옵션들을 변수 하나에 모아서 $CTX 로 넘겼습니다. bash 에서는 공백으로 나뉘어 옵션 여러 개가 됩니다.
그런데 macOS 기본 셸인 zsh 는 변수를 공백으로 나누지 않습니다. 옵션 전체가 한 덩어리로 넘어가서 CDK 가 무시했습니다.
결과: API 서버 공개 주소가 꺼진, 관리자가 아무도 없는 클러스터가 생겼습니다.
보안 관점에서는 '가장 안전한' 클러스터였지만 아무도 쓸 수 없었습니다. 12분을 날리고 다시 배포했습니다.
→ 옵션마다 따옴표로 따로 넘기세요.

render.sh 는 이미지 태그를 다이제스트로 바꾸고, 내 계정 레지스트리 주소를 넣은 오버레이를 만듭니다.
계정 ID 가 들어가므로 오버레이 폴더는 git 에 올리지 않습니다(.gitignore).

kubectl get nodes 를 바로 치면 0개입니다. 정상입니다. 파드가 생겨야 Auto Mode 가 노드를 주문합니다.

ALB 를 공개하고 몇 분 만에 접근 로그에 인터넷 스캐너 요청(/boaform/admin/login.asp 같은 공유기 관리 페이지 찾기)이 찍혔습니다.
인터넷에 뭔가를 여는 순간 몇 분 안에 두드린다는 실감나는 증거입니다.
""")

s = new("실배포에서 만난 함정 3가지 (Lab 00)", "LAB 00 · 실측", ["2.8.6", "2.10.1"])
table(s, L, T, CW, [
    ["증상", "원인", "수정"],
    ["NodeClass \"hardened\" is invalid:\nsubnetSelectorTerms: Required",
     "사용자 NodeClass 는 서브넷·보안 그룹\n선택 조건이 필수 (기본 NodeClass 에선 안 보임)",
     "태그로 선택\n(internal-elb, aws:eks:cluster-name)"],
    ["앱 파드가 하나도 안 뜸:\nopentelemetry-auto-instrumentation-java\nmust set allowPrivilegeEscalation=false",
     "CloudWatch Observability 애드온이\n모든 파드에 계측 init 컨테이너를 자동 주입\n→ PSA restricted 위반",
     "애드온 설정\nautoMonitor.monitorAllServices\n= false"],
    ["Ingress ADDRESS 가 안 생김:\nHealth check timeout '5' must be\nsmaller than the interval '5'",
     "상태 확인 간격만 5초로 줄이고\n제한 시간은 기본값(5초)",
     "healthcheck-timeout-seconds: 3"],
], col_w=[4, 4.6, 3.4], size=13, row_h=0.9)
callout(s, L, Inches(5.6), CW, Inches(1.0), "교훈",
        ["관리형 애드온도 내 파드 스펙을 바꾼다 → 변형(mutating) 웹훅 목록은 변경 통제 대상 (ISMS-P 2.8.6)"], RED)
notes(s, """
[실배포 함정 — 5분. 오늘 가장 중요한 슬라이드 중 하나]
세 가지 모두 kind 로컬 시험에서는 안 나오고 실제 EKS 에서만 나왔습니다.

1) NodeClass. 기본 NodeClass 를 쓸 때는 서브넷과 보안 그룹을 EKS 가 알아서 고릅니다.
   하드닝용 NodeClass 를 직접 만들면 그 선택 조건을 반드시 적어야 합니다. 문서 예시만 보고 놓쳤습니다.

2) 가장 놀라운 것. CloudWatch Observability 애드온을 설치했더니 앱 파드가 하나도 안 떴습니다.
   애드온의 Application Signals 기능이 '모든 파드'에 Java 계측용 init 컨테이너를 자동으로 끼워 넣었고,
   그 컨테이너가 PSA restricted 기준을 지키지 않아서 파드 생성 자체가 거부됐습니다.
   우리 앱은 Go 인데도 Java 계측기를 넣었습니다.

   보안 관점에서 생각해 봅시다. 내가 배포 승인을 받은 파드 스펙과, 실제로 돌아가는 파드 스펙이 다릅니다.
   누가 바꿨나? 관리형 애드온이 바꿨습니다. 이건 변경 통제(2.8.6) 관점에서 심각한 이야기입니다.
   이번에는 PSA 가 막아 줘서 드러났지만, PSA 기준을 지키는 주입이었다면 아무도 몰랐을 겁니다.
   → 클러스터의 mutating webhook 목록을 정기 점검 대상에 넣으세요.

3) ALB 상태 확인. 빠른 장애 감지를 위해 간격을 5초로 줄였는데, 제한 시간 기본값도 5초라서 ALB 생성이 거부됐습니다.
   Ingress 이벤트에만 메시지가 남고 kubectl apply 는 성공으로 끝나기 때문에 한참 찾았습니다.
""")

# ====================================================================== Lab 01-02
section("01–02", "이미지와 파드 하드닝: 세 겹의 검사",
        "PSA 가 막는 것 · 못 막는 것 · ValidatingAdmissionPolicy(CEL) · 린터", """
[섹션 전환]
이미지는 ECS 과정과 똑같습니다. 같은 Dockerfile, 같은 빌드 스크립트입니다.
달라지는 것은 "그 이미지를 어떤 조건으로 실행하게 할 것인가"를 강제하는 위치입니다.
ECS 는 CDK Aspect 와 Config 가 했고, EKS 는 클러스터 입구(승인 단계)가 합니다.
""")

s = new("이미지: ECS 와 같은 것, EKS 에서 달라지는 것", "LAB 01", ["2.10.9"])
table(s, L, T, CW, [
    ["주제", "ECS", "EKS"],
    ["다이제스트 고정", "versionConsistency 가 자동 고정", "자동 없음 → 매니페스트에 @sha256 + 정책이 태그 거부"],
    ["멀티 아키", "runtimePlatform 으로 하나 고름", "NodePool 이 arm64·amd64 섞음, index 다이제스트 하나로"],
    ["셸 없는 이미지", "셸이 없으면 ECS Exec 무의미", "kubectl debug 로 도구 컨테이너를 옆에 붙일 수 있음 → 막아야"],
    ["종료 지연", "앱이 SIGTERM 받고 대기", "preStop.sleep (셸 없이 동작)"],
    ["파드 정보", "메타데이터 엔드포인트 v4", "Downward API 환경 변수"],
], col_w=[2.2, 4, 6], size=14, row_h=0.6)
code(s, L, Inches(5.5), CW, Inches(1.1), """
$ curl -s $URL/api/info | jq '{launch_type, rootfs_writable, uid, gomaxprocs}'
{ "launch_type": "eks", "rootfs_writable": false, "uid": 65532, "gomaxprocs": 1 }     # 실측
""", 13)
notes(s, """
[이미지 — 3분]
distroless 이미지에는 셸이 없습니다. ECS 에서는 이것만으로 ECS Exec 가 사실상 무의미해졌습니다.
쿠버네티스에서는 아닙니다. kubectl debug 는 셸과 도구가 든 '임시 컨테이너'를 대상 파드 옆에 붙입니다.
같은 프로세스 공간과 네트워크를 보면서 마음대로 명령을 칠 수 있습니다. 셸 없는 이미지의 방어 효과를 우회합니다.
그래서 Lab 03 에서 임시 컨테이너 주입을 승인 정책으로 막습니다.

다이제스트 고정: ECS 의 versionConsistency 는 서비스가 태그를 다이제스트로 자동 고정해 줬습니다.
쿠버네티스에는 그런 기능이 없습니다. 매니페스트에 직접 @sha256 을 쓰고, 태그로 된 이미지는 승인 정책이 거부합니다.

앱 화면 실측값을 보세요.
 - launch_type eks: 같은 앱이 ECS 메타데이터가 없으면 Downward API 환경 변수로 자기 정보를 읽습니다.
 - rootfs_writable false, uid 65532: 하드닝이 실제로 적용됐다는 런타임 증거입니다.
 - gomaxprocs 1: CPU 한도를 GOMAXPROCS 로 넘겨서, Go 가 노드 전체 CPU 수로 스레드를 잡지 않게 했습니다.

멀티 아키 질문: arm64 노드와 amd64 노드의 imageID 가 같은 이유는? index 다이제스트이기 때문입니다.
취약점 스캔 결과는 플랫폼별 manifest 에 붙어 있으므로 증적을 낼 때는 풀어서 봐야 합니다(Lab 11).
""")

s = new("필드 대응표: 누가 무엇을 강제하나", "LAB 02", ["2.10.1", "2.8.1"])
table(s, L, T, CW, [
    ["위협", "파드 스펙", "강제하는 곳"],
    ["root 실행 · 권한 상승", "runAsNonRoot, allowPrivilegeEscalation: false", "PSA restricted"],
    ["커널 기능 · 시스템 콜", "capabilities.drop: [ALL], seccomp RuntimeDefault", "PSA restricted"],
    ["호스트 접근", "hostNetwork/PID/IPC, hostPath", "PSA restricted"],
    ["쓰기 가능한 루트", "readOnlyRootFilesystem: true", "VAP (PSA 는 안 봄)"],
    ["클러스터 토큰", "automountServiceAccountToken: false", "VAP"],
    ["자원 한도", "resources.requests / limits", "VAP"],
    ["이미지 출처", "<ECR>@sha256:...", "VAP image-provenance"],
    ["AWS 권한", "Pod Identity (서비스 계정별 역할)", "ClusterStack"],
], col_w=[2.6, 5.6, 3.2], size=14, row_h=0.5)
notes(s, """
[대응표 — 4분]
PSA(Pod Security Admission)는 쿠버네티스 내장 기능입니다. 네임스페이스에 라벨 하나만 붙이면 restricted 기준을 강제합니다.
매우 편하지만 '고정된 기준'이라 우리가 원하는 것을 전부 검사하지 않습니다.

PSA restricted 가 검사하지 않는 대표적인 것 세 가지:
 - 읽기 전용 루트 파일시스템
 - 서비스 계정 토큰 자동 마운트
 - 자원 한도
그리고 당연히 '이미지가 어디서 왔나'도 보지 않습니다.

이 빈칸을 ValidatingAdmissionPolicy(VAP)로 채웁니다.
VAP 는 1.30 에서 GA 된 기능으로, CEL 이라는 짧은 식으로 규칙을 씁니다. 가장 큰 장점은 웹훅 서버가 필요 없다는 것입니다.
Kyverno 나 OPA Gatekeeper 같은 웹훅은 그 서버가 죽으면 배포가 멈추거나(failurePolicy Fail), 검사가 빠집니다(Ignore).
VAP 는 API 서버 안에서 돌기 때문에 그런 고민이 없습니다.

Pod Identity: 서비스 계정마다 IAM 역할을 줍니다. ECS 태스크 역할과 같은 수준입니다.
세션 태그로 kubernetes-namespace 가 자동으로 붙어서, "shop 네임스페이스 파드만 이 Secret 을 읽을 수 있다" 같은 ABAC 를 쓸 수 있습니다.
""")

s = new("함정: PSA 는 Deployment 를 '경고만' 하고 통과시킨다", "LAB 02 · 실측")
code(s, L, T, CW, Inches(2.7), """
$ kubectl -n shop patch deploy api --type json \\
    -p '[{"op":"replace","path":"/spec/template/spec/securityContext/runAsUser","value":0}]'
Warning: would violate PodSecurity "restricted:latest": runAsUser=0 ...
deployment.apps/api patched                                   ← 성공!

$ kubectl -n shop get events --field-selector reason=FailedCreate
Error creating: pods "api-..." is forbidden: violates PodSecurity "restricted:latest"
""", 13)
text(s, L, Inches(4.5), CW, Inches(2.2), [
    "- PSA 는 **파드를 만들 때** 거부한다 → ReplicaSet 이 조용히 멈춘다. 파이프라인은 '성공'",
    "- 그래서 VAP 는 Deployment 단계에서도 검사: object.kind == 'Pod' ? object.spec : object.spec.template.spec",
    "- 파이프라인에 kubectl rollout status --timeout 단계를 넣어 '새 파드가 실제로 떴는지' 확인",
], 16)
notes(s, """
[PSA 함정 — 3분]
kind 로컬 시험에서 확인한 동작입니다. 데모로 보여 주면 반응이 좋습니다.

root 로 실행하도록 Deployment 를 고치면 경고 한 줄과 함께 '성공'합니다.
파드를 만드는 것은 ReplicaSet 컨트롤러인데, 그때 PSA 가 거부합니다. 이벤트에만 남습니다.
maxUnavailable 0 이라 기존 파드는 살아 있으니 장애는 아닙니다. 하지만 배포 파이프라인은 초록불입니다.
"배포했는데 왜 반영이 안 됐지?"가 몇 시간 뒤에 드러납니다.

그래서 우리 VAP 두 개는 Pod 뿐 아니라 Deployment, StatefulSet 같은 워크로드 오브젝트도 검사하도록 썼습니다.
CEL 식에서 object.kind 를 보고 파드 스펙 위치를 고르는 한 줄이 그 역할입니다.
이렇게 하면 잘못된 Deployment 는 kubectl apply 단계에서 바로 거부됩니다. 실패가 빨리, 크게 보입니다.
""")

s = new("세 겹의 검사와 로컬 시험 (AWS 비용 0)", "LAB 02", ["2.8.1", "2.8.2"])
table(s, L, T, Inches(5.6), [
    ["어디서", "도구", "언제"],
    ["CI", "podspec-lint.py", "PR · 빌드"],
    ["클러스터 입구", "PSA + VAP 3종", "apply 순간"],
    ["상시 점검", "collect-evidence.sh", "정기 · 심사"],
], col_w=[1.8, 2.4, 1.6], size=14, row_h=0.55)
text(s, L, Inches(4.0), Inches(5.6), Inches(2.6), [
    "- 같은 규칙을 세 번: 빨리 알려 주고, 반드시 막고, 지금도 지켜지는지 증명",
    "- 정책도 코드 → 올리기 전에 시험",
    "- kind 에 실제 API 서버 + 감사 로그를 켜고 시험",
], 15)
code(s, Inches(6.5), T, Inches(6.2), Inches(5.0), """
$ eks/tools/local-policy-test/run.sh
결과 | 시험                         | 근거
PASS | 하드닝된 Deployment 생성     |
PASS | 태그 이미지(:v1)             | image-provenance
PASS | 다른 레지스트리              | image-provenance
PASS | 쓰기 가능한 루트             | workload-hardening
PASS | 토큰 자동 마운트             | workload-hardening
PASS | 메모리 한도 없음             | workload-hardening
PASS | FIS 서비스 계정 도용         | image-provenance
PASS | root/hostPath/hostNetwork    | PodSecurity
PASS | 관리자 exec/attach/debug     | deny-interactive
PASS | 배포 담당 exec/Secret        | RBAC
...
PASS=22 FAIL=0      (k8s 1.37, 2026-12-12)
""", 12)
notes(s, """
[세 겹 검사 — 4분]
왜 같은 규칙을 세 번이나 검사하나?
 - CI 린터: 개발자에게 가장 빨리 알려 줍니다. PR 단계에서 "readOnlyRootFilesystem 빠졌어요".
 - 클러스터 입구: 린터를 건너뛴 배포(사람이 직접 kubectl apply)도 반드시 막습니다. 유일하게 '강제'하는 단계.
 - 상시 점검: 정책이 지금도 걸려 있는지, 정책 전에 들어온 파드는 없는지 확인합니다. 심사 증적은 여기서 나옵니다.

승인 정책은 이미 떠 있는 파드를 다시 검사하지 않습니다. 정책을 나중에 넣으면 그 전 파드는 그대로입니다.
그래서 세 번째 단계가 필요합니다.

로컬 시험: kind 는 도커 안에 쿠버네티스를 띄웁니다. 진짜 API 서버라서 VAP, PSA, RBAC 가 실제와 똑같이 동작합니다.
감사 로그도 켜서, 그 로그를 Lab 03 의 CloudWatch 지표 필터 시험에도 씁니다.
22개 중 FIS 서비스 계정 도용 시험이 재미있습니다. FIS 전용 서비스 계정은 하드닝 정책 예외라서,
다른 사람이 그 계정을 빌려 쓰면 하드닝을 우회할 수 있습니다. 그래서 그 계정은 FIS 사용자만 쓸 수 있게 묶었습니다.
'예외'를 만들면 그 예외를 악용하는 길도 같이 막아야 합니다.
""")

# ====================================================================== Lab 03
shot("로컬 시험 결과 화면: 누가 막았는지가 다르다", "LAB 02 · 화면", ["2.8.1"],
     "terminal-local-policy-test.png",
     ["- 근거 열: 이미지 출처 = image-provenance · root/hostPath = PodSecurity · 배포 담당 exec = RBAC · 관리자 exec = deny-interactive-access",
      "- 위 8줄: kind 의 실제 감사 로그로 CloudWatch 지표 필터를 미리 시험 (aws logs test-metric-filter)"], """
[로컬 시험 화면 — 2분]
앞 슬라이드의 결과를 실제 화면으로 보여 줍니다. 오른쪽 '근거' 열을 같이 읽어 보세요.
같은 "거부"라도 막은 주체가 다릅니다. 이미지 출처는 VAP, root 실행은 PSA, 배포 담당의 exec 는 RBAC, 관리자의 exec 는 또 다른 VAP.
이 열이 "어느 통제가 어떤 위협을 맡는가"를 보여 주는 대응표의 실물입니다.

"is invalid" 로 끝나는 3줄은 workload-hardening 정책이 Deployment 단계에서 거부한 것입니다. PSA 는 Deployment 를 경고만 하고 통과시키기 때문에 이렇게 만들었습니다.
""", h=4.1)

shot("같은 앱, EKS 에서: 하드닝이 런타임에 보인다", "LAB 01 · 화면", ["2.10.1"],
     "app-dashboard-eks.png",
     ["- Launch type eks · UID 65532 non-root · Root FS 읽기 전용 · arm64 — 매니페스트가 아니라 '돌고 있는 파드'가 보여 주는 증거",
      "- 이미지는 레지스트리@sha256 다이제스트로 실행 (계정 ID 는 가림). 화면 문구 일부는 ECS 판 그대로"], """
[앱 화면 — 2분]
ECS 워크샵과 같은 앱입니다. ECS 메타데이터가 없으면 쿠버네티스 Downward API 로 자기 정보를 읽습니다.
Task ID 자리에 파드 이름, AZ 자리에 노드 이름이 나옵니다. Downward API 로는 AZ 라벨을 바로 받을 수 없어서 노드 이름을 넣었습니다.

오른쪽 '런타임 보안 상태'가 중요합니다. 매니페스트에 적힌 값이 아니라 실제로 돌고 있는 프로세스가 스스로 확인한 값입니다.
uid 65532, 루트 파일시스템 쓰기 불가. 심사에서 "설정"과 "실제 동작"을 둘 다 보여 줄 수 있습니다.

화면의 'Service Connect', 'TASK METADATA V4' 같은 글자는 ECS 판 화면을 그대로 쓴 것입니다. EKS 에서 upstream 은 쿠버네티스 Service 입니다.
""", h=4.1)

section("03", "컨테이너 로그인 차단",
        "들어가는 길 13개 · RBAC + 승인 정책 두 겹 · 감사 로그 탐지 · break-glass", """
[섹션 전환]
ECS 과정에서 "컨테이너에 로그인하는 길"은 사실상 ECS Exec 하나였습니다.
EKS 에서는 몇 개일까요? 청중에게 먼저 물어보세요. 보통 3~5개라는 답이 나옵니다. 저희가 센 것은 13개입니다.
""")

s = new("들어가는 길 13개", "LAB 03", ["2.6.2", "2.5.5"])
table(s, L, T, CW, [
    ["#", "경로", "차단", "탐지"],
    ["1–3", "kubectl exec · attach · port-forward", "RBAC + VAP deny-interactive-access", "PodExec, PodAttach…"],
    ["4", "kubectl debug (임시 컨테이너)", "VAP (pods/ephemeralcontainers)", "EphemeralContainer"],
    ["5", "nodes/proxy → kubelet 직접", "VAP + RBAC 에 아무에게도 안 줌", "NodesProxy"],
    ["6", "셸 있는 파드를 새로 띄우기", "VAP image-provenance + distroless", "—"],
    ["7", "AWS 관리형 Edit/Admin 정책", "쓰지 않음 (pods/exec 포함)", "EventBridge"],
    ["8", "파드 안 쿠버네티스 토큰", "자동 마운트 금지 (VAP)", "—"],
    ["9–10", "노드 SSM · SSH", "Auto Mode 노드에 없음", "—"],
    ["11", "파드 → IMDS → 노드 역할", "IMDSv2 + 홉 1", "GuardDuty"],
    ["12", "aws-auth ConfigMap", "authenticationMode=API", "RbacChange"],
    ["13", "인터넷 → API 서버", "공개 주소 끄기 (워크샵: 내 IP)", "Config, Anonymous"],
], col_w=[0.8, 3.9, 4.3, 2.4], size=13, row_h=0.43)
notes(s, """
[경로 지도 — 6분]
하나씩 짚되, 처음 듣는 사람이 놀라는 것 위주로 설명합니다.

4번 kubectl debug: 앞에서 말한 임시 컨테이너입니다. 셸 없는 이미지 옆에 도구를 붙입니다.

5번 nodes/proxy: 많이 모르는 길입니다. nodes/proxy 권한이 있으면 API 서버를 거쳐 노드의 kubelet API 를 직접 부를 수 있고,
kubelet 에는 컨테이너 안에서 명령을 실행하는 API 가 있습니다. pods/exec 권한 없이도 exec 가 되는 셈입니다.
그리고 kubelet 에 직접 붙는 경우는 API 서버의 승인 정책을 안 거칩니다. 그래서 RBAC 에서 아무에게도 안 주는 것이 핵심입니다.
(Lab 11 에서 보겠지만, CloudWatch 에이전트 애드온이 이 권한을 가지고 있었습니다.)

6번: exec 를 막아도 배포 권한이 있으면 셸 있는 이미지로 새 파드를 띄우면 됩니다. 그래서 '승인된 레지스트리 + 다이제스트'만 허용합니다.

7번: 가장 흔한 실수. "배포만 하라고" AWS 관리형 AmazonEKSEditPolicy 를 주면 그 안에 pods/exec 가 들어 있습니다.
쿠버네티스 기본 edit 역할과 같기 때문입니다. 배포 권한이 곧 로그인 권한이 됩니다.

8번: 파드에 기본으로 마운트되는 쿠버네티스 토큰. 앱이 털리면 그 토큰으로 API 서버를 부를 수 있습니다.

ECS 와 비교하면 길이 3배 이상 많습니다. 하지만 각 길을 닫는 도구도 더 세밀합니다.
""")

s = new("왜 두 겹인가: RBAC(누가) + 승인 정책(무엇을)", "LAB 03", ["2.5.5", "2.5.6"])
code(s, L, T, Inches(6.6), Inches(4.4), """
# k8s/policies/deny-interactive-access.yaml (요약)
kind: ValidatingAdmissionPolicy
spec:
  failurePolicy: Fail
  matchConstraints:
    resourceRules:
      - operations: ["CONNECT"]
        resources: ["pods/exec", "pods/attach",
                    "pods/portforward", "pods/proxy",
                    "nodes/proxy"]
      - operations: ["UPDATE"]
        resources: ["pods/ephemeralcontainers"]
  validations:
    - expression: >-
        request.userInfo.groups.exists(g,
          g == 'eksdd:breakglass')
""", 13)
text(s, Inches(7.5), T, Inches(5.2), Inches(4.8), [
    "**RBAC 만으로 부족한 이유",
    "- 권한은 실수로 넓어지기 쉽다",
    "- 관리형 Edit/Admin 에 pods/exec 포함",
    "- 클러스터 관리자는 당연히 exec 가능",
    "",
    "**승인 정책은 요청 자체를 본다",
    "- break-glass 그룹이 아니면",
    "  **클러스터 관리자의 exec 도 거부**",
    "- RBAC 실수 하나로 뚫리지 않음",
    "- 거부 이력이 감사 로그에 남음",
], 16)
notes(s, """
[두 겹 — 4분]
보안에서 '심층 방어'라고 부르는 구조입니다.
RBAC 는 "이 사람에게 이 권한이 있나"를 봅니다. 승인 정책은 "이 요청이 허용되는 종류인가"를 봅니다.
둘은 서로 독립적이라 한쪽이 실수해도 다른 쪽이 막습니다.

가장 강력한 점: 클러스터 관리자도 exec 를 못 합니다.
"관리자는 다 할 수 있어야 하지 않나?" 질문이 나옵니다. 답은 "관리자 권한이 털리는 경우를 생각하라"입니다.
관리자 자격 증명이 유출돼도 운영 컨테이너 안으로는 못 들어갑니다. 들어가려면 break-glass 절차(MFA, 알림, 1시간)를 거쳐야 합니다.

물론 관리자는 이 정책을 지울 수 있습니다. 그래서 정책 변경 자체를 감사 로그 경보(GuardrailChange)로 잡습니다.
"막을 수 없는 것은 반드시 알린다"가 원칙입니다.

CONNECT 라는 동작이 낯설 수 있습니다. exec, attach, port-forward 는 HTTP 연결을 업그레이드하는 요청이라 쿠버네티스에서 CONNECT 동작으로 분류됩니다.
임시 컨테이너는 파드의 하위 리소스를 UPDATE 하는 방식이라 따로 적었습니다.
""")

s = new("막았다는 증거: verify-blocked.sh (실제 EKS)", "LAB 03 · 실측", ["2.6.2"])
image(s, "terminal-verify-blocked.png", Inches(1.3), Inches(1.45), h=Inches(4.15))
callout(s, L, Inches(5.7), CW, Inches(1.1), "13개 중 12 BLOCKED, 1 PARTIAL (2026-12-12)",
        ["attach 는 거부 전에 \"If you don't see a command prompt…\" 를 먼저 찍는다 — 접속된 게 아니다. -v=6 으로 보면 403"], GREEN)
notes(s, """
[증거 — 3분]
"막았습니다"라고 말하는 것과 "막혔다는 걸 보여 드리겠습니다"는 심사에서 완전히 다릅니다.
이 스크립트는 각 경로를 실제로 시도하고, 거부된 이유(근거)까지 출력합니다. 출력 자체가 ISMS-P 2.6.2 증적입니다.

6, 7번은 --as 로 배포 담당 사용자를 흉내 냈습니다. 근거가 RBAC 메시지입니다.
1~5번은 관리자로 시도했고 근거가 승인 정책입니다. 두 겹이 각각 동작한다는 것을 보여 줍니다.

attach 함정: kubectl attach 는 연결을 시도하기 전에 "If you don't see a command prompt, try pressing enter" 를 먼저 출력합니다.
처음 보면 접속된 줄 압니다. 실제로는 바로 403 으로 끊깁니다. 스크립트는 종료 코드와 메시지로 판정합니다.

13번 PARTIAL 은 의도입니다. 워크샵에서 노트북으로 kubectl 을 써야 하니 공개 주소를 내 IP 하나에 열었습니다.
운영에서는 꺼야 하고, Config 규칙이 일부러 NON_COMPLIANT 로 표시합니다.
""")

s = new("탐지: 감사 로그 → 지표 필터 8개 → 경보", "LAB 03", ["2.9.4", "2.11.3"])
table(s, L, T, Inches(6.4), [
    ["경보", "kind 실로그 시험"],
    ["PodExec", "6/6 · 오탐 0/30"],
    ["PodAttachOrPortForward", "4/4 · 0/30"],
    ["EphemeralContainer", "1/1 · 0/30"],
    ["NodesProxy", "1/1 · 0/30"],
    ["RbacChange", "20/20 · 0/30"],
    ["GuardrailChange", "10/10 · 0/30"],
    ["SecretReadByHuman", "3/3 · 0/30"],
    ["AnonymousRequest", "1/1 · 0/30"],
], col_w=[3.6, 2.8], size=13, row_h=0.45)
callout(s, Inches(7.3), T, Inches(5.4), Inches(2.4), "실배포 문제 1: 경보가 하나도 안 울렸다",
        ["필터는 exec 4건을 셌는데 경보는 OK.",
         "감사 로그가 1~3분 늦게 도착 + 경보는 최근 1분만 봄 + 지표 기본값 0 이 빈 시간을 먼저 채움",
         "→ 5분 중 1분(M of N), 기본값 제거"], RED)
callout(s, Inches(7.3), Inches(4.25), Inches(5.4), Inches(1.6), "수정 후",
        ["8개 모두 시도 1~2분 안에 ALARM"], GREEN)
text(s, Inches(7.3), Inches(6.0), Inches(5.4), Inches(0.6), "시험: aws logs test-metric-filter (AWS 에 아무것도 안 만듦)", 13, MUTED)
notes(s, """
[탐지 — 5분]
승인 정책에 거부된 시도도 감사 로그에 남습니다. 그래서 '시도 횟수'를 셀 수 있습니다.
막았는데 왜 알림이 필요한가? 누군가 시도했다는 것 자체가 사건이기 때문입니다. 자격 증명 유출의 첫 신호일 수 있습니다.

지표 필터는 배포하기 전에 시험했습니다. kind 에서 만든 진짜 감사 로그를 aws logs test-metric-filter API 에 넣으면,
AWS 에 아무것도 만들지 않고 "이 패턴이 이 로그 몇 줄에 맞나"를 알려 줍니다. 잡아야 할 것과 오탐 둘 다 셌습니다.

그런데 실제 EKS 에서는 경보가 하나도 안 울렸습니다. 지표 필터는 정확히 셌는데요.
원인은 시간입니다.
 - EKS 감사 로그는 CloudWatch 에 1~3분 늦게 도착합니다.
 - 경보는 "최근 1분" 데이터만 봤습니다. 늦게 온 데이터는 이미 지나간 1분에 들어갑니다.
 - 게다가 지표 기본값을 0 으로 해 뒀더니, 데이터가 오기 전에 0 이 먼저 채워져서 "문제 없음"으로 판정됐습니다.
고친 방법: 5분을 보고 그중 1분이라도 넘으면 경보(M of N). 기본값은 없앴습니다.

이 문제는 kind 시험으로는 절대 못 찾습니다. 로그 전달 지연은 실제 환경에만 있기 때문입니다.
"탐지 규칙은 실제 환경에서 실제로 울려 봐야 한다" — GameDay 의 탐지 버전입니다.
""")

shot("거부된 시도도 감사 로그에 남는다", "LAB 03 · 화면", ["2.6.2", "2.9.4"],
     "terminal-audit-log-query.png",
     ["- 전부 403(거부)인데도 누가 · 언제 · 어느 파드에 · 어떤 방법(exec/attach/portforward/ephemeralcontainers/proxy)으로 시도했는지 남는다",
      "- kubectl --as 로 흉내 낸 시도도 user.username 에는 '실제로 요청한 사람'으로 남는다 (흉내 대상은 impersonatedUser)"], """
[감사 로그 조회 — 2분]
verify-blocked.sh 직후 Logs Insights 로 조회한 실제 결과입니다. 계정 ID 와 사용자 이름은 가렸습니다.
모든 줄이 403, 즉 거부입니다. 그래도 기록은 남습니다. 이게 경보의 원천이고 2.6.2·2.9.4 증적입니다.

하나 더: 배포 담당 역할을 --as 로 흉내 낸 시도도 username 에는 흉내를 낸 관리자로 남습니다.
"누가 흉내를 냈나"가 남으므로 impersonate 권한 자체도 강력한 권한으로 관리해야 합니다.
""", h=4.3)

shot("감사 경보: 시도 1~2분 안에 울린다", "LAB 03 · 화면", ["2.11.3"],
     "console-cloudwatch-audit-alarms.png",
     ["- 8개 중 6개 경보 상태 — 위 시도에 반응. 조건 '5 분 내 1개의 데이터 포인트' 가 실배포에서 고친 부분",
      "- RbacChange · shop-5xx 는 이미 울렸다가 정상으로 돌아온 상태 (매니페스트 적용 때, Lab 07 불량 릴리스 때)"], """
[경보 화면 — 2분]
조건 열을 보세요. "5 분 내 1개의 데이터 포인트". 처음에는 1분짜리였고 한 번도 안 울렸습니다.
감사 로그가 1~3분 늦게 오기 때문입니다. 이 한 줄이 실배포에서 고친 것입니다.

RbacChange 가 '정상'인 것은 고장이 아닙니다. 매니페스트를 처음 적용할 때 사람이 RoleBinding 을 만들어서 한 번 울렸고, 10분 뒤 돌아왔습니다.
운영에서는 이 경보가 "배포 파이프라인 외의 사람이 RBAC 를 바꿨다"를 알려 주도록, 파이프라인 역할은 필터에서 빼는 식으로 다듬습니다.
""", h=4.6)

s = new("감사 로그가 알려 준 것 두 가지 (실측)", "LAB 03 · 실측", ["2.9.4"])
callout(s, L, T, Inches(5.9), Inches(4.4), "실배포 문제 2: 익명 요청",
        ["EKS 는 인증 없는 리소스 요청을 system:anonymous 가 아니라",
         "사용자 없음 + 401, ResponseStarted 단계로만 기록 (kind 는 system:anonymous + 403)",
         "",
         "상태 확인 익명 요청(/healthz · /livez · /readyz)은 15분에 약 1,270건",
         "→ 익명 요청을 전부 셌다면 경보가 계속 울렸을 것",
         "",
         "최종 패턴: (anonymous && resource && ResponseComplete) || code = 401"], ORANGE)
callout(s, Inches(6.8), T, Inches(5.9), Inches(4.4), "실배포 문제 3: 감사 로그 안의 액세스 키 ID",
        ["IAM 사용자로 kubectl 을 쓰면 user.extra 에 액세스 키 ID 가 남는다",
         "",
         "→ 감사 로그 그룹을 읽을 수 있는 사람도 통제 대상",
         "→ 사람은 IAM 사용자 대신 역할(Identity Center)로 접속",
         "",
         "감사 로그는 '보호해야 할 데이터'이기도 하다"], RED)
notes(s, """
[감사 로그의 두 얼굴 — 4분]
익명 요청 이야기. kind 에서 처음 만든 패턴은 익명 요청을 전부 셌는데, 19건 중 18건이 상태 확인 요청이었습니다.
그래서 "리소스에 접근한 익명 요청"만 세도록 고쳤습니다.
그런데 실제 EKS 에서는 그것도 안 잡혔습니다. EKS 는 인증 없는 리소스 요청을 사용자 이름 없이 401 로, 그것도 응답 시작 단계에만 남겼습니다.
kind 와 EKS 의 감사 로그 형식이 다릅니다. 같은 쿠버네티스라도 인증 앞단이 다르기 때문입니다.
두 경우를 모두 잡도록 패턴을 바꿨습니다.

1,270건이라는 숫자를 기억하세요. 15분 동안 상태 확인 요청만 이만큼입니다. 탐지 규칙을 대충 만들면 경보가 소음이 되고,
소음이 된 경보는 아무도 안 봅니다. 그게 탐지 실패보다 더 나쁩니다.

액세스 키 ID 이야기. 감사 로그를 열어 보다가 발견했습니다. IAM 사용자 자격 증명으로 접속하면 그 액세스 키 ID 가 감사 로그에 남습니다.
비밀 키는 아니지만, 누가 어떤 키를 쓰는지 알려 주는 정보입니다.
감사 로그는 보안팀의 도구이면서 동시에 보호해야 할 데이터입니다. 로그 그룹 읽기 권한도 최소화하세요.
""")

s = new("비상 접속 (break-glass)", "LAB 03", ["2.5.5", "2.5.6", "2.9.4"])
table(s, L, T, CW, [
    ["단계", "무엇을", "남는 기록"],
    ["1", "티켓 발급 → eksdd-breakglass 역할을 MFA 로 (세션 1시간)", "CloudTrail AssumeRole + SNS 알림"],
    ["2", "update-kubeconfig --role-arn <BreakGlassRoleArn>", "—"],
    ["3", "shop 네임스페이스에서만 exec (Role 범위)", "감사 로그: assumed-role/eksdd-breakglass/<세션>"],
    ["4", "세션 만료 → 사후 검토", "Logs Insights 결과 + CloudTrail + 티켓 묶어 보관"],
], col_w=[0.8, 6.6, 4.6], size=14, row_h=0.6)
callout(s, L, Inches(4.9), CW, Inches(1.6), "주의",
        ["distroless 라 break-glass 로도 exec -- sh 는 안 된다. 디버깅 절차가 필요하면 break-glass 그룹에 임시로",
         "pods/ephemeralcontainers 를 주고 승인된 디버그 이미지를 쓰는 절차를 따로 만든다 (정책은 이미 그룹 허용)"])
notes(s, """
[break-glass — 3분]
로그인을 막았으면, 진짜 장애 때 들어갈 방법도 정해 둬야 합니다. 그렇지 않으면 장애 중에 누군가 정책을 지우고 들어갑니다.
그게 가장 나쁜 결과입니다. 통제도 사라지고 기록도 엉망이 됩니다.

break-glass 의 조건:
 - 누구나 쓸 수 있지만 쓰는 순간 모두가 안다 (SNS 알림)
 - 짧다 (1시간)
 - 범위가 좁다 (shop 네임스페이스만)
 - 사후에 검토한다

솔직히 말씀드리면, 이 부분은 실배포에서 자동으로 시험하지 못했습니다. MFA 가 필요한 역할이라 스크립트로 맡을 수 없었습니다.
권한 범위는 --as 흉내로 확인했고(kind 시험), 알림 규칙은 코드로 검사했습니다. 각자 환경에서 한 번은 꼭 사람이 직접 연습하세요.
""")

# ====================================================================== Lab 04-05
section("04–05", "이미지 반입과 네트워크 분리",
        "노드 역할이 모든 이미지를 받는다 · NetworkPolicy 는 기본 허용 · 켜는 곳이 두 군데", """
[섹션 전환]
반입 파이프라인 자체는 ECS 과정의 SupplyChain 스택을 그대로 씁니다. 레지스트리 쪽 설정이라 오케스트레이터와 무관합니다.
이 섹션에서는 "실행 시점" 통제가 어디로 옮겨 가는지, 그리고 네트워크 분리가 ECS 와 얼마나 다른지 봅니다.
""")

s = new("이미지 반입: 실행 시점 통제가 클러스터 안으로", "LAB 04", ["2.6.7", "2.10.9"])
table(s, L, T, CW, [
    ["통제", "ECS", "EKS"],
    ["승인된 레지스트리만", "실행 역할의 ECR 권한 범위 + 이미지 게이트", "노드 역할이 pull (계정 전체 ECR) → 승인 정책으로 제한"],
    ["태그 금지", "이미지 게이트 Lambda", "VAP image-provenance 의 @sha256 검사"],
    ["취약점 차단", "블루/그린 PRE_SCALE_UP 훅", "배포 훅 없음 → 승격 단계(approved/)에서 막는 것이 기본"],
    ["서명 검증", "managed signing + 게이트", "VAP 는 외부 호출 불가 → Kyverno verifyImages / Ratify"],
], col_w=[2.4, 4.4, 5.4], size=14, row_h=0.62)
code(s, L, Inches(4.9), CW, Inches(1.3), """
# 승인 영역(approved/*)만 실행되도록 좁히기 — 정책은 ConfigMap 을 파라미터로 읽는다
kubectl -n kube-system patch cm eksdd-image-policy --type merge \\
  -p "{\\"data\\":{\\"registry\\":\\"$REGISTRY/approved\\"}}"
""", 13)
notes(s, """
[반입 — 4분]
ECS 에서는 서비스마다 실행 역할이 달라서 "이 서비스는 이 리포지토리만"을 IAM 으로 강제할 수 있었습니다.
EKS 는 노드가 여러 서비스의 파드를 함께 돌립니다. 이미지를 받는 주체는 노드 역할 하나이고,
Auto Mode 기본 노드 정책(AmazonEC2ContainerRegistryPullOnly)은 계정의 모든 ECR 을 받을 수 있습니다.

그래서 두 가지 방법이 있습니다.
 1) 리포지토리 정책으로 노드 역할이 받을 수 있는 리포지토리를 제한
 2) 승인 정책으로 파드가 요청할 수 있는 이미지를 제한 (이 워크샵)
2번의 장점은 거부 이력이 감사 로그에 남는다는 것입니다. 둘 다 하면 가장 좋습니다.

승인 정책은 ConfigMap 을 파라미터로 읽습니다(paramKind). 정책 코드를 안 바꾸고 허용 레지스트리만 바꿀 수 있습니다.
registry 를 approved 로 좁히면 반입 절차를 거치지 않은 이미지는 새 파드가 뜨지 않습니다.

서명 검증은 VAP 로 못 합니다. CEL 은 외부 API 를 부를 수 없기 때문입니다. Kyverno 나 Ratify 같은 웹훅이 필요합니다.
ISMS-P 상 서명 검증이 필수는 아니므로, "승격 단계에서 서명 + 실행 시점 다이제스트 고정"으로 대체하는 것도 합리적입니다.
웹훅을 넣으면 웹훅 장애 시 동작(failurePolicy)까지 설계해야 한다는 점도 비용입니다.
""")

s = new("NetworkPolicy: 기본 허용, 켜는 곳이 두 군데", "LAB 05", ["2.6.1"])
code(s, L, T, Inches(5.6), Inches(3.4), """
# 1) 컨트롤러 켜기 (Auto Mode 기본 꺼짐)
kind: ConfigMap
metadata:
  name: amazon-vpc-cni
  namespace: kube-system
data:
  enable-network-policy-controller: "true"
---
# 2) 노드에서 강제 + 이벤트 로그
kind: NodeClass
spec:
  networkPolicy: DefaultAllow
  networkPolicyEventLogs: Enabled
""", 13)
table(s, Inches(6.5), T, Inches(6.2), [
    ["shop 정책", "왜"],
    ["default-deny", "기본 거부"],
    ["allow-dns (53)", "이름 풀이"],
    ["api ← VPC 대역 8080", "ALB (target-type ip)"],
    ["api → backend 8080", "서비스 호출"],
    ["api → VPC 대역 443", "VPC 엔드포인트"],
    ["api → 169.254.170.23:80", "Pod Identity 에이전트"],
    ["backend ← api 만", "api 만 부를 수 있음"],
], col_w=[3.2, 3], size=13, row_h=0.45)
callout(s, L, Inches(5.25), Inches(5.6), Inches(1.4), "함정",
        ["ConfigMap 을 빼먹으면 정책은 만들어지지만 아무 효과가 없다. 에러도 없다."], RED)
notes(s, """
[NetworkPolicy — 4분]
ECS 의 보안 그룹은 기본 거부입니다. 규칙을 안 적으면 아무것도 안 통합니다.
쿠버네티스 NetworkPolicy 는 반대로 기본 허용입니다. 네임스페이스마다 default-deny 를 넣어야 거부가 시작됩니다.

그리고 Auto Mode 에서는 정책을 강제하는 컨트롤러 자체가 꺼져 있습니다. 두 군데를 켜야 합니다.
 1) VPC CNI ConfigMap 의 enable-network-policy-controller
 2) NodeClass 의 networkPolicy 설정 (이벤트 로그도 여기서)
ConfigMap 을 빼먹으면? NetworkPolicy 오브젝트는 잘 만들어지고, kubectl get 으로도 보이고, 아무 효과가 없습니다.
"정책 목록 캡처"만 증적으로 내면 심사는 통과하는데 실제로는 다 통하는 상태가 됩니다.
그래서 다음 슬라이드처럼 "막혀야 할 연결이 막히는지"를 반드시 직접 시험합니다.

열어야 하는 길 중 가장 많이 놓치는 것: Pod Identity 에이전트(169.254.170.23:80).
노드에서 도는 에이전트라 VPC 대역이 아닙니다. 빠뜨리면 앱이 AWS 자격 증명을 못 받아서 NoCredentialProviders 오류가 납니다.
""")

s = new("NetworkPolicy 는 '새 연결'만 막는다 (재배포 실측)", "LAB 05 · 실측", ["2.6.1"])
image(s, "terminal-networkpolicy-test.png", Inches(0.6), Inches(1.45), h=Inches(3.7))
callout(s, Inches(0.6), Inches(5.3), CW, Inches(1.45), "교훈 — 격리는 정책 변경만으로 끝나지 않는다",
        ["정책을 바꿔도 이미 맺은 연결(keep-alive)은 20초 넘게 살아 있었다. backend 를 재시작해 새 연결을 맺자 502.",
         "사고 대응: 정책 변경 + 파드 재시작(또는 노드 격리). 시험: '막혔는지'는 반드시 새 연결로 확인"], RED)
notes(s, """
[NetworkPolicy 강제 시험 — 5분. 재배포에서 새로 찾은 것]
로그인을 막아 놨기 때문에 파드 안에서 curl 을 칠 수 없습니다. 그래서 앱이 스스로 backend 를 부르는 /api/chain 으로 시험합니다.

순서대로 보겠습니다.
 1) 평소 200.
 2) backend 정책을 app: nobody 로 바꿔서 아무도 못 들어오게 했습니다.
 3) 20초 뒤에도 200 입니다. 처음 재배포 때는 60초를 기다려도 200 이었습니다.
    정책 기능이 꺼진 줄 알고 확인해 봤는데, 컨트롤러는 켜져 있었고 PolicyEndpoint 도 올바르게 계산돼 있었습니다.
 4) 원인은 연결입니다. api 의 HTTP 클라이언트는 backend 와 맺은 연결을 계속 재사용합니다(keep-alive).
    VPC CNI 의 네트워크 정책은 이미 성립된 연결은 끊지 않고, 새 연결부터 막습니다.
    backend 를 재시작해서 연결을 새로 맺게 하자
 5) 바로 502, 5초 시간 초과.
 6) 되돌리면 200.

처음 실배포에서 5초 만에 막혔던 것은 마침 그때 연결이 새로 맺어졌기 때문으로 보입니다. 운이었습니다.

이 결과가 왜 중요한가: 침해 사고 대응에서 "이 파드를 격리하라"는 지시를 받고 NetworkPolicy 만 바꾸면, 공격자가 이미 맺어 둔 연결(예: 외부로 나가는 리버스 셸, DB 연결)은 그대로 살아 있습니다.
정책 변경 후 파드를 재시작하거나 노드를 격리해야 격리가 끝납니다. 사고 대응 절차서에 이 한 줄을 넣으세요.

그리고 NetworkPolicy 시험 증적을 만들 때도 '새 연결'로 시험해야 합니다. 그렇지 않으면 "정책이 동작하지 않는다"는 잘못된 결론이나, 반대로 우연히 맞은 결과를 증적으로 내게 됩니다.
ISMS-P 2.6.1 증적: 정책 덤프 + 이 시험 결과(날짜 포함) + 정책 이벤트 로그.
""")

# ====================================================================== Lab 06
section("06", "대규모 트래픽: 두 단계 확장",
        "HPA 가 파드를 늘리고, 자리가 없으면 Auto Mode 가 노드를 늘린다", """
[섹션 전환]
ECS Fargate 는 태스크 하나가 작은 VM 하나라서 확장 단계가 하나였습니다.
EKS 는 파드를 먼저 늘리고, 자리가 없으면 노드를 늘리는 두 단계입니다. 어느 단계가 느린지 재 봅니다.
""")

s = new("기동 시간 실측: 자리가 있으면 3초, 없으면 31초", "LAB 06 · 실측", ["2.9.2"])
table(s, L, T, CW, [
    ["경우", "파드", "Ready 까지", "내역"],
    ["기존 노드에 자리 있음 (3→12)", "9개", "중앙값 3초, 최대 3초", "이미지 이미 있음"],
    ["새 노드 필요 (12→40)", "28개", "중앙값 31초, 최대 33초", "노드 준비 18~27초, 이미지 ≤1초"],
    ["(참고) ECS Fargate", "—", "태스크 시작 24~38초", "ENI ~25초"],
], col_w=[3.6, 1.2, 3.4, 3.8], size=15, row_h=0.6)
text(s, L, Inches(4.3), CW, Inches(2.4), [
    "- 새 노드 7대 (c7g.large 6 + xlarge 1) 가 3개 AZ 에",
    "- 시간의 대부분은 **노드 준비**. 이미지(distroless, 작음)는 1초 이하",
    "- **노드 여유분이 곧 확장 속도** → 낮은 우선순위 '자리 맡기' 파드로 노드를 미리 확보",
    "- 요청 수 기준 확장은 HPA 기본에 없다 → KEDA aws-cloudwatch 스케일러",
], 16)
notes(s, """
[기동 시간 — 4분]
measure-pod-startup.sh 가 파드마다 스케줄, 노드 준비, 이미지 받기, 시작, Ready 시간을 나눠서 보여 줍니다.

결과는 극명합니다. 노드에 자리가 있으면 3초, 새 노드가 필요하면 31초.
31초 중 대부분은 EC2 가 뜨고 노드가 클러스터에 등록되는 시간(18~27초)입니다. 이미지 받기는 1초도 안 걸렸습니다.
Lab 01 의 작은 이미지가 여기서 효과를 냅니다. 큰 이미지였다면 여기에 수십 초가 더해졌을 것입니다.

ECS Fargate 와 비교하면 새 노드가 필요한 경우는 비슷합니다. 차이는 자리가 있으면 3초라는 것.
그래서 EKS 의 확장 전략은 "노드 여유분을 얼마나 둘 것인가"로 바뀝니다.
흔한 기법: 우선순위가 낮은 빈 파드(pause)를 띄워서 자리를 맡아 두고, 진짜 파드가 오면 그 파드를 밀어냅니다.
진짜 파드는 3초에 뜨고, 밀려난 빈 파드가 새 노드를 기다립니다.

HPA 는 CPU 50% 기준, 확장은 30초마다 100% 까지 공격적으로 설정했습니다.
ECS 의 ALBRequestCountPerTarget 같은 요청 수 기준은 HPA 기본에 없어서 KEDA 예시(미검증)를 넣어 뒀습니다.
""")

s = new("함정: AZ 분산은 '놓을 때'만 지켜진다 (실측)", "LAB 06 · 실측", ["2.12.1"])
table(s, L, T, CW, [
    ["상황", "실측 분포", "원인", "대책"],
    ["40 → 3 으로 축소", "2a:0 · 2b:1 · 2c:2", "축소할 때 어느 파드를 지울지는\n분산을 보지 않음", "축소 후 rollout restart\n또는 descheduler"],
    ["롤링 배포 중", "2a:2 · 2b:1 · 2c:0", "이전 버전 파드까지\n분산 계산에 포함", "matchLabelKeys:\n[pod-template-hash]"],
    ["첫 배포 (재배포 실측)", "5개 모두 2b 노드 하나", "그 순간 Ready 노드가 있는 AZ 만 셈\n→ skew 0 으로 판단", "minDomains: 3"],
], col_w=[2.4, 2.8, 3.8, 3], size=14, row_h=0.85)
callout(s, L, Inches(5.0), CW, Inches(0.95), "왜 중요한가",
        ["2a 에 api 가 0개인 상태에서 Lab 09 의 2a 차단 실험 → '오류 0' = 가짜 안심"], RED)
text(s, L, Inches(6.1), CW, Inches(0.5),
     "무중단 4종 세트: preStop.sleep 15 · deregistration_delay 10 · PDB maxUnavailable 1 · topologySpread (AZ 필수)", 14, MUTED)
notes(s, """
[AZ 분산 함정 — 4분]
topologySpreadConstraints 로 "AZ 마다 고르게"를 필수로 걸었습니다. 그런데 실제로는 두 번 깨졌습니다.

첫째, 축소. 40개에서 3개로 줄였더니 2a 에 하나도 안 남았습니다.
분산 규칙은 파드를 '놓을 때' 스케줄러가 보는 규칙입니다. 줄일 때 어느 파드를 지울지는 ReplicaSet 이 정하는데, 분산을 고려하지 않습니다.
이 상태에서 2a 를 차단하는 장애 실험을 했더니 "오류 0" 이 나왔습니다. 당연합니다. 2a 에 api 가 없었으니까요.
실험이 성공한 게 아니라, 실험이 아무것도 시험하지 않은 겁니다. 가장 위험한 종류의 결과입니다.

둘째, 롤링 배포. 새 버전 파드를 놓을 때 이전 버전 파드도 분산 계산에 들어가서 한쪽으로 쏠렸습니다.
matchLabelKeys 에 pod-template-hash 를 넣으면 "같은 버전끼리만" 분산을 계산합니다. 매니페스트에 반영했습니다.

아래 4종 세트는 노드가 자주 바뀌는 EKS 에서 무중단을 위한 기본입니다.
Auto Mode 는 노드를 정리(consolidation)하고 주기적으로 교체(이 NodePool 은 14일)하기 때문에 PDB 가 필수입니다.
ECS 는 앞의 두 개만 신경 쓰면 됐습니다.

셋째, 재배포에서 새로 본 것. 처음 배포한 api 3개와 backend 2개가 모두 2b 의 노드 하나에 놓였습니다.
Auto Mode 가 shop 노드를 세 AZ 에 주문했는데, 2b 노드가 몇 초 먼저 Ready 가 됐습니다.
스케줄러는 분산을 "지금 노드가 있는 AZ" 만으로 계산합니다. AZ 가 하나뿐이니 전부 거기 놓아도 차이가 0, 규칙 위반이 아닙니다.
DoNotSchedule 로 '필수'를 걸어도 막지 못합니다.
minDomains: 3 을 넣으면 AZ 가 3개 미만으로 보일 때 없는 AZ 를 '0개'로 세서, 각 AZ 에 하나씩만 놓고 나머지는 기다립니다.
넣고 다시 배포하자 2a, 2b, 2c 에 하나씩 놓였습니다. 매니페스트에 반영했습니다.
노드를 미리 만들어 두지 않는 Auto Mode·Karpenter 환경에서는 거의 필수 설정입니다.
""")

# ====================================================================== Lab 07
section("07", "무중단 배포: 블루/그린이 없다면",
        "롤링 배포는 readiness 만 본다 · Argo Rollouts 로 조립하기", """
[섹션 전환]
ECS 과정의 Lab 07 에서는 불량 릴리스를 스모크 테스트 훅이 잡아서 운영 트래픽 노출이 0 이었습니다.
같은 불량 릴리스를 EKS 기본 롤링 배포로 내보내면 어떻게 될까요?
""")

s = new("같은 불량 릴리스, 다른 결과 (실측)", "LAB 07 · 실측", ["2.8.6", "2.9.1"])
code(s, L, T, CW, Inches(1.5), """
kubectl -n shop set env deploy/api FAIL_RATE=0.3              # 요청의 30% 를 500 으로
kubectl -n shop rollout status deploy/api --timeout=120s      # → 10초 만에 "successfully rolled out"
""", 13)
table(s, L, Inches(3.3), Inches(7.4), [
    ["단계", "EKS 롤링 (실측)"],
    ["rollout status", "10초 만에 '성공'"],
    ["이후 요청 200개", "200 응답 140, 오류 60 (30%)"],
    ["rollout undo 직후 200개", "오류 9 (preStop 15초 동안 불량 파드 응답)"],
    ["5xx 지표 필터", "5분 73건 → eksdd-shop-5xx ALARM"],
], col_w=[3, 4.4], size=14, row_h=0.5)
callout(s, Inches(8.3), Inches(3.3), Inches(4.4), Inches(2.6), "ECS 네이티브 블루/그린",
        ["같은 릴리스를 테스트 리스너 스모크 테스트가 차단",
         "",
         "운영 트래픽 노출 0"], GREEN)
notes(s, """
[불량 릴리스 — 5분. 이 과정에서 ECS 와 EKS 차이가 가장 크게 드러나는 장면]
FAIL_RATE=0.3 은 앱이 요청의 30% 에 500 을 돌려주게 하는 옵션입니다. 앱은 살아 있고 readiness 도 통과합니다.
"살아 있지만 틀린" 릴리스입니다. 실제 장애의 상당수가 이런 모양입니다.

쿠버네티스 롤링 배포는 readiness 만 봅니다. 그래서 10초 만에 "성공"이라고 보고했습니다.
그 뒤 200개 요청 중 정확히 30% 인 60개가 오류였습니다. 불량 릴리스가 운영 트래픽에 100% 나간 것입니다.

되돌린 직후에도 9개 오류가 났습니다. 무중단을 위해 넣은 preStop 15초 때문입니다.
종료 중인 불량 파드가 ALB 에서 빠지는 동안 계속 응답합니다. 무중단 장치가 불량 버전에도 똑같이 적용되는 셈입니다.

5xx 지표 필터는 73건을 세어 경보를 울렸습니다. 감지는 됐습니다. 하지만 아무것도 되돌리지 않았습니다.
ECS 는 같은 상황에서 경보가 롤백을 걸었습니다.

ISMS-P 2.8.6 변경 관리 관점: "배포 전에 검증하고, 실패하면 되돌린다"를 플랫폼이 해 주느냐, 내가 조립하느냐의 차이입니다.
""")

shot("재배포에서 다시 재 보니: 9초 '성공', 32% 오류", "LAB 07 · 화면", ["2.8.6"],
     "terminal-bad-release-rolling.png",
     ["- 같은 실험을 다시 해도 결과가 같다: rollout status 9초 만에 성공 → 200개 중 63개 오류",
      "- undo 직후에도 64개 — 되돌리는 동안 불량 파드가 계속 응답. 30초 뒤에야 0"], """
[재현 — 1분]
재배포 때 같은 실험을 다시 해서 화면으로 남겼습니다. 숫자가 거의 같습니다. 우연이 아니라 롤링 배포의 구조적인 한계라는 뜻입니다.
undo 직후 오류가 64개로 처음 실배포(9개)보다 많았던 것은, 되돌리는 롤링도 한 파드씩 바꾸기 때문입니다. 되돌리기에도 시간이 걸립니다.
""", h=4.4)

s = new("우회: Argo Rollouts 로 조립하기", "LAB 07", ["2.8.6"])
table(s, L, T, Inches(6.6), [
    ["ECS 기능", "EKS 우회"],
    ["Blue/Green (테스트 리스너)", "Rollouts blueGreen (preview 서비스)"],
    ["Canary / Linear", "Rollouts canary + ALB 가중치"],
    ["라이프사이클 훅", "AnalysisTemplate (Job 스모크 테스트)"],
    ["알람 롤백", "AnalysisTemplate cloudWatch 공급자"],
    ["versionConsistency", "매니페스트 다이제스트 + VAP"],
], col_w=[3, 3.6], size=13, row_h=0.55)
code(s, Inches(7.5), T, Inches(5.2), Inches(3.6), """
strategy:
  canary:
    canaryService: api-canary
    stableService: api
    trafficRouting:
      alb: { ingress: api,
             servicePort: 8080 }
    steps:
      - setWeight: 10
      - analysis:
          templates:
            - templateName: smoke-and-5xx
      - setWeight: 50
      - pause: { duration: 3m }
""", 12)
callout(s, L, Inches(5.3), CW, Inches(1.4), "미검증 예시 (k8s/examples/argo-rollout-canary.yaml)",
        ["Auto Mode 내장 ALB 컨트롤러가 Rollouts 의 가중치 주석을 모두 지원하는지 먼저 확인.",
         "안 되면 AWS Load Balancer Controller 직접 설치 또는 blueGreen(셀렉터 전환) 사용"])
notes(s, """
[Argo Rollouts — 4분]
EKS 에서 ECS 수준의 배포 안전장치를 원하면 Argo Rollouts 가 가장 흔한 답입니다.
Deployment 대신 Rollout 이라는 오브젝트를 쓰고, 단계마다 분석(AnalysisTemplate)을 넣습니다.
10% → 스모크 테스트와 5xx 비율 분석 → 50% → 3분 대기 → 100%. 분석이 실패하면 자동 중단·롤백.

증적 관점의 장점: 분석 결과가 AnalysisRun 이라는 오브젝트로 남습니다. "이 배포는 이런 검증을 이런 값으로 통과했다"가 기록됩니다.
ECS 의 서비스 배포 이력 + 훅 Lambda 로그에 해당합니다.

정직하게 말씀드리면, 이 예시는 실배포에서 시험하지 않았습니다.
특히 Auto Mode 에 내장된 ALB 컨트롤러가 Argo Rollouts 가 쓰는 주석 기반 가중치 라우팅을 다 지원하는지는 확인이 필요합니다.
안 되면 Auto Mode 의 로드밸런싱을 끄고 AWS Load Balancer Controller 를 직접 설치하거나, 서비스 셀렉터만 바꾸는 blueGreen 전략을 쓰세요.

그리고 이건 '도구를 하나 더 운영한다'는 뜻입니다. 컨트롤러 업그레이드, 권한, 장애 시 동작까지 내 책임입니다.
EKS 의 Capabilities(관리형 Argo CD 등)가 이 부담을 일부 덜어 주는 방향입니다(Lab 10).
""")

# ====================================================================== Lab 08-09
section("08–09", "관측성과 GameDay",
        "로그가 세 종류로 늘어난다 · 보안 통제와 장애 실험이 부딪힌다", """
[섹션 전환]
로그 설계에서 ECS 와 가장 다른 점은 "앱 로그 수집기를 내가 깔아야 한다"는 것입니다.
그리고 GameDay 에서는 오늘 만든 보안 통제가 장애 실험을 막는 장면을 보게 됩니다.
""")

s = new("로그 세 종류, 로그 그룹은 먼저 만든다", "LAB 08", ["2.9.4", "2.7.1"])
table(s, L, T, CW, [
    ["로그", "어디에", "누가 만드나"],
    ["AWS API 호출", "CloudTrail", "AWS"],
    ["쿠버네티스 API 호출 (감사)", "/aws/eks/eksdd-cluster/cluster", "EKS 컨트롤 플레인 (5종 모두 켬)"],
    ["앱 표준 출력 (접근 로그)", "/aws/containerinsights/eksdd-cluster/application", "내가 설치한 수집기 (Fluent Bit 애드온)"],
], col_w=[3.2, 5, 3.8], size=14, row_h=0.6)
text(s, L, Inches(4.2), CW, Inches(2.5), [
    "- 수집기가 없으면 앱 로그는 노드에만 → 노드 교체와 함께 사라짐 (접속기록 1년 보존 위반)",
    "- EKS · Fluent Bit 는 로그 그룹이 없으면 **암호화 없이, 영구 보관**으로 직접 만든다",
    "  → ClusterStack 이 로그 그룹 5개를 KMS · 365일로 먼저 만들고, 클러스터 · 애드온이 그 뒤에 생기게 의존",
    "- 감사 로그 비용의 대부분은 컨트롤러의 watch/list → 쿼리 범위를 좁히고 장기 보관은 S3 + Object Lock",
], 15)
notes(s, """
[로그 — 4분]
ECS 는 awslogs 드라이버가 기본이라 앱 로그 수집을 따로 설계할 일이 거의 없었습니다.
EKS 는 세 종류를 각각 챙겨야 합니다.

감사 로그는 컨트롤 플레인 로그 설정에서 켭니다. 이 워크샵은 api, audit, authenticator, controllerManager, scheduler 5종을 모두 켰습니다.
앱 로그는 CloudWatch Observability 애드온의 Fluent Bit 가 수집합니다. 이 애드온이 Lab 00 에서 파드를 바꿔치기한 그 애드온입니다.

로그 그룹을 먼저 만드는 이유가 중요합니다.
EKS 와 Fluent Bit 는 로그 그룹이 없으면 스스로 만드는데, 그때는 KMS 암호화도 없고 보관 기간도 '영구'입니다.
한 번 만들어진 뒤에 CDK 로 같은 이름을 만들려고 하면 "이미 있다"로 실패합니다.
그래서 로그 그룹을 먼저 만들고 클러스터가 그 뒤에 생기도록 의존 관계를 걸었고, 이 순서를 단위 테스트로 검사합니다.
ISMS-P 2.7.1 암호화와 2.9.4 로그 보존을 동시에 챙기는 작은 장치입니다.

Logs Insights 쿼리 예시는 Lab 08 README 에 있습니다. 접속기록(누가, 언제, 어디서, 무엇을)과 쿠버네티스 변경 이력 두 가지.
""")

s = new("GameDay: FIS 가 클러스터 안에서 일하려면", "LAB 09", ["2.11.5", "2.12.1"])
table(s, L, T, Inches(6.4), [
    ["실험", "실측 (2026-12-12)"],
    ["DeleteApi30 1차", "시작 거부 — 중지 조건 경보가 ALARM\n(직전 Lab 07 의 5xx)"],
    ["DeleteApi30 2차", "실패: Target resolution returned\nempty set (감사 로그에 FIS 요청 0건)"],
    ["AzNetworkDisrupt 1차", "오류 0 — 2a 에 api 가 없었음 (가짜)"],
    ["AzNetworkDisrupt 2차", "134 요청 중 502 2건, 이후 정상"],
], col_w=[2.4, 4], size=13, row_h=0.75)
text(s, Inches(7.3), T, Inches(5.4), Inches(5), [
    "**FIS 파드 실험 준비물",
    "- FIS 역할 → 액세스 항목 (fis-experiment)",
    "- shop 네임스페이스 RBAC",
    "- FIS 파드 이미지를 ECR 로 복사 (NAT 없음)",
    "- FIS 파드도 PSA · 승인 정책 통과",
    "  (전용 서비스 계정 예외 + FIS 만 사용)",
    "",
    "**ECS 는?",
    "- ecs:StopTask 만 부르면 끝",
    "- 실측: api 30% 종료 중 오류 0",
], 15)
notes(s, """
[GameDay — 5분]
ECS 의 FIS 실험은 AWS API(StopTask) 하나만 부르면 됐습니다. EKS 의 파드 실험은 훨씬 복잡합니다.
FIS 가 쿠버네티스 API 를 부르고, 클러스터 안에 자기 파드를 띄워서 일합니다. 그래서 오늘 만든 통제를 전부 통과해야 합니다.
액세스 항목, RBAC, 이미지 반입, PSA, 승인 정책. 준비물만 네 가지입니다.

결과를 하나씩 봅니다.
1차 시도는 시작 자체가 거부됐습니다. 중지 조건으로 건 5xx 경보가 직전 Lab 07 때문에 ALARM 상태였기 때문입니다.
FIS 는 중지 조건이 OK 일 때만 시작합니다. 이건 실패가 아니라 안전장치가 동작한 것입니다. 경보가 풀리길 기다려 다시 했습니다.

2차 시도는 "대상이 없다"로 실패했습니다. 감사 로그를 보니 FIS 의 요청이 한 건도 없었습니다. API 서버에 닿지조차 못한 것입니다.
다음 슬라이드에서 원인을 봅니다.

AZ 네트워크 차단 실험은 처음에 오류 0 이 나왔는데, Lab 06 에서 본 축소 함정 때문에 2a 에 api 파드가 없었습니다.
AZ 마다 하나씩 있게 맞추고 다시 하니 134개 요청 중 2개가 502 였습니다. 다른 AZ 의 api 가 차단된 AZ 의 backend 를 부르다 시간 초과된 것입니다.
ECS 는 Service Connect 의 재시도와 이상치 제거가 이런 오류를 흡수했습니다. EKS 기본 Service 에는 그런 기능이 없습니다.

측정 스크립트 함정도 있었습니다. 장애 중에는 kubectl 자체가 실패할 수 있는데, set -e 때문에 스크립트가 첫 실패에서 멈춰 초반 70초를 놓쳤습니다.
장애 실험 도구는 장애 중에도 살아 있어야 합니다.
""")

s = new("보안 통제 ↔ 장애 실험의 충돌", "LAB 09", ["2.6.2", "2.11.5"])
table(s, L, T, CW, [
    ["충돌", "왜", "선택지"],
    ["FIS 가 대상 파드를 못 찾음", "FIS 는 VPC 밖에서 쿠버네티스 API 를 부름.\nAPI 서버를 내 IP 하나로만 열어 둠 (유력)",
     "AWS 수준 실험(서브넷 차단, 노드 종료) 위주\n+ 클러스터 안에서 도는 카오스 도구"],
    ["pod-network-latency, cpu-stress\n실험이 거부됨", "대상 파드에 임시 컨테이너를 주입하는데\nLab 03 이 그걸 막음",
     "보호 라벨 없는 시험 네임스페이스에서만\n또는 기간 한정 예외 + 변경 승인"],
], col_w=[3.4, 4.6, 4], size=14, row_h=0.9)
callout(s, L, Inches(4.8), CW, Inches(1.8), "0.0.0.0/0 으로 열어서 확인하는 시험은 하지 않았다",
        ["실험 기간에만 공개 주소 허용 대역을 넓히는 것은 2.6.2 통제를 약화시킨다.",
         "꼭 해야 한다면: 변경 승인 · 기간 한정 · 사후 원복 기록을 남긴다.",
         "이 충돌은 버그가 아니라 '통제가 동작한다는 증거'"], ORANGE)
notes(s, """
[충돌 — 4분]
이 슬라이드는 보안팀과 SRE 팀이 같이 보면 좋습니다.

FIS 는 AWS 쪽(VPC 밖)에서 쿠버네티스 API 를 부릅니다. 우리는 API 서버 공개 주소를 접속자 IP 하나에만 열었습니다.
운영 권장대로 공개 주소를 아예 끄면 결과는 같습니다. 즉 "API 서버를 잘 잠근 클러스터에서는 FIS 파드 실험이 안 된다"는 뜻입니다.

솔직히 말씀드리면 원인을 100% 확정하지는 못했습니다. 확정하려면 공개 주소를 0.0.0.0/0 으로 열어 보면 되는데,
보안 워크샵에서 그 시험을 하는 것은 맞지 않다고 판단했습니다. 감사 로그에 FIS 요청이 0건이라는 것이 근거입니다.

임시 컨테이너 충돌도 같은 구조입니다. 네트워크 지연, CPU 부하 같은 FIS 실험은 대상 파드 옆에 임시 컨테이너를 붙여서 일합니다.
Lab 03 에서 그걸 막았으니 당연히 거부됩니다.

교훈: 보안 통제와 장애 실험은 같은 '접근 경로'를 두고 경쟁합니다.
장애 실험을 위한 예외를 만들면, 그 예외가 공격자의 길이 될 수 있습니다.
그래서 실험은 AWS 수준(서브넷 차단, 노드 종료)을 중심으로 하고, 파드 내부 실험은 운영 네임스페이스 밖에서 하는 것을 권합니다.
""")

# ====================================================================== Lab 10-11
section("10–11", "최신 기능과 ISMS-P 증적",
        "Auto Mode · Pod Identity · VAP · 18개 항목 자동 판정", """
[섹션 전환]
최신 기능은 이 워크샵에서 실제로 쓴 것 위주로 짧게 보고, 시간은 증적 자동화에 씁니다.
""")

s = new("최신 기능: 이 워크샵에서 실제로 쓴 것", "LAB 10")
table(s, L, T, CW, [
    ["기능", "의미", "쓴 곳"],
    ["EKS Auto Mode", "노드 패치·교체 자동, 노드 로그인 경로 없음", "Lab 00"],
    ["액세스 항목 + authenticationMode=API", "IAM → 쿠버네티스 권한 변경이 CloudTrail 에", "Lab 00"],
    ["Pod Identity (세션 태그)", "서비스 계정별 역할, 네임스페이스 ABAC", "ClusterStack"],
    ["ValidatingAdmissionPolicy (1.30 GA)", "웹훅 없이 CEL 승인 정책", "Lab 02–03"],
    ["preStop sleep", "셸 없는 distroless 에서도 종료 지연", "Lab 06"],
    ["trafficDistribution: PreferSameZone", "같은 AZ 우선 → 지연·AZ 간 비용 감소", "backend Service"],
    ["존 이동 (ARC zonal shift)", "한 AZ 를 트래픽에서 뺀다", "Lab 09"],
    ["Cluster Insights", "업그레이드 전 호환성 점검", "Lab 11 증적"],
], col_w=[4.2, 5.8, 2], size=14, row_h=0.5)
text(s, L, Inches(6.25), CW, Inches(0.5),
     "소개만: MutatingAdmissionPolicy · 네이티브 사이드카 · in-place resize · 사용자 네임스페이스 · Hybrid Nodes · EKS Capabilities", 13, MUTED)
notes(s, """
[최신 기능 — 3분]
목록 전체와 ECS 에만 있는 기능의 대안은 Lab 10 README 에 있습니다. 여기서는 실제로 쓴 것만 짚습니다.

VAP 는 1.30 에서 GA 되면서 "승인 정책 = Kyverno/OPA 웹훅"이라는 공식을 바꿨습니다.
간단한 규칙은 VAP 로, 이미지 서명 검증처럼 외부 호출이 필요한 것만 웹훅으로.

PreferSameZone 은 1.34 에서 생긴 값입니다. 예전 값인 PreferClose 는 지원 중단 예정이라 kind 1.37 에서 경고가 나왔습니다.

MutatingAdmissionPolicy 는 아직 베타지만 기대되는 기능입니다. 웹훅 없이 securityContext 기본값을 자동으로 채울 수 있습니다.
다만 Lab 00 에서 본 것처럼, "누군가 내 파드 스펙을 바꾼다"는 것은 변경 통제 관점에서 신중해야 합니다.

출시 상태와 리전 지원은 적용 전에 반드시 AWS 문서로 확인하세요.
""")

s = new("증적 자동화: 18개 항목 자동 판정", "LAB 11", ["1.2.1", "2.5.6", "2.6.1", "2.9.4", "2.11.2"])
code(s, L, T, Inches(5.4), Inches(1.4), """
source scripts/env.sh
labs/11-isms-p/collect-evidence.sh
open labs/11-isms-p/evidence/*/SUMMARY.md
""", 13)
text(s, L, Inches(3.2), Inches(5.4), Inches(3.4), [
    "- 감사 담당 역할(읽기 전용, Secret 못 읽음)로도 동작",
    "  → 증적 수집 권한이 운영 권한보다 넓으면 안 된다",
    "- evidence/ 는 계정 ID 가 들어가므로 git 에 안 올림",
    "",
    "**실측: 18개 중 16 적합, 2 주의",
    "- 주의 2개는 둘 다 API 서버 공개 주소 (의도)",
], 15)
table(s, Inches(6.3), T, Inches(6.4), [
    ["ISMS-P", "자동 판정 예"],
    ["2.5.1/2.5.6", "인증 방식 API 전용, exec 류 권한 보유자"],
    ["2.6.1", "네트워크 정책 켜짐 + default-deny"],
    ["2.6.2", "공개 주소, 30일 접속 성공 (bg 외)"],
    ["2.6.7", "NAT 라우팅 없음"],
    ["2.7.1/2.7.2", "Secret 봉투 암호화, KMS 회전"],
    ["2.8.6/2.10.9", "승인 정책 3종, 승인 외 이미지"],
    ["2.9.4", "컨트롤 플레인 로그 5종, 로그 그룹 KMS"],
    ["2.10.8", "21일 넘은 노드, Cluster Insights"],
    ["2.11.2", "Critical 취약점 (플랫폼별)"],
    ["2.11.5", "감사 경보 8종"],
], col_w=[1.9, 4.5], size=12, row_h=0.43)
notes(s, """
[증적 — 4분]
심사 전날 콘솔을 돌아다니며 캡처하는 방식에서 벗어나는 것이 목표입니다.
스크립트 하나가 AWS 와 쿠버네티스에서 근거를 모으고, summarize.py 가 18개 항목을 ✅/⚠️/❌ 로 판정해서 SUMMARY.md 를 만듭니다.

중요한 설계 원칙: 이 스크립트는 감사 담당 역할로도 돌아갑니다.
증적을 모으려고 관리자 권한을 쓰면, 증적 수집 도구가 가장 위험한 도구가 됩니다.
감사 담당은 읽기 전용이고 Secret 은 못 읽습니다. 그래도 18개 판정이 다 됩니다.

판정 항목 중 2.5.6 이 특히 유용합니다. 클러스터의 모든 Role/ClusterRole 을 훑어서
exec, attach, port-forward, debug, nodes/proxy 를 주는 역할과 그 역할을 받은 주체를 뽑습니다.
"로그인 권한이 있는 사람 목록"을 매번 자동으로 만들어 주는 셈입니다.

실측 결과 16 ✅, 2 ⚠️. ⚠️ 두 개는 공개 주소 관련이고 의도된 것입니다.
그런데 처음부터 이랬던 것은 아닙니다. 처음에는 ⚠️ 가 6개였습니다. 다음 슬라이드.
""")

shot("증적 판정 화면: 재배포에서도 16 적합 · 2 주의", "LAB 11 · 화면", ["2.5.6", "2.6.2", "2.11.5"],
     "terminal-evidence-summary.png",
     ["- 주의 2개 = 워크샵 편의로 연 API 서버 공개 주소(2.6.2)와, 그 때문에 일부러 부적합이 뜨는 Config 규칙(2.10.1)",
      "- 2.6.2 '10 / 0 / 0' = 지난 30일 컨테이너 접속 시도 10건, 성공 0건, break-glass 외 성공 0건"], """
[판정 화면 — 2분]
재배포에서 다시 돌린 결과입니다. 처음 실배포와 같은 16 적합, 2 주의. 스크립트가 재현 가능하다는 것도 증적의 품질입니다.
2.6.2 줄의 10 / 0 / 0 이 특히 좋은 증적입니다. 시도는 있었지만(우리가 verify-blocked 로 시도한 것) 성공은 0.
2.11.5 의 '8 / 2' 는 경보 8개 중 판정 시점에 2개가 ALARM 이라는 뜻입니다. 경보는 몇 분 지나면 OK 로 돌아갑니다.
""", h=4.5)

s = new("처음엔 '주의' 6개: 전부 '판정 범위' 문제였다 (실측)", "LAB 11 · 실측", ["2.5.6", "2.11.2"])
table(s, L, T, CW, [
    ["처음 결과", "원인", "교훈"],
    ["Config 부적합 4개", "같은 계정의 다른 EKS 클러스터 평가가 섞임\n(이 클러스터는 적합)", "계정 단위 규칙 결과는\n대상 리소스로 걸러서 제출"],
    ["exec 류 권한 5건", "4건은 kube-system 컨트롤러,\n1건은 CloudWatch 에이전트 애드온의 nodes/proxy", "관리형 애드온도 위험한 권한을 가진다\n→ 예외 대장에 사유와 함께"],
    ["승인 안 된 이미지 1개", "파드 status.image 가 sha256:… 만 남는 경우", "실제로 받은 이미지는 imageID 로"],
    ["스캔 결과 없음 4개", "AWS 관리형 애드온 이미지 (다른 계정 ECR)", "내 계정 이미지만 판정,\n애드온은 AWS 책임 영역으로 기록"],
], col_w=[2.6, 5, 4.4], size=14, row_h=0.95)
callout(s, L, Inches(6.0), CW, Inches(1.0), "앱 이미지",
        ["arm64 · amd64 모두 스캔 COMPLETE, Critical 0"], GREEN)
notes(s, """
[판정 범위 — 4분]
자동 판정의 가장 어려운 부분은 "무엇을 판정 대상으로 볼 것인가"였습니다. 네 가지 모두 그 문제였습니다.

1) Config 규칙은 계정 단위입니다. 같은 계정에 다른 EKS 클러스터가 있으면 그 평가도 섞여 나옵니다.
   실제로 실습 계정에 원래 있던 다른 클러스터가 부적합으로 나왔습니다. 우리 클러스터는 적합이었습니다.
   심사에 낼 때는 대상 시스템의 리소스만 걸러서 내야 합니다. 그렇지 않으면 남의 시스템 문제로 결함 판정을 받습니다.

2) exec 류 권한 분석에서 kube-system 컨트롤러들이 걸렸습니다. 이건 쿠버네티스가 원래 그렇게 동작하는 것이라 제외했습니다.
   그런데 하나가 남았습니다. CloudWatch 에이전트 애드온이 nodes/proxy 권한을 가지고 있었습니다.
   Lab 03 에서 "nodes/proxy 는 아무에게도 주지 말라"고 했던 그 권한입니다. 메트릭 수집에 kubelet API 가 필요하기 때문입니다.
   AWS 관리형 애드온이라고 해서 위험한 권한이 없는 게 아닙니다. 지울 수 없다면 예외 대장에 사유와 함께 기록하고,
   그 애드온 네임스페이스에 대한 접근을 통제합니다. 심사원이 물었을 때 "알고 있고, 이런 이유로 허용했다"고 답할 수 있어야 합니다.

3) 파드의 status.image 가 가끔 레지스트리 주소 없이 sha256 만 남습니다. 실제로 받은 이미지는 imageID 가 정확합니다.

4) 애드온 이미지는 AWS 계정의 ECR 에 있어서 우리가 스캔 결과를 볼 수 없습니다. 책임 공유 모델상 AWS 영역으로 기록합니다.
""")

# ====================================================================== 정리
section("정리", "ECS vs EKS, 그리고 실배포가 가르쳐 준 것",
        "어느 쪽이 수월한가 · EKS 에서 새로 생기는 위험 · 고친 것과 확인 못 한 것", """
[섹션 전환]
마지막 섹션입니다. ECS 와 EKS 를 ISMS-P 항목별로 나란히 놓고, 오늘 실배포에서 배운 것을 정리합니다.
""")

s = new("ISMS-P 항목별 한 줄 비교", "ECS vs EKS")
table(s, L, T, CW, [
    ["ISMS-P", "ECS", "EKS", "수월한 쪽"],
    ["2.5.1 계정", "IAM", "IAM + 액세스 항목 + RBAC", "ECS"],
    ["2.5.5 특수 권한", "Exec 거부 정책 + break-glass", "승인 정책(관리자도 거부) + break-glass", "EKS"],
    ["2.6.1 네트워크", "태스크별 보안 그룹 (기본 거부)", "NetworkPolicy (켜야 함, 더 세밀)", "비슷"],
    ["2.6.2 시스템 접근", "경로 4개 차단", "경로 13개 차단", "ECS"],
    ["2.8.1 보안 요구사항", "CDK Aspect + 린터", "PSA + 승인 정책 + 린터 (클러스터가 강제)", "EKS"],
    ["2.8.6 변경", "블루/그린 + 훅: 불량 노출 0", "롤링: 불량 30% 그대로 (실측)", "ECS"],
    ["2.9.4 로그", "awslogs + CloudTrail", "수집기 + 감사 로그 + CloudTrail", "ECS 단순 / EKS 세밀"],
    ["2.11.3 탐지", "EventBridge (CloudTrail)", "감사 로그 경보 + EventBridge + GuardDuty", "EKS"],
    ["2.11.5 훈련", "태스크 종료: 오류 0", "AZ 차단 134 중 2, 파드 실험 충돌", "ECS"],
], col_w=[2.3, 3.6, 4.6, 1.9], size=13, row_h=0.5)
notes(s, """
[한 줄 비교 — 4분]
전체 표는 isms-p/ecs-vs-eks.md 5장에 있습니다. 여기서는 차이가 큰 것만 골랐습니다.

EKS 가 수월한 쪽은 "세밀하게 강제하는" 항목입니다.
 - 2.5.5: 관리자의 exec 까지 막을 수 있습니다. ECS 는 IAM Deny 로 막지만, IAM 을 고칠 수 있는 관리자는 풀 수 있습니다.
 - 2.8.1: 규칙을 클러스터 입구에서 강제합니다. 누가 어떤 도구로 배포하든 걸립니다.
 - 2.11.3: 감사 로그 덕분에 탐지 신호가 훨씬 많습니다.

ECS 가 수월한 쪽은 "통제할 대상이 적은" 항목입니다.
 - 2.6.2: 막을 길이 4개 대 13개.
 - 2.8.6: 배포 안전장치를 플랫폼이 줍니다. 오늘 실측에서 가장 큰 차이가 난 항목입니다.
 - 2.11.5: 장애 실험이 보안 통제와 덜 부딪힙니다.

선택 가이드:
 - 심사 부담을 최소로 하고 싶다 → ECS Fargate
 - 여러 팀이 플랫폼을 공유하고, 정책을 코드로 세밀하게 강제하고 싶고, 쿠버네티스 생태계가 필요하다 → EKS
   다만 다음 슬라이드의 위험을 '처음부터' 닫고 시작하세요.
""")

s = new("EKS 에서 새로 생기는 위험 (실측 4건 포함)", "RISKS", ["2.5.6", "2.8.6", "2.9.4"])
table(s, L, T, CW, [
    ["위험", "통제 (이 워크샵)"],
    ["API 서버 인터넷 노출 (기본값 공개)", "공개 주소 끄기 (워크샵은 내 IP), Config 규칙"],
    ["숨은 관리자 (생성자 자동 관리자, aws-auth)", "자동 관리자 끔, authenticationMode=API"],
    ["배포 권한 = 로그인 권한 (관리형 Edit/Admin)", "쓰지 않음 + exec 금지 승인 정책"],
    ["kubelet 직접 호출 (nodes/proxy)", "아무에게도 안 줌, 시도 탐지"],
    ["Secret 평문 (etcd base64)", "KMS 봉투 암호화"],
    ["통제 장치 삭제 (관리자가 정책 삭제)", "GuardrailChange 경보, 정책 변경도 변경관리"],
    ["실측 ① 애드온이 내 파드를 바꿈", "자동 모니터 끄기, mutating 웹훅 목록 점검"],
    ["실측 ② 애드온의 위험한 권한 (nodes/proxy)", "예외 대장에 사유 기록"],
    ["실측 ③ 감사 로그 안의 액세스 키 ID", "로그 그룹 읽기 권한 제한, 사람은 역할로"],
    ["실측 ④ 비공개 API 서버 ↔ FIS 파드 실험", "AWS 수준 실험 위주"],
], col_w=[5.6, 6.4], size=13, row_h=0.45)
notes(s, """
[새 위험 — 4분]
위의 여섯 개는 문서에서 찾을 수 있는 잘 알려진 위험입니다. EKS 를 쓴다면 첫날 닫아야 합니다.
이 워크샵의 ClusterStack 과 k8s/policies/ 가 그 출발점입니다. 그대로 가져가서 쓰셔도 됩니다.

아래 네 개는 오늘 실배포에서 처음 발견한 것입니다. 문서에 잘 안 나옵니다.
공통점이 있습니다. 전부 "AWS 관리형이니까 괜찮겠지"라고 생각하기 쉬운 곳에서 나왔습니다.
 - 관리형 애드온이 내 파드 스펙을 바꿨고
 - 관리형 애드온이 위험한 권한을 가지고 있었고
 - 관리형 감사 로그에 민감한 정보가 들어 있었고
 - 관리형 장애 실험 서비스가 잘 잠근 클러스터에 못 들어왔습니다.

관리형 서비스는 운영 부담을 덜어 주지만, 보안 판단까지 대신해 주지는 않습니다.
ISMS-P 관점에서는 "관리형 구성요소도 자산이고, 변경·권한 검토 대상"이라고 정리할 수 있습니다.
""")

s = new("실배포에서 고친 것 — kind 로는 못 찾은 것들", "LESSONS")
table(s, L, T, CW, [
    ["#", "증상", "원인", "수정"],
    ["1", "NodeClass 거부", "selectorTerms 필수", "태그 기준 선택"],
    ["2", "앱 파드 전부 PSA 거부", "애드온이 OTel init 컨테이너 주입", "autoMonitor off"],
    ["3", "감사 경보가 안 울림", "로그 1~3분 지연 + 1분 평가 + 기본값 0", "5분 중 1분, 기본값 제거"],
    ["4", "익명 경보가 안 울림", "EKS 는 사용자 없음 + 401", "401 조건 추가"],
    ["5", "ALB 가 안 생김", "상태 확인 간격 = 제한 시간", "제한 시간 3초"],
    ["6", "배포 중 AZ 쏠림", "이전 버전 파드 포함 계산", "matchLabelKeys"],
    ["—", "CDK 옵션이 안 먹음", "zsh 는 $VAR 를 나누지 않음", "옵션마다 따옴표"],
    ["—", "측정 스크립트 중단", "장애 중 kubectl 실패 + set -e", "set +e, timeout"],
    ["7", "첫 배포 파드가 한 AZ 에 (재배포)", "Ready 노드가 있는 AZ 만 셈", "minDomains: 3"],
    ["8", "정책을 바꿔도 계속 통함 (재배포)", "기존 연결(keep-alive) 유지", "새 연결로 시험·재시작"],
], col_w=[0.6, 3.6, 4.8, 3], size=13, row_h=0.44)
text(s, L, Inches(6.25), CW, Inches(0.5),
     "로컬 시험을 다 통과한 뒤에도 첫 실배포에서 6건, 재배포에서 2건이 더 나왔다", 15, RED, True)
notes(s, """
[고친 것 — 3분]
이 표가 오늘 과정에서 가장 솔직한 슬라이드입니다.
로컬 시험을 꼼꼼히 했습니다. 승인 정책 22개 시험 전부 통과, 지표 필터 8개 전부 통과.
그래도 실제 EKS 에 올리니 6건이 나왔습니다.

종류를 나눠 보면:
 - 1, 5: 실제 AWS 리소스의 검증 규칙 (kind 에는 NodeClass 도 ALB 도 없음)
 - 2: 관리형 애드온의 동작 (kind 에는 애드온이 없음)
 - 3, 4: 실제 로그 전달 경로와 EKS 인증 앞단 (kind 와 형식이 다름)
 - 6: 실제 다중 AZ 노드 (kind 는 노드 하나)

로컬 시험은 '정책 논리'를 검증하고, 실배포는 '환경과의 상호작용'을 검증합니다. 둘 다 필요합니다.
그리고 실배포 시험은 한 번으로 끝나지 않습니다. 애드온 버전이 바뀌면 2번 같은 일이 또 생길 수 있습니다.
""")

s = new("확인하지 못한 것 (정직하게)", "LIMITS")
table(s, L, T, CW, [
    ["항목", "왜", "대신 한 것"],
    ["break-glass 역할 사용 알림, 배포·감사 역할 실사용", "MFA 가 필요해 자동 시험 불가", "--as 로 권한 흉내 (kind), 규칙은 단위 테스트"],
    ["Pod Identity 로 Secrets Manager 읽기", "앱이 AWS SDK 를 안 씀", "역할·연결 구성만 확인"],
    ["FIS 파드 실험", "API 서버 IP 제한과 충돌 (유력)", "AWS 수준 AZ 차단 실험"],
    ["KEDA, Argo Rollouts 예시", "범위 밖", "kubeconform 으로 문법만"],
], col_w=[4.4, 3.6, 4], size=14, row_h=0.75)
text(s, L, Inches(5.2), CW, Inches(1.4), [
    "- 전체 기록: eks/docs/measurements.md (실측) · isms-p/eks-mapping.md (실측·로컬 검증 여부 표시)",
    "- 각자 환경에서 위 항목은 한 번씩 사람이 직접 연습해 보기를 권한다",
], 15)
notes(s, """
[한계 — 2분]
확인하지 못한 것을 명시하는 것도 증적의 일부입니다.
심사원이 "break-glass 는 시험해 봤나요?"라고 물으면, "자동 시험은 못 했고, 이런 방식으로 권한 범위를 확인했다"고 답할 수 있어야 합니다.
"다 됩니다"보다 신뢰를 얻습니다.

isms-p/eks-mapping.md 의 검증 열에 각 통제가 실배포(✅)로 확인됐는지, 로컬(🧪)로만 확인됐는지 표시해 두었습니다.
""")

s = new("내일 각자 환경에서 확인할 10가지", "TAKEAWAYS")
text(s, L, T, Inches(6), Inches(4.8), [
    "- 1. 클러스터 생성자가 숨은 관리자로 남아 있나",
    "- 2. aws-auth ConfigMap 을 아직 쓰나 (authenticationMode)",
    "- 3. 관리형 Edit/Admin 정책을 '배포용'으로 준 곳이 있나",
    "- 4. nodes/proxy 를 가진 주체는 누구인가",
    "- 5. 관리자의 exec 를 막는 장치가 있나",
], 17)
text(s, Inches(6.9), T, Inches(5.8), Inches(4.8), [
    "- 6. NetworkPolicy 를 '새 연결'로 시험해 봤나",
    "- 7. 감사 로그 경보가 실제로 울려 본 적 있나",
    "- 8. 로그 그룹이 KMS · 보관 기간과 함께 먼저 만들어졌나",
    "- 9. mutating 웹훅이 내 파드를 바꾸고 있지 않나",
    "- 10. 첫 배포·축소 후에도 AZ 마다 파드가 있나",
], 17)
callout(s, L, Inches(5.0), CW, Inches(1.3), "정리 (중요)",
        ["kubectl delete -k (Ingress → ALB 먼저) → cdk destroy (스택 4개) → eks/docs/cleanup.md. KMS 키는 7일 대기 후 삭제"], RED)
notes(s, """
[정리 — 5분]
오늘 내용을 내일 바로 확인할 수 있는 질문 10개로 줄였습니다.
하나씩 읽고 "우리 환경은 이미 된다 / 확인해 봐야 한다"를 손들어 보게 하면 참여도가 올라갑니다.

1~5번은 '로그인 권한'에 대한 질문입니다. 대부분의 EKS 클러스터에서 하나 이상 걸립니다.
특히 3번은 거의 모든 조직에서 나옵니다. "배포 권한만 줬다"고 생각했는데 exec 가 되는 경우.

6~7번은 "설정했다"와 "동작한다"의 차이입니다. 오늘 실배포에서 두 번 다 차이가 났습니다.

9~10번은 오늘 실측에서 처음 찾은 것입니다.

정리 순서가 중요합니다.
 - Ingress 를 먼저 지워야 ALB 가 지워집니다. ALB 가 남아 있으면 VPC 삭제가 실패합니다.
 - 그다음 cdk destroy 로 스택 4개를 역순으로 지웁니다.
 - KMS 키는 바로 지워지지 않고 7일 대기 상태가 됩니다. 정상입니다.
 - 자세한 순서와 남는 리소스 확인 명령은 eks/docs/cleanup.md 에 있습니다.
""")

s = prs.slides.add_slide(BLANK)
rect(s, 0, 0, W, H, NAVY)
text(s, Inches(0.8), Inches(2.6), Inches(11), Inches(1.2), "Q & A", 60, WHITE, True)
text(s, Inches(0.8), Inches(3.9), Inches(11), Inches(1), "github.com/gnosia93/zero-trust-containers  →  eks/ · isms-p/", 20, ORANGE)
notes(s, """
[Q&A]
자주 나오는 질문과 짧은 답:
 Q. Kyverno 를 쓰면 VAP 가 필요 없지 않나?
    → Kyverno 는 더 강력하지만 웹훅 서버를 운영해야 합니다. 간단한 거부 규칙은 VAP, 서명 검증·변형은 Kyverno 로 나누는 것을 권합니다.
 Q. Auto Mode 대신 Karpenter 를 직접 설치하면?
    → 더 세밀하게 조정할 수 있지만 노드 OS 패치, 애드온 관리가 다시 내 책임이 됩니다. ISMS-P 2.10.8 증적도 직접 만들어야 합니다.
 Q. exec 를 완전히 막으면 장애 대응은 어떻게?
    → 관측성(로그, 지표, /api/info 같은 진단 엔드포인트)으로 '들어가지 않고' 진단하는 것이 목표입니다. 정말 필요하면 break-glass.
 Q. ECS 와 EKS 중 무엇을 골라야 하나?
    → 통제 대상을 줄이고 싶으면 ECS, 세밀한 강제와 생태계가 필요하면 EKS. isms-p/ecs-vs-eks.md 의 선택 가이드를 보세요.
""")

prs.save(OUT)
print(f"saved {OUT} ({len(prs.slides)} slides)")
