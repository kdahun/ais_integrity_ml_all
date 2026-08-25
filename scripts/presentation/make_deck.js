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
imgOrHole(s, '04_unknown.png', { x: 0.7, y: 1.65, w: 7.4, h: 3.4 }, '미분류 차트');
bullet(s, 8.5, 1.75, 4.2, 1, '확률을 못 낸다',
  '위반이거나 아니거나 둘뿐. 위배 기준 §3 이 요구하는 확률가중 증거량을 만들 수 없다.', NAVY);
bullet(s, 8.5, 3.15, 4.2, 2, '증거가 없으면 침묵한다',
  '전파 유실·참조 데이터 부재로 논리가 옳아도 판정 못 하는 천장이 생긴다.', BLUE);
bullet(s, 8.5, 4.55, 4.2, 3, '모르는 모양은 못 본다',
  '정의된 패턴만 탐지한다. 새 공격·미지의 고장에 구조적으로 무력하다.', TEAL);
s.addText('→ 이 셋을 각각 ML 분류기 · ML 분류기 · 이상탐지가 맡는다',
  { x: 0.7, y: 5.35, w: 7.4, h: 0.5, fontFace: SANS, fontSize: 15, bold: true, color: ORANGE });
note(s, '"ML 이 규칙보다 정확해서 쓴다"고 말하면 안 된다 — 측정값이 반박한다.');

function sectionCover(n, title, sub, noteText) {
  const t = pptx.addSlide();
  t.background = { color: DEEP };
  t.addText(n, { x: 0.9, y: 2.6, w: 1.2, h: 1.2, fontFace: SERIF, fontSize: 64,
    bold: true, color: ORANGE });
  t.addText(title, { x: 2.3, y: 2.75, w: 10, h: 0.9, fontFace: SERIF,
    fontSize: 40, bold: true, color: 'FFFFFF' });
  t.addText(sub, { x: 2.35, y: 3.75, w: 10, h: 0.5, fontFace: SANS,
    fontSize: 17, color: TEAL });
  t.addNotes(noteText);
  return t;
}

// ══════════════════════════════════════════════════════════════════
// ① 생성기
// ══════════════════════════════════════════════════════════════════
sectionCover('①', '데이터를 어떻게 모으나',
  '실해역 항적을 씨앗으로, 정답이 붙은 전파 데이터를 만든다', '절 표지. 3초.');

s = pptx.addSlide();
head(s, 4, '생성기 — 실측 씨앗에서 합성까지', '무엇이 실측이고 무엇을 만드는가');
imgOrHole(s, '16_generator_flow.png', { x: 0.7, y: 1.5, w: 11.9, h: 4.3 }, '생성기 흐름도');
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 5.95, w: 11.9, h: 1.15,
  rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '왜 씨앗을 실측에서 뽑나  ', options: { bold: true, fontSize: 14.5, color: INK } },
  { text: '— 예전엔 임의 상수(감쇠 2.0 · σ 2.0)로 전파 세기를 냈는데, 실측은 감쇠 2.55 · σ 10.4 로 5배 더 흩어진다. ',
    options: { fontSize: 13.5, color: MUTE } },
  { text: 'σ 하나만 틀려도 합성인지 실측인지 분류기가 바로 알아본다.',
    options: { fontSize: 13.5, color: ORANGE, bold: true } },
], { x: 1.0, y: 5.95, w: 11.3, h: 1.15, valign: 'middle', fontFace: SANS });
note(s, '요점은 경계다 — 항적·전파세기·예약·수역은 실측, 메시지·슬롯·체인·위반은 합성. ' +
        '항적만 실측이라고 하면 부정확하다(전파세기 회귀상수와 FATDMA 도 실측이다).');

// ══════════════════════════════════════════════════════════════════
// ② rulebase
// ══════════════════════════════════════════════════════════════════
sectionCover('②', '규칙 기반 판정',
  '국제표준 조항을 그대로 옮긴 결정적 판정 — 그리고 ML 의 교사', '절 표지.');

