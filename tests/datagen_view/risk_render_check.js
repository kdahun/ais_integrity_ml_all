// 위험 해역 · ML 결과 탭 렌더 확인 — 브라우저 없이 node 로 (2026-10-08, 후속 §3·§4 검사 추가 · 2026-10-09 A2: ds_015·15코드·속성(kind) 필터).
// 정답 있는 벌(생성 평가 벌) — 두 번째 인자로 바꿀 수 있다: node risk_render_check.js <url> <벌>. 2026-10-28 A4: ds_015 → ds_024 기본
const TRUTH_DS = process.argv[3] || 'ds_033';
//
//   node tests/datagen_view/risk_render_check.js [http://127.0.0.1:8765]
//
// 콘솔 서버가 떠 있어야 한다(실제 /api/risk_* 응답을 쓴다). 가짜 DOM(최소한의 querySelector·innerHTML·
// canvas 2d 컨텍스트 흉내)에 /static/risk.js 를 물려 showRisk()·showSummary()·칸 상세·산점도·표가
// HTML 을 만들어 내는지, 숫자가 API 응답과 맞는지 본다. 그림의 생김새는 보지 못한다 — 실제 화면은 브라우저로.
// 후속(저녁): 분 모드 — 브라우저 집계(aggWindowCells) = 서버 /api/risk_window (같은 요약표·같은 정의) 오차 0,
// 집계 함수 시간(10·60분 창), 배 점 수 = /api/risk_ships, 원인 패널(설명 몫 합 = 1), 진하기 슬라이더.
// 2026-10-27 A3(4색): 조작부(왼쪽 격자 묶음 선택기 하나·오른쪽 층 없음·왼쪽 판정기에 정답 없음) · 왼쪽 배 점 4분류(tp/fp/fn/tn) 수 =
// /api/risk_ships 의 viol·truth 로 손으로 센 값 = 정답 판정기 호출의 viol(ds_015 · 시간대 하나 · 필터 T3·T5·코드 하나) · 분 모드 4분류 =
// 요약표 비트에서 따로 센 값 · 오른쪽 범례 정답 위반 수 · 실해역 오른쪽 "정답 없음" · PNG 내보내기.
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
const window = { devicePixelRatio: 1, open() {}, XMLSerializer: function () { this.serializeToString = () => '<svg></svg>'; },
  matchMedia: () => ({ matches: false }) };
