// 발표 자료 초안 — AIS/VDES 무결성 판정 소프트웨어 (10분)
// 수치는 전부 output/datagen 의 실제 판정 산출물에서 온 것.
const pptx = new (require('pptxgenjs'))();
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const IMG = path.join(ROOT, 'output', '발표', 'img') + path.sep;

pptx.layout = 'LAYOUT_WIDE';                 // 13.3 x 7.5
const W = 13.3, H = 7.5;

// ── 팔레트 — 심해(주제)와 신호 경보(위반) ─────────────────────────
const DEEP = '0F1E3D', NAVY = '21295C', BLUE = '065A82',
      TEAL = '1C7293', ORANGE = 'FF6B35', LIGHT = 'F4F7F9',
      INK = '1A2332', MUTE = '6B7A8F';
const SANS = 'Calibri', SERIF = 'Cambria';

const has = f => fs.existsSync(IMG + f);

// ── 공통 조각 ─────────────────────────────────────────────────────
function titleSlide(s, kicker, title, sub) {
  s.background = { color: DEEP };
  s.addText(kicker, { x: 0.9, y: 2.25, w: 11.5, h: 0.4, fontFace: SANS,
    fontSize: 15, color: TEAL, charSpacing: 3 });
  s.addText(title, { x: 0.9, y: 2.75, w: 11.5, h: 1.5, fontFace: SERIF,
    fontSize: 44, bold: true, color: 'FFFFFF', lineSpacing: 52 });
  s.addText(sub, { x: 0.9, y: 4.4, w: 11.5, h: 0.9, fontFace: SANS,
    fontSize: 17, color: 'C7D3E0', lineSpacing: 28 });
}

function head(s, n, title, sub) {
  s.addText(String(n).padStart(2, '0'), { x: 0.65, y: 0.42, w: 0.9, h: 0.5,
    fontFace: SANS, fontSize: 15, bold: true, color: ORANGE });
  s.addText(title, { x: 1.45, y: 0.35, w: 10.5, h: 0.62, fontFace: SERIF,
    fontSize: 30, bold: true, color: INK });
  if (sub) s.addText(sub, { x: 1.47, y: 0.98, w: 10.9, h: 0.42,
    fontFace: SANS, fontSize: 13.5, color: MUTE });
}

// 아이콘 대신 번호 원 — 시각 모티프로 전 장에서 반복한다
function bullet(s, x, y, w, n, title, body, color) {
  s.addShape(pptx.ShapeType.ellipse, { x, y, w: 0.42, h: 0.42,
    fill: { color: color || BLUE } });
  s.addText(String(n), { x, y, w: 0.42, h: 0.42, align: 'center',
    valign: 'middle', fontFace: SANS, fontSize: 13, bold: true, color: 'FFFFFF' });
  s.addText(title, { x: x + 0.62, y: y - 0.04, w: w - 0.62, h: 0.38,
    fontFace: SANS, fontSize: 16, bold: true, color: INK, margin: 0 });
  s.addText(body, { x: x + 0.62, y: y + 0.34, w: w - 0.62, h: 0.9,
    fontFace: SANS, fontSize: 12.5, color: MUTE, lineSpacing: 19, margin: 0 });
}

function stat(s, x, y, w, big, label, note, color) {
  s.addShape(pptx.ShapeType.roundRect, { x, y, w, h: 1.75, rectRadius: 0.08,
    fill: { color: LIGHT } });
  s.addText(big, { x: x + 0.25, y: y + 0.18, w: w - 0.5, h: 0.72,
    fontFace: SERIF, fontSize: 34, bold: true, color: color || BLUE, margin: 0 });
  s.addText(label, { x: x + 0.25, y: y + 0.92, w: w - 0.5, h: 0.32,
    fontFace: SANS, fontSize: 13.5, bold: true, color: INK, margin: 0 });
  s.addText(note, { x: x + 0.25, y: y + 1.24, w: w - 0.5, h: 0.42,
    fontFace: SANS, fontSize: 11, color: MUTE, margin: 0, lineSpacing: 15 });
}

// 그림을 박스에 <b>맞춰 넣되 비율은 지킨다.</b> pptxgenjs 는 w/h 를 주면
// 그대로 늘려 버려서, 세로로 긴 히트맵이 가로로 뭉개진다(실측 최대 162% 왜곡).
// 박스 안에서 축소 후 가운데 정렬한다.
function fit(file, opt) {
  const d = sizeOf(IMG + file);
  if (!d) return opt;
  const k = Math.min(opt.w / d.width, opt.h / d.height);
  const w = d.width * k, h = d.height * k;
  return { x: opt.x + (opt.w - w) / 2, y: opt.y + (opt.h - h) / 2, w, h };
}

