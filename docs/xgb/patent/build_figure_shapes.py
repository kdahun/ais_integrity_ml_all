"""도 2·3·5·6 을 편집 가능한 PPT 도형으로 재구성 (이미지 → 네이티브 도형).

좌표는 matplotlib 원본과 동일한 0~XLIM / 0~100 공간을 쓰고, y 는 위가 큰 값이다.
(PPT 는 y 가 아래로 커지므로 렌더 시 뒤집는다.)
"""
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from lxml import etree

BLUE = RGBColor(0x00, 0x70, 0xC0)
RED = RGBColor(0xC0, 0x00, 0x00)
BLACK = RGBColor(0x00, 0x00, 0x00)
NS_A = 'http://schemas.openxmlformats.org/drawingml/2006/main'
FONT = '맑은 고딕'
MIN_PT = 4.0


# ────────────────────────── 렌더러 ──────────────────────────
class Fig:
    """0~xlim × 0~100 좌표계를 슬라이드 위 사각형에 그린다."""

    def __init__(self, group, left, top, width, height, xlim, mpl_w_inch):
        self.g = group
        self.L, self.T, self.W, self.H = left, top, width, height
        self.xlim = xlim
        # matplotlib 폰트(pt) → 슬라이드 폰트(pt) 축소비
        self.fscale = (width / 914400) / mpl_w_inch

    def X(self, x): return Emu(int(self.L + self.W * x / self.xlim))
    def Y(self, y): return Emu(int(self.T + self.H * (100 - y) / 100))
    def DX(self, w): return Emu(int(self.W * w / self.xlim))
    def DY(self, h): return Emu(int(self.H * h / 100))
    def PT(self, fs): return Pt(max(MIN_PT, round(fs * self.fscale, 1)))

    # ── 텍스트 채우기 ──
    def _fill_text(self, shape, text, fs, color, bold=False, strike=False):
        tf = shape.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Emu(9000)
        tf.margin_top = tf.margin_bottom = Emu(0)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        lines = text.split('\n')
        for i, ln in enumerate(lines):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = PP_ALIGN.CENTER
            run = para.add_run()
            run.text = ln
            f = run.font
            f.size, f.bold, f.name = self.PT(fs), bold, FONT
            f.color.rgb = color
            if strike:
                run._r.get_or_add_rPr().set('strike', 'sngStrike')

    # ── 도형 ──
    def box(self, x, y, w, h, text='', fs=11, color=BLACK, line=BLACK,
            bold=False, dashed=False, rounded=True, lw=1.0):
        shp = self.g.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
            self.X(x), self.Y(y + h), self.DX(w), self.DY(h))
        shp.fill.background()
        shp.line.color.rgb = line
        shp.line.width = Pt(lw)
        shp.shadow.inherit = False
        if rounded:  # 모서리 반경 최소화 (원본과 유사)
            adj = shp._element.spPr.find(f'{{{NS_A}}}prstGeom')
            av = etree.SubElement(adj, f'{{{NS_A}}}avLst')
            gd = etree.SubElement(av, f'{{{NS_A}}}gd')
            gd.set('name', 'adj'); gd.set('fmla', 'val 6000')
        if dashed:
            ln = shp.line._get_or_add_ln()
            d = etree.SubElement(ln, f'{{{NS_A}}}prstDash'); d.set('val', 'dash')
        self._fill_text(shp, text, fs, color, bold)
        return shp

    def diamond(self, cx, cy, hw, hh, text='', fs=11, color=BLACK, line=BLACK):
        shp = self.g.shapes.add_shape(
            MSO_SHAPE.DIAMOND, self.X(cx - hw), self.Y(cy + hh),
            self.DX(hw * 2), self.DY(hh * 2))
        shp.fill.background()
        shp.line.color.rgb = line
        shp.line.width = Pt(1.0)
        shp.shadow.inherit = False
        self._fill_text(shp, text, fs, color)
        return shp

    def arrow(self, x1, y1, x2, y2, color=BLACK, head=True, lw=1.0):
        cn = self.g.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT, self.X(x1), self.Y(y1), self.X(x2), self.Y(y2))
        cn.line.color.rgb = color
        cn.line.width = Pt(lw)
        if head:
            ln = cn.line._get_or_add_ln()
            te = etree.SubElement(ln, f'{{{NS_A}}}tailEnd')
            te.set('type', 'triangle'); te.set('w', 'med'); te.set('len', 'med')
        return cn

    def label(self, x, y, text, fs=10, color=BLACK, bold=False, w=18, h=4,
              strike=False, rot=None):
        tb = self.g.shapes.add_textbox(
            self.X(x - w / 2), self.Y(y + h / 2), self.DX(w), self.DY(h))
        tb.text_frame.word_wrap = False
        self._fill_text(tb, text, fs, color, bold, strike)
        if rot is not None:
            tb.rotation = rot
        return tb

    def strike_line(self, x1, x2, y, color=RED, lw=0.9):
        return self.arrow(x1, y, x2, y, color=color, head=False, lw=lw)


