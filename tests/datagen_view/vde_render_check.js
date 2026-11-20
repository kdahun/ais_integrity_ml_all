// 📡 VDE-TER 화면 렌더 확인 — 브라우저 없이 node 로 (2026-11-06 A7).
//
//   node tests/datagen_view/vde_render_check.js [http://127.0.0.1:8799]
//
// 콘솔 서버가 떠 있어야 한다(실제 /api/vde_compare · /api/vde_rows 응답). index.html 인라인 스크립트를 가짜 DOM 에 물려
// ① 📊 모델 성능 탭이 그대로 그려지고(기존 AIS 표 불변) 그 아래 VDE 블록(5코드 × 룰·G·R F1)이 채워지는지,
// ② 📡 VDE 판정 목록이 코드 5개 × 판정기 5개 × 보기(TP/FP/FN) 조합에서 행 표를 내는지, API 카운트와 문장 숫자가 같은지 본다.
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
  check('VDE 버튼이 상단 메뉴에 있음', html.includes('onclick="showVde()"'));
  check('#vde 해시 라우팅', html.includes("'#vde':()=>showVde()"));
  const V = await fetch(BASE + '/api/vde_compare').then(r => r.json());
  console.log(`== /api/vde_compare: ready ${V.ready}` + (V.ready ? ` · 코드 ${V.codes.length} · 평가 ${V.eval_truth} ${V.eval_rows}행` : ''));
  // ① 📊 탭 — 기존 AIS 표 + VDE 블록
  await ctx.showCompare('G');
  const out = elements['detail']._html;
  check('📊 탭 HTML(기존 AIS 표) 생성', out.length > 500 && out.includes('코드별 지표'), `${out.length}자`);
  check('📊 탭에 VDE 자리(vdeCmp)', out.includes('id="vdeCmp"'));
  await new Promise(r => setTimeout(r, 300));
  const vb = (elements['vdeCmp'] || {})._html || '';
  if (V.ready) {
    check('VDE 블록 — 5코드 행', V.codes.every(r => vb.includes(`<b>${r.code}</b>`)), `${V.codes.filter(r => vb.includes(`<b>${r.code}</b>`)).length}/5`);
    check('VDE 블록 — 열 5개(룰·G XGB·G kNN·R XGB·R kNN)', ['룰 F1', 'G XGB F1', 'G kNN F1', 'R XGB F1', 'R kNN F1'].every(c => vb.includes(c)));
    const f1 = V.codes[0]['룰'].f1;
    check('VDE 블록 — 첫 코드 룰 F1 숫자가 API 와 같음', f1 == null || vb.includes((f1 * 100).toFixed(1)), f1 == null ? '—' : (f1 * 100).toFixed(1));
    check('VDE 블록 — 종류별 표', vb.includes('VDE 종류별 검출률') && V.kinds.every(k => vb.includes(`<b>${k.kind}</b>`)), `${V.kinds.length}종류`);
    check('VDE 블록 — ID 본/처음 표', vb.includes('처음 보는 ID') || !(V.id_split || []).some(r => r.ids === 'unseen' && r.actual > 0));
  } else {
    check('VDE 블록 — 채점 전 안내', vb.includes('VDE 층 아직 채점 전'));
  }
  // ② 📡 VDE 판정 목록
  const codes = V.ready ? V.codes.map(r => r.code) : ['VDE_NO_ALLOC'];
  for (const code of codes) {
    for (const model of ['rule', 'G_xgb', 'G_knn', 'R_xgb', 'R_knn']) {
      for (const cls of ['all', 'fp', 'fn']) {
        await ctx.showVde(code, model, cls);
        const o = elements['detail']._html;
        const api = await fetch(BASE + `/api/vde_rows?code=${code}&model=${model}&cls=${cls}&limit=300`).then(r => r.json());
        if (!api.ready) { check(`${code} ${model} ${cls}: 채점 전 안내`, o.includes('VDE 층 아직 채점 전')); continue; }
        const nRows = (o.match(/<tr class="/g) || []).length;
        const ok = o.includes('📡 VDE 판정 목록') && nRows === api.rows.length && o.includes(`맞게 잡은 패킷 <b>${api.counts.tp.toLocaleString('ko-KR')}</b>`);
        if (!ok || cls === 'all') check(`${code} ${model} ${cls}: 표 ${nRows}행 = API ${api.rows.length}행 · TP ${api.counts.tp} FP ${api.counts.fp} FN ${api.counts.fn}`, ok);
      }
    }
  }
  // 재현 — 같은 판정기의 TP+FN = 정답 양성(hold 제외), 모든 판정기 같은 수
  if (V.ready) for (const r of V.codes) {
    const s = [];
    for (const model of ['rule', 'G_xgb', 'G_knn', 'R_xgb', 'R_knn']) {
      const api = await fetch(BASE + `/api/vde_rows?code=${r.code}&model=${model}&cls=pos&limit=1`).then(x => x.json());
      s.push(api.counts.tp + api.counts.fn);
    }
    check(`${r.code}: TP+FN = 정답 ${r.actual} (판정기 5개 모두)`, s.every(x => x === r.actual), s.join('/'));
  }
  console.log(fails ? `\n실패 ${fails}` : '\n전부 통과');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