s = pptx.addSlide();
head(s, 5, 'rulebase — 무엇을 어떻게 보나', '표준 조항 = 규칙. 확신이 없으면 보류로 유보한다');
[['AIS 규칙 20종', '보고주기 · 슬롯 체인 · 채널 교차 · 예약 침범', 'ITU-R M.1371', NAVY],
 ['위협 규칙 11종', '비인가 제어 · 해안국 사칭 · DOS · 스푸핑', 'IALA G1181 위협 1~3', BLUE],
 ['ASM 규칙 6종', '체인 과다 · 예산 초과 · 예고 불일치 · 침묵시간', 'ITU-R M.2092 (VDES)', TEAL]
].forEach(([t, b, src, c], i) => {
  const x = 0.72 + i * 4.12;
  s.addShape(pptx.ShapeType.roundRect, { x, y: 1.6, w: 3.85, h: 2.5, rectRadius: 0.1, fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.roundRect, { x, y: 1.6, w: 3.85, h: 0.78, rectRadius: 0.1, fill: { color: c } });
  s.addText(t, { x: x + 0.28, y: 1.72, w: 3.3, h: 0.5, fontFace: SERIF, fontSize: 18, bold: true, color: 'FFFFFF', margin: 0 });
  s.addText(b, { x: x + 0.28, y: 2.55, w: 3.3, h: 0.9, fontFace: SANS, fontSize: 12.5, color: INK, lineSpacing: 19, margin: 0 });
  s.addText(src, { x: x + 0.28, y: 3.6, w: 3.3, h: 0.35, fontFace: SANS, fontSize: 11, color: MUTE, margin: 0 });
});
s.addText('두 가지 역할', { x: 0.72, y: 4.4, w: 5, h: 0.4, fontFace: SANS, fontSize: 15, bold: true, color: INK });
bullet(s, 0.72, 4.9, 5.9, 1, '관제사에게 근거를 준다',
  '"어느 조항의 무엇을 어겼는지" 가 판정과 함께 나온다. 확률 모델이 못 하는 것이다.', NAVY);
bullet(s, 6.9, 4.9, 5.7, 2, 'ML 의 교사가 된다',
  '학습 라벨 전부가 규칙엔진 산출이다. 그래서 라벨 품질이 ML 의 상한을 정한다.', ORANGE);
note(s, '규칙엔진을 폐기하지 않는 이유 — 학습 정답을 만들 수단이 사라진다.');

s = pptx.addSlide();
head(s, 6, 'rulebase 가 만든 라벨의 품질', '코드마다 크게 다르다 — 이것이 ML 의 상한');
imgOrHole(s, '05_rule_labels.png', { x: 0.7, y: 1.5, w: 8.4, h: 5.3 }, '라벨 정밀도');
s.addShape(pptx.ShapeType.roundRect, { x: 9.4, y: 1.6, w: 3.2, h: 2.2, rectRadius: 0.08, fill: { color: LIGHT } });
s.addText('AIS', { x: 9.66, y: 1.75, w: 2.7, h: 0.36, fontFace: SANS, fontSize: 14, bold: true, color: BLUE, margin: 0 });
s.addText('11종 · 정밀도 3 ~ 100%\n\n낮은 넷은 그만큼이\n잘못된 양성 라벨이다',
  { x: 9.66, y: 2.15, w: 2.7, h: 1.5, fontFace: SANS, fontSize: 12.5, color: INK, lineSpacing: 20, margin: 0 });
s.addShape(pptx.ShapeType.roundRect, { x: 9.4, y: 4.05, w: 3.2, h: 2.2, rectRadius: 0.08, fill: { color: ORANGE } });
s.addText('ASM  (신규)', { x: 9.66, y: 4.2, w: 2.7, h: 0.36, fontFace: SANS, fontSize: 14, bold: true, color: 'FFFFFF', margin: 0 });
s.addText('6종 중 5종이 100%\n\n예고와 실제를 빼는 구조라\n추정이 아니라 계산이다',
  { x: 9.66, y: 4.6, w: 2.7, h: 1.5, fontFace: SANS, fontSize: 12.5, color: 'FFFFFF', lineSpacing: 20, margin: 0 });
note(s, '⚠ "라벨 정밀도가 ML F1 을 정한다" 는 상관 주장은 금지. 실측 r=+0.071.');

// ══════════════════════════════════════════════════════════════════
// ③ ML 모델 생성
// ══════════════════════════════════════════════════════════════════
sectionCover('③', 'ML 모델을 어떻게 만드나',
  '멀티라벨 — 코드마다 독립 분류기, 추후 마스킹으로 단일 모델', '절 표지.');

s = pptx.addSlide();
head(s, 7, 'ML 모델 구성', '위반은 동시에 여러 개가 성립한다 — 그래서 멀티라벨');
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 1.55, w: 12, h: 0.95, rectRadius: 0.08, fill: { color: DEEP } });
s.addText('한 메시지가 "슬롯 침범" 이면서 동시에 "보고주기 위반" 일 수 있다  →  코드마다 독립 이진 분류기 (Binary Relevance)',
  { x: 1.0, y: 1.55, w: 11.4, h: 0.95, valign: 'middle', fontFace: SANS, fontSize: 16, color: 'FFFFFF' });