# ────────────────────────── 도 2 ──────────────────────────
def fig2(f):
    f.label(50, 97.4, '도 2. 머신러닝 기반 VDES 데이터링크 무결성 저해요소\n탐지·분류 시스템의 세부 구성 (수정안)',
            fs=14.5, bold=True, w=80, h=6)
    f.box(3, 4, 94, 89, rounded=False)
    f.label(11, 90.0, '시스템(100)', fs=12, w=14)

    CX, BW, BH = 42, 34, 5.0
    ys = [85.0, 78.4, 71.8, 65.2, 58.6, 52.0, 45.4, 38.8, 32.2]
    names = ['데이터 수집부(110)', '데이터 전처리부(120)', '특징정보 추출부(130)',
             '특징벡터 생성부(140)', '학습데이터 저장부(150)', '지도학습 처리부(160)',
             '최근접 이웃 분석부(180)', '무결성 저해요소 분류부(190)', '미분류 이상 탐지부(200)']
    for y, t in zip(ys, names):
        f.box(CX - BW / 2, y - BH / 2, BW, BH, t, fs=11.5)
    for a, b in zip(ys[:-1], ys[1:]):
        f.arrow(CX, a - BH / 2, CX, b + BH / 2)

    y170, y210, yop = 25.6, 19.0, 12.4
    f.box(CX - BW / 2, y170 - BH / 2, BW, BH, '비지도학습 처리부(170) — 군집화', fs=11, color=BLUE, line=BLUE)
    f.arrow(CX, ys[-1] - BH / 2, CX, y170 + BH / 2)
    f.box(CX - BW / 2, y210 - BH / 2, BW, BH, '신규 이상군 생성부(210)', fs=11.5)
    f.arrow(CX, y170 - BH / 2, CX, y210 + BH / 2)
    f.box(CX - BW / 2, yop - BH / 2, BW, BH, '운영자 판정부 — 승격·기각·보류', fs=11, color=BLUE, line=BLUE)
    f.arrow(CX, y210 - BH / 2, CX, yop + BH / 2)

    f.arrow(CX - BW / 2, yop, 18, yop, color=BLUE, head=False)
    f.arrow(18, yop, 18, 58.6, color=BLUE, head=False)
    f.arrow(18, 58.6, CX - BW / 2, 58.6, color=BLUE)
    f.label(13.5, 35.0, '신규 카테고리\n라벨 반영\n(재학습)', fs=9.5, color=BLUE, w=14, h=10)

    f.box(66, 40.0, 30, 7.4, color=BLUE, line=BLUE, lw=1.3)
    f.label(81, 44.6, '위험도 표출·통보부(220)', fs=11.5, color=BLUE, w=28)
    f.label(81, 41.9, '완화조치 선정부(220)', fs=10, color=RED, w=28, strike=True)
    f.arrow(CX + BW / 2, 38.8, 66, 43.7, color=BLUE)
    f.label(60.5, 41.6, '분류 결과·위험도', fs=9.5, color=BLUE, w=16)

    f.box(66, 52.0, 30, 5.6, '관제 화면 · 관계기관', fs=11, color=BLUE, line=BLUE)
    f.arrow(81, 47.4, 81, 52.0, color=BLUE)

    f.box(66, 27.0, 30, 7.0, color=RED, line=RED, dashed=True)
    f.label(81, 31.6, '무결성 재평가부(230)', fs=11, color=RED, w=28, strike=True)
    f.label(81, 29.0, '(삭제 — 조치 실행은 본 시스템 범위 밖)', fs=8.8, color=RED, w=29)


