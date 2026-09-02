// 발명신고서 발표 뼈대 — 사용자 6장 구성 그대로.
// 이미지 상자 + 사실 몇 줄만. 빈 자리는 점선 placeholder — 직접 채워 넣는 용도.
const pptx = new (require('pptxgenjs'))();
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const IMG = path.join(ROOT, 'output', '발표', 'img') + path.sep;

pptx.layout = 'LAYOUT_WIDE';
const INK = '1A2332', MUTE = '6B7A8F', LINE = 'C7D3E0', DEEP = '0F1E3D', ACCENT = '0E6E8C';
const SANS = 'Calibri', SERIF = 'Cambria';

function sizeOf(p) {
  try {
    const b = fs.readFileSync(p, { length: 33 });
    if (b.readUInt32BE(12) !== 0x49484452) return null;
    return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  } catch { return null; }
}
function has(f) { return !!f && fs.existsSync(IMG + f); }

function box(s, file, opt, label) {
  if (has(file)) {
    const d = sizeOf(IMG + file);
    const k = Math.min(opt.w / d.width, opt.h / d.height);
    const w = d.width * k, h = d.height * k;
    s.addImage({ path: IMG + file, x: opt.x + (opt.w - w) / 2, y: opt.y + (opt.h - h) / 2, w, h });
  } else {
    s.addShape(pptx.ShapeType.roundRect, { ...opt, rectRadius: 0.06,
      fill: { color: 'FFFFFF' }, line: { color: LINE, width: 1.5, dashType: 'dash' } });
    s.addText('[ ' + (label || file) + ' ]', { ...opt, align: 'center', valign: 'middle',
      fontFace: SANS, fontSize: 13, color: MUTE });
  }
}
function shapeSlot(s, opt, label) {
  s.addShape(pptx.ShapeType.roundRect, { ...opt, rectRadius: 0.06,
    fill: { color: 'FFFFFF' }, line: { color: LINE, width: 1.5, dashType: 'dash' } });
  s.addText('[ ' + label + ' ]', { ...opt, align: 'center', valign: 'middle',
    fontFace: SANS, fontSize: 13, color: MUTE });
}
function title(s, t) {
  s.addText(t, { x: 0.6, y: 0.32, w: 12.1, h: 0.6, fontFace: SERIF,
    fontSize: 24, bold: true, color: INK });
}
function caption(s, t, y = 6.95) {
  s.addText(t, { x: 0.6, y, w: 12.1, h: 0.4, fontFace: SANS,
    fontSize: 12.5, color: MUTE, align: 'left' });
}
// 오른쪽 사실 칸 — 소제목 + 본문 몇 줄.
function factRow(s, x, y, w, head, lines) {
  s.addText(head, { x, y, w, h: 0.35, fontFace: SANS, fontSize: 14,
    bold: true, color: ACCENT, margin: 0 });
  s.addText(lines.map((t, i) => ({ text: t, options: {
    bullet: { code: '2022', indent: 10 }, breakLine: i < lines.length - 1,
    paraSpaceAfter: 4 } })), { x, y: y + 0.38, w, h: lines.length * 0.34 + 0.1,
    fontFace: SANS, fontSize: 12.5, color: INK, margin: 0, valign: 'top' });
}