function sizeOf(p) {
  try {                                   // PNG 헤더에서 폭·높이만 읽는다
    const b = fs.readFileSync(p, { length: 33 });
    if (b.readUInt32BE(12) !== 0x49484452) return null;   // 'IHDR'
    return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  } catch { return null; }
}

function imgOrHole(s, file, opt, note) {
  if (has(file)) { s.addImage({ path: IMG + file, ...fit(file, opt) }); return; }
  s.addShape(pptx.ShapeType.roundRect, { ...opt, rectRadius: 0.06,
    fill: { color: 'FFFFFF' }, line: { color: 'C7D3E0', width: 1.5, dashType: 'dash' } });
  s.addText('📷  ' + note, { ...opt, align: 'center', valign: 'middle',
    fontFace: SANS, fontSize: 14, color: MUTE });
}

function note(s, t) { s.addNotes(t); }

// ══════════════════════════════════════════════════════════════════
// 1. 표지
// ══════════════════════════════════════════════════════════════════
let s = pptx.addSlide();
titleSlide(s,
  '연구과제 · 소프트웨어 진척 보고',
  'AIS / VDES 무결성 판정 시스템',
  '선박 전파 신호에서 규격 위반 · 위조 · 공격을 자동으로 찾아낸다\n\n' +
  '〈발표자 / 소속 / 날짜 — 채워 넣을 것〉');
note(s, '10분. 기술 3분 / 수요자 3분 / 사업가치 4분으로 배분한다. ' +
        '상무님 지시가 ①맡은 소프트웨어 ②수요자 ③사업가치 셋이므로 ②③에 무게를 둔다.');

// ══════════════════════════════════════════════════════════════════
// 2. 한 줄 소개 + 수요자
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 2, '무엇을, 누구를 위해 만드나', '수요자는 세 층으로 나뉜다');
s.addShape(pptx.ShapeType.roundRect, { x: 0.65, y: 1.6, w: 12, h: 1.0,
  rectRadius: 0.08, fill: { color: DEEP } });
s.addText('선박이 내보내는 전파를 규격과 대조해, 조치가 필요한 배를 골라 올려준다',
  { x: 0.95, y: 1.6, w: 11.4, h: 1.0, valign: 'middle', fontFace: SERIF,
    fontSize: 21, bold: true, color: 'FFFFFF' });

bullet(s, 0.75, 3.1, 3.9, 1, '직접 사용자 — VTS 관제사',
  '화면에 배가 수백 척인데 다 볼 수 없다. 어느 배를 봐야 하는지 알려줄 수단이 없다.', BLUE);
bullet(s, 4.8, 3.1, 3.9, 2, '구매 결정자 — 운영기관',
  '국제 표준(IALA G1181)이 무결성 감시를 요구하는데 대응 수단이 없다.', TEAL);
bullet(s, 8.85, 3.1, 3.9, 3, '제도적 배경 — IALA · ITU',
  'AIS → VDES 전환기. 새 표준에 맞는 감시 도구가 아직 시장에 없다.', ORANGE);

s.addShape(pptx.ShapeType.roundRect, { x: 0.65, y: 5.15, w: 12, h: 1.5,
  rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '왜 지금 필요한가  ', options: { bold: true, color: INK, fontSize: 15 } },
  { text: '— 규칙 기반만으로는 실해역 메시지의 ', options: { color: MUTE, fontSize: 14 } },
  { text: '60%', options: { bold: true, color: ORANGE, fontSize: 18 } },
  { text: ' 가 "판정 없음" 으로 남는다. 989,129행 중 597,193행.',
    options: { color: MUTE, fontSize: 14 } },
], { x: 1.0, y: 5.15, w: 11.3, h: 1.5, valign: 'middle', fontFace: SANS });
note(s, '수요자를 3층으로 말하는 이유: 상무님이 "수요자가 누구냐"를 물었는데, ' +
        '사용자와 구매자가 다르고 그 뒤에 제도적 수요가 있다는 게 핵심이다. ' +
        '60% 숫자를 여기서 미리 던져 두고 3장에서 회수한다.');