# ────────────────────────── 도 3 ──────────────────────────
def fig3(f):
    f.label(50, 97.5, '도 3. VDES 데이터로부터 특징정보를 추출하고 특징벡터를 생성하는 과정',
            fs=19, bold=True, w=90, h=5)
    cx, bw, bh = 50, 46, 5.5
    ys = [89, 80.5, 72]
    for y, t in zip(ys, ['AIS / ASM / VDE Raw Data', 'Parsing',
                         'Time synchronization / Data association']):
        f.box(cx - bw / 2, y - bh / 2, bw, bh, t, fs=15)
    for a, b in zip(ys[:-1], ys[1:]):
        f.arrow(cx, a - bh / 2, cx, b + bh / 2)

    gx, gy, gw, gh = 4, 34.5, 92, 30.5
    f.box(gx, gy, gw, gh, lw=1.3)
    f.label(50, gy + gh - 2.8, '특징정보 추출', fs=16, bold=True, w=30)
    f.arrow(cx, ys[-1] - bh / 2, cx, gy + gh)

    g1 = [('F1', 'Message\nStructure\n(메시지 구조)', BLACK), ('F2', 'Time / Slot\n(시간·슬롯)', BLACK),
          ('F3', 'RF Signal\n(무선신호)', BLACK), ('F4', 'Navigation\nState\n(선박 상태)', BLACK)]
    g2 = [('F5', 'Message\nRelationship\n(메시지 상관관계)', BLACK),
          ('F6', 'History /\nContext\n(이력·운용환경)', BLUE),
          ('F7', 'Standard\nCompliance\n(표준 적합성)', BLACK)]
    sw, sh = 20, 10.5
    for i, (k, t, c) in enumerate(g1):
        f.box(6.5 + i * 22.5, gy + gh - 6 - sh, sw, sh, f'{k}\n{t}', fs=11.5, color=c, line=c)
    for i, (k, t, c) in enumerate(g2):
        f.box(17.5 + i * 22.5, gy + 2.2, sw, sh, f'{k}\n{t}', fs=11.5, color=c, line=c)

    ry = [28.5, 20, 11.5]
    f.arrow(cx, gy, cx, ry[0] + bh / 2 - 0.4)
    f.box(cx - bw / 2, ry[0] - bh / 2, bw, bh, 'Normalization / Scaling', fs=15)
    f.arrow(cx, ry[0] - bh / 2, cx, ry[1] + bh / 2)
    f.box(cx - bw / 2, ry[1] - bh / 2, bw, bh, 'Feature Vector  X = [x1, x2, ... , xn]', fs=16, bold=True)
    f.arrow(cx, ry[1] - bh / 2, cx, ry[2] + bh / 2)
    f.box(cx - bw / 2, ry[2] - bh / 2, bw, bh, 'Machine Learning Feature Space', fs=15)


