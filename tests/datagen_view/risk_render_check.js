// 위험 해역 · ML 결과 탭 렌더 확인 — 브라우저 없이 node 로 (2026-10-08).
//
//   node tests/datagen_view/risk_render_check.js [http://127.0.0.1:8765]
//
// 콘솔 서버가 떠 있어야 한다(실제 /api/risk_* 응답을 쓴다). 가짜 DOM(최소한의 querySelector·innerHTML·
// canvas 2d 컨텍스트 흉내)에 /static/risk.js 를 물려 showRisk()·showSummary()·칸 상세·산점도·표가
// HTML 을 만들어 내는지, 숫자가 API 응답과 맞는지 본다. 그림의 생김새는 보지 못한다 — 실제 화면은 브라우저로.
'use strict';
const BASE = process.argv[2] || 'http://127.0.0.1:8765';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

// ── 가짜 DOM ────────────────────────────────────────────────────────
const elements = {};
function makeEl(id) {
  const el = { id, _html: '', style: {}, dataset: {}, width: 0, height: 0, children: [], attrs: {},
    set innerHTML(v) { this._html = String(v); collectIds(this._html); }, get innerHTML() { return this._html; },
    set textContent(v) { this._html = String(v); }, get textContent() { return this._html.replace(/<[^>]+>/g, ''); },
    getContext() { return ctx2d; }, getBoundingClientRect() { return { left: 0, top: 0, width: 560, height: 440 }; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k] || (k === 'viewBox' ? '0 0 640 200' : null); },
    scrollIntoView() {}, appendChild() {}, remove() {}, click() {}, classList: { toggle() {}, add() {}, remove() {} },
    querySelector(s) { return makeEl(s); }, querySelectorAll() { return []; } };
  return el;
}
function collectIds(html) {
  const re = /id="([^"]+)"/g; let m;
  while ((m = re.exec(html))) if (!elements[m[1]]) elements[m[1]] = makeEl(m[1]);
}
const ctx2d = new Proxy({}, { get: (t, k) => (k === 'measureText' ? () => ({ width: 10 }) : () => {}) , set: () => true });
const document = {
  body: { appendChild() {} },
  querySelector(sel) {
    const id = sel.startsWith('#') ? sel.slice(1).split(' ')[0] : sel;
    if (!elements[id]) elements[id] = makeEl(id);
    return elements[id];
  },
  querySelectorAll() { return []; },
  createElement(tag) { const e = makeEl('_' + tag); if (tag === 'canvas') e.toDataURL = () => 'data:image/png;base64,'; return e; },
};
const window = { devicePixelRatio: 1, open() {}, XMLSerializer: function () { this.serializeToString = () => '<svg></svg>'; } };
class Image { set src(v) { setTimeout(() => this.onload && this.onload(), 0); } }
const ctx = {
  location: { hash: '' },
  document, window, Image, fetch: (u, o) => fetch(BASE + u, o), console, setTimeout, Math, Number, String, Object, Array, Set, Map, JSON, Date,
  getComputedStyle: () => ({ color: '#111', backgroundColor: '#fff', getPropertyValue: () => '#fff' }),
  alert: m => { throw new Error('alert: ' + m); }, prompt: () => '', URL: { createObjectURL: () => 'blob:' }, Blob: function () {}, XMLSerializer: window.XMLSerializer, URLSearchParams,
  _hbars: () => '<svg viewBox="0 0 640 200"></svg>',           // index.html 의 가로 막대 — 여기서는 대역
};
vm.createContext(ctx);
const src = fs.readFileSync(path.join(__dirname, '..', '..', 'src', 'aisint', 'apps', 'console', 'static', 'risk.js'), 'utf8');
vm.runInContext(src, ctx);
const G = expr => vm.runInContext(expr, ctx);   // const/let 전역은 ctx 속성이 아니라 식으로 읽는다

const sleep = ms => new Promise(r => setTimeout(r, ms));
let fails = 0;
function check(name, ok, info = '') { console.log((ok ? '  ✔ ' : '  ✘ ') + name + (info ? ' — ' + info : '')); if (!ok) fails++; }