stat(s, 0.7, 2.75, 3.85, '11 / 23', 'AIS 모델', '양성 200건 미만 코드는 학습에서 제외', BLUE);
stat(s, 4.75, 2.75, 3.85, '6 / 6', 'ASM 모델', '전 코드 학습 — 양성이 고르게 있다', ORANGE);
stat(s, 8.8, 2.75, 3.85, '63 / 25', 'feature (AIS / ASM)', '모집단이 달라 학습 표를 분리', TEAL);
bullet(s, 0.7, 4.85, 5.9, 1, '왜 코드마다 모델을 따로 두나',
  '코드별 불균형이 극단적으로 다르다(양성 200 ~ 18만건). 임계·제외 feature 를 따로 가져갈 수 있고, 한 코드의 실패가 번지지 않는다.', NAVY);
bullet(s, 6.9, 4.85, 5.7, 2, '추후 — 마스킹으로 단일 모델',
  '1차 검증이 끝나면 hold/feature 마스크를 써서 하나로 합친다 (Algorithm Adaptation 또는 Multi-Task Learning).', ORANGE);
note(s, '"모델이 왜 이렇게 많냐" 는 질문이 반드시 나온다. 답: 성능 극대화가 1차 목표라서.');

s = pptx.addSlide();
head(s, 8, '학습 결과 — 코드별', 'valid F1 은 정확도가 아니라 "규칙을 얼마나 재현했나" 다');
imgOrHole(s, '09_ml_training.png', { x: 1.4, y: 1.5, w: 10.5, h: 5.4 }, '학습 F1');
note(s, 'valid F1 은 규칙 라벨로 학습·평가한 값이라 룰 재현도다. 정답지 대비 성능은 다음 절.');

// ══════════════════════════════════════════════════════════════════
// ④ ML 성능
// ══════════════════════════════════════════════════════════════════
sectionCover('④', '성능은 얼마나 나오나',
  '정답이 있는 test 선박에서 — 정밀도 · 재현율 · F1', '절 표지.');