# ────────────────────────── 도 5 ──────────────────────────
def fig5(f):
    f.label(44, 98.4, '도 5. 미분류 이상데이터 탐지, 비지도 군집화 및\n신규 데이터링크 무결성 저해요소 후보군 생성 과정',
            fs=17, bold=True, w=80, h=7)
    CX, BW, BH = 32, 46, 4.2
    SX, SW = 61, 25
    PX, PW = 89.5, 13.5

    f.box(PX, 25.5, PW, 58.5, color=BLUE, line=BLUE, lw=1.3)
    f.label(PX + PW / 2, 78.0, '관제 화면 표출\n및\n위험도 평가', fs=11.5, color=BLUE, bold=True, w=13, h=10)
    f.label(PX + PW / 2, 56.0, '· 확정 분류\n\n· 추정(관찰)\n\n· 잠정 귀속', fs=10.5, color=BLUE, w=13, h=16)
    f.label(PX + PW / 2, 33.5, '등급별\n신뢰도 계수\n차등 적용', fs=10, color=BLUE, w=13, h=10)

    f.box(CX - BW / 2, 93.2 - BH / 2, BW, BH, '신규 입력 특징벡터', fs=13)
    f.box(CX - BW / 2, 87.2 - BH / 2, BW, BH,
          '[1차] 통합 특징공간에서 기 학습 Normal / C1~Cn과 거리·유사도 계산', fs=11)
    f.arrow(CX, 93.2 - BH / 2, CX, 87.2 + BH / 2)

    d1 = 80.0
    f.diamond(CX, d1, 14, 3.0, '기존 카테고리 조건 만족?', fs=11)
    f.arrow(CX, 87.2 - BH / 2, CX, d1 + 3.0)
    f.box(SX, d1 - 2.4, SW, 4.8, '해당 Category 확정 분류\n(다중라벨 가능)', fs=11)
    f.arrow(CX + 14, d1, SX, d1)
    f.label(55, d1 + 1.9, 'YES', fs=10.5, bold=True, w=7)
    f.arrow(SX + SW, d1, PX, d1, color=BLUE)
    f.label(34.5, 75.4, 'NO', fs=10.5, bold=True, w=6)

    f.box(CX - BW / 2, 71.8 - BH / 2, BW, BH, '[2차] 카테고리별 판별공간에서 재차 거리 산출',
          fs=11, color=BLUE, line=BLUE)
    f.arrow(CX, d1 - 3.0, CX, 71.8 + BH / 2, color=BLUE)
    d2 = 64.8
    f.diamond(CX, d2, 14, 3.0, '어느 카테고리 조건 만족?', fs=10.5, color=BLUE, line=BLUE)
    f.arrow(CX, 71.8 - BH / 2, CX, d2 + 3.0, color=BLUE)
    f.box(SX, d2 - 3.0, SW, 6.0, 'Cx 추정 (관찰 등급)\n확정 분류와 구분 표시\n학습데이터 미반영',
          fs=10.5, color=BLUE, line=BLUE)
    f.arrow(CX + 14, d2, SX, d2, color=BLUE)
    f.label(55, d2 + 1.9, 'YES', fs=10.5, bold=True, color=BLUE, w=7)
    f.arrow(SX + SW, d2, PX, d2, color=BLUE)
    f.label(34.5, 60.2, 'NO', fs=10.5, bold=True, color=BLUE, w=6)

    prev = d2 - 3.0
    for yy, t, fs in [(56.8, 'Unknown 확정 → 창고 저장', 12.5),
                      (50.8, '복수 Unknown 데이터 상호간의 거리·밀도 분석 (비지도 군집화)', 11)]:
        f.box(CX - BW / 2, yy - BH / 2, BW, BH, t, fs=fs)
        f.arrow(CX, prev, CX, yy + BH / 2)
        prev = yy - BH / 2

    d3 = 44.4
    f.diamond(CX, d3, 14, 2.9, '군집 형성?', fs=12)
    f.arrow(CX, prev, CX, d3 + 2.9)
    f.box(0.5, d3 - 4.2, 15, 8.4,
          '군집 미형성(노이즈)\n· 폐기하지 않고 보관\n· 주기적 재군집화\n· 운영자 개별 확인',
          fs=9.5, color=BLUE, line=BLUE)
    f.arrow(CX - 14, d3, 15.5, d3, color=BLUE)
    f.label(19.5, d3 + 1.9, 'NO', fs=10, bold=True, color=BLUE, w=6)
    f.label(35, 39.8, 'YES', fs=10.5, bold=True, w=7)

    f.box(CX - BW / 2, 36.0 - BH / 2 - 0.7, BW, BH + 1.4,
          '[3차] 군집 중심 ↔ 기존 카테고리 중심 거리 및\n구성원의 최근접 카테고리 다수결 확인',
          fs=10.5, color=BLUE, line=BLUE)
    f.arrow(CX, d3 - 2.9, CX, 36.0 + BH / 2 + 0.7, color=BLUE)
    d4 = 28.6
    f.diamond(CX, d4, 14, 3.0, '기존 카테고리의 변종?', fs=10.5, color=BLUE, line=BLUE)
    f.arrow(CX, 36.0 - BH / 2 - 0.7, CX, d4 + 3.0, color=BLUE)
    f.box(SX, d4 - 3.2, SW, 6.4, 'Cx로 잠정 귀속 (자동)\n운영자 판정 없이 표출\n사후 검토 대상 기록',
          fs=10.5, color=BLUE, line=BLUE, lw=1.3)
    f.arrow(CX + 14, d4, SX, d4, color=BLUE)
    f.label(55, d4 + 1.9, 'YES', fs=10.5, bold=True, color=BLUE, w=7)
    f.arrow(SX + SW, d4, PX, d4, color=BLUE)
    f.label(34.5, 24.0, 'NO', fs=10.5, bold=True, color=BLUE, w=6)

    prev = d4 - 3.0
    for yy, t, fs in [(20.6, '신규 저해요소 후보군 U1 생성 + 판정 근거정보 구성', 11),
                      (14.6, '운영자 / 전문가 판정 (승격 · 기각 · 보류)', 11.5),
                      (8.6, '신규 Category Cn+1으로 등록', 11.5)]:
        f.box(CX - BW / 2, yy - BH / 2, BW, BH, t, fs=fs)
        f.arrow(CX, prev, CX, yy + BH / 2)
        prev = yy - BH / 2
    f.label(66, 14.6, '← 사람은 여기만 개입', fs=10.5, color=BLUE, w=22)

    f.box(4, 0.8, 96, 4.6,
          '학습데이터 반영 및 판별 모델 재학습 (거리 임계값 재산출) → 이후 동일 유형 데이터는 자동 분류',
          fs=12, bold=True, lw=1.4)
    f.arrow(CX, prev, CX, 5.4, lw=1.4)


