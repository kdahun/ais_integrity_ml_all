// 「코드별 지표」 통합 표(AIS·ASM·VDE) · 📶 ASM 판정 목록 렌더 확인 — 브라우저 없이 node 로 (2026-11-18 A8).
//
//   node tests/datagen_view/asm_render_check.js [http://127.0.0.1:8799]
//
// 콘솔 서버가 떠 있어야 한다. index.html 인라인 스크립트를 가짜 DOM 에 물려
// ① 📊 탭 「코드별 지표」 표가 메시지 열(AIS/ASM/VDE)·AIS 15 → ASM 7 → VDE 5 순·메시지별 평균 줄로 그려지는지(G·R),
//    AIS 칸 숫자가 /api/compare 와, ASM·VDE 칸 숫자가 /api/layer_compare 와 같은지,
// ② 📶 ASM 판정 목록이 7코드 × 판정기 5 × 보기(TP/FP/FN)에서 행 표를 내고 카운트가 API 와 같은지 본다.
'use strict';
const BASE = process.argv[2] || 'http://127.0.0.1:8799';
const vm = require('vm');

const elements = {};
function makeEl(id) {
  return { id, _html: '', style: {}, dataset: {}, width: 0, height: 0, attrs: {},
    set innerHTML(v) { this._html = String(v); collectIds(this._html); }, get innerHTML() { return this._html; },
    set textContent(v) { this._html = String(v); }, get textContent() { return this._html.replace(/<[^>]+>/g, ''); },
    getContext() { return ctx2d; }, getBoundingClientRect() { return { left: 0, top: 0, width: 560, height: 440 }; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] || null; },
    scrollIntoView() {}, appendChild() {}, remove() {}, click() {}, addEventListener() {}, removeEventListener() {},
    classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } },
    querySelector(s) { return makeEl(s); }, querySelectorAll() { return []; }, onclick: null };
}
function collectIds(html) { const re = /id="([^"]+)"/g; let m; while ((m = re.exec(html))) if (!elements[m[1]]) elements[m[1]] = makeEl(m[1]); }
const ctx2d = new Proxy({}, { get: (t, k) => (k === 'measureText' ? () => ({ width: 10 }) : () => {}), set: () => true });
const document = {
  body: { appendChild() {}, classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } } },
  documentElement: { dataset: {}, classList: { toggle() {}, add() {}, remove() {}, contains() { return false; } }, setAttribute() {} },
  querySelector(sel) { const id = sel.startsWith('#') ? sel.slice(1).split(' ')[0] : sel; if (!elements[id]) elements[id] = makeEl(id); return elements[id]; },
  querySelectorAll() { return []; }, getElementById(id) { return this.querySelector('#' + id); },
  createElement(tag) { const e = makeEl('_' + tag); if (tag === 'canvas') e.toDataURL = () => 'data:image/png;base64,'; return e; },
  addEventListener() {},
};
const window = { devicePixelRatio: 1, open() {}, addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }),
  location: { hash: '' }, innerWidth: 1200 };
const store = {};
const localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const ctx = {
  location: window.location, document, window, fetch: (u, o) => fetch(BASE + u, o), console, setTimeout, clearTimeout, setInterval, clearInterval,
  Math, Number, String, Object, Array, Set, Map, JSON, Date, isFinite, parseFloat, parseInt, encodeURIComponent, decodeURIComponent, URLSearchParams,
  localStorage, performance: { now: () => Number(process.hrtime.bigint()) / 1e6 }, requestAnimationFrame: f => setTimeout(f, 0),
  getComputedStyle: () => ({ color: '#111', backgroundColor: '#fff', getPropertyValue: () => '#fff' }),
  alert: m => { throw new Error('alert: ' + m); }, Image: class { set src(v) { setTimeout(() => this.onload && this.onload(), 0); } },
  URL: { createObjectURL: () => 'blob:' }, Blob: function () {}, XMLSerializer: function () { this.serializeToString = () => '<svg></svg>'; },
  addEventListener() {},
};
vm.createContext(ctx);
let fails = 0;
function check(name, ok, info = '') { console.log((ok ? '  ✔ ' : '  ✘ ') + name + (info ? ' — ' + info : '')); if (!ok) fails++; }