s = pptx.addSlide();
head(s, 9, '정밀도 · 재현율 · F1', 'MMSI 단위로 나눈 test 선박 — 정답지 대비');
imgOrHole(s, '14_precision_recall_f1.png', { x: 0.65, y: 1.45, w: 7.2, h: 5.5 }, '정밀도·재현율·F1');
imgOrHole(s, '13_precision_recall.png', { x: 8.1, y: 1.45, w: 4.55, h: 3.5 }, '산점도');
s.addShape(pptx.ShapeType.roundRect, { x: 8.1, y: 5.2, w: 4.55, h: 1.75, rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '무엇이 F1 을 깎았나\n', options: { bold: true, fontSize: 13.5, color: INK } },
  { text: '유령 선단 · 육상 위치 — 검출 100% 인데 정밀 42/56%. 다 잡지만 헛집는다.\n', options: { fontSize: 11.5, color: MUTE } },
  { text: '슬롯 재선택 이탈 — 정밀 3%. 거의 다 오탐이라 라벨로 쓸 수 없다.', options: { fontSize: 11.5, color: MUTE } },
], { x: 8.38, y: 5.35, w: 4, h: 1.45, fontFace: SANS, lineSpacing: 16, margin: 0 });
note(s, '세 지표를 같은 축에 두면 어느 쪽이 F1 을 깎았는지 바로 보인다.');

s = pptx.addSlide();
head(s, 10, '⚠ 정확도는 주지표가 될 수 없다', '위반이 전체의 1~5% 뿐이라서');
imgOrHole(s, '15_accuracy_trap.png', { x: 0.7, y: 1.5, w: 8.0, h: 5.3 }, '정확도 vs F1');
s.addShape(pptx.ShapeType.roundRect, { x: 9.0, y: 1.6, w: 3.6, h: 2.6, rectRadius: 0.08, fill: { color: ORANGE } });
s.addText('예: 슬롯 재선택 이탈', { x: 9.28, y: 1.78, w: 3.05, h: 0.4, fontFace: SANS, fontSize: 14, bold: true, color: 'FFFFFF', margin: 0 });
s.addText('정확도   91.4%\n정밀도     3.1%\n재현율    51.3%\nF1         0.058',
  { x: 9.28, y: 2.28, w: 3.05, h: 1.7, fontFace: 'Courier New', fontSize: 14, color: 'FFFFFF', lineSpacing: 24, margin: 0 });
s.addText('정확도만 보면 "91% 나 맞췄다" 로 읽힌다. 실제로는 100건 집으면 3건만 진짜다.',
  { x: 9.0, y: 4.45, w: 3.6, h: 1.2, fontFace: SANS, fontSize: 12.5, color: INK, lineSpacing: 19 });
s.addText('→ 발표·보고에는 정밀도 · 재현율 · F1 을 쓴다. 정확도는 참고용으로만.',
  { x: 0.7, y: 6.95, w: 12, h: 0.4, fontFace: SANS, fontSize: 13.5, bold: true, color: MUTE });
note(s, '먼저 한계를 말하면 오히려 신뢰를 얻는다.');