# ────────────────────────── 도 6 ──────────────────────────
def fig6(f):
    f.label(50, 97.2, '도 6. 선박 단위 위험도 평가 및 관제 표출·통보 과정',
            fs=18, bold=True, w=80, h=5)
    CX, BW = 50, 58
    f.box(6, 87.0, 40, 7.0, '메시지 단위 확정 판정 결과\n(세부 위반 코드별 판정·확률)', fs=11.5)
    f.box(54, 87.0, 40, 7.0,
          '미분류 이상데이터의 발생 비율·이상도\n추정(관찰)·잠정 귀속분 — 낮은 신뢰도 계수',
          fs=10.8, color=BLUE, line=BLUE, lw=1.3)

    flow = [(80.0, '선박(무선국) 단위 집계 — 코드별 초과율 및 미분류 이상 비율 산출', 5.8, 11.5, BLACK),
            (69.0, '위협별 위험 점수 산출\n점수 = Σ{초과율(코드) × 신뢰도 계수 C(코드)} × 영향 가중치 W(위협)', 7.2, 11.5, BLACK),
            (58.0, '위험 단계 판정 (High / Medium / Low)', 5.4, 12.5, BLACK),
            (47.0, '관제 화면 표출 — 위험 단계 및 위협별 상세', 5.4, 12, BLUE),
            (36.0, '관계기관 통보 (제어국 · 해안국 · 관계기관)\n관계 무선국 통보 · 송신원 확인 요청 · 전파관리기관 이첩 등', 7.0, 10.8, BLUE)]
    prev = None
    for y, t, h, fs, c in flow:
        f.box(CX - BW / 2, y - h / 2, BW, h, t, fs=fs, color=c, line=c)
        if prev is not None:
            f.arrow(CX, prev, CX, y + h / 2, color=(BLUE if y == 47.0 else BLACK))
        prev = y - h / 2
    f.arrow(26, 87.0, 34, 83.0)
    f.arrow(74, 87.0, 66, 83.0, color=BLUE)

    f.box(81, 64.0, 18, 11.5,
          '계수의 사전 정의\nW 영향\nHigh=3 / Medium=2 / Low=1\nC 신뢰도\nA=1.0 / B=0.3 / C=0.0', fs=9.5)
    f.arrow(81, 69.7, CX + BW / 2, 69.0, head=False)
    f.box(81, 50.0, 18, 11.5,
          '승격 규칙\nR1 오작동∧설정 → Medium\nR2 스푸핑∧장비 → High\nR3 결정적 검출 즉시 부여', fs=9.5)
    f.arrow(81, 55.7, CX + BW / 2, 58.0, head=False)

    f.box(14, 18.0, 72, 10.5, color=RED, line=RED, dashed=True)
    f.label(50, 25.0, '완화지침 생성·제공  /  무결성 재평가부(230) — 조치 전후 비교·평가',
            fs=11, color=RED, w=70, strike=True)
    f.label(50, 21.0, '(삭제 — 조치 실행 및 조치 후 재평가는 본 시스템의 범위 밖)',
            fs=10, color=RED, w=70)