const store = {};
const localStorage = { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const performance = { now: () => Number(process.hrtime.bigint()) / 1e6 };
class Image { set src(v) { setTimeout(() => this.onload && this.onload(), 0); } }
const ctx = {
  location: { hash: '' },
  document, window, Image, fetch: (u, o) => fetch(BASE + u, o), console, setTimeout, Math, Number, String, Object, Array, Set, Map, JSON, Date,
  getComputedStyle: () => ({ color: '#111', backgroundColor: '#fff', getPropertyValue: () => '#fff' }),
  localStorage, performance, clearTimeout, setInterval, clearInterval, isFinite,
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

// ── 후속 §1~§4 ─────────────────────────────────────────────────────
const RJ = u => fetch(BASE + u).then(r => r.json());
function sameVal(a, b) {
  if (a == null || b == null) return a == null && b == null;
  if (typeof a === 'boolean' || typeof b === 'boolean') return Boolean(a) === Boolean(b);
  return a === b;                                            // 수치: 마지막 비트까지 같아야 한다(오차 0)
}
async function followUp(ds) {
  console.log(`\n== 후속 — ${ds}: 진하기 · 배 점 · 분 창 · SNR 잔차 · 원인 나누기`);
  const RMD = G('RMD');
  // §1 진하기
  ctx.setAlpha(0.7); ctx.drawRiskMaps();
  check('칸 진하기 슬라이더 → 범례에 값', G('RM.alpha') === 0.7 && elements['rkLegL']._html.includes('진하기 0.70') && store['aisint.risk.alpha'] === '0.7');
  ctx.setAlpha(0.55);
  // §4 SNR 잔차 층 · 위치 효과 층 (A3: 왼쪽 격자 선택기 RM.layer)
  G(`RM.layer=${JSON.stringify('snr_resid_med')}`); ctx.drawRiskMaps();
  check('SNR 잔차 층(칸 값·범례)', RMD.cells.some(c => c.snr_resid_med != null) && elements['rkLegL']._html.includes('SNR 잔차'));
  G(`RM.layer=${JSON.stringify('pos_effect')}`); ctx.drawRiskMaps();
  check('위치 효과 층(전체 기간 고정 칸·범례)', RMD.pos_cells.length > 0 && elements['rkLegL']._html.includes('전체 기간 고정'), `고정 칸 ${RMD.pos_cells.length}`);
  check('띠: SNR 잔차 모델 검증값', elements['rkBand']._html.includes('SNR 잔차 모델'), (elements['rkBand']._html.match(/SNR 잔차 모델[^<]*/) || [''])[0]);
  G(`RM.layer=${JSON.stringify('snr_med')}`);
  // §2 배 점(시간 모드) = /api/risk_ships
  await ctx.loadShips();
  const api = await RJ('/api/risk_ships?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', hour: 'all', judge: 'rule', version: 'G', filter: 'all' }));
  check('배 점(시간 모드) 수 = API', G('RSHIPS') && G('RSHIPS').length === api.n_ships, `${G('RSHIPS') && G('RSHIPS').length}척 (위반 ${api.n_viol})`);
  ctx.hoverShip(G('RSHIPS')[0]);
  check('배 올림 글(mmsi·코드·행·SNR·잔차)', ['mmsi', '행', 'SNR', '잔차'].every(k => elements['rkHover']._html.includes(k)) || elements['rkHover']._html.includes(String(G('RSHIPS')[0].mmsi)));
  check(ds === TRUTH_DS ? '배 올림 글: 판정·정답·분류 함께(A3 §2-10)' : '배 올림 글(실해역): 판정만, 정답 문구 없음', ds === TRUTH_DS
    ? ['판정', '정답', '분류'].every(k => elements['rkHover']._html.includes(k)) : (elements['rkHover']._html.includes('판정') && !elements['rkHover']._html.includes('정답')));
  // A3 4분류(시간 모드) — 배 점 cls 수 = 범례 수 = API viol·truth 로 손으로 센 수 = 정답 판정기 호출의 viol
  if (ds === TRUTH_DS) {
    const codeOne = G('RS').codes.map(c => c.code).find(c => c === 'SLOT_FLOOD') || G('RS').codes[0].code;
    for (const f of ['T3', 'T5', codeOne]) {
      G('RM.judge="xgb"'); G('RM.version="G"'); G('RM.hour="12"'); G(`RM.filter=${JSON.stringify(f)}`);
      await ctx.loadShips();
      const S = G('RSHIPS'); const n = ctx.clsCounts(S);
      const A = await RJ('/api/risk_ships?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', hour: '12', judge: 'xgb', version: 'G', filter: f }));
      const hand = { tp: 0, fp: 0, fn: 0, tn: 0 };
      for (const s of A.ships) hand[s.viol ? (s.truth ? 'tp' : 'fp') : (s.truth ? 'fn' : 'tn')]++;
      const T = await RJ('/api/risk_ships?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', hour: '12', judge: 'truth', version: 'G', filter: f }));
      const tmap = new Map(T.ships.map(s => [s.mmsi, s.viol]));
      const truthAgree = A.ships.every(s => tmap.get(s.mmsi) === s.truth) && T.ships.length === A.ships.length;
      const leg = elements['rkLegL']._html, legR = elements['rkLegR']._html;
      const legOk = ['tp', 'fp', 'fn', 'tn'].every(k => new RegExp(k.toUpperCase() + ' <b>' + hand[k].toLocaleString('ko-KR') + '</b>').test(leg));
      const legROk = legR.includes('정답 위반 <b>' + (hand.tp + hand.fn).toLocaleString('ko-KR') + '</b>');
      check(`4분류 시간 모드 12시 · XGB G · 필터 ${f}: 배 점 = 범례 = 손 셈 = 정답 판정기 viol`,
        ['tp', 'fp', 'fn', 'tn'].every(k => n[k] === hand[k]) && S.length === A.ships.length && legOk && legROk && truthAgree && A.n_cls && ['tp', 'fp', 'fn', 'tn'].every(k => A.n_cls[k] === hand[k]),
        `배 ${A.ships.length} · TP ${hand.tp} · FP ${hand.fp} · FN ${hand.fn} · TN ${hand.tn} (정답 위반 ${hand.tp + hand.fn})`);
      check(`범례: 오탐·미탐 단위 문구(배 × 시간 창 · 📋 행 단위 F1 과 다름) · 필터 ${f}`, leg.includes('배 ×') && leg.includes('행 단위 F1'));
    }
    G('RM.judge="rule"'); G('RM.hour="all"'); G('RM.filter="all"'); await ctx.loadShips();
  } else {
    check('실해역: 왼쪽 배 점 2색(pos/neg)·오른쪽 "정답 없음"', G('RSHIPS').every(s => s.truth == null && (s.cls === 'pos' || s.cls === 'neg')) && elements['rkLegR']._html.includes('정답 없음') && elements['rkLegL']._html.includes('정답 없음 — 2색'));
  }
  // A3 격자 '없음' · PNG 내보내기(가짜 캔버스 — alert 없이 끝나면 통과)
  G('RM.layer="none"'); ctx.drawRiskMaps();
  check('왼쪽 격자 없음: 칸 0 · 범례 "격자 없음"', ctx.sideCells('L').length === 0 && elements['rkLegL']._html.includes('격자 없음') && ctx.cellAt([100, 100], G('MAPS').L) === null);
  G('RM.layer="snr_med"'); ctx.drawRiskMaps();
  check('오른쪽 지도: 격자 없음(칸 0) · 칸 hover 없음', ctx.sideCells('R').length === 0 && ctx.cellAt([100, 100], G('MAPS').R) === null);
  let pngOk = true; try { ctx.exportMapsPng(); } catch (e) { pngOk = false; }
  check('PNG 내보내기(두 지도 + 4색 범례) 오류 없음', pngOk);
  await ctx.selectShip(G('RSHIPS')[0].mmsi);
  check('배 클릭 → 항적 + 표 거르기', G('RTRACK') && G('RTRACK').length > 0 && G('RT.mmsi') === G('RSHIPS')[0].mmsi, `항적 점 ${G('RTRACK') && G('RTRACK').length}`);
  ctx.clearShip();
  // §3 분 모드 — 요약표 받고 창 집계 = 서버 risk_window (오차 0)
  G(`RM.mode=${JSON.stringify('min')}`); G('RM.minute=null');
  await ctx.enterMinuteMode(true);
  const MIN = G('RMIN');
  check('배×분 요약표 수신', !!MIN && MIN.n > 0, MIN && `${MIN.n}행 · ${MIN.n_minutes}분 · ${Math.round(MIN.load_ms)} ms(받기+파싱) · 풀린 글자 ${(MIN.bytes / 1e6).toFixed(1)} MB · 서버 생성 ${MIN.seconds}s`);
  const WIN = G('RWIN');
  check('창 집계(브라우저) 칸·배', WIN && WIN.cells.length > 0 && WIN.ships.length > 0, WIN && `창 [${WIN.m0},${WIN.m1}) 칸 ${WIN.cells.length} · 배 ${WIN.ships.length} · 배×분 ${WIN.n_ship_minutes}`);
  check('띠: 분 모드 정의 문구', elements['rkBand']._html.includes('배별 분 중앙값의 중앙값') && elements['rkBand']._html.includes('서버 요청 0'));
  const judges = [['rule', 'G'], ['knn', 'G'], ['xgb', 'R']].concat(ds === TRUTH_DS ? [['truth', 'G']] : []);
  for (const [j, v] of judges) {
    for (const win of [10, 60]) {
      G(`RM.judge=${JSON.stringify(j)}`); G(`RM.version=${JSON.stringify(v)}`); G(`RM.win=${win}`); G('RM.filter="all"');
      ctx.aggWindow();
      const W = G('RWIN');
      const S = await RJ('/api/risk_window?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', grid: G('RM.grid'), m0: W.m0, m1: W.m1, judge: j, version: v, filter: 'all' }));
      const js = new Map(W.cells.map(c => [c.ix + ',' + c.iy, c]));
      let bad = 0, nf = 0, fields = 0; const ex = [];
      for (const sc of S.cells) {
        const jc = js.get(sc.ix + ',' + sc.iy); if (!jc) { bad++; ex.push('없음 ' + sc.ix + ',' + sc.iy); continue; }
        for (const k of Object.keys(sc)) { if (k === 'ix' || k === 'iy') continue; fields++; if (!sameVal(sc[k], jc[k])) { nf++; if (ex.length < 3) ex.push(`${sc.ix},${sc.iy}.${k} 서버 ${sc[k]} vs 브라우저 ${jc[k]}`); } }
      }
      check(`분 창 ${win}분 · ${j} ${v}: 브라우저 집계 = 서버 risk_window (오차 0)`, S.n_cells === W.cells.length && bad === 0 && nf === 0, `칸 ${S.n_cells} · 값 ${fields}개 비교 · 불일치 ${nf + bad}${ex.length ? ' · ' + ex.join(' | ') : ''}`);
    }
  }
  // 위협 필터로도 한 번
  G('RM.judge="rule"'); G('RM.version="G"'); G('RM.win=10'); G('RM.filter="T3"'); ctx.aggWindow();
  { const W = G('RWIN'); const S = await RJ('/api/risk_window?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', grid: G('RM.grid'), m0: W.m0, m1: W.m1, judge: 'rule', version: 'G', filter: 'T3' }));
    const js = new Map(W.cells.map(c => [c.ix + ',' + c.iy, c])); let nf = 0;
    for (const sc of S.cells) { const jc = js.get(sc.ix + ',' + sc.iy); if (!jc) { nf++; continue; } for (const k of Object.keys(sc)) if (!sameVal(sc[k], jc[k])) nf++; }
    check('분 창 · 필터 T3: 브라우저 = 서버', nf === 0 && S.n_cells === W.cells.length, `칸 ${S.n_cells} 불일치 ${nf}`); }
  // 속성(kind) 필터(2026-10-09 A2 (d)-11) — 위반 갈래 하나 · 위반 아닌 갈래(REPORT_RATE_SLOW ENV_LOSS) 하나: 브라우저 = 서버
  { const ks = (G('RS').datasets[ds] || {}).kinds || {}; const picks = [];
    for (const [code, attrs] of Object.entries(ks)) for (const [attr, list] of Object.entries(attrs)) for (const kd of list) picks.push(`${code}:${attr}=${kd}`);
    const nv = picks.filter(f => ctx.filterKind(f).nonviol), vi = picks.filter(f => !ctx.filterKind(f).nonviol);
    check('속성(kind) 필터 항목', picks.length > 0, `${picks.length}개 (위반 아님 ${nv.length})`);
    for (const f of [vi[0], nv[0]].filter(Boolean)) {
      G(`RM.filter=${JSON.stringify(f)}`); G('RM.judge="rule"'); G('RM.version="G"'); G('RM.win=60'); ctx.aggWindow();
      const W = G('RWIN'); const S = await RJ('/api/risk_window?' + ctx.rq({ dataset: ds, site: G('RM.site'), date: 'all', grid: G('RM.grid'), m0: W.m0, m1: W.m1, judge: 'rule', version: 'G', filter: f }));
      const js = new Map(W.cells.map(c => [c.ix + ',' + c.iy, c])); let nf = 0;
      for (const sc of S.cells) { const jc = js.get(sc.ix + ',' + sc.iy); if (!jc) { nf++; continue; } for (const k of Object.keys(sc)) if (!sameVal(sc[k], jc[k])) nf++; }
      check(`분 창 · 갈래 필터 ${f}: 브라우저 = 서버`, nf === 0 && S.n_cells === W.cells.length, `칸 ${S.n_cells} 불일치 ${nf} · 위반 배 ${W.ships.filter(x => x.viol).length}`);
      await ctx.loadRiskMap(false); ctx.drawRiskMaps();
      check(`시간 모드 · 갈래 필터 ${f}: 집계·범례(왼쪽)`, G('RMD').kind && G('RMD').kind.kind === f.split('=')[1] && elements['rkLegL']._html.includes('갈래'), ctx.filterKind(f).nonviol ? '위반 아님 문구: ' + elements['rkLegL']._html.includes('위반 아님') : '');
    }
    G('RM.filter="all"'); await ctx.loadRiskMap(false); }
  // 속도 — 집계 함수만(가짜 DOM 이라 그리기는 못 잰다; 실제 브라우저 값은 CHANGES)
  for (const win of [10, 60]) {
    G(`RM.win=${win}`); const ts = [];
    for (let i = 0; i < 30; i++) { const m = 10 + Math.floor(i * (MIN.n_minutes - 20) / 30); G(`RM.minute=${m}`); const t = performance.now(); ctx.aggWindow(); ts.push(performance.now() - t); }
    ts.sort((a, b) => a - b);
    check(`집계 함수 ${win}분 창 중앙값 ≤ 30 ms`, ts[15] <= 30, `중앙 ${ts[15].toFixed(1)} ms · 최대 ${ts[29].toFixed(1)} ms (30회, 서버 요청 0)`);
  }
  G('RM.win=10'); G(`RM.minute=${Math.floor(MIN.n_minutes / 2)}`); ctx.redrawMinute();
  // 분 모드 산점도·칸 상세·항적 — 브라우저 계산
  ctx.scatterFromWindow(); ctx.drawScatter();
  check('분 모드 산점도 = 창 안 칸', G('RSC').window && elements['rkScatter']._html.includes('창 안 칸'), `점 ${G('RSC').n_points}`);
  const W2 = G('RWIN'); const big = W2.cells.reduce((a, b) => (b.n_ships > a.n_ships ? b : a));
  await ctx.openCell(big);
  check('분 모드 칸 상세(브라우저) 배 수 = 창 집계', G('RCELL') && G('RCELL').window && G('RCELL').n_ships === big.n_ships && elements['rkCell']._html.includes('분별'), `칸 (${big.ix},${big.iy}) 배 ${big.n_ships}`);
  check('분 모드 배 점 = 창 안 배', G('RSHIPS').length === W2.ships.length && G('RSHIPS').every(s => typeof s.viol === 'boolean'));
  // A3 4분류(분 모드) — 창 안 배의 cls 를 요약표 비트에서 따로 세어 대조(판정 비트·정답 비트 OR → 필터 코드 비트와 겹치면 1건↑)
  { G('RM.judge="xgb"'); G('RM.version="G"'); G('RM.filter="T3"'); ctx.aggWindow();
    const C = MIN.columns, bits = ctx.filterCodes().reduce((a, c) => a | (1 << MIN.codes.indexOf(c)), 0), lo = ctx.lowerBound(C.minute, G('RWIN').m0), hi = ctx.lowerBound(C.minute, G('RWIN').m1);
    const J = C['xgb_G'], T = C.truth || null; const per = new Map();
    for (let i = lo; i < hi; i++) { const mm = C.mmsi[i]; let s = per.get(mm); if (!s) { s = { v: false, t: false }; per.set(mm, s); } if ((J[i] & bits) !== 0) s.v = true; if (T && (T[i] & bits) !== 0) s.t = true; }
    const hand = { tp: 0, fp: 0, fn: 0, tn: 0, pos: 0, neg: 0 };
    for (const s of per.values()) hand[T ? (s.v ? (s.t ? 'tp' : 'fp') : (s.t ? 'fn' : 'tn')) : (s.v ? 'pos' : 'neg')]++;
    const n = ctx.clsCounts(G('RSHIPS')); const keys = T ? ['tp', 'fp', 'fn', 'tn'] : ['pos', 'neg'];
    check(`4분류 분 모드 ${G('RM.win')}분 창 · XGB G · 필터 T3: 배 점 cls 수 = 요약표에서 따로 센 수`, keys.every(k => n[k] === hand[k]) && per.size === G('RSHIPS').length,
      keys.map(k => k.toUpperCase() + ' ' + hand[k]).join(' · ') + ` (배 ${per.size})`);
    ctx.drawRiskMaps();
    if (T) check('분 모드 범례: 4색 수 · 오른쪽 정답 위반 수', ['tp', 'fp', 'fn', 'tn'].every(k => new RegExp(k.toUpperCase() + ' <b>' + hand[k].toLocaleString('ko-KR') + '</b>').test(elements['rkLegL']._html)) && elements['rkLegR']._html.includes('정답 위반 <b>' + (hand.tp + hand.fn).toLocaleString('ko-KR') + '</b>'));
    G('RM.judge="rule"'); G('RM.filter="all"'); ctx.aggWindow(); ctx.drawRiskMaps(); }
  check('분 모드 항적(요약표)', ctx.trackFromMinutes(W2.ships[0].mmsi).length > 0);
  // 재생 단추 — 한 번 눌렀다 멈춤
  ctx.togglePlay(); check('재생 단추', G('RPLAY') != null); ctx.stopPlay(); check('재생 멈춤', G('RPLAY') == null);
  G(`RM.mode=${JSON.stringify('hour')}`); G('RWIN=null'); G('RSHIPS=null');
  // §4 원인 나누기
  await ctx.loadCause();
  const CA = G('RCAUSE'); const ch = elements['rkCause']._html;
  check('원인 패널(설명 몫·구간 선·시간대 선·한계 문구)', CA && ch.includes('SNR 저하 분산') && ch.includes('rkCauseSvg1') && ch.includes('rkCauseSvg2') && ch.includes('밤의 전파 환경'), CA && ch.replace(/<[^>]+>/g, '').slice(0, 110));
  for (const k of ['site_ships', 'near_ships']) { const sh = CA.shares[k]; if (sh.pos == null) { check(`설명 몫 ${k} 계산`, false, 'null'); continue; }
    check(`설명 몫 ${k} 합 = 100%`, Math.abs(sh.pos + sh.cong + sh.rest - 1) < 1e-9, `위치 ${(sh.pos * 100).toFixed(1)} · 혼잡 ${(sh.cong * 100).toFixed(1)} · 나머지 ${(sh.rest * 100).toFixed(1)} (n=${sh.n}, 구간 ${sh.bins.length})`); }
  check('띠: 설명 몫 한 줄', elements['rkBand']._html.includes('SNR 저하 분산'));
  G('RM.causeX="near_ships"'); ctx.drawCause(); check('x 전환(반경 3 km)', elements['rkCause']._html.includes('반경'), ''); G('RM.causeX="site_ships"');
}