// ══════════════════════════════════════════════════════════════════
// 3. 문제 — 규칙만으로는 안 된다
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 3, '규칙 기반만으로는 왜 부족한가', '실해역 989,129행에 규칙엔진을 그대로 돌린 결과');
imgOrHole(s, '04_unknown.png', { x: 0.7, y: 1.65, w: 7.4, h: 3.4 },
  '미분류 차트');
bullet(s, 8.5, 1.75, 4.2, 1, '확률을 못 낸다',
  '위반이거나 아니거나 둘뿐. 위배 기준 §3 이 요구하는 확률가중 증거량을 만들 수 없다.', NAVY);
bullet(s, 8.5, 3.15, 4.2, 2, '증거가 없으면 침묵한다',
  '전파 유실·참조 데이터 부재로 논리가 옳아도 판정 못 하는 천장이 생긴다.', BLUE);
bullet(s, 8.5, 4.55, 4.2, 3, '모르는 모양은 못 본다',
  '정의된 패턴만 탐지한다. 새 공격·미지의 고장에 구조적으로 무력하다.', TEAL);
s.addText('→ 이 셋을 각각 ML 분류기 · ML 분류기 · 이상탐지가 맡는다',
  { x: 0.7, y: 5.35, w: 7.4, h: 0.5, fontFace: SANS, fontSize: 15,
    bold: true, color: ORANGE });
note(s, '"ML 이 규칙보다 정확해서 쓴다"고 말하면 안 된다 — 측정값이 반박한다. ' +
        '20개 코드 중 ML 이 이긴 건 1개뿐이다. 역할 분담으로 설명한다.');

// ══════════════════════════════════════════════════════════════════
// 4. 전체 flow
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 4, '전체 구조', '데이터 두 갈래 → 적재 → 판정 3층 → 위험도 → 화면');
imgOrHole(s, '03_flow.png', { x: 1.15, y: 1.5, w: 11.0, h: 5.4 }, 'flow 다이어그램');
note(s, '3분 구간의 핵심 장. 여기서 깊이 들어가지 말고 "판정이 3층"이라는 것만 남긴다.');

// ══════════════════════════════════════════════════════════════════
// 5. 판정 3층
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 5, '판정 3층 — 역할 분담', '대체 관계가 아니라 서로 못 하는 것을 맡는다');
const layers = [
  ['규칙엔진', '아는 것을 확실하게', 'AIS 29종 + ASM 6종\n국제표준 조항을 그대로 옮긴 결정적 판정.\n근거가 명확해 관제사에게 설명된다.', NAVY],
  ['ML 분류', '애매한 것에 확률을', '코드별 XGBoost\n규칙이 침묵한 구간에 확률·등급을 매겨\n우선순위를 만든다.', BLUE],
  ['이상탐지', '모르는 것을 발굴', '거리 게이트 + DBSCAN\n라벨을 쓰지 않는다. "정상에서 얼마나\n먼가"만 보므로 이름 없는 이상도 찾는다.', TEAL],
];
layers.forEach(([t, sub, body, c], i) => {
  const x = 0.72 + i * 4.12;
  s.addShape(pptx.ShapeType.roundRect, { x, y: 1.7, w: 3.85, h: 4.6,
    rectRadius: 0.1, fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.roundRect, { x, y: 1.7, w: 3.85, h: 1.15,
    rectRadius: 0.1, fill: { color: c } });
  s.addText(t, { x: x + 0.3, y: 1.82, w: 3.3, h: 0.44, fontFace: SERIF,
    fontSize: 21, bold: true, color: 'FFFFFF', margin: 0 });
  s.addText(sub, { x: x + 0.3, y: 2.28, w: 3.3, h: 0.34, fontFace: SANS,
    fontSize: 12.5, color: 'DCE6F0', margin: 0 });
  s.addText(body, { x: x + 0.3, y: 3.05, w: 3.3, h: 3.0, fontFace: SANS,
    fontSize: 13, color: INK, lineSpacing: 22, margin: 0, valign: 'top' });
});
s.addText('실증 — 규칙이 0건 잡은 위반을, 라벨 없이 거리 기반 군집화가 되찾았다 (RESULTS §7-4)',
  { x: 0.72, y: 6.5, w: 12, h: 0.45, fontFace: SANS, fontSize: 14,
    bold: true, color: ORANGE });
note(s, '이 장이 "왜 ML 인가"의 답이다. 세 칸이 각각 3장의 세 문제에 대응한다.');

// ══════════════════════════════════════════════════════════════════
// 6. 데이터 설비 ★
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 6, '데이터 설비 — 정답이 있는 데이터를 만든다', 'AI 개발의 병목은 알고리즘이 아니라 라벨이다');
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 1.65, w: 5.9, h: 2.15,
  rectRadius: 0.1, fill: { color: LIGHT } });