(async () => {
  for (const ds of ['ds_008', 'real']) {
    console.log(`\n== 🌊 위험 해역 — ${ds}`);
    G(`RM.dataset=${JSON.stringify(ds)}`); G(`RM.site=${JSON.stringify(null)}`); G('RSEL=null');
    await ctx.showRisk();
    await sleep(300);
    const detail = elements['detail']._html;
    check('탭 뼈대(지도 2·산점도·칸 상세·표 영역)', ['rkCvL', 'rkCvR', 'rkScatter', 'rkCell', 'rkTbl'].every(id => detail.includes(id)));
    const RMD = G('RMD');
    check('칸 집계 응답', !!RMD && RMD.cells.length > 0, RMD && `칸 ${RMD.n_cells} · 배 ${RMD.n_ships} · ${RMD.seconds}s`);
    check('집계 1초 이내', RMD && RMD.seconds < 1.0, RMD && RMD.seconds + 's');
    const band = elements['rkBand']._html;
    check('데이터 범위 띠', band.includes('구간') && band.includes('위치 조인율') && band.includes('커밋'), band.replace(/<[^>]+>/g, '').slice(0, 120));
    check(ds === 'real' ? '띠: 정답 없음 문구' : '띠: 생성기 RSSI 문구', band.includes(ds === 'real' ? '정답 없음' : '거리+잡음만'));
    check('범례 왼쪽/오른쪽', elements['rkLegL']._html.includes('진할수록') && elements['rkLegR']._html.includes('판정기'));
    // 층 전환 — SNR 문턱 미정 문구
    G(`RM.layerL=${JSON.stringify('snr_low')}`); ctx.drawRiskMaps();
    check('SNR 문턱 미만 층: 문턱 미정 문구', elements['rkLegL']._html.includes('문턱 미정') || elements['rkLegL']._html.includes('문턱 '), elements['rkLegL']._html.replace(/<[^>]+>/g, '').slice(0, 90));
    G(`RM.layerL=${JSON.stringify('env_idx')}`); ctx.drawRiskMaps();
    check('환경 지수 층: X 문턱 표시', elements['rkLegL']._html.includes('X = 4'));
    G(`RM.layerL=${JSON.stringify('snr_med')}`);
    // 산점도
    await ctx.loadScatter();
    const sc = elements['rkScatter']._html;
    check('산점도 SVG', sc.includes('<svg') && sc.includes('<circle'), `점 ${G('RSC').n_points}`);
    // 칸 상세 — 배가 가장 많은 칸
    const big = RMD.cells.reduce((a, b) => (b.n_ships > a.n_ships ? b : a));
    await ctx.openCell(big);
    const cell = elements['rkCell']._html;
    check('칸 상세(시간별·잔차·코드별·배 목록)', cell.includes('시간별') && cell.includes('잔차 분포') && cell.includes('코드별 위반') && cell.includes('배 목록'), `칸 (${big.ix},${big.iy}) 배 ${G('RCELL').n_ships}척`);
    check('칸 상세 배 수 = 집계 칸 배 수', G('RCELL').n_ships === big.n_ships, `${G('RCELL').n_ships} vs ${big.n_ships}`);
    // 표
    await ctx.loadRiskTable();
    const tbl = elements['rkTbl']._html;
    check('ML 결과 표', tbl.includes('<table') && G('RTD') && G('RTD').total > 0, `행 ${G('RTD') && G('RTD').total}`);
    check('표: 우선 처리 점수(2단계) 열·확인 열', tbl.includes('우선 처리 점수') && tbl.includes('맞음'));
    // 필터: 룰과 ML 이 다른 것만 · 판정기 xgb
    G(`RT.diff=${JSON.stringify(true)}`); G(`RT.judge=${JSON.stringify('xgb')}`); await ctx.loadRiskTable();
    check('표 필터(룰≠ML·XGB)', G('RTD').rows.every(r => r.xgb && !r.rule || !r.xgb), `행 ${G('RTD').total}`);
    G(`RT.diff=${JSON.stringify(false)}`); G(`RT.judge=${JSON.stringify('any')}`);
    // 판정기 전환
    for (const j of ['xgb', 'knn']) { G(`RM.judge=${JSON.stringify(j)}`); await ctx.loadRiskMap(false); check(`판정기 ${j} 집계`, G('RMD') && G('RMD').judge === j, `${G('RMD').seconds}s`); }
    G(`RM.judge=${JSON.stringify('rule')}`);
    if (ds === 'ds_008') {
      G(`RM.judge=${JSON.stringify('xgb')}`); G(`RM.layerR=${JSON.stringify('fp')}`); await ctx.loadRiskMap(false); ctx.drawRiskMaps();
      check('ds_008 오탐 지도 층', G('RMD').cells.some(c => c.fp != null) && elements['rkLegR']._html.includes('오탐'));
      G(`RM.layerR=${JSON.stringify('viol_rate')}`); G(`RM.judge=${JSON.stringify('rule')}`);
    }
  }
  console.log('\n== 📋 ML 결과');
  for (const [ds, model] of [['ds_008', 'xgb'], ['real', 'knn'], ['real', 'rule']]) {
    G(`RSM.dataset=${JSON.stringify(ds)}`); G(`RSM.model=${JSON.stringify(model)}`); await ctx.showSummary(); await sleep(100);
    const b = elements['rsBody']._html; const S = G('RSMD');
    check(`${ds} ${model}: 띠·막대·위협 표·코드 표`, b.includes('위협 × 영향등급') && b.includes('코드별') && S && S.threats.length > 0, S && S.threats.map(t => `T${t.threat}:${t.ships}척`).join(' '));
    if (ds === 'ds_008') check('ds_008: F1 열', b.includes('F1(위협 단위)'));
    if (ds === 'real' && model !== 'rule') check('실해역: 룰 일치율·수동 확인 대비', b.includes('일치율') && b.includes('수동 확인 대비'));
    if (ds === 'real') check('실해역: 정답 없음 띠', b.includes('정답 없음'));
    check('잠정 배지', b.includes('잠정'));
  }
  console.log(fails ? `\n실패 ${fails}건` : '\n전부 통과');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('오류', e); process.exit(2); });
