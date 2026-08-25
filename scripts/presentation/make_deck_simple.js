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
chip(s, 6.85, 5.55, 5.75, '운영 임계는 0.85 로 통일했다',
  '"확신 높은 것만 위반으로 표시" 방침. 모델 쪽을 이 지점에서 잘하도록 학습·선정한다 — 임계를 모델에 맞추는 게 아니라 모델을 임계에 맞춘다.', ORANGE);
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

// ── 5. ② 재튜닝 — 코드별 후보 6벌 경쟁 ─────────────────────────────
s = pptx.addSlide();
head(s, '② 하이퍼파라미터 재튜닝 — 무엇을 고쳤나',
  '운영 임계 0.85 에서 잘하도록, 코드마다 후보 6벌을 valid 에서 겨뤄 선정 (test 는 안 읽는다)');
img(s, '22_tuning_gain.png', { x: 0.65, y: 1.45, w: 7.55, h: 5.5 });
chip(s, 8.4, 1.6, 4.25, '발견한 학습 결함 ①',
  'early stopping 이 순위지표(aucpr) 기준이라 분리 쉬운 코드는 나무 1그루에서 멈춤 — 확률이 0.5 근처라 0.85 에 못 닿았다. logloss 로 바꾸니 나무 100~400그루로 제대로 자란다.', ORANGE);
chip(s, 8.4, 3.6, 4.25, '발견한 학습 결함 ②',
  '설정이 depth6·eta0.1 하나로 고정 — 코드마다 승자가 다르다. 유령 선단은 depth4·나무404, 슬롯 점거는 eta0.05·spw2.3.', NAVY);
chip(s, 8.4, 5.6, 4.25, '결과',
  '11개 중 8개 개선. 슬롯번호 불일치 0.92→0.96, 유령 선단 0.79→0.94. 후보별 성적은 ml_tuning.json 에 전부 남긴다.', TEAL);
s.addNotes('선정 기준 = valid F1@0.85, 동률이면 PR-AUC. test 미접촉 원칙. ' +
           '나빠진 둘(타임아웃 분포·보고주기 과속)은 라벨 문제라 valid 선정이 test 로 이전 안 됨 — 다음 장.');

// ── 5-2. ② ML 모델별 정확도·F1 ─────────────────────────────────────
s = pptx.addSlide();
head(s, '② ML 모델별 정확도 · F1 (재튜닝 후)', 'test 선박 — 운영 임계 0.85 로 자른 뒤, 모델 하나마다 집계');
img(s, '20_ml_per_model.png', { x: 0.85, y: 1.45, w: 11.6, h: 5.55 });
s.addNotes('정확도는 전부 94~100% — 위반이 test 의 1~3% 뿐이라 참고용이다. 비교는 F1 로. ' +
           '정밀도 90%+ 가 6개 모델 — 0.85 컷이 헛집기를 걸러낸 결과. ' +
           '보고주기 과속: 정확도 98.7% 인데 F1 0.000 이 정확도 함정의 증거.');

// ── 6. ② 모델의 실력 vs 임계의 성적 ────────────────────────────────
s = pptx.addSlide();
head(s, '② F1 이 낮다고 모델이 나쁜 게 아니다',
  'PR-AUC = 임계 없이 본 확률 순위 품질 (무작위 모델 = 양성비). F1 과 벌어지면 임계 문제다');
img(s, '21_f1_vs_prauc.png', { x: 0.85, y: 1.45, w: 11.6, h: 4.4 });
chip(s, 0.7, 6.0, 5.9, '★ 갭이 닫힌 사례 — 슬롯번호 불일치',
  '재튜닝 전 F1 0.56 vs PR-AUC 0.996 으로 크게 벌어져 "임계·학습 문제" 로 진단했고, 재튜닝 후 F1 0.964 로 갭이 닫혔다 — 진단이 맞았다는 검증.', TEAL);