s.addText('전 (실해역만)', { x: 1.0, y: 1.85, w: 5.3, h: 0.4, fontFace: SANS,
  fontSize: 14, bold: true, color: MUTE, margin: 0 });
s.addText('989,129행을 모았지만 정답이 없다.\n' +
          '스푸핑 · 제어 공격은 관측 0건 — 학습 데이터를 구할 방법이 없었다.',
  { x: 1.0, y: 2.3, w: 5.3, h: 1.3, fontFace: SANS, fontSize: 14,
    color: INK, lineSpacing: 24, margin: 0 });

s.addShape(pptx.ShapeType.roundRect, { x: 6.85, y: 1.65, w: 5.75, h: 2.15,
  rectRadius: 0.1, fill: { color: ORANGE } });
s.addText('후 (생성 설비 구축)', { x: 7.15, y: 1.85, w: 5.15, h: 0.4,
  fontFace: SANS, fontSize: 14, bold: true, color: 'FFE4D6', margin: 0 });
s.addText('원하는 위반을 원하는 만큼 생성.\n' +
          '정답지가 100% 붙어 있어 검출률 · 정밀도를 정량으로 낼 수 있다.',
  { x: 7.15, y: 2.3, w: 5.15, h: 1.3, fontFace: SANS, fontSize: 14,
    color: 'FFFFFF', lineSpacing: 24, margin: 0 });

stat(s, 0.7, 4.15, 3.85, '10,170건', 'ASM 생성 · 판정 완료',
     'VDES 응용메시지. 위배 기준 6종 전부 포함', ORANGE);
stat(s, 4.75, 4.15, 3.85, '4건', '이번 주 잡은 생성기 결함',
     '전부 "행 수는 맞고 오류도 안 나는" 조용한 결함', BLUE);
stat(s, 8.8, 4.15, 3.8, '100%', '정답지 대조 일치',
     'DB 전 행이 생성기 정답과 일치 (verify_load)', TEAL);

s.addText('→ 아직 일어나지 않은 공격의 탐지기를 지금 만들 수 있다',
  { x: 0.7, y: 6.25, w: 12, h: 0.5, fontFace: SERIF, fontSize: 18,
    bold: true, color: INK });
note(s, '임원에게 가장 잘 먹히는 장. "경쟁사는 사고가 나야 대응하지만 ' +
        '우리는 사고 전에 탐지기를 만들어 둘 수 있다"로 마무리한다. 12장에서 회수.');

// ══════════════════════════════════════════════════════════════════
// 7. 규칙엔진 라벨링 결과
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 7, 'rulebase 라벨링 결과', '규칙엔진이 만든 라벨 — 코드마다 품질이 크게 다르다');
imgOrHole(s, '05_rule_labels.png', { x: 0.75, y: 1.5, w: 8.5, h: 5.3 },
  '라벨 정밀도 차트');
s.addShape(pptx.ShapeType.roundRect, { x: 9.55, y: 1.6, w: 3.1, h: 2.1,
  rectRadius: 0.08, fill: { color: LIGHT } });
s.addText('AIS', { x: 9.8, y: 1.75, w: 2.6, h: 0.36, fontFace: SANS,
  fontSize: 14, bold: true, color: BLUE, margin: 0 });
s.addText('11종 · 정밀도 3 ~ 100%\n\n낮은 넷은 그만큼이\n잘못된 양성 라벨이다',
  { x: 9.8, y: 2.15, w: 2.6, h: 1.45, fontFace: SANS, fontSize: 12.5,
    color: INK, lineSpacing: 20, margin: 0 });
s.addShape(pptx.ShapeType.roundRect, { x: 9.55, y: 3.95, w: 3.1, h: 2.1,
  rectRadius: 0.08, fill: { color: ORANGE } });
s.addText('ASM  (신규)', { x: 9.8, y: 4.1, w: 2.6, h: 0.36, fontFace: SANS,
  fontSize: 14, bold: true, color: 'FFFFFF', margin: 0 });
