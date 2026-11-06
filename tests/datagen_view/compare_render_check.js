// 📊 모델 성능 탭 렌더 확인 — 브라우저 없이 node 로 (2026-10-08 ML 통합: 28코드 · 핵심 feature 표 · 2026-10-09 A2: 15코드 · 속성(kind) 참고 표).
// 정답 있는 평가 벌 — 두 번째 인자로 바꿀 수 있다(기본 ds_024, 2026-10-28 A4)
const TRUTH_DS = process.argv[3] || 'ds_033';
//
//   node tests/datagen_view/compare_render_check.js [http://127.0.0.1:8799]
//
// 콘솔 서버가 떠 있어야 한다(실제 /api/compare 응답을 쓴다). index.html 의 인라인 스크립트를 가짜 DOM 에 물려
// showCompare('G')·('R') 이 HTML 을 만들어 내는지, 코드 수가 API 의 코드 수와 같은지, 룰베이스 9코드 행과
// 핵심 feature 표(SHAP)가 들어 있는지 본다. 그림(지도 캔버스)의 생김새는 보지 못한다.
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
  // 페이지 로드 때 돌아가는 꼬리(loadState 호출·해시 라우팅)는 떼어 내고 함수 정의만 넣는다
  let src = m[1].replace(/\n\s*loadState\(\);?\s*$/m, '\n');
  try { vm.runInContext(src, ctx); } catch (e) { console.log('스크립트 로드 오류(무시하고 진행):', String(e).slice(0, 200)); }
  const api = {};
  for (const v of ['G', 'R']) api[v] = await fetch(BASE + '/api/compare?version=' + v).then(r => r.json());
  console.log(`== /api/compare: ready ${api.G.ready} · 코드 ${api.G.ready ? new Set(api.G.rows.map(r => r.code)).size : '-'} · features ${api.G.features ? (api.G.features.ready ? '있음' : api.G.features.message) : '없음'}`);
  for (const v of ['G', 'R']) {
    await ctx.showCompare(v);
    const out = elements['detail']._html;
    check(`버전 ${v}: 탭 HTML 생성`, out.length > 500, `${out.length}자`);
    if (!api[v].ready) { check(`버전 ${v}: 학습 전 안내`, out.includes('아직 학습·평가 전')); continue; }
    const codes = [...new Set(api[v].rows.map(r => r.code))];
    const rowsInTable = codes.filter(c => out.includes(`<b>${c}</b>`)).length;
    check(`버전 ${v}: 코드 행 수 = API 코드 수`, rowsInTable === codes.length, `${rowsInTable}/${codes.length}`);
    const ruleCodes = (api[v].meta.rule_codes || []);
    // 2026-10-09: 15코드 체계 — 동결 룰베이스 코드는 학습 목표가 아니라 표에 없어도 된다(있으면 행이 있어야 한다)
    check(`버전 ${v}: 동결 룰베이스 코드 행${ruleCodes.length ? '' : '(없음 — 15코드 체계, 참고 열)'}`, ruleCodes.every(c => out.includes(`<b>${c}</b>`)), `${ruleCodes.length}개`);
    check(`버전 ${v}: 15코드`, codes.length === 15 && out.includes('15코드'), `${codes.length}`);
    check(`버전 ${v}: 머리글에 코드 수`, out.includes(`${codes.length}코드`));
    check(`버전 ${v}: hold 제외 안내`, out.includes('hold'));
    check(`버전 ${v}: 띠 — 학습 벌 · 평가 ${TRUTH_DS} · 채점 횟수 · 코드 15`, out.includes(`평가 ${TRUTH_DS}`) && out.includes('시험지 채점') && out.includes('코드 15(2026-10-09 재정의)'), (out.match(/학습 [^<]*/) || [''])[0].slice(0, 120));
    const kr = api[v].kind_rows || [];
    check(`버전 ${v}: 속성(kind)별 F1 참고 표`, kr.length > 0 && out.includes('속성(갈래)별 F1') && out.includes('위반 아님'), `kind 행 ${kr.length}`);
    const f1cells = (out.match(/class="f1/g) || []).length;
    check(`버전 ${v}: F1 칸`, f1cells > 0, `${f1cells}칸`);
    if (api[v].features && api[v].features.ready) {
      check(`버전 ${v}: 핵심 feature 표(SHAP)`, out.includes('핵심 feature 상위 5') && out.includes('SHAP'));
      const nTrained = api[v].features.rows.filter(r => r.trained).length;
      const nTop = (out.match(/<b>\d+\.\d%<\/b>/g) || []).length;
      check(`버전 ${v}: 코드별 상위 feature 몫 표시`, nTop >= Math.min(5, nTrained), `${nTop}칸 (학습 코드 ${nTrained})`);
      check(`버전 ${v}: 전방 feature 표시 ▶ 또는 없음`, true, out.includes('▶') ? '▶ 있음' : '▶ 없음');
    } else {
      check(`버전 ${v}: feature 선택 전 안내`, out.includes('SHAP') || out.includes('select_features'));
    }
    if (v === 'R') check('버전 R: 룰 따라 하기 표', out.includes('룰 판정을 얼마나 따라 하나'));
    // 2026-10-30 A6: 룰 전담(meta.rule_only) — ML 칸이 "룰 전담" · 룰 칸은 F1 그대로 · 평균에서 뺀다
    { const ro = Object.keys(api[v].meta.rule_only || {});
      if (ro.length) {
        const ml = api[v].rows.filter(r => ro.includes(r.code) && r.model !== 'rule');
        check(`버전 ${v}: 룰 전담 ML 칸 ${ro.join(',')}`, out.includes('룰 전담') && ml.length > 0 && ml.every(r => r.rule_only && !r.trained), `ML 행 ${ml.length}`);
        const avg = api[v].meta.averages || {};
        check(`버전 ${v}: 평균 코드 수 = 14(룰 전담 제외)`, ['xgb', 'knn'].every(m => (avg[`${v}_${m}`] || {}).n === codes.length - ro.length), ['xgb', 'knn'].map(m => (avg[`${v}_${m}`] || {}).n).join('/'));
      } else check(`버전 ${v}: 룰 전담 코드 없음(옛 채점)`, !out.includes('룰 전담')); }
  }
  console.log(fails ? `\n실패 ${fails}` : '\n전부 통과');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