(async () => {
  const html = await fetch(BASE + '/').then(r => r.text());
  const m = html.match(/<script>([\s\S]*?)<\/script>/);
  if (!m) { console.log('index.html 인라인 스크립트를 찾지 못함'); process.exit(1); }
  let src = m[1].replace(/\n\s*loadState\(\);?\s*$/m, '\n');
  try { vm.runInContext(src, ctx); } catch (e) { console.log('스크립트 로드 오류(무시하고 진행):', String(e).slice(0, 200)); }
  await new Promise(r => setTimeout(r, 2000));   // 첫 화면 비동기 렌더가 끝난 뒤 시작(그게 #detail 을 덮지 않게)
  check('ASM 버튼이 상단 메뉴에 있음', html.includes('onclick="showAsm()"'));
  check('VDE 버튼 유지', html.includes('onclick="showVde()"'));
  check('#asm 해시 라우팅', html.includes("'#asm':()=>showAsm()"));
  const pct = v => (v == null ? '–' : (v * 100).toFixed(1));
  for (const ver of ['G', 'R']) {
    const C = await fetch(BASE + '/api/compare?version=' + ver).then(r => r.json());
    const L = await fetch(BASE + '/api/layer_compare?version=' + ver).then(r => r.json());
    await ctx.showCompare(ver);
    const out = elements['detail']._html;
    const i0 = out.indexOf('<h2>코드별 지표'), i1 = out.indexOf('</table>', i0);
    const tbl = out.slice(i0, i1);
    check(`[${ver}] 표 제목`, i0 >= 0 && tbl.includes(`코드별 지표 (버전 ${ver}, %)`));
    check(`[${ver}] 메시지 열 머리`, tbl.includes('<th rowspan="2">메시지</th>'));
    check(`[${ver}] 설명 문구 — ASM·VDE 따로 학습`, tbl.includes('ASM·VDE 는 AIS 와 따로 학습·채점한 모델(평가 ds_033 각 층 1회)'));
    const aisCodes = [...new Set(C.rows.map(r => r.code))];
    const pos = (s) => tbl.indexOf(s);
    check(`[${ver}] AIS ${aisCodes.length}코드 행`, aisCodes.every(c => tbl.includes(`<b>${c}</b>`)), `${aisCodes.length}`);
    // AIS 칸 숫자 = /api/compare (F1·정밀도·재현율·정확도)
    let bad = 0, n = 0;
    for (const r of C.rows) {
      if (!r.trained || r.rule_only || r.structural_untrained) continue;
      n++;
      const cell = `<td>${pct(r.accuracy)}</td><td>${pct(r.precision)}</td><td>${pct(r.recall)}</td><td class="f1`;
      if (!tbl.includes(cell) || !tbl.includes(`TP ${r.tp} · FP ${r.fp} · FN ${r.fn}`)) bad++;
    }
    check(`[${ver}] AIS 칸 숫자 = /api/compare`, bad === 0, `${n - bad}/${n}`);
    const msgs = ['AIS', ...L.layers.map(l => l.message)];
    check(`[${ver}] 메시지 순서 AIS → ASM → VDE`, msgs.join(',') === 'AIS,ASM,VDE' &&
      pos('msgcol" style="font-weight:700;vertical-align:top;border-right:2px solid var(--line)">AIS') < pos('>ASM<br>') && pos('>ASM<br>') < pos('>VDE<br>'));
    check(`[${ver}] 평균 줄 3개(메시지별)`, (tbl.match(/class="meanrow"/g) || []).length === 1 + L.layers.filter(l => l.ready).length,
      `${(tbl.match(/class="meanrow"/g) || []).length}`);
    for (const Ly of L.layers) {
      if (!Ly.ready) { check(`[${ver}] ${Ly.message} 채점 전 안내`, tbl.includes('아직 채점 전')); continue; }
      const lc = [...new Set(Ly.rows.map(r => r.code))];
      check(`[${ver}] ${Ly.message} ${lc.length}코드 행`, lc.every(c => tbl.includes(`<b>${c}</b>`)), `${lc.length}`);
      let b2 = 0;
      for (const r of Ly.rows) {
        const cell = `<td>${pct(r.accuracy)}</td><td>${pct(r.precision)}</td><td>${pct(r.recall)}</td><td class="f1`;
        if (!tbl.includes(cell) || !tbl.includes(`TP ${r.tp} · FP ${r.fp} · FN ${r.fn}`)) b2++;
      }
      check(`[${ver}] ${Ly.message} 칸 숫자 = /api/layer_compare (정확도·정밀도·재현율·F1·TP/FP/FN)`, b2 === 0, `${Ly.rows.length - b2}/${Ly.rows.length}`);
      check(`[${ver}] ${Ly.message} 전체배 "–"`, tbl.includes('전체배 –'));
      const fails = Ly.rows.filter(r => r.f1 != null && r.f1 < 0.85);
      check(`[${ver}] ${Ly.message} F1<85 칸에 ✗ (${fails.length}칸)`, fails.length === 0 || tbl.includes(' ✗<br>'));
    }
    check(`[${ver}] VDE 블록 자리 유지`, out.includes('id="vdeCmp"'));
  }
  // ② 📶 ASM 판정 목록
  const A = await fetch(BASE + '/api/asm_compare').then(r => r.json());
  console.log(`== /api/asm_compare: ready ${A.ready}` + (A.ready ? ` · 코드 ${A.codes.length} · 평가 ${A.eval_truth} ${A.eval_rows}행` : ''));
  const codes = A.ready ? A.codes.map(r => r.code) : ['ASM_CHAIN_OVERSIZE'];
  const MCOL = { rule: '룰', G_xgb: 'G XGB', G_knn: 'G kNN', R_xgb: 'R XGB', R_knn: 'R kNN' };
  for (const code of codes) {
    for (const model of ['rule', 'G_xgb', 'G_knn', 'R_xgb', 'R_knn']) {
      await ctx.showAsm(code, model, 'all', 0);
      const o = elements['detail']._html;
      const D = await fetch(`${BASE}/api/asm_rows?code=${code}&model=${model}&cls=all&limit=300`).then(r => r.json());
      if (!D.ready) { check(`${code}/${model} 채점 전 안내`, o.includes('ASM 층 아직 채점 전')); continue; }
      const row = A.codes.find(r => r.code === code)[MCOL[model]];
      const same = D.counts.tp === row.tp && D.counts.fp === row.fp && D.counts.fn === row.fn;
      const okHtml = o.includes('📶 ASM 판정 목록') && o.includes(`맞게 잡은 문장 <b>${D.counts.tp.toLocaleString()}`) || o.includes(`<b>${D.counts.tp}</b>`);
      check(`${code} / ${model} — 목록·카운트(TP ${D.counts.tp} FP ${D.counts.fp} FN ${D.counts.fn}) = 채점표`, same && o.includes('<table class="cmp">'));
    }
  }
  for (const cls of ['tp', 'fp', 'fn', 'pos']) {
    const D = await fetch(`${BASE}/api/asm_rows?code=${codes[0]}&model=G_xgb&cls=${cls}&limit=50`).then(r => r.json());
    if (!D.ready) continue;
    const okRows = D.rows.every(r => cls === 'tp' ? (r.pred && r.truth) : cls === 'fp' ? (r.pred && !r.truth) : cls === 'fn' ? (!r.pred && r.truth) : r.truth);
    check(`${codes[0]} G_xgb 보기 ${cls} — 행이 조건에 맞음 (${D.total}행)`, okRows);
  }
  console.log(fails ? `\n✘ 실패 ${fails}` : '\n✔ 전부 통과');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