s.addText('6종 중 5종이 100%\n\n예고와 실제를 빼는 구조라\n추정이 아니라 계산이다',
  { x: 9.8, y: 4.5, w: 2.6, h: 1.45, fontFace: SANS, fontSize: 12.5,
    color: 'FFFFFF', lineSpacing: 20, margin: 0 });
s.addText('라벨이 ML 의 교사다 — 라벨이 틀린 만큼 학습도 틀린다',
  { x: 9.55, y: 6.25, w: 3.1, h: 0.6, fontFace: SANS, fontSize: 12,
    bold: true, color: MUTE, lineSpacing: 17 });
note(s, '⚠ "라벨 정밀도가 ML F1 을 정한다"는 상관 주장은 하지 말 것. ' +
        '실측 r=+0.071 로 상관 없다. valid F1 은 정확도가 아니라 룰 재현도라서다.');

// ══════════════════════════════════════════════════════════════════
// 8. ML 정확도
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 8, 'ML 모델 정확도', '정답이 있는 생성 데이터에서만 정량이 나온다');
imgOrHole(s, '06_ml_accuracy.png', { x: 0.75, y: 1.5, w: 11.8, h: 4.4 },
  'ML 정확도 차트');
stat(s, 0.75, 5.55, 3.85, '63개 / 25개', 'feature 수 (AIS / ASM)',
     'ASM 은 모집단이 달라 표를 따로 만든다', BLUE);
stat(s, 4.8, 5.55, 3.85, '코드별 1개', '모델 구성',
     '멀티라벨 → 코드마다 독립 이진 분류기', TEAL);
stat(s, 8.85, 5.55, 3.75, '+39%p', 'ML 이 규칙을 넘은 최대폭',
     '슬롯 재선택 이탈 50.9% → 89.7%', ORANGE);
note(s, '이 장은 사실만. 자랑은 다음 장에서.');

// ══════════════════════════════════════════════════════════════════
// 8-2. 종합 히트맵 — 한 판에 전부
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 9, '판정 성능 종합', '코드 × 지표 — 어느 코드가 어디서 약한지 한 판에');
imgOrHole(s, '10_heatmap_overview.png', { x: 0.7, y: 1.45, w: 6.4, h: 5.6 },
  '종합 히트맵');
s.addText('읽는 법', { x: 7.45, y: 1.55, w: 5.2, h: 0.4, fontFace: SANS,
  fontSize: 15, bold: true, color: INK });
[
  ['라벨 정밀도가 낮은데 룰 검출률이 100%',
   '과검출이다. 다 잡지만 그중 상당수가 위반이 아니다 — 정지선박 송신 32%, 유령 선단 42%.'],
  ['룰이 낮은데 ML 이 높다',
   '관측 한계다. 규칙 논리는 옳은데 증거가 안 온다 — 슬롯 재선택 51→90%.'],
  ['ML F1 은 정확도가 아니다',
   '규칙 라벨로 학습·평가하므로 "규칙을 얼마나 흉내 냈나"다. 라벨 정밀도와 상관 없다(r=+0.07).'],
  ['ASM 블록이 눈에 띄게 진하다',
   '예고와 실제를 빼는 구조라 라벨이 정확하다. 구조가 정밀도를 만든다.'],
].forEach(([t, b], i) => {
  const y = 2.05 + i * 1.28;
  s.addShape(pptx.ShapeType.ellipse, { x: 7.45, y: y + 0.02, w: 0.34, h: 0.34,
    fill: { color: i === 3 ? ORANGE : BLUE } });
  s.addText(String(i + 1), { x: 7.45, y: y + 0.02, w: 0.34, h: 0.34,
    align: 'center', valign: 'middle', fontFace: SANS, fontSize: 11,
    bold: true, color: 'FFFFFF' });
  s.addText(t, { x: 7.93, y: y - 0.04, w: 4.7, h: 0.36, fontFace: SANS,
    fontSize: 13, bold: true, color: INK, margin: 0 });
  s.addText(b, { x: 7.93, y: y + 0.34, w: 4.7, h: 0.82, fontFace: SANS,
    fontSize: 11.5, color: MUTE, lineSpacing: 17, margin: 0 });
});
note(s, '개발자 청중용 핵심 장. 네 지표를 나란히 두면 서로 다른 이야기가 보인다. ' +
        '질문이 나오면 이 표 하나로 대부분 답할 수 있다.');

