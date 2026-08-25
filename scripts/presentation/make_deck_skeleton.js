// 뼈대 발표 — 부제목 없이 이미지 상자 + 한 줄 설명만.
// 이미지가 없는 자리는 점선 placeholder 로 남는다 — 직접 채워 넣는 용도.
const pptx = new (require('pptxgenjs'))();
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const IMG = path.join(ROOT, 'output', '발표', 'img') + path.sep;

pptx.layout = 'LAYOUT_WIDE';
const INK = '1A2332', MUTE = '6B7A8F', LINE = 'C7D3E0', DEEP = '0F1E3D';
const SANS = 'Calibri', SERIF = 'Cambria';

function sizeOf(p) {
  try {
    const b = fs.readFileSync(p, { length: 33 });
    if (b.readUInt32BE(12) !== 0x49484452) return null;
    return { width: b.readUInt32BE(16), height: b.readUInt32BE(20) };
  } catch { return null; }
}
function has(f) { return fs.existsSync(IMG + f); }

// 이미지가 있으면 비율 유지해서 박스 안에 꽉 채우고, 없으면 점선 상자만 남긴다.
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
// 빈 도형 자리 — 직접 그려 넣을 자리. 이미지가 아니라 순수 placeholder.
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

// ── 1. 표지 ─────────────────────────────────────────────────────────
let s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('AIS / VDES 무결성 판정', { x: 0.9, y: 3.0, w: 11.5, h: 1.0,
  fontFace: SERIF, fontSize: 38, bold: true, color: 'FFFFFF' });
s.addText('데이터 생성 · 판정 · ML', { x: 0.92, y: 4.0, w: 11.5, h: 0.5,
  fontFace: SANS, fontSize: 15, color: 'C7D3E0' });

// ── 2. 시드 → 생성기 ─────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '① 실해역 데이터로 시드를 만든다');
box(s, '16_generator_flow.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '생성기 흐름도');
caption(s, '실측 항적·전파세기·기지국예약·항행수역 → 생성기 → AIS·ASM 메시지 + 정답지');

// ── 3. 확률 → 임계 → 판정 ───────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 확률은 어떻게 판정이 되나');
box(s, '19_prob_to_f1.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '확률→임계→판정→F1');
caption(s, '모델 출력(확률) → 임계 0.85 → 판정(0/1) → 전부 합산해 정밀도·재현율·F1');

// ── 4. 메시지 1건당 정확도 ───────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 메시지 1건당 정확도 (룰베이스)');
box(s, '18_per_message.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '메시지 1건 단위 일치율');
caption(s, 'AIS 70.3% · ASM 92.4% — 판정 코드 집합이 정답지와 완전히 일치한 비율');

// ── 5. 재튜닝 전후 ───────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 하이퍼파라미터 재튜닝');
box(s, '22_tuning_gain.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '재튜닝 전후 F1');
caption(s, '코드마다 후보 6벌을 valid 에서 겨뤄 선정 (test 미접촉) — 11개 중 8개 개선');

// ── 6. 모델별 정확도·F1 ──────────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 모델별 정확도 · F1 (재튜닝 후)');
box(s, '20_ml_per_model.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '모델별 정확도·F1');
caption(s, 'test 선박 · 임계 0.85 — 정확도는 참고용, 비교는 F1 로');

// ── 7. F1 vs PR-AUC ──────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '② F1 이 낮다고 모델이 나쁜 게 아니다');
box(s, '21_f1_vs_prauc.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, 'F1 vs PR-AUC');
caption(s, 'PR-AUC = 임계 없이 본 모델의 실력 · F1 = 임계 0.85 에서의 운영 성적');

// ── 8. 종합 히트맵 ───────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 판정 성능 종합');
box(s, '10_heatmap_overview.png', { x: 1.6, y: 1.1, w: 10.1, h: 5.6 }, '종합 히트맵');
caption(s, '코드 × (라벨 정밀도 · 룰 검출률 · ML 검출률 · ML F1)');

// ── 9. 실해역 적용 ───────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '② 실해역 데이터에 적용');
box(s, '07_real_sea.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '실해역 적용 결과');
caption(s, '⚠ 실해역엔 정답이 없어 발견인지 오탐인지 가릴 수 없다 — 정량 성능은 생성 데이터에서만');

// ── 10. 재학습으로 안 되는 4개 ───────────────────────────────────────
s = pptx.addSlide();
title(s, '③ 재학습으로 안 되는 4개 — 원인 진단');
shapeSlot(s, { x: 0.6, y: 1.1, w: 3.85, h: 5.6 }, '라벨 문제\n(도형/텍스트)');
shapeSlot(s, { x: 4.58, y: 1.1, w: 3.85, h: 5.6 }, 'feature 무정보\n(도형/텍스트)');
shapeSlot(s, { x: 8.56, y: 1.1, w: 3.85, h: 5.6 }, '관측 한계\n(도형/텍스트)');
caption(s, '타임아웃분포·보고주기과속(라벨) · 동기오프셋(feature) · ASM선택규칙(관측한계)');

// ── 11. 군집화 ───────────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '④ 군집화 — 왜, 어디에 쓰나');
box(s, '08_unknown_clusters.png', { x: 0.6, y: 1.1, w: 12.1, h: 5.6 }, '군집 서류철');
caption(s, '규칙이 0건 잡은 위반 2종이 군집 10 으로 회수됨 — 신규 카테고리 승격 경로');

// ── 12. 화면 캡처 4장 ────────────────────────────────────────────────
s = pptx.addSlide();
title(s, '사용자 화면');
box(s, 'S1_rulebase_page.png', { x: 0.6, y: 1.1, w: 5.9, h: 2.75 }, 'rulebase 결과 (8501)');
box(s, 'S2_ml_page.png',       { x: 6.65, y: 1.1, w: 5.9, h: 2.75 }, 'ML 분석 결과 (8501)');
box(s, 'S3_console.png',       { x: 0.6, y: 4.0, w: 5.9, h: 2.75 }, '판정 콘솔 (8765)');
box(s, 'S4_signal.png',        { x: 6.65, y: 4.0, w: 5.9, h: 2.75 }, '신호 분석 (8502)');

// ── 13. 요약 ─────────────────────────────────────────────────────────
s = pptx.addSlide();
s.background = { color: DEEP };
s.addText('요약', { x: 0.9, y: 0.7, w: 11.5, h: 0.8, fontFace: SERIF,
  fontSize: 32, bold: true, color: 'FFFFFF' });
[
  '① 실측 시드 위에서 정답 100% 붙은 데이터를 만든다',
  '② 운영 임계 0.85 — 재튜닝으로 11개 중 8개 개선',
  '③ 남은 4개는 원인 확정 (라벨 2 · feature 1 · 관측한계 1)',
  '④ 군집화가 규칙 0건 위반을 회수한다',
].forEach((t, i) => {
  s.addText('•  ' + t, { x: 0.95, y: 2.0 + i * 0.85, w: 11.3, h: 0.6,
    fontFace: SANS, fontSize: 17, color: 'FFFFFF' });
});

pptx.writeFile({ fileName: path.join(ROOT, 'output', '발표', '무결성_발표_뼈대.pptx') })
  .then(f => console.log('저장:', f));
