// 발표 — 9장. 질문·답변으로 다듬어진 순서 그대로.
//   ① 시드   ② 확률→판정→지표 (4장)   ③ 낮으면 어떻게   ④ 군집화
const pptx = new (require('pptxgenjs'))();
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const IMG = path.join(ROOT, 'output', '발표', 'img') + path.sep;

pptx.layout = 'LAYOUT_WIDE';
const DEEP = '0F1E3D', NAVY = '21295C', BLUE = '065A82', TEAL = '1C7293',
      ORANGE = 'FF6B35', LIGHT = 'F4F7F9', INK = '1A2332', MUTE = '6B7A8F';
const SANS = 'Calibri', SERIF = 'Cambria';

function sizeOf(p) {
  try {
    const b = fs.readFileSync(p, { length: 33 });
    if (b.readUInt32BE(12) !== 0x49484452) return null;
    return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  } catch { return null; }
}
function img(s, file, opt) {
  const d = sizeOf(IMG + file);
  if (!d) return;
  const k = Math.min(opt.w / d.width, opt.h / d.height);
  const w = d.width * k, h = d.height * k;
  s.addImage({ path: IMG + file, x: opt.x + (opt.w - w) / 2, y: opt.y + (opt.h - h) / 2, w, h });
}
function head(s, title, sub) {
  s.addText(title, { x: 0.7, y: 0.35, w: 11.9, h: 0.62, fontFace: SERIF,
    fontSize: 28, bold: true, color: INK });
  if (sub) s.addText(sub, { x: 0.72, y: 0.98, w: 11.9, h: 0.4,
    fontFace: SANS, fontSize: 13, color: MUTE });
}
function chip(s, x, y, w, title, body, color, h = 1.55) {
  s.addShape(pptx.ShapeType.roundRect, { x, y, w, h, rectRadius: 0.08,
    fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.roundRect, { x, y, w: 0.12, h, rectRadius: 0,
    fill: { color } });
  s.addText(title, { x: x + 0.32, y: y + 0.14, w: w - 0.55, h: 0.36,
    fontFace: SANS, fontSize: 14.5, bold: true, color: INK, margin: 0 });
  s.addText(body, { x: x + 0.32, y: y + 0.54, w: w - 0.55, h: h - 0.68,
    fontFace: SANS, fontSize: 12, color: MUTE, lineSpacing: 17, margin: 0 });
}

// ── 1. 표지 ─────────────────────────────────────────────────────────
let s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('AIS / VDES 무결성 판정', { x: 0.9, y: 2.7, w: 11.5, h: 1.0,
  fontFace: SERIF, fontSize: 40, bold: true, color: 'FFFFFF' });
s.addText('데이터 생성 · 판정 · ML — 진행 상황',
  { x: 0.92, y: 3.8, w: 11.5, h: 0.5, fontFace: SANS, fontSize: 16, color: 'C7D3E0' });
s.addText('① 시드   ② 판정과 평가지표   ③ 개선 방향   ④ 군집화',
  { x: 0.92, y: 4.5, w: 11.5, h: 0.45, fontFace: SANS, fontSize: 13, color: TEAL });

// ── 2. ① 실해역 → 시드 ─────────────────────────────────────────────
s = pptx.addSlide();
head(s, '① 실해역 데이터로 시드를 만든다',
  '실측에서 뽑는 것 4가지 — 나머지(메시지·슬롯·위반)는 생성기가 1건씩 만든다');
img(s, '16_generator_flow.png', { x: 0.7, y: 1.5, w: 11.9, h: 4.5 });
s.addText('실해역 3곳 수집분에서 항적 1,440척·전파 세기 분포·기지국 예약·항행 수역을 추출 → ' +
          '이 시드 위에서 가상 시계를 돌려 메시지를 생성하고, 위반 37종을 주입해 정답지를 함께 남긴다.',
  { x: 0.7, y: 6.15, w: 11.9, h: 0.85, fontFace: SANS, fontSize: 13.5,
    color: INK, lineSpacing: 20 });
s.addNotes('전파 세기를 임의 상수(σ 2.0)로 내면 실측(σ 10.4)과 5배 달라 합성 티가 난다 — ' +
           '그래서 실측 분포를 그대로 쓴다. 실측에는 정답이 없어(공격 관측 0건) 이 설비가 필요했다.');

// ── 3. ② 확률 → 판정 → 지표 ────────────────────────────────────────
s = pptx.addSlide();
head(s, '② 확률은 어떻게 판정과 지표가 되나',
  '모델은 확률(예: 95%)을 낸다 — 임계로 잘라 판정을 만들고, 전부 합산해야 지표가 된다');
img(s, '19_prob_to_f1.png', { x: 0.7, y: 1.45, w: 11.9, h: 3.9 });
chip(s, 0.7, 5.55, 5.9, '임계를 왜 정하나',
  '판정은 행동이다 — "확률 60%" 인 채로는 알람을 못 울린다. 정밀도·재현율·F1 도 판정 위에서만 정의된다.', NAVY);
chip(s, 6.85, 5.55, 5.75, '왜 0.5 로 고정하지 않나',
  '코드마다 양성 비율이 달라 0.5 가 최적이 아니다. valid 에서 F1 최대점을 코드별로 찾는다 (실제 0.10~0.95).', ORANGE);
s.addNotes('확신도(95%)는 임계를 넘는 순간 "위반 1건" 으로 소모된다 — 점수에 들어가지 않는다. ' +
           '지표 100% 는 확률이 100% 라는 뜻이 아니라, 위반과 정상의 확률 분포가 임계를 사이에 두고 ' +
           '완전히 분리됐다는 뜻이다 (실제 ASM 위반 확률은 0.88~0.94).');

// ── 4. ② 메시지 1건당 정확도 ───────────────────────────────────────
s = pptx.addSlide();
head(s, '② 메시지 1건당, 얼마나 정확히 판정했나',
  '전체 메시지를 정답지와 1건씩 대조 — 코드 집합까지 완전히 일치해야 "일치" (룰베이스)');
img(s, '18_per_message.png', { x: 0.7, y: 1.5, w: 11.9, h: 3.5 });
chip(s, 0.7, 5.25, 5.9, '코드별 100% 와의 관계',
  '"위반을 그 코드로 맞춘" 칸을 코드별로 쪼갠 값이 코드별 지표다. ASM 일부 코드는 예고−실제 뺄셈이라 100% — 메시지 전체로는 92.4%.', TEAL);
chip(s, 6.85, 5.25, 5.75, 'AIS 가 70.3% 인 이유',
  '"코드 다름" 15.4% + 오탐 13.0% 가 대부분 — 정밀도 낮은 규칙 넷이 만든다. 개선 방향은 ③.', ORANGE);
s.addNotes('룰 판정에 확률 임계는 없다 — 불리언 판정을 메시지 키(mmsi·frame·slot·channel)로 정확 조인.');

// ── 5. ② ML 모델별 정확도·F1 ───────────────────────────────────────
s = pptx.addSlide();
head(s, '② ML 모델별 정확도 · F1', 'test 선박 — 코드별 임계로 자른 뒤, 모델 하나마다 집계');
img(s, '20_ml_per_model.png', { x: 0.85, y: 1.45, w: 11.6, h: 5.55 });
s.addNotes('정확도는 거의 다 90%+ — 위반이 test 의 1~3% 뿐이라 "전부 정상" 이라 해도 그렇게 나온다. ' +
           '그래서 모델 비교는 F1 로 한다. TIMEOUT_DIST_BAD: 정확도 95.6% · F1 0.000.');

// ── 6. ② 모델의 실력 vs 임계의 성적 ────────────────────────────────
s = pptx.addSlide();
head(s, '② F1 이 낮다고 모델이 나쁜 게 아니다',
  'PR-AUC = 임계 없이 본 확률 순위 품질 (무작위 모델 = 양성비). F1 과 벌어지면 임계 문제다');
img(s, '21_f1_vs_prauc.png', { x: 0.85, y: 1.45, w: 11.6, h: 4.4 });
chip(s, 0.7, 6.0, 5.9, '★ 슬롯번호 불일치',
  'F1 0.561 인데 PR-AUC 0.996 — 확률 순위는 거의 완벽하고 임계(0.75)만 잘못 그었다. 임계 재조정만으로 회복된다.', TEAL);
chip(s, 6.85, 6.0, 5.75, '반대 함정 — ROC-AUC',
  '보고주기 과속은 ROC 0.965 로 좋아 보이지만 PR-AUC 0.226 — 불균형에서 ROC 는 후하다. 탐지 문제에선 PR-AUC 를 쓴다.', ORANGE);
s.addNotes('역할 분담: PR-AUC = 모델의 실력(임계 무관), F1 = 그 임계로 잘랐을 때의 운영 성적. ' +
           '확률의 정직함(0.95 라 했으면 실제 95% 인가)은 Brier 점수·캘리브레이션으로 따로 본다.');

// ── 7. ③ 성능이 낮으면 어떻게 하나 ─────────────────────────────────
s = pptx.addSlide();
head(s, '③ 성능이 낮은 코드는 이렇게 확인·개선한다', '진단 → 원인별 처방');
const rows = [
  ['임계값 재조정', 'PR-AUC 는 높은데 F1 이 낮으면 임계 문제다 — valid 에서 F1 최대점으로 다시 잡는다. 슬롯번호 불일치가 이 경우.', TEAL],
  ['라벨 품질부터 본다', '라벨 정밀도 3~33% 인 코드는 모델이 아니라 교사(규칙)가 문제다 — 규칙 임계를 보정하거나 라벨에서 제외.', NAVY],
  ['SHAP 로 판정 근거 확인', '모델이 어떤 feature 로 판정했는지 기여도를 뜯어본다. 엉뚱한 축(배 암기 등)을 배웠으면 feature 를 빼고 재학습.', BLUE],
  ['데이터 증강 (생성기)', '양성이 모자라면 생성기로 벌을 더 뽑는다. 위반 선박이 1~3척뿐인 코드는 로스터 배정을 넓혀 재생성.', ORANGE],
];
rows.forEach(([t, b, c], i) => {
  const x = 0.7 + (i % 2) * 6.15, y = 1.7 + Math.floor(i / 2) * 2.4;
  s.addShape(pptx.ShapeType.roundRect, { x, y, w: 5.85, h: 2.1, rectRadius: 0.1,
    fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.ellipse, { x: x + 0.28, y: y + 0.26, w: 0.44, h: 0.44,
    fill: { color: c } });
  s.addText(String(i + 1), { x: x + 0.28, y: y + 0.26, w: 0.44, h: 0.44,
    align: 'center', valign: 'middle', fontFace: SANS, fontSize: 14, bold: true, color: 'FFFFFF' });
  s.addText(t, { x: x + 0.92, y: y + 0.24, w: 4.7, h: 0.42, fontFace: SANS,
    fontSize: 15.5, bold: true, color: INK, margin: 0 });
  s.addText(b, { x: x + 0.92, y: y + 0.72, w: 4.7, h: 1.25, fontFace: SANS,
    fontSize: 12.5, color: MUTE, lineSpacing: 19, margin: 0 });
});
s.addText('순서가 중요하다 — 모델을 만지기 전에 임계와 라벨을 본다. 라벨이 틀린 만큼은 어떤 모델도 못 넘는다.',
  { x: 0.7, y: 6.55, w: 11.9, h: 0.45, fontFace: SANS, fontSize: 13.5,
    bold: true, color: ORANGE });
s.addNotes('실측 사례: GHOST_FLEET 라벨 100% → F1 0.94, TIMEOUT_DIST_BAD 라벨 13% → F1 0.00.');

// ── 8. ④ 군집화 — 왜, 어디에 ───────────────────────────────────────
s = pptx.addSlide();
head(s, '④ 군집화 — 왜 하고, 어디에 쓰나',
  '분류기는 규칙이 붙인 라벨만 배운다 — 규칙이 모르는 위반은 구조적으로 못 찾는다');
chip(s, 0.7, 1.65, 5.9, '왜 하나',
  '규칙이 아무 코드도 못 붙인 행(미분류)에서 "정상과 먼 것" 을 거리로 골라 DBSCAN 으로 묶는다. 라벨을 안 쓰므로 이름 없는 이상도 걸린다.', BLUE);
chip(s, 6.85, 1.65, 5.75, '어디에 쓰나',
  '되풀이되는 군집에 사람이 이름을 붙여 신규 카테고리로 승격 — 새 규칙 또는 새 모델의 출발점. 미지의 위협에 대응하는 경로다.', ORANGE);
img(s, '08_unknown_clusters.png', { x: 1.5, y: 3.5, w: 10.3, h: 3.0 });
s.addText('실증 — 규칙엔진이 0건 잡은 위반 2종이 군집 10(주황)으로 모였다. 서류철을 열면 새 기준이 보인다.',
  { x: 0.7, y: 6.65, w: 11.9, h: 0.45, fontFace: SANS, fontSize: 13.5,
    bold: true, color: INK });
s.addNotes('군집 15개 중 군집 10 에 TIMEOUT_NOT_DECREMENTED·CH_ALTERNATION_FAIL — 규칙 검출 0건 코드다.');

// ── 9. 요약 ─────────────────────────────────────────────────────────
s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('요약', { x: 0.9, y: 0.8, w: 11.5, h: 0.8, fontFace: SERIF,
  fontSize: 34, bold: true, color: 'FFFFFF' });
[
  ['①', '실측 시드 위에서 정답 100% 붙은 데이터를 만든다', '실해역엔 정답이 없다 — 공격 관측 0건'],
  ['②', '평가는 F1 로, 모델 실력은 PR-AUC 로', '정확도는 불균형 때문에 참고용. 지표 100% ≠ 확률 100%'],
  ['③', '모델보다 임계·라벨을 먼저 본다', '라벨이 틀린 만큼은 어떤 모델도 못 넘는다'],
  ['④', '군집화가 미지의 위반을 회수한다', '규칙 0건 코드 2종이 군집으로 나타났다 — 신규 카테고리 승격 경로'],
].forEach(([n, t, b], i) => {
  const y = 2.0 + i * 1.25;
  s.addText(n, { x: 0.9, y, w: 0.7, h: 0.6, fontFace: SERIF, fontSize: 26,
    bold: true, color: ORANGE });
  s.addText(t, { x: 1.75, y: y + 0.02, w: 10.6, h: 0.45, fontFace: SANS,
    fontSize: 17, bold: true, color: 'FFFFFF', margin: 0 });
  s.addText(b, { x: 1.77, y: y + 0.5, w: 10.6, h: 0.4, fontFace: SANS,
    fontSize: 12.5, color: 'A9BBD0', margin: 0 });
});

pptx.writeFile({ fileName: path.join(ROOT, 'output', '발표', '무결성_발표_간단.pptx') })
  .then(f => console.log('저장:', f));