// ══════════════════════════════════════════════════════════════════
// 8-3. F1 · 정밀도×검출률
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 10, '코드별 성능 상세', 'F1 과 정밀도·검출률 평면');
imgOrHole(s, '14_precision_recall_f1.png', { x: 0.65, y: 1.45, w: 7.1, h: 5.5 },
  '정밀도·재현율·F1');
imgOrHole(s, '13_precision_recall.png', { x: 8.0, y: 1.45, w: 4.65, h: 3.6 },
  '정밀도×재현율 산점');
s.addShape(pptx.ShapeType.roundRect, { x: 8.0, y: 5.25, w: 4.65, h: 1.7,
  rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '무엇이 F1 을 깎았나\n', options: { bold: true, fontSize: 13.5, color: INK } },
  { text: '유령 선단 · 육상 위치 — 검출 100% 인데 정밀 42/56%. 다 잡지만 헛집는다.\n',
    options: { fontSize: 11.5, color: MUTE } },
  { text: '슬롯 재선택 이탈 — 정밀 3%. 거의 다 오탐이라 라벨로 쓸 수 없다.',
    options: { fontSize: 11.5, color: MUTE } },
], { x: 8.28, y: 5.4, w: 4.1, h: 1.4, fontFace: SANS, lineSpacing: 16, margin: 0 });
note(s, '왼쪽이 핵심 — 세 지표를 같은 축에 두면 어느 쪽이 F1 을 깎았는지 바로 보인다. ' +
        'F1 은 정답지 대비이고 valid F1(룰 재현도)과 다른 값이다.');

// ══════════════════════════════════════════════════════════════════
// 9. 룰 vs ML
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 11, '규칙과 ML 은 어디서 갈리나', 'ML 이 이기는 곳은 규칙이 "관측 한계"에 막힌 코드뿐');
imgOrHole(s, '02_rule_vs_ml.png', { x: 0.75, y: 1.5, w: 11.8, h: 4.5 },
  '룰 vs ML 비교 차트');
s.addShape(pptx.ShapeType.roundRect, { x: 0.75, y: 6.15, w: 11.8, h: 0.95,
  rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '왜 이 둘만 넘었나  ', options: { bold: true, fontSize: 14.5, color: INK } },
  { text: '— 규칙의 논리가 틀린 게 아니라 판정에 필요한 증거가 도착하지 않는 코드다. ' +
          'ML 은 직접 증거 대신 체인 모양 · 수신 패턴 같은 간접 상관으로 알아본다.',
    options: { fontSize: 13.5, color: MUTE } },
], { x: 1.05, y: 6.15, w: 11.2, h: 0.95, valign: 'middle', fontFace: SANS });
note(s, '핵심 문장: "규칙이 약한 곳이 아니라 관측이 막힌 곳에서만 ML 이 이긴다." ' +
        '이렇게 말해야 방어가 된다.');

// ══════════════════════════════════════════════════════════════════
// 10. ASM 신규 결과
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 12, 'ASM — VDES 응용메시지 판정 (신규)', '이번 주 생성기 → 적재기 → 판정 엔진 → ML 을 전부 연결');
imgOrHole(s, '01_asm_rule_score.png', { x: 0.75, y: 1.5, w: 8.3, h: 4.3 },
  'ASM 채점 차트');
bullet(s, 9.35, 1.65, 3.4, 1, '6종 중 5종 기준 통과',
  '검출 70% · 정밀 50% 기준. 정밀도는 4종이 100%.', ORANGE);
bullet(s, 9.35, 3.0, 3.4, 2, '왜 정밀도가 높은가',
  '메시지가 "다음엔 어디서 보낼지"를 미리 적는다. 예고와 실제를 빼면 끝이라 추정이 아니다.', BLUE);
bullet(s, 9.35, 4.55, 3.4, 3, '남은 하나',
  '선택규칙 위반 35% — 첫 블록 수신과 AIS 슬롯맵이 둘 다 있어야 해 천장이 있다.', TEAL);
s.addText('AIS 위협 규칙의 정밀도가 3~33% 인 것과 대비된다 — 구조가 정밀도를 만든다',
  { x: 0.75, y: 6.05, w: 8.3, h: 0.5, fontFace: SANS, fontSize: 13.5,
    bold: true, color: MUTE });
note(s, 'ASM = VDES 의 Application Specific Message. AIS 후속 표준이라 ' +
        '"경쟁사보다 먼저"라는 시장 논리로 연결된다.');