s = pptx.addSlide();
head(s, 11, '판정 성능 종합 — 히트맵', '코드 × 지표. 어느 코드가 어디서 약한지 한 판에');
imgOrHole(s, '10_heatmap_overview.png', { x: 0.7, y: 1.45, w: 6.4, h: 5.6 }, '종합 히트맵');
s.addText('읽는 법', { x: 7.45, y: 1.55, w: 5.2, h: 0.4, fontFace: SANS, fontSize: 15, bold: true, color: INK });
[['라벨 정밀도가 낮은데 룰 검출률이 100%', '과검출이다. 다 잡지만 상당수가 위반이 아니다 — 정지선박 송신 32%, 유령 선단 42%.'],
 ['룰이 낮은데 ML 이 높다', '관측 한계다. 규칙 논리는 옳은데 증거가 안 온다 — 슬롯 재선택 51→90%.'],
 ['ML F1 은 정확도가 아니다', '규칙 라벨로 학습·평가하므로 "규칙을 얼마나 흉내 냈나" 다. 라벨 정밀도와 상관 없다(r=+0.07).'],
 ['ASM 블록이 눈에 띄게 진하다', '예고와 실제를 빼는 구조라 라벨이 정확하다. 구조가 정밀도를 만든다.'],
].forEach(([t, b], i) => {
  const y = 2.05 + i * 1.28;
  s.addShape(pptx.ShapeType.ellipse, { x: 7.45, y: y + 0.02, w: 0.34, h: 0.34, fill: { color: i === 3 ? ORANGE : BLUE } });
  s.addText(String(i + 1), { x: 7.45, y: y + 0.02, w: 0.34, h: 0.34, align: 'center', valign: 'middle', fontFace: SANS, fontSize: 11, bold: true, color: 'FFFFFF' });
  s.addText(t, { x: 7.93, y: y - 0.04, w: 4.7, h: 0.36, fontFace: SANS, fontSize: 13, bold: true, color: INK, margin: 0 });
  s.addText(b, { x: 7.93, y: y + 0.34, w: 4.7, h: 0.82, fontFace: SANS, fontSize: 11.5, color: MUTE, lineSpacing: 17, margin: 0 });
});
note(s, '질문이 나오면 이 표 하나로 대부분 답할 수 있다.');

s = pptx.addSlide();
head(s, 12, '규칙과 ML 은 어디서 갈리나', 'ML 이 이기는 곳은 규칙이 "관측 한계" 에 막힌 코드뿐');
imgOrHole(s, '02_rule_vs_ml.png', { x: 0.75, y: 1.5, w: 11.8, h: 4.5 }, '룰 vs ML');
s.addShape(pptx.ShapeType.roundRect, { x: 0.75, y: 6.15, w: 11.8, h: 0.95, rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '왜 이 둘만 넘었나  ', options: { bold: true, fontSize: 14.5, color: INK } },
  { text: '— 규칙의 논리가 틀린 게 아니라 판정에 필요한 증거가 도착하지 않는 코드다. ML 은 직접 증거 대신 체인 모양 · 수신 패턴 같은 간접 상관으로 알아본다.',
    options: { fontSize: 13.5, color: MUTE } },
], { x: 1.05, y: 6.15, w: 11.2, h: 0.95, valign: 'middle', fontFace: SANS });
note(s, '핵심: "규칙이 약한 곳이 아니라 관측이 막힌 곳에서만 ML 이 이긴다."');

s = pptx.addSlide();
head(s, 13, '실해역 데이터에 적용', '⚠ 정답이 없어 발견인지 오탐인지 가릴 수 없다');
imgOrHole(s, '07_real_sea.png', { x: 0.7, y: 1.5, w: 8.2, h: 5.3 }, '실해역 적용');
s.addShape(pptx.ShapeType.roundRect, { x: 9.2, y: 1.6, w: 3.4, h: 2.9, rectRadius: 0.08, fill: { color: '3D2317' } });
s.addText('한계를 먼저 말한다', { x: 9.48, y: 1.8, w: 2.85, h: 0.4, fontFace: SANS, fontSize: 14, bold: true, color: ORANGE, margin: 0 });
s.addText('실해역에는 정답이 없다.\n\n미분류의 64% 를 위반으로 집는데, 이건 발견이 아니라 과검출이다.\n\n정량 성능은 생성 데이터에서만 나온다.',
  { x: 9.48, y: 2.3, w: 2.85, h: 2.05, fontFace: SANS, fontSize: 12, color: 'E8DDD6', lineSpacing: 18, margin: 0 });
s.addText('→ 그래서 정답이 붙은 데이터를 만드는 설비(①)가 필요했다',
  { x: 9.2, y: 4.75, w: 3.4, h: 0.8, fontFace: SANS, fontSize: 12.5, bold: true, color: INK, lineSpacing: 18 });
note(s, '약점을 먼저 말하면 그게 다음 투자의 근거가 된다.');