// ── 순서도 도형 — 이미지가 아니라 도형이라 PPT 안에서 직접 옮기고 고칠 수 있다 ──
function flowBox(s, opt, head, sub, emphasis) {
  s.addShape(pptx.ShapeType.roundRect, { ...opt, rectRadius: 0.08,
    fill: { color: emphasis ? ACCENT : 'FFFFFF' }, line: { color: ACCENT, width: 1.5 } });
  const paras = [{ text: head, options: { breakLine: !!sub, bold: true, fontSize: 14.5,
    color: emphasis ? 'FFFFFF' : INK } }];
  if (sub) paras.push({ text: sub, options: { fontSize: 11, color: emphasis ? 'E3EEF2' : MUTE } });
  s.addText(paras, { ...opt, align: 'center', valign: 'middle', fontFace: SANS, margin: 0 });
}
function vArrow(s, x, y1, y2) {
  s.addShape(pptx.ShapeType.line, { x, y: y1, w: 0, h: y2 - y1,
    line: { color: ACCENT, width: 1.75, endArrowType: 'triangle' } });
}
function vLine(s, x, y1, y2) {
  s.addShape(pptx.ShapeType.line, { x, y: y1, w: 0, h: y2 - y1, line: { color: ACCENT, width: 1.75 } });
}
function hLine(s, x1, x2, y) {
  s.addShape(pptx.ShapeType.line, { x: x1, y, w: x2 - x1, h: 0, line: { color: ACCENT, width: 1.75 } });
}
// 실해역 시드 → 생성기 → (AIS 갈래 / ASM 갈래) → 정답지. 전부 도형 + 선.
function generatorFlow(s) {
  const cx = 6.665;
  flowBox(s, { x: 5.0, y: 1.25, w: 3.33, h: 0.7 }, '실해역 시드', '항적 · 전파세기 · 기지국예약 · 항행수역');
  vArrow(s, cx, 1.95, 2.35);

  flowBox(s, { x: 4.8, y: 2.35, w: 3.73, h: 0.8 }, '생성기', null, true);
  vLine(s, cx, 3.15, 3.45);
  hLine(s, 3.4, 9.73, 3.45);
  vArrow(s, 3.4, 3.45, 3.75);
  vArrow(s, 9.73, 3.45, 3.75);

  flowBox(s, { x: 0.9, y: 3.75, w: 5.0, h: 1.25 }, 'AIS 메시지', 'SOTDMA · ITDMA · RATDMA');
  flowBox(s, { x: 7.23, y: 3.75, w: 5.0, h: 1.25 }, 'ASM 메시지', 'MITDMA');

  vLine(s, 3.4, 5.0, 5.35);
  vLine(s, 9.73, 5.0, 5.35);
  hLine(s, 3.4, 9.73, 5.35);
  vArrow(s, cx, 5.35, 5.65);

  flowBox(s, { x: 4.8, y: 5.65, w: 3.73, h: 0.8 }, '정답지', '메시지별 위반 라벨 100%', true);
}

// ── 표지 ─────────────────────────────────────────────────────────────
let s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('머신러닝 기반 VDES 데이터링크\n무결성 저해요소 탐지·분류', { x: 0.9, y: 2.6, w: 11.5, h: 1.8,
  fontFace: SERIF, fontSize: 34, bold: true, color: 'FFFFFF' });
s.addText('데이터 생성 → 학습 → 검증 → Unknown 군집화 → 위험군', { x: 0.92, y: 4.5, w: 11.5, h: 0.5,
  fontFace: SANS, fontSize: 15, color: 'C7D3E0' });

// ── 1. 실해역 시드 → 정상·오답 데이터 생성 ────────────────────────────
s = pptx.addSlide();
title(s, '① 실해역 데이터를 시드로 — 정상·오답 데이터 생성');
generatorFlow(s);
caption(s, '실해역 시드 → 생성기 → AIS 메시지(SOTDMA/ITDMA/RATDMA) + ASM 메시지(MITDMA) + 정답지 — 609척 · 53.5만 행, 라벨 100%');

// ── 2. kNN — 입력·전처리·출력 ────────────────────────────────────────
s = pptx.addSlide();
title(s, '② kNN — 최근접 이웃 기반 멀티라벨 분류');
box(s, '', { x: 0.6, y: 1.1, w: 6.7, h: 5.6 }, '도4 — 이웃 7개 탐색·투표 순서도');
factRow(s, 7.65, 1.15, 5.05, '입력', [
  'feature 43개 (속도·침로·보고간격·슬롯·채널·환경)',
  '코드별 축소 — 슬롯군 21개 · 보고간격군 17개',
]);
factRow(s, 7.65, 2.55, 5.05, '전처리', [
  '각도(침로·방위·시각) → sin/cos 분해',
  '항해상태 → 원-핫, 결측 → 중앙값 대치',
  'StandardScaler (train 에서만 fit) → 약 50차원',
]);
factRow(s, 7.65, 4.3, 5.05, '출력 — 이웃 7개 탐색 1회로 셋 다', [
  '평균거리 > 게이트(정상 p99) → Unknown',
  '거리가중 투표 → 코드별 확률 (멀티라벨)',
  '코드별 임계 초과 → 위반 / 아니면 정상',
]);
caption(s, '다중분류가 아니라 코드마다 독립 판정 — 한 메시지가 위반 여러 개를 동시에 가질 수 있다');