// ══════════════════════════════════════════════════════════════════
// 11. 사용자 화면
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 13, '사용자 화면', '판정 결과를 관제사가 보는 형태로');
imgOrHole(s, 'S1_rulebase_page.png', { x: 0.7, y: 1.5, w: 5.95, h: 3.4 },
  'rulebase 결과 (8501)');
imgOrHole(s, 'S2_ml_page.png', { x: 6.9, y: 1.5, w: 5.7, h: 3.4 },
  'ML 분석 결과 (8501)');
imgOrHole(s, 'S3_console.png', { x: 0.7, y: 5.15, w: 5.95, h: 1.75 },
  '판정 콘솔 (8765)');
imgOrHole(s, 'S4_signal.png', { x: 6.9, y: 5.15, w: 5.7, h: 1.75 },
  '신호 분석 · 슬롯맵 (8502)');
[['rulebase 결과 — AIS·ASM 위배 토폴로지 (신규)', 0.7, 4.95, 5.95],
 ['ML 분석 결과 — 학습·평가·실해역·군집 (신규)', 6.9, 4.95, 5.7],
 ['판정 콘솔 — 사람 판정·재학습', 0.7, 6.95, 5.95],
 ['신호 분석 — 슬롯맵·RSSI/SNR', 6.9, 6.95, 5.7]].forEach(([t, x, y, w]) =>
  s.addText(t, { x, y, w, h: 0.3, fontFace: SANS, fontSize: 11,
    color: MUTE, align: 'center', margin: 0 }));
note(s, '캡처 4장: S1 8501 rulebase 결과 · S2 8501 ML 분석 결과 · ' +
        'S3 8765 판정 콘솔 · S4 8502 슬롯맵');

// ══════════════════════════════════════════════════════════════════
// 12. 진척 + 사업가치
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
head(s, 14, '진척과 사업가치', 'IALA G1181 위협 5종 기준');
const rows = [
  ['1', '비인가 시그널링 · 제어', 'H', '2코드 · 검출 100% / 96%', ORANGE],
  ['2', 'DOS 공격', 'H', '3코드 · 2개 기준 통과', ORANGE],
  ['3', '스푸핑', 'M', '3코드 · 1개 기준 통과', TEAL],
  ['4', '무선 간섭', 'M', '범위 밖 (설계 §0)', MUTE],
  ['5', '오작동 · 잘못된 설정', 'L', '룰 9종 + ASM 6종 · 주력', BLUE],
];
s.addText('위협별 진척', { x: 0.7, y: 1.5, w: 6.2, h: 0.4, fontFace: SANS,
  fontSize: 15, bold: true, color: INK });
rows.forEach(([n, name, imp, st_, c], i) => {
  const y = 2.0 + i * 0.83;
  s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y, w: 6.2, h: 0.7,
    rectRadius: 0.06, fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.ellipse, { x: 0.88, y: y + 0.16, w: 0.38, h: 0.38,
    fill: { color: c } });
  s.addText(imp, { x: 0.88, y: y + 0.16, w: 0.38, h: 0.38, align: 'center',
    valign: 'middle', fontFace: SANS, fontSize: 11, bold: true, color: 'FFFFFF' });
  s.addText(`${n}. ${name}`, { x: 1.4, y: y + 0.05, w: 2.9, h: 0.3,
    fontFace: SANS, fontSize: 12.5, bold: true, color: INK, margin: 0 });
  s.addText(st_, { x: 1.4, y: y + 0.35, w: 5.3, h: 0.3, fontFace: SANS,
    fontSize: 11, color: MUTE, margin: 0 });
});

s.addText('사업가치 다섯', { x: 7.3, y: 1.5, w: 5.3, h: 0.4, fontFace: SANS,
  fontSize: 15, bold: true, color: INK });