// ══════════════════════════════════════════════════════════════════
// ⑤ 군집화
// ══════════════════════════════════════════════════════════════════
sectionCover('⑤', '모르는 것을 찾는다',
  '거리 게이트 + 군집화 — 라벨 없이 새 카테고리를 만든다', '절 표지.');

s = pptx.addSlide();
head(s, 14, '군집화 — 새 카테고리 발굴', '분류기는 규칙 라벨을 배운다. 규칙이 모르는 것은 못 찾는다');
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 1.5, w: 12, h: 1.15, rectRadius: 0.08, fill: { color: DEEP } });
s.addText('거리 게이트는 라벨을 쓰지 않는다 — "정상에서 얼마나 먼가" 만 본다. 그래서 이름이 없는 이상도 찾아낸다.',
  { x: 1.0, y: 1.5, w: 11.4, h: 1.15, valign: 'middle', fontFace: SANS, fontSize: 16, color: 'FFFFFF' });
[['판정 풀', '133,809행', '라벨 없는 비-train'],
 ['Unknown', '2,093행', '이웃 7개 평균거리 > p99'],
 ['군집', '15개', 'DBSCAN · eps 7.37'],
 ['잡음', '857행', '군집에 안 든 행']].forEach(([t, v, sub], i) =>
  stat(s, 0.7 + i * 3.1, 2.9, 2.9, v, t, sub, i === 2 ? ORANGE : BLUE));
imgOrHole(s, '08_unknown_clusters.png', { x: 2.2, y: 4.9, w: 9.0, h: 2.15 }, '군집 서류철');
note(s, 'DBSCAN 을 쓰는 이유 — 군집 수를 미리 정하지 않아도 되고, 잡음을 남겨 둔다.');

s = pptx.addSlide();
head(s, 15, '★ 규칙이 0건 잡은 위반을 되찾았다', '이 실험의 실증');
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 1.5, w: 12, h: 1.9, rectRadius: 0.1, fill: { color: ORANGE } });
s.addText('군집 10 — 76행 · 선박 4척', { x: 1.1, y: 1.72, w: 11.2, h: 0.5, fontFace: SERIF, fontSize: 22, bold: true, color: 'FFFFFF', margin: 0 });
s.addText('정답지 라벨:  TIMEOUT_NOT_DECREMENTED  ·  CH_ALTERNATION_FAIL\n규칙엔진 검출:  0건',
  { x: 1.1, y: 2.32, w: 11.2, h: 0.95, fontFace: SANS, fontSize: 16, color: 'FFFFFF', lineSpacing: 26, margin: 0 });
bullet(s, 0.7, 3.75, 5.9, 1, '분류기는 못 하는 일이다',
  'ML 분류기는 규칙이 붙인 라벨을 배운다. 규칙이 0건이면 학습할 양성이 없어 구조적으로 찾을 수 없다.', NAVY);
bullet(s, 6.9, 3.75, 5.7, 2, '게이트는 라벨을 안 본다',
  '"정상에서 먼가" 만 보므로 이름이 없어도 걸린다. 사람이 그 서류철을 열면 새 기준의 이름을 붙일 수 있다.', TEAL);
s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y: 5.5, w: 12, h: 1.4, rectRadius: 0.08, fill: { color: LIGHT } });
s.addText([
  { text: '신규 카테고리 승격 경로  ', options: { bold: true, fontSize: 14.5, color: INK } },
  { text: '— 군집이 반복해서 나타나면 사람이 이름을 붙이고, 그 라벨로 참조 집합을 만들어 규칙 또는 모델로 승격한다. 미지의 위협에 대응하는 유일한 경로다.',
    options: { fontSize: 13.5, color: MUTE } },
], { x: 1.0, y: 5.5, w: 11.4, h: 1.4, valign: 'middle', fontFace: SANS });
note(s, '이 장이 발표의 절정이다. 경쟁 기술과의 차별점이기도 하다.');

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