// ── 3. XGBoost — 입력·전처리·출력 ────────────────────────────────────
s = pptx.addSlide();
title(s, '③ XGBoost — 코드별 이진 분류기 묶음 (멀티라벨)');
box(s, '09_ml_training.png', { x: 0.6, y: 1.1, w: 6.7, h: 5.6 }, '학습 구조도');
factRow(s, 7.65, 1.15, 5.05, '구조', [
  '위반 코드마다 이진 분류기 1개 = 모델 15개',
  'AIS 10개 · ASM 5개 (표 분리 — 누설 방지)',
]);
factRow(s, 7.65, 2.55, 5.05, '입력·전처리', [
  'AIS 63개 · ASM 25개 feature',
  '트리 모델 — 스케일링 없음, 결측 그대로',
  '금지: mmsi · 정답지 · 룰엔진 판정값',
]);
factRow(s, 7.65, 4.3, 5.05, '출력', [
  '코드별 확률 → 운영 임계 0.85 → 판정 0/1',
  '불균형 보정: scale_pos_weight',
  '코드별 하이퍼파라미터 6벌 중 valid 선정',
]);
caption(s, '분할은 MMSI 단위 6:2:2 — 같은 배가 train/test 양쪽에 못 들어간다');

// ── 4. 검증 — 생성 데이터의 정답지로 채점 ─────────────────────────────
s = pptx.addSlide();
title(s, '④ 검증 — 생성 데이터는 정답지를 갖고 있다');
box(s, '19_prob_to_f1.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '확률→임계→판정→채점 흐름');
caption(s, 'test 선박 116척은 학습·튜닝 미접촉 — 정답 라벨과 대조해 정밀도·재현율·F1 산출 (실해역엔 정답이 없어 불가)');

// ── 5. Unknown — DBSCAN 군집화 → 승격 or 기존 카테고리 ────────────────
s = pptx.addSlide();
title(s, '⑤ Unknown — DBSCAN 군집화로 새 카테고리 후보를 만든다');
box(s, '08_unknown_clusters.png', { x: 0.6, y: 1.1, w: 8.3, h: 5.6 }, '군집 서류철');
factRow(s, 9.25, 1.15, 3.45, '흐름', [
  '거리 게이트 초과 → Unknown 창고',
  'DBSCAN — 군집 수 자동 · 잡음 허용',
  '서류철: 규모·선박수·최근접 기존 카테고리 거리',
  '사람 판정 → 승격 → 재학습 → 자동 분류',
]);
factRow(s, 9.25, 3.6, 3.45, '기존 카테고리 흡수 (검증 필요)', [
  '군집 중심 ↔ 기존 카테고리 거리가 가까우면',
  '신규가 아니라 기존으로 편입하는 안',
  '현재: 거리 기록까지 구현, 흡수 판단은 사람',
]);
caption(s, '실증: 룰이 0건 잡은 위반 2종이 군집 10 하나로 회수됨 — 승격 후 참조 밖 행 86% 자동 분류');

// ── 6. 위험군 — 승격 방법과 표시 ─────────────────────────────────────
s = pptx.addSlide();
title(s, '⑥ 위험군 — 위협 5종 · 증거량 → 등급 승격 (설계)');
shapeSlot(s, { x: 0.6, y: 1.1, w: 5.9, h: 5.6 }, '위협 5종 × 영향 H/M/L 표\n(비인가제어 H · DOS H · 스푸핑 M\n· 간섭 M · 장비결함 L)');
factRow(s, 6.95, 1.15, 5.75, '증거량 → 단계', [
  '증거량 = Σ 확률가중 초과율 × 등급계수(A 1.0 / B 0.3 / C 0)',
  'Unknown 비율도 반영 — Unknown 많은 배가 깨끗해 보이는 구멍 차단',
  '증거량 ≥ θ_H → High / ≥ θ_M → Medium / >0 → Low',
]);
factRow(s, 6.95, 3.1, 5.75, '승격 규칙', [
  'R0 상한 — 증거량이 커도 위협의 영향 등급을 못 넘는다',
  'R1 오작동 ∧ 잘못된 설정 → Medium 승격',
  'R2 스푸핑 ∧ 기타 동반 → High 승격',
  'R3 결정적 검출 1건 → 즉시 영향 등급 (ML 확률 탐지는 제외)',
]);
factRow(s, 6.95, 5.3, 5.75, '표시', [
  '선박 종합 위험 = 발현 위협 중 최고 단계 → 관제 화면 표출',
]);
caption(s, '현재 명세 확정 단계 — θ 캘리브레이션과 등급 재보정 후 구현 예정 (현행 9코드는 전부 위협 5번·영향 Low)');

pptx.writeFile({ fileName: path.join(ROOT, 'output', '발표', '무결성_발표_발명뼈대.pptx') })
  .then(f => console.log('저장:', f));