const vals = [
  ['특허', '발명신고서 작성 완료 — ML 기반 해상 데이터링크 무결성 탐지 시스템'],
  ['국제표준 대응', 'IALA G1181 위협 5종 체계를 그대로 구현. 수요가 제도적으로 발생'],
  ['실측 검증', '수신국 4곳 · 989,129행. 시뮬레이션이 아닌 실제 해역'],
  ['VDES 선점', 'AIS 후속 표준의 ASM 판정을 이미 확보'],
  ['데이터 설비', '정답 있는 학습데이터를 무한 생성 — 미발생 공격도 대비 가능'],
];
vals.forEach(([t, b], i) => {
  const y = 2.0 + i * 0.83;
  s.addShape(pptx.ShapeType.ellipse, { x: 7.3, y: y + 0.14, w: 0.34, h: 0.34,
    fill: { color: i === 4 ? ORANGE : BLUE } });
  s.addText(String(i + 1), { x: 7.3, y: y + 0.14, w: 0.34, h: 0.34,
    align: 'center', valign: 'middle', fontFace: SANS, fontSize: 11,
    bold: true, color: 'FFFFFF' });
  s.addText(t, { x: 7.78, y: y + 0.03, w: 4.8, h: 0.3, fontFace: SANS,
    fontSize: 12.5, bold: true, color: INK, margin: 0 });
  s.addText(b, { x: 7.78, y: y + 0.33, w: 4.8, h: 0.42, fontFace: SANS,
    fontSize: 10.5, color: MUTE, margin: 0, lineSpacing: 14 });
});
note(s, '"영향 Low 인 5번을 왜 먼저 했나" 질문이 반드시 나온다. 답: ' +
        '발생확률 최다 + 라벨 확보 용이 → 여기서 판정 파이프라인이라는 기반을 만들었고 ' +
        '그 위에 1~4번이 꽂힌다.');

// ══════════════════════════════════════════════════════════════════
// 13. 한계와 다음
// ══════════════════════════════════════════════════════════════════
s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('한계와 다음', { x: 0.9, y: 0.75, w: 11.5, h: 0.8, fontFace: SERIF,
  fontSize: 34, bold: true, color: 'FFFFFF' });
s.addText('되는 것만 말하면 다음 투자의 근거가 안 된다',
  { x: 0.92, y: 1.5, w: 11.5, h: 0.4, fontFace: SANS, fontSize: 14, color: TEAL });

const lim = [
  ['실해역 일반화 실패', '미분류의 64% 를 위반으로 집는다 — 발견이 아니라 과검출이다. ' +
   '정량은 생성 데이터에서만 나온다.'],
  ['위험도 판정 층 미구현', '명세(위배 기준 §3·§4)는 있고 코드가 없다. ' +
   'θ 캘리브레이션과 등급 재보정이 먼저다.'],
  ['정밀도 낮은 규칙 넷', '위치 위조 11.8% · 슬롯 재선택 3.1% 등. ' +
   '라벨로 쓸지, Unknown 경로로만 다룰지 정해야 한다.'],
];
lim.forEach(([t, b], i) => {
  const y = 2.35 + i * 1.35;
  s.addShape(pptx.ShapeType.roundRect, { x: 0.9, y, w: 7.4, h: 1.1,
    rectRadius: 0.08, fill: { color: '1A2E52' } });
  s.addText(t, { x: 1.2, y: y + 0.12, w: 6.9, h: 0.36, fontFace: SANS,
    fontSize: 15, bold: true, color: ORANGE, margin: 0 });
  s.addText(b, { x: 1.2, y: y + 0.5, w: 6.9, h: 0.52, fontFace: SANS,
    fontSize: 12, color: 'C7D3E0', margin: 0, lineSpacing: 17 });
});

s.addText('다음 단계', { x: 8.75, y: 2.35, w: 3.7, h: 0.4, fontFace: SANS,
  fontSize: 15, bold: true, color: 'FFFFFF' });
s.addText([
  { text: '① 위험도 판정 층 구현\n', options: { bold: true } },
  { text: '   위협별 증거량 → 선박 등급\n\n', options: { color: 'A9BBD0' } },
  { text: '② 생성 위반의 선박 분산\n', options: { bold: true } },
  { text: '   현재 일부 코드가 1~3척뿐이라\n   ML 학습이 안 된다\n\n', options: { color: 'A9BBD0' } },
  { text: '③ 위협 1·2 정밀도 개선\n', options: { bold: true } },
  { text: '   영향 High 인데 오탐이 남는다', options: { color: 'A9BBD0' } },
], { x: 8.75, y: 2.8, w: 3.7, h: 3.6, fontFace: SANS, fontSize: 12.5,
     color: 'FFFFFF', lineSpacing: 18 });
note(s, '동료 개발자 앞이라 약점을 먼저 말하면 오히려 신뢰를 얻는다. ' +
        '한계 셋이 그대로 다음 단계 셋으로 이어지게 배치했다.');

pptx.writeFile({ fileName: path.join(ROOT, 'output', '발표', '무결성_판정_소프트웨어_발표.pptx') })
  .then(f => console.log('저장:', f));