# ────────────────────────── 실행 ──────────────────────────
SPEC = [
    # (슬라이드 index, media, 빌더, xlim, 원본 figsize 폭(inch), 배치 rect 덮어쓰기)
    (7, 'image2.png', fig2, 100, 14.5, None),
    (8, 'image3.png', fig3, 100, 14.0, None),
    (9, 'image5.png', fig5, 104, 16.0, None),
    # 도 6 은 아래 여백이 남아 있어 도 5 와 같은 폭으로 키운다 (글자 확대 목적)
    (9, 'image6.png', fig6, 100, 15.0, (1612900, 5300000, 5105400, 3460000)),
]


def main():
    prs = Presentation('target_ml_v04.pptx')
    for sidx, media, builder, xlim, mplw, rect in SPEC:
        slide = prs.slides[sidx]
        target = None
        for shp in list(slide.shapes):
            if shp.shape_type != 13:
                continue
            rid = shp._element.blipFill.blip.rEmbed
            part = slide.part.rels[rid].target_part
            if part.partname.endswith(media):
                target = shp
                break
        assert target is not None, f'{media} not found on slide {sidx+1}'
        L, T, W, H = rect if rect else (target.left, target.top, target.width, target.height)
        dead_rid = target._element.blipFill.blip.rEmbed
        target._element.getparent().remove(target._element)
        slide.part.drop_rel(dead_rid)  # 고아 관계 제거 → 미사용 이미지도 함께 정리

        grp = slide.shapes.add_group_shape()
        f = Fig(grp, L, T, W, H, xlim, mplw)
        builder(f)
        # 그룹 크기는 건드리지 않는다 — 자식이 이미 절대좌표로 배치돼 있고,
        # ext 를 강제로 바꾸면 chExt 와 어긋나 자식이 늘어난다.
        print(f'  slide{sidx+1} {media} → 도형 {len(grp.shapes)}개')

    prs.save('target_ml_v05.pptx')
    print('saved target_ml_v05.pptx')


if __name__ == '__main__':
    main()