(async () => {
  for (const ds of [TRUTH_DS, 'real']) {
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
    check('범례 왼쪽(격자·판정기·배 점)/오른쪽(정답)', elements['rkLegL']._html.includes('진할수록') && elements['rkLegL']._html.includes('판정기') && elements['rkLegR']._html.includes('정답'));
    // A3 조작부: 왼쪽 격자 선택기 하나(없음 + 잡음비 묶음 + 위반 묶음) · 오른쪽 층 선택기 없음 · 왼쪽 판정기에 정답 없음
    { const c = elements['rkCtl']._html; const judgeSel = (c.match(/왼쪽 판정기 <select[^>]*>([\s\S]*?)<\/select>/) || ['', ''])[1];
      check('조작부: 왼쪽 격자 묶음(없음·잡음비·위반) · 오른쪽 층 없음 · 왼쪽 판정기에 정답 없음', c.includes('왼쪽 격자') && c.includes('optgroup label="잡음비') && c.includes('optgroup label="위반') && c.includes('value="none"')
        && !c.includes('오른쪽 층') && !c.includes('왼쪽 층') && judgeSel.includes('value="rule"') && judgeSel.includes('value="knn"') && !judgeSel.includes('value="truth"'),
        `오탐/미탐 층 ${c.includes('value="fp"') ? '있음' : '없음'}(정답 ${ds === TRUTH_DS ? '있음' : '없음'})`);
      check('조작부: 오탐·미탐 층은 정답 있는 벌에만', (ds === TRUTH_DS) === c.includes('value="fp"')); }
    check('띠: 코드 15(2026-10-09 재정의)', band.includes('코드 15'));
    if (ds === 'real') check('실해역 배지(대조 불가 · A 경로 미적용 · UNAUTH_CONTROL_MSG)', band.includes('대조 불가') && band.includes('A 경로 미적용') && band.includes('UNAUTH_CONTROL_MSG'));
    check('필터 목록에 속성(갈래) 항목', elements['rkCtl']._html.includes('↳'));
    // 2026-10-30 A6: SPOOF_BASE_STATION 룰 전담 — 지도용 표 meta.rule_only 가 있으면 띠에 "룰 전담" 배지(옛 벌 ds_024·ds_015 는 없음)
    { const ro = Object.keys((G('RMD').meta || {}).rule_only || {}); check(ro.length ? `띠: 룰 전담 배지(${ro.join(',')})` : '띠: 룰 전담 코드 없음(옛 지도용 표)', ro.length ? ro.every(c => band.includes(c + ' 룰 전담')) : !band.includes('룰 전담'), ro.join(',') || '없음'); }
    // 층 전환 — SNR 문턱 미정 문구
    ctx.setLayer('snr_low'); await sleep(50);
    check('SNR 문턱 미만 층: 문턱 미정 문구', elements['rkLegL']._html.includes('문턱 미정') || elements['rkLegL']._html.includes('문턱 '), elements['rkLegL']._html.replace(/<[^>]+>/g, '').slice(0, 90));
    ctx.setLayer('env_idx'); await sleep(50);
    check('환경 지수 층: X 문턱 표시', elements['rkLegL']._html.includes('X = 4'));
    check('격자 선택기 → 산점도 x 따라감(setLayer)', G('RM.layerL') === 'env_idx' && G('RM.layerR') === 'viol_rate');
    ctx.setLayer('viol_rate'); await sleep(50);
    check('위반 묶음 층(왼쪽 격자 = 위반 비율, 붉은 눈금)', elements['rkLegL']._html.includes('위반 선박 비율') && ctx.layerGroup('viol_rate') === 'R');
    G(`RM.layer=${JSON.stringify('snr_med')}`); G(`RM.layerL=${JSON.stringify('snr_med')}`);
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
    check('표: 갈래 열·갈래 필터', tbl.includes('갈래') && elements['rkTblCtl']._html.includes('갈래'));
    // 갈래 필터 — REPORT_RATE_SLOW 의 위반 아닌 갈래(ENV_LOSS)는 이 필터일 때만 표에 나온다
    { const ks = ((G('RS').datasets[ds] || {}).kinds || {}).REPORT_RATE_SLOW; const kd = ks && ks.slow_kind && ks.slow_kind.find(k => k === 'ENV_LOSS' || k === 'UNKNOWN');
      if (kd) { G('RT.code="REPORT_RATE_SLOW"'); G(`RT.kind=${JSON.stringify('slow_kind=' + kd)}`); await ctx.loadRiskTable();
        check(`표: 갈래 ${kd}(위반 아님) 행`, G('RTD') && G('RTD').rows.every(r => r.code === 'REPORT_RATE_SLOW') && (G('RTD').total === 0 || elements['rkTbl']._html.includes('위반 아님')), `행 ${G('RTD') && G('RTD').total}`);
        G('RT.code="all"'); G('RT.kind="all"'); } }
    // 필터: 룰과 ML 이 다른 것만 · 판정기 xgb
    G(`RT.diff=${JSON.stringify(true)}`); G(`RT.judge=${JSON.stringify('xgb')}`); await ctx.loadRiskTable();
    check('표 필터(룰≠ML·XGB)', G('RTD').rows.every(r => r.xgb && !r.rule || !r.xgb), `행 ${G('RTD').total}`);
    G(`RT.diff=${JSON.stringify(false)}`); G(`RT.judge=${JSON.stringify('any')}`);
    // 판정기 전환
    for (const j of ['xgb', 'knn']) { G(`RM.judge=${JSON.stringify(j)}`); await ctx.loadRiskMap(false); check(`판정기 ${j} 집계`, G('RMD') && G('RMD').judge === j, `${G('RMD').seconds}s`); }
    G(`RM.judge=${JSON.stringify('rule')}`);
    if (ds === TRUTH_DS) {
      G(`RM.judge=${JSON.stringify('xgb')}`); G(`RM.layer=${JSON.stringify('fp')}`); await ctx.loadRiskMap(false); ctx.drawRiskMaps();
      check(`${ds} 오탐 지도 층(왼쪽 격자)`, G('RMD').cells.some(c => c.fp != null) && elements['rkLegL']._html.includes('오탐'));
      G(`RM.layer=${JSON.stringify('snr_med')}`); G(`RM.layerR=${JSON.stringify('viol_rate')}`); G(`RM.judge=${JSON.stringify('rule')}`);
    }
    await followUp(ds);
  }
  console.log('\n== 📋 ML 결과');
  for (const [ds, model] of [[TRUTH_DS, 'xgb'], ['real', 'knn'], ['real', 'rule']]) {
    G(`RSM.dataset=${JSON.stringify(ds)}`); G(`RSM.model=${JSON.stringify(model)}`); await ctx.showSummary(); await sleep(100);
    const b = elements['rsBody']._html; const S = G('RSMD');
    check(`${ds} ${model}: 띠·막대·위협 표·코드 표`, b.includes('위협 × 영향등급') && b.includes('코드별') && S && S.threats.length > 0, S && S.threats.map(t => `T${t.threat}:${t.ships}척`).join(' '));
    if (ds === TRUTH_DS) check(`${ds}: F1 열`, b.includes('F1(위협 단위)'));
    check('코드별 표: 갈래(kind) 행·배', b.includes('행·') && /pill (viol|pending)/.test(b));
    if (ds === 'real') check('실해역: 대조 불가 · A 경로 미적용 · 실해역 판정 배지', b.includes('대조 불가') && b.includes('A 경로 미적용') && b.includes('실해역 판정'));
    if (ds === 'real' && model !== 'rule') check('실해역: 룰 일치율·수동 확인 대비', b.includes('일치율') && b.includes('수동 확인 대비'));
    if (ds === 'real') check('실해역: 정답 없음 띠', b.includes('정답 없음'));
    // 2026-10-30 A6: 룰 전담 코드는 ML 모델을 고르면 코드 행에 "룰 전담" 배지, 룰을 고르면 없음
    { const ro = Object.keys((S && S.meta && S.meta.rule_only) || {});
      if (ro.length) check(`${ds} ${model}: 룰 전담 배지 ${model === 'rule' ? '없음(룰 모델)' : '있음'}`, model === 'rule' ? !b.includes('룰 전담') : b.includes('룰 전담'), ro.join(','));
      if (ro.length && model !== 'rule') { const c0 = S.by_code.find(c => c.code === ro[0]), r0 = S.by_code.find(c => c.code === ro[0]);
        check(`${ds} ${model}: 룰 전담 코드의 ML 탐지 = 룰 행(ML 만 0 · 룰 만 0)`, c0 && c0.rule_agree && c0.rule_agree.ml_only === 0 && c0.rule_agree.rule_only === 0, c0 && c0.rule_agree ? `ML∧룰 ${c0.rule_agree.both} · ML 만 ${c0.rule_agree.ml_only} · 룰 만 ${c0.rule_agree.rule_only}` : '없음'); } }
    // 잠정 배지는 잠정 코드(PROVISIONAL_CODES)가 있을 때만 — 2026-10-27 현재 threats.py 에서 비어 있어 ds_015 는 배지가 없는 것이 맞다
    { const prov = G('RS').codes.some(c => c.provisional); check(prov ? '잠정 배지' : '잠정 배지 없음(잠정 코드 0)', prov ? b.includes('잠정') : !/pill pending">잠정/.test(b)); }
  }
  console.log(fails ? `\n실패 ${fails}건` : '\n전부 통과');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('오류', e); process.exit(2); });