chip(s, 6.85, 6.0, 5.75, '갭이 남은 곳의 읽는 법',
  '슬롯 점거(F1 0.65 vs PR-AUC 0.85)는 재현율 여지 — 임계를 낮추면 회수되지만 정밀도와 교환. PR-AUC 자체가 낮은 코드는 ③ 의 근본 문제다.', ORANGE);
s.addNotes('역할 분담: PR-AUC = 모델의 실력(임계 무관), F1 = 그 임계로 잘랐을 때의 운영 성적. ' +
           '확률의 정직함(0.95 라 했으면 실제 95% 인가)은 Brier 점수·캘리브레이션으로 따로 본다.');

// ── 7. ③ 재학습으로 안 되는 4개 — 원인과 처방 ──────────────────────
s = pptx.addSlide();
head(s, '③ 재학습으로 안 되는 4개 — 원인 진단', '튜닝을 실제로 돌렸기에 남은 것의 원인이 확정됐다');
const diag = [
  ['타임아웃 분포 · 보고주기 과속', '라벨 문제', NAVY,
   '교사(규칙)의 라벨 정밀도가 13% 수준 — 모델이 오답지로 공부한다. valid 에서 고른 모델이 test 로 이전되지 않는 전형. 처방: 규칙 임계 보정 또는 라벨 제외.'],
  ['동기 오프셋 이상', 'feature 무정보', ORANGE,
   'PR-AUC 0.03 ≈ 무작위. 지금 feature 축으로는 이 위반이 안 보인다. 처방: 위반 정의에 맞는 feature 재설계.'],
  ['선택규칙 위반 (ASM)', '관측 한계', TEAL,
   '판정에 첫 블록 수신 + AIS 슬롯맵이 둘 다 필요 — 전파 유실이 천장을 만든다. 처방: 생성기로 수신율 높은 벌 증강.'],
];
diag.forEach(([t, tag, c, b], i) => {
  const y = 1.7 + i * 1.62;
  s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y, w: 12, h: 1.42, rectRadius: 0.1,
    fill: { color: LIGHT } });
  s.addShape(pptx.ShapeType.roundRect, { x: 0.7, y, w: 0.12, h: 1.42, rectRadius: 0,
    fill: { color: c } });
  s.addText(t, { x: 1.02, y: y + 0.12, w: 7.6, h: 0.4, fontFace: SANS,
    fontSize: 15.5, bold: true, color: INK, margin: 0 });
  s.addShape(pptx.ShapeType.roundRect, { x: 10.4, y: y + 0.14, w: 2.05, h: 0.42,
    rectRadius: 0.15, fill: { color: c } });
  s.addText(tag, { x: 10.4, y: y + 0.14, w: 2.05, h: 0.42, align: 'center',
    valign: 'middle', fontFace: SANS, fontSize: 12.5, bold: true, color: 'FFFFFF' });
  s.addText(b, { x: 1.02, y: y + 0.56, w: 11.4, h: 0.82, fontFace: SANS,
    fontSize: 12.5, color: MUTE, lineSpacing: 18, margin: 0 });
});
s.addText('공통 교훈 — 모델을 만지기 전에 라벨·feature·관측을 본다. 라벨이 틀린 만큼은 어떤 모델도 못 넘는다.',
  { x: 0.7, y: 6.7, w: 12, h: 0.45, fontFace: SANS, fontSize: 13.5,
    bold: true, color: ORANGE });
s.addNotes('"제외" 가 아니라 "진단 완료·처방 별도" 로 말한다. 실측: 라벨 100% 코드 F1 0.94+, 라벨 13% 코드 F1 0.07.');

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
  ['②', '운영 임계 0.85 — 모델을 임계에 맞춰 재튜닝', '11개 중 8개 개선 · 정밀도 90%+ 모델 6개 · F1 최고 0.96'],
  ['③', '남은 4개는 원인 확정 — 라벨 2 · feature 1 · 관측한계 1', '재학습으로 풀 수 없는 부류. 처방이 각각 다르다'],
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
