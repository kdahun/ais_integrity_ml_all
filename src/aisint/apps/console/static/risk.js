// 🌊 위험 해역 지도 · 📋 ML 결과 탭 (2026-10-08 지시서 §1 (d)~(f)) — 판정 콘솔 index.html 이 불러 쓴다.
// 외부 라이브러리 없음(사내망). 지도는 canvas 에 직접 그린다 — 웹 메르카토르 투영, 배경 타일은
// 서버가 /api/risk_state 로 알려 준 주소(.env.local AISINT_TILE_URL)에서만 가져오고, 타일이 없으면
// config/sea_mask.json 의 육지 칸을 회색으로 깐다. 두 지도는 같은 보기(중심·확대)를 공유한다.
// 2026-10-27(A3, 2026-10-27-risk-map-4color-spec-A3.md §0): 왼쪽 = 모델 판정(격자는 잡음비/위반/없음 중 하나 · 배 점은 정답 대비
// 4색 TP·FP·FN·TN) · 오른쪽 = 시뮬레이터 정답 배 점만(격자 없음). 판정기·버전은 왼쪽 전용. 오탐·미탐의 단위 = 현재 필터 안 ·
// 배 × 시간 창(판정 1건↑ vs 정답 1건↑) — 📋 ML 결과의 행 단위 F1 과 수치가 다르다(범례에 명시).
'use strict';
const RQ=s=>document.querySelector(s);
const rfmt=n=>n==null?'–':Number(n).toLocaleString('ko-KR');
const rpct=v=>v==null?'–':(v*100).toFixed(1)+'%';
const rnum=(v,d=1)=>v==null?'–':Number(v).toFixed(d);
let RS=null;                                   // /api/risk_state
const RM={dataset:'ds_033',site:null,date:'all',grid:1,hour:'all',layer:'snr_med',layerL:'snr_med',layerR:'viol_rate',judge:'rule',version:'G',filter:'all',
  mode:'hour',win:10,minute:null,ships:true,alpha:0.55,selShip:null,causeX:'site_ships'};   // 후속: 시간/분 모드·창(분)·분 번호·배 점·칸 진하기·선택 배·원인 x
// RM.layer = 왼쪽 지도 격자 층('none' | 잡음비 층 | 위반 층, A3 §0-①). RM.layerL/RM.layerR 는 산점도의 x(잡음비 층)·y(위반 층) —
// 격자 선택기에서 잡음비 층을 고르면 x 가, 위반 층을 고르면 y 가 따라 바뀐다(산점도 머리에서 따로 바꿀 수도 있다).
const SHIP_COLORS={tp:'#e34948',fp:'#f59e0b',fn:'#8b5cf6',pos:'#e34948'};   // A3 §2-7: TP 빨강 · FP 주황 · FN 보라 · TN/정상 = 검정(밝은 테마)/흰(어두운 테마)
const CLS_LABEL={tp:'맞게 잡음(TP)',fp:'오탐(FP)',fn:'미탐(FN)',tn:'맞게 정상(TN)',pos:'위반',neg:'정상'};
let RMD=null, RSC=null, RCELL=null;            // 칸 집계 · 산점도 · 칸 상세
let RSEL=null;                                 // 산점도 영역 선택 {cells:Set('ix,iy'), hours:Set}
let RHOV=null;                                 // 마우스 올린 칸 'ix,iy'
let RHOVS=null;                                // 마우스 올린 배 mmsi
let RMIN=null;                                 // /api/risk_minutes — 배×분 요약표 {key, t0, n, columns, ...}
let RWIN=null;                                 // 분 모드 창 집계 {cells, ships, m0, m1, ms}
let RSHIPS=null;                               // 배 점(시간 모드: /api/risk_ships · 분 모드: RWIN.ships)
let RTRACK=null;                               // 선택 배 항적 [[lat,lon,t]...]
let RCAUSE=null;                               // /api/risk_cause
const RPERF={last:null,max:0,n:0};             // 분 슬라이더 다시 그리기 시간(ms, performance.now)
const ALPHA_KEY='aisint.risk.alpha';           // 칸 진하기 — localStorage(사용자 PC 마다)
const THIN_ALPHA=0.25;                         // 표본 부족(회색) 칸 불투명도
let RPLAY=null;                                // 재생 타이머
const VIEW={lat:35.08,lon:129.05,z:11};
const MAPS={};                                 // side → {cv, ctx, W, H}
const TILES=new Map();                         // 타일 이미지 캐시
const RT={judge:'any',threat:'all',code:'all',kind:'all',pmin:'',pmax:'',date:'all',hour:'all',diff:false,unrev:false,sort:'hour_s',desc:true,page:1,size:50,mmsi:null,cells:null,hours:null};
let RTD=null;
// 주소 #risk?dataset=real · #summary?dataset=real — 처음 열 데이터 벌
{const q=new URLSearchParams((location.hash.split('?')[1])||'');const d=q.get('dataset');if(d){RM.dataset=d;}
  // 후속: 주소로 처음 상태를 줄 수 있다(스크린샷·검사용) — mode=min&win=10&minute=600&ships=0&alpha=0.55&layer_l=snr_resid_med&judge=knn
  if(q.get('mode'))RM.mode=q.get('mode')==='min'?'min':'hour'; if(q.get('win'))RM.win=+q.get('win'); if(q.get('minute'))RM.minute=+q.get('minute');
  if(q.get('ships')!=null)RM.ships=q.get('ships')!=='0'; if(q.get('alpha'))RM.alpha=+q.get('alpha');
  // layer = 왼쪽 격자 층(none|잡음비|위반). 옛 주소의 layer_l / layer_r 도 받는다(layer_l → 격자 층, layer_r → 산점도 y). 모르는 값은 showRisk 가 기본값으로
  if(q.get('layer'))RM.layer=q.get('layer'); if(q.get('layer_l')){RM.layerL=q.get('layer_l');if(!q.get('layer'))RM.layer=q.get('layer_l');}
  if(q.get('layer_r'))RM.layerR=q.get('layer_r'); if(q.get('judge'))RM.judge=q.get('judge'); if(q.get('version'))RM.version=q.get('version'); if(q.get('filter'))RM.filter=q.get('filter'); if(q.get('grid'))RM.grid=+q.get('grid');
  if(q.get('hour'))RM.hour=q.get('hour'); if(q.get('mmsi'))RM.selShip=+q.get('mmsi'); if(q.get('sweep'))RM.sweep=+q.get('sweep');   // sweep=N: 분 모드 진입 뒤 슬라이더를 N번 옮겨 다시 그리기 시간을 띠에 남긴다(헤드리스 측정용)
  if(q.get('shot')==='png')RM.shot='png';   // shot=png: 다 그린 뒤 "지도 두 장 PNG" 결과를 내려받지 않고 화면 맨 위에 붙인다(헤드리스 캡처용, A3 §3-15)
  else{try{const a=localStorage.getItem(ALPHA_KEY);if(a!=null&&isFinite(+a))RM.alpha=Math.min(0.9,Math.max(0.2,+a));}catch(e){}}}

async function rget(url){
  const r=await fetch(url);
  if(!r.ok){const e=await r.json().catch(()=>({}));const d=e.detail;throw new Error(typeof d==='string'?d:(d&&d.message)||('HTTP '+r.status));}
  return r.json();
}
function rq(params){return Object.entries(params).filter(([k,v])=>v!==null&&v!==undefined&&v!=='').map(([k,v])=>k+'='+encodeURIComponent(v)).join('&');}

// ── 투영 (웹 메르카토르) ────────────────────────────────────────────
const TS=256;
const lon2x=(lon,z)=>(lon+180)/360*TS*Math.pow(2,z);
const lat2y=(lat,z)=>{const r=lat*Math.PI/180;return (1-Math.log(Math.tan(r)+1/Math.cos(r))/Math.PI)/2*TS*Math.pow(2,z);};
const x2lon=(x,z)=>x/(TS*Math.pow(2,z))*360-180;
const y2lat=(y,z)=>{const n=Math.PI-2*Math.PI*y/(TS*Math.pow(2,z));return 180/Math.PI*Math.atan(0.5*(Math.exp(n)-Math.exp(-n)));};
function toScreen(lat,lon,M){return [M.W/2+lon2x(lon,VIEW.z)-lon2x(VIEW.lon,VIEW.z), M.H/2+lat2y(lat,VIEW.z)-lat2y(VIEW.lat,VIEW.z)];}
function toGeo(sx,sy,M){return [y2lat(lat2y(VIEW.lat,VIEW.z)+sy-M.H/2,VIEW.z), x2lon(lon2x(VIEW.lon,VIEW.z)+sx-M.W/2,VIEW.z)];}
function denseBounds(D){
  // 처음 보기는 표본이 충분한(배 ≥ 최소) 칸들만 담는다 — 먼 바다의 사칭 좌표 한두 칸이 전국 보기로 만들지 않게
  const g=D.grid,cs=D.cells.filter(c=>!c.thin);if(cs.length<3)return null;
  const xs=cs.map(c=>c.ix).sort((a,b)=>a-b),ys=cs.map(c=>c.iy).sort((a,b)=>a-b),q=(a,t)=>a[Math.floor((a.length-1)*t)];
  return {lat_min:g.lat0+q(ys,.02)*g.dlat,lat_max:g.lat0+(q(ys,.98)+1)*g.dlat,lon_min:g.lon0+q(xs,.02)*g.dlon,lon_max:g.lon0+(q(xs,.98)+1)*g.dlon};
}
function fitBounds(b,M){
  if(!b)return;
  VIEW.lat=(b.lat_min+b.lat_max)/2;VIEW.lon=(b.lon_min+b.lon_max)/2;
  for(let z=14;z>=6;z-=0.25){const w=lon2x(b.lon_max,z)-lon2x(b.lon_min,z),h=lat2y(b.lat_min,z)-lat2y(b.lat_max,z);
    if(w<=M.W-20&&h<=M.H-20){VIEW.z=z;return;}}
  VIEW.z=6;
}

// ── 색 ──────────────────────────────────────────────────────────────
function lerpColor(a,b,t){const p=x=>[parseInt(x.slice(1,3),16),parseInt(x.slice(3,5),16),parseInt(x.slice(5,7),16)];const A=p(a),B=p(b);
  return 'rgb('+A.map((v,i)=>Math.round(v+(B[i]-v)*t)).join(',')+')';}
const SCALE={L:['#dcecf5','#1f4e79'],R:['#fff1d6','#b3452f']};
function layerDomain(cells,key){
  const vals=cells.filter(c=>!c.thin&&c[key]!=null).map(c=>c[key]).sort((a,b)=>a-b);
  if(!vals.length)return null;
  if(key==='impact')return [0,3];
  if(['snr_low','env_idx','viol_rate','unknown','fp','fn'].includes(key))return [0,Math.max(0.05,vals[vals.length-1])];
  return [vals[Math.floor(vals.length*0.05)],vals[Math.floor(vals.length*0.95)]];
}
function curCells(){return RM.mode==='min'&&RWIN?RWIN.cells:(RMD?RMD.cells:[]);}            // 지금 그리는 칸 목록(시간 모드 = 서버, 분 모드 = 브라우저 창 집계)
// 층 묶음(A3 §0-①): 'L' = 잡음비(수신 상태, 파란 눈금) · 'R' = 위반(붉은 눈금) · null = 없음. 눈금 색은 묶음을 따른다(지도 쪽이 아니라).
function layerGroup(key){return key&&RS.layers_l[key]?'L':(key&&RS.layers_r[key]?'R':null);}
function layerInfo(key){return RS.layers_l[key]||RS.layers_r[key]||null;}
function sideCells(side){if(side==='R')return [];const key=RM.layer;if(!layerGroup(key))return [];return (key==='pos_effect'&&RMD)?RMD.pos_cells:curCells();}  // 오른쪽은 격자 없음 · 위치 효과 층은 전체 기간 고정 칸
function cellColor(c,key,grp,dom){
  if(c.thin)return null;
  const v=c[key];if(v==null||!dom)return null;
  let t=(v-dom[0])/((dom[1]-dom[0])||1);t=Math.max(0,Math.min(1,t));
  if(grp==='L'&&!RS.layers_l[key].higher_is_worse)t=1-t;   // SNR·잔차: 낮을수록 나쁨 → 진하게
  return lerpColor(SCALE[grp][0],SCALE[grp][1],t);
}
// 배 점 4분류(A3 §1-3): 판정 viol × 정답 truth → tp/fp/fn/tn. 정답 없는 벌(truth==null)은 pos/neg(2색 유지)
function shipClass(viol,truth){if(truth==null)return viol?'pos':'neg';return viol?(truth?'tp':'fp'):(truth?'fn':'tn');}
function shipColor(cls,dk){return SHIP_COLORS[cls]||(dk?'#ffffff':'#000000');}
function clsCounts(ships){const n={tp:0,fp:0,fn:0,tn:0,pos:0,neg:0};for(const s of (ships||[]))n[s.cls]=(n[s.cls]||0)+1;return n;}

// ── 탭 진입 ─────────────────────────────────────────────────────────
async function showRisk(){
  try{ if(!RS)RS=await rget('/api/risk_state'); }
  catch(e){RQ('#detail').innerHTML=`<p class="hint">위험 해역 상태를 읽지 못했습니다: ${e.message}</p>`;return;}
  const ds=RS.datasets[RM.dataset];
  if(ds&&ds.ready&&ds.sites&&RM.site==null)RM.site=ds.sites[0];
  // 옛 값 호환(A3 §2-5): 판정기 '정답지'는 왼쪽 선택지에서 뺐다(오른쪽이 정답 고정) · 모르는 층 이름은 기본값으로 · 정답 없는 벌에서 오탐/미탐 층은 못 고른다
  if(!RS.judges[RM.judge]||RM.judge==='truth')RM.judge='rule';
  if(RM.layer!=='none'&&!layerGroup(RM.layer))RM.layer='snr_med';
  if(!RS.layers_l[RM.layerL])RM.layerL='snr_med'; if(!RS.layers_r[RM.layerR])RM.layerR='viol_rate';
  if(ds&&!ds.has_truth){if(['fp','fn'].includes(RM.layer))RM.layer='viol_rate';if(['fp','fn'].includes(RM.layerR))RM.layerR='viol_rate';}
  RQ('#detail').innerHTML=`<h2>🌊 위험 해역 — 왼쪽 모델 판정(정답 대비 4색) · 오른쪽 시뮬레이터 정답</h2>
    <p class="hint"><b>왼쪽</b>은 고른 판정기(룰·XGBoost·kNN)의 결과 — 격자는 <b>잡음비(수신 상태) / 위반 / 없음</b> 중 하나, 배 점은 정답과 견준 <b>4색</b>(맞게 잡음 빨강 · 오탐 주황 · 미탐 보라 · 맞게 정상 검정/흰).
    <b>오른쪽</b>은 시뮬레이터 <b>정답</b> 배 점만(격자 없음 — 정답 위반 빨강 · 정상 검정/흰). 두 지도는 같은 보기(이동·확대 연동)이고 배를 클릭하면 양쪽에서 같은 배가 선택됩니다(항적 + 아래 표 거르기).
    <b>격자 집계는 배 단위</b> — 칸×시간대마다 "그 칸에 있었던 서로 다른 배 수"가 분모이고, 배 ${RS.settings.min_ships}척 미만 칸은 회색(표본 부족). 드래그=이동 · 휠=확대/축소 · 더블클릭=전체 보기 · 왼쪽 칸 클릭=상세.
    <b>오탐·미탐의 단위</b> = 현재 필터(위협/코드/갈래) 안 · 배 × 시간 창(판정 1건 이상 vs 정답 1건 이상) — 📋 ML 결과 표의 행 단위 F1 과 수치가 다릅니다.</p>
    <div id="rkCtl"></div><div id="rkBand"></div>
    <div class="rmaps">
      <div class="rmap"><div class="rmhead"><b>모델 판정</b> <span id="rkLegL" class="hint"></span></div><canvas id="rkCvL"></canvas></div>
      <div class="rmap"><div class="rmhead"><b>정답(시뮬레이터)</b> <span id="rkLegR" class="hint"></span></div><canvas id="rkCvR"></canvas></div>
    </div>
    <div id="rkHover" class="hint" style="min-height:1.4em;margin:4px 0"></div>
    <div class="btnrow"><button class="mapbtn" onclick="exportMapsPng()">🖼 지도 두 장 PNG</button><button class="mapbtn" onclick="exportCellsCsv()">⬇ 칸 집계 CSV(왼쪽 칸)</button><button class="mapbtn" onclick="exportScatterPng()">🖼 산점도 PNG</button></div>
    <div class="rbelow">
      <div class="rsc"><h3>칸×시간대 산점도 <span class="hint">(점 = 칸×시간대 · x = 잡음비 층 · y = 위반 층(왼쪽 판정기 기준) · 영역 드래그 = 그 칸들 강조 + 아래 표 필터 · 분 모드에서는 점 = 창 안 칸)</span></h3><div id="rkScatter"></div></div>
      <div class="rcell"><h3>칸 상세 <span class="hint">(지도에서 칸을 클릭)</span></h3><div id="rkCell"><p class="hint">칸을 클릭하면 시간별 SNR·배 수, 잔차 분포, 코드별 위반 배 수, 배 목록이 나옵니다.</p></div></div>
      <div class="rcause"><h3>원인 나누기 — 위치 탓인가, 혼잡 탓인가 <span class="hint">(배×분 단위 · r2 = SNR 잔차 − 위치 효과 · x = 그 분의 배 수)</span></h3><div id="rkCause"><p class="hint">불러오는 중…</p></div></div>
    </div>
    <h2 style="margin-top:18px">📄 ML 결과 표 <span class="hint">행 = 배 × 코드 × 시간대 (룰·XGB·kNN·정답 중 하나라도 양성인 것만)</span></h2>
    <div id="rkTblCtl"></div><div id="rkTbl"></div>`;
  renderRiskControls();
  if(!(ds&&ds.ready)){
    RQ('#rkBand').innerHTML=`<div class="band warn"><div class="w">${ds?ds.label:RM.dataset} 지도용 표가 아직 없습니다 — PowerShell 에서 저장소 폴더 기준으로 차례로:</div><pre class="cmds">${(ds&&ds.commands||[]).join('\n')}</pre></div>`;
    return;}
  initMaps();
  await loadRiskMap(true);
  if(RM.mode==='min'){await enterMinuteMode(true);}else{await loadShips();}
  loadScatter();
  loadRiskTable();
  loadCause();
  if(RM.shot==='png')exportMapsPng();
}

function renderRiskControls(){
  const dsOpts=Object.entries(RS.datasets).map(([k,v])=>`<option value="${k}" ${k===RM.dataset?'selected':''}>${v.label}${v.ready?'':' (표 없음)'}</option>`).join('');
  const ds=RS.datasets[RM.dataset]||{};
  const sites=(ds.sites||[1]).map(s=>`<option value="${s}" ${s===RM.site?'selected':''}>${s}</option>`).join('');
  const dates=['all',...(ds.days||[])].map(d=>`<option value="${d}" ${d===RM.date?'selected':''}>${d==='all'?'전체':d}</option>`).join('');
  const grids=RS.settings.grids_km.map(g=>`<option value="${g}" ${g===RM.grid?'selected':''}>${g} km</option>`).join('');
  // 왼쪽 격자 선택기 하나(A3 §2-5): 없음 · <optgroup 잡음비(수신 상태)> 6층 · <optgroup 위반> 5층(오탐·미탐은 정답 있을 때만)
  const lOpt=([k,v])=>`<option value="${k}" ${k===RM.layer?'selected':''}>${v.label}</option>`;
  const layerSel=`<option value="none" ${RM.layer==='none'?'selected':''}>없음 (배 점만)</option>`
    +`<optgroup label="잡음비(수신 상태)">${Object.entries(RS.layers_l).map(lOpt).join('')}</optgroup>`
    +`<optgroup label="위반 (왼쪽 판정기 기준)">${Object.entries(RS.layers_r).filter(([k])=>ds.has_truth||!['fp','fn'].includes(k)).map(lOpt).join('')}</optgroup>`;
  const judges=Object.entries(RS.judges).filter(([k])=>k!=='truth').map(([k,v])=>`<option value="${k}" ${k===RM.judge?'selected':''}>${v}</option>`).join('');   // 정답지는 오른쪽 고정 — 선택지에서 뺌
  const filt=[['all','전체'],...RS.threats.filter(t=>t.codes.length).map(t=>['T'+t.rank,`위협 ${t.rank} ${t.title} (${t.impact})`]),...RS.codes.flatMap(c=>[[c.code,c.code+(c.provisional?' ·잠정':'')],...kindOptions(c.code)])]
    .map(([k,l])=>`<option value="${k}" ${k===RM.filter?'selected':''}>${l}</option>`).join('');
  const hourOpts=['all',...Array.from({length:24},(_,i)=>i)].map(h=>`<option value="${h}" ${String(h)===String(RM.hour)?'selected':''}>${h==='all'?'전체 합산':String(h).padStart(2,'0')+'시'}</option>`).join('');
  RQ('#rkCtl').innerHTML=`<div class="rctl">
    <label>데이터 <select onchange="RM.dataset=this.value;RM.site=null;RSEL=null;RCELL=null;showRisk()">${dsOpts}</select></label>
    <label>수신소 <select onchange="RM.site=+this.value;reloadRisk()">${sites}</select></label>
    <label>날짜 <select onchange="RM.date=this.value;reloadRisk()">${dates}</select></label>
    <label>격자 <select onchange="RM.grid=+this.value;RSEL=null;reloadRisk()">${grids}</select></label>
    <label>시간 모드 <span class="viewbtns" style="margin:0;vertical-align:middle"><button class="vb ${RM.mode==='hour'?'on':''}" onclick="setMode('hour')">시간(1h)</button><button class="vb ${RM.mode==='min'?'on':''}" onclick="setMode('min')">분</button></span></label>
    ${RM.mode==='hour'?`<label>시간대 <input type="range" min="-1" max="23" value="${RM.hour==='all'?-1:RM.hour}" oninput="setHour(this.value)" style="vertical-align:middle;width:140px"> <select id="rkHourSel" onchange="setHour(this.value==='all'?-1:this.value)">${hourOpts}</select></label>`
      :`<label>창 <select onchange="RM.win=+this.value;redrawMinute()">${[5,10,30,60].map(w=>`<option value="${w}" ${w===RM.win?'selected':''}>${w}분</option>`).join('')}</select></label>
    <label>분 <input id="rkMinSl" type="range" min="0" max="${RMIN?RMIN.n_minutes-1:0}" step="1" value="${RM.minute==null?0:RM.minute}" oninput="setMinute(this.value)" style="vertical-align:middle;width:220px"> <b id="rkMinLab" style="font-variant-numeric:tabular-nums"></b></label>
    <button class="mapbtn" id="rkPlay" style="padding:1px 8px;font-size:12px" onclick="togglePlay()">${RPLAY?'⏸ 멈춤':'▶ 재생(1분/초)'}</button>`}
    <label title="칸 채우기 불투명도 — 이 PC 에 기억">칸 진하기 <input type="range" min="0.2" max="0.9" step="0.01" value="${RM.alpha}" oninput="setAlpha(this.value)" style="vertical-align:middle;width:90px"> <span id="rkAlphaV">${RM.alpha.toFixed(2)}</span></label>
    <label><input type="checkbox" ${RM.ships?'checked':''} onchange="RM.ships=this.checked;drawRiskMaps()"> 배 표시</label>
    <label title="왼쪽 지도의 격자 — 잡음비(수신 상태) 묶음 · 위반 묶음(왼쪽 판정기·버전·필터로 집계) · 없음(육지·배 점만)">왼쪽 격자 <select onchange="setLayer(this.value)">${layerSel}</select></label>
    <label title="왼쪽 지도 전용 — 오른쪽은 정답 고정">왼쪽 판정기 <select onchange="RM.judge=this.value;renderRiskControls();reloadRisk()">${judges}</select></label>
    <label title="왼쪽 판정기의 모델 버전(G 정답 학습 · R 룰 학습). 룰은 버전 없음">버전 <select onchange="RM.version=this.value;reloadRisk()" ${RM.judge==='rule'?'disabled':''}><option ${RM.version==='G'?'selected':''}>G</option><option ${RM.version==='R'?'selected':''}>R</option></select></label>
    <label>필터 <select onchange="RM.filter=this.value;reloadRisk()">${filt}</select></label>
  </div>`;
}
function setHour(v){RM.hour=(+v<0)?'all':String(+v);const s=RQ('#rkHourSel');if(s)s.value=RM.hour;loadRiskMap(false);loadShips();}
// 왼쪽 격자 층 바꾸기 — 잡음비 층이면 산점도 x, 위반 층이면 산점도 y 도 따라간다(A3 §2-6)
function setLayer(k){RM.layer=k;const g=layerGroup(k);if(g==='L')RM.layerL=k;if(g==='R')RM.layerR=k;drawRiskMaps();loadScatter();}
async function reloadRisk(){await loadRiskMap(false);if(RM.mode==='min'){await enterMinuteMode(false);}else{loadShips();}loadScatter();loadRiskTable();loadCause();}
function setAlpha(v){RM.alpha=Math.min(0.9,Math.max(0.2,+v));const e=RQ('#rkAlphaV');if(e)e.textContent=RM.alpha.toFixed(2);try{localStorage.setItem(ALPHA_KEY,String(RM.alpha));}catch(e){}drawRiskMaps();}

// 룰 전담 배지(2026-10-30 사용자 결정 ①-A): 이 코드는 ML 판정을 끄고, 지도용 표의 XGB·kNN 칸에 룰 값을 실었다 — ML 판정기를 고른 화면에서 표시
function ruleOnlyCodes(){return (RMD&&RMD.meta&&RMD.meta.rule_only)||{};}
function ruleOnlyPill(code,judge,ro){ro=ro||ruleOnlyCodes();if(judge==='rule'||judge==='truth'||!ro[code])return '';
  return ` <span class="pill pending rule-only" title="${ro[code]} — XGB·kNN 칸 = 룰 값">룰 전담</span>`;}
// 실해역 배지(2026-10-09 A2 (d)-11·12-1): SPOOF_BASE_STATION 대조 불가(VDO 없음) · SPOOF_POSITION_RSSI A 경로 미적용 · UNAUTH_CONTROL_MSG 는 실해역도 판정
function realBadges(codes){const m=RMD&&RMD.meta;if(!m||!m.real)return '';let s='';
  if(codes.includes('SPOOF_BASE_STATION'))s+=` · <span class="pill pending" title="실해역 DB 에 VDO(자기 송신 기록)가 없어 사칭 대조가 불가 — 정식 국 ${m.sbs_vdo_na?m.sbs_vdo_na.stations:'?'}곳 ${m.sbs_vdo_na?rfmt(m.sbs_vdo_na.rows):'?'}행">SPOOF_BASE_STATION 대조 불가(VDO 없음)</span>`;
  if(codes.includes('SPOOF_POSITION_RSSI')&&m.pos_rssi_abs_path===false)s+=` · <span class="pill pending" title="실해역은 배별 세기 편차가 커서 (A) 24 h 절대 잔차 경로를 끄고 (B) 자기 중앙값 뺀 1 h 국소 경로만 적용 — 잠정(코디네이터 2026-10-09)">SPOOF_POSITION_RSSI A 경로 미적용</span>`;
  if(codes.includes('UNAUTH_CONTROL_MSG'))s+=` · <span class="pill" title="선박 형식·목록 밖 주체 판정은 VDO 가 필요 없어 실해역에서도 판정·표시(결정 문서 §4)">UNAUTH_CONTROL_MSG 실해역 판정</span>`;
  return s;}
function riskBand(){
  const m=RMD.meta, st=RMD.settings, ds=RS.datasets[RM.dataset];
  const note=m.real?`<b>정답 없음 — 룰/ML 판정만(오른쪽 정답 지도 없음 · 왼쪽 배 점 2색).</b>`:`<b>생성기 RSSI·SNR 은 거리+잡음만 — 잡음비 격자가 평평한 것이 정상.</b>`;
  const tiles=tilesOn()?` · 타일 ${tileUrl().split('/styles/')[1]||tileUrl()}`:' · <span style="color:var(--no)">타일 서버 없음 — 육지 격자만 회색</span>';
  RQ('#rkBand').innerHTML=`<div class="band">${note} 데이터 <b>${RMD.label}</b> · 구간 ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 수신소 ${RM.site} · 행 ${rfmt(m.rows)}(위치 있는 행 ${rfmt(m.rows_with_pos)}) · 선박 ${rfmt(m.n_mmsi)}척(위치 ${rfmt(m.mmsi_with_pos)}) · 위치 조인율 ${rpct(m.latlon_rate_all)} (위치 메시지 ${rpct(m.latlon_rate_pos)})<br>
    표 만든 시각 ${m.created} · 커밋 ${m.commit||'?'} · 예측 G ${m.preds&&m.preds.G?m.preds.G.created:'없음'} / R ${m.preds&&m.preds.R?m.preds.R.created:'없음'}${tiles} · <b>${m.code_scheme||'코드 '+(m.n_codes||'?')}</b>${m.real?realBadges(RS.codes.map(c=>c.code)):''}${Object.keys(m.rule_only||{}).map(c=>` · <span class="pill pending rule-only" title="${m.rule_only[c]} — XGB·kNN 칸 = 룰 값">${c} 룰 전담</span>`).join('')}<br>
    ${RM.mode==='min'&&RWIN?`이번 보기(분 모드): <b>${minuteLabel()}</b> · 격자 ${RM.grid} km · 칸 ${rfmt(RWIN.cells.length)}(표본 부족 ${rfmt(RWIN.cells.filter(c=>c.thin).length)}) · 창 안 배 ${rfmt(RWIN.ships.length)}척 · 행 ${rfmt(RWIN.n_rows)} · 다시 그리기 ${RPERF.last==null?'–':RPERF.last.toFixed(1)+' ms'}(최대 ${RPERF.max.toFixed(1)} ms · ${RPERF.n}회, 서버 요청 0) · 요약표 ${rfmt(RMIN.n)}행 ${RMIN.bytes?(RMIN.bytes/1e6).toFixed(2)+' MB':''} ${RMIN.load_ms?Math.round(RMIN.load_ms)+' ms':''}<br><span class="hint">분 모드 = 배별 분 중앙값의 중앙값 → 칸 중앙값(칸 정의는 시간 모드와 같음 · 배 ${RS.settings.min_ships}척 미만 회색)</span>`
      :`이번 보기: ${RM.date==='all'?'전체 날짜':RM.date} · ${RM.hour==='all'?'전체 합산':RM.hour+'시'} · 격자 ${RM.grid} km · 칸 ${rfmt(RMD.n_cells)}(표본 부족 ${rfmt(RMD.cells.filter(c=>c.thin).length)}) · 배 ${rfmt(RMD.n_ships)}척 · 행 ${rfmt(RMD.n_rows)} · 집계 ${RMD.seconds}s`}
    ${RCAUSE&&RCAUSE.shares[RM.causeX].pos!=null?`<br>${causeHeadline()}`:''}${m.snr_fit?` · SNR 잔차 모델: 정상 배 ${m.snr_fit.normal_ships}척 잔차 중앙값 ${rnum(m.snr_fit.resid_med_normal,2)} dB`:''}</div>`;
}
function minuteLabel(){if(!RMIN||RM.minute==null)return '–';const t=new Date(RMIN.t0);t.setMinutes(t.getMinutes()+RM.minute);const hh=String(t.getHours()).padStart(2,'0'),mm=String(t.getMinutes()).padStart(2,'0');
  return `${t.getMonth()+1}/${t.getDate()} ${hh}:${mm} ± ${RM.win/2}분 (${RM.win}분 창)`;}

// ── 지도 ───────────────────────────────────────────────────────────
function initMaps(){
  for(const side of ['L','R']){
    const cv=RQ('#rkCv'+side),W=560,H=440,dpr=window.devicePixelRatio||1;
    cv.width=W*dpr;cv.height=H*dpr;cv.style.width='100%';cv.style.height='auto';cv.style.aspectRatio=W+'/'+H;
    const ctx=cv.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);
    const M={cv,ctx,W,H,side};MAPS[side]=M;
    const pos=e=>{const r=cv.getBoundingClientRect();return[(e.clientX-r.left)*W/r.width,(e.clientY-r.top)*H/r.height];};
    let drag=null,moved=false;
    cv.onmousedown=e=>{e.preventDefault();drag=pos(e);moved=false;};
    cv.onmousemove=e=>{const p=pos(e);
      if(drag){const dx=p[0]-drag[0],dy=p[1]-drag[1];if(Math.hypot(dx,dy)>2)moved=true;
        VIEW.lon=x2lon(lon2x(VIEW.lon,VIEW.z)-dx,VIEW.z);VIEW.lat=y2lat(lat2y(VIEW.lat,VIEW.z)-dy,VIEW.z);drag=p;drawRiskMaps();return;}
      const sh=shipAt(p,M);const sk=sh?sh.mmsi:null;
      const c=side==='L'?cellAt(p,M):null;const key=c?c.ix+','+c.iy:null;     // 오른쪽은 격자가 없다 — 칸 hover·클릭 없음, 배는 양쪽 같게(A3 §2-8)
      if(key!==RHOV||sk!==RHOVS){RHOV=key;RHOVS=sk;drawRiskMaps();if(sh)hoverShip(sh);else hoverText(c);}};
    cv.onmouseleave=()=>{drag=null;if(RHOV||RHOVS){RHOV=null;RHOVS=null;drawRiskMaps();hoverText(null);}};
    cv.onmouseup=()=>{drag=null;};
    cv.onwheel=e=>{e.preventDefault();const p=pos(e),g=toGeo(p[0],p[1],M);const nz=Math.max(6,Math.min(16,VIEW.z+(e.deltaY<0?0.25:-0.25)));
      VIEW.z=nz;const q=toScreen(g[0],g[1],M);
      VIEW.lon=x2lon(lon2x(VIEW.lon,nz)+(q[0]-p[0]),nz);VIEW.lat=y2lat(lat2y(VIEW.lat,nz)+(q[1]-p[1]),nz);drawRiskMaps();};
    cv.ondblclick=()=>{fitBounds(RMD&&(denseBounds(RMD)||RMD.bounds),M);drawRiskMaps();};
    cv.onclick=e=>{if(moved)return;const p=pos(e);const sh=shipAt(p,M);if(sh){selectShip(sh.mmsi);return;}if(side!=='L')return;const c=cellAt(p,M);if(c)openCell(c);};
  }
}
function cellRect(c,M){
  const g=RMD.grid;const lat0=g.lat0+c.iy*g.dlat,lat1=lat0+g.dlat,lon0=g.lon0+c.ix*g.dlon,lon1=lon0+g.dlon;
  const a=toScreen(lat1,lon0,M),b=toScreen(lat0,lon1,M);return [a[0],a[1],b[0]-a[0],b[1]-a[1]];
}
function cellAt(p,M){
  if(!RMD||(M&&M.side==='R')||RM.layer==='none')return null;const g=RMD.grid,[lat,lon]=toGeo(p[0],p[1],M);
  const ix=Math.floor((lon-g.lon0)/g.dlon),iy=Math.floor((lat-g.lat0)/g.dlat);
  return curCells().find(c=>c.ix===ix&&c.iy===iy)||null;
}
function shipAt(p,M){                           // 반지름 6 px 안의 가장 가까운 배 점
  if(!RM.ships||!RSHIPS)return null;let best=null,bd=36;
  for(const s of RSHIPS){const q=toScreen(s.lat,s.lon,M);const d=(q[0]-p[0])**2+(q[1]-p[1])**2;if(d<bd){bd=d;best=s;}}
  return best;
}
function hoverShip(s){
  const el=RQ('#rkHover');if(!el)return;
  // A3 §2-10: 판정·정답·분류를 함께. 정답 없는 벌은 판정만
  const cls=s.cls||shipClass(s.viol,s.truth),col=SHIP_COLORS[cls]||null;
  const truthPart=s.truth==null?'':` · 정답 ${s.truth?'<span style="color:var(--pos)">위반</span>':'정상'}${s.truth_codes&&s.truth_codes.length?' ('+s.truth_codes.join(', ')+')':''} · 분류 <b style="${col?'color:'+col:''}">${CLS_LABEL[cls]}</b>`;
  el.innerHTML=`배 <b>${s.mmsi}</b> · ${RS.judges[RM.judge]}${RM.judge==='rule'?'':' '+RM.version} 판정 ${s.viol?'<span style="color:var(--pos)">위반</span>':'정상'}${s.unk?' <span class="hint">(kNN Unknown)</span>':''} · 코드 ${s.codes.join(', ')||'—'}${truthPart} · ${RM.mode==='min'?'창 안':'선택 안'} 행 ${rfmt(s.n_rows)} · SNR 중앙 ${rnum(s.snr_med,1)} dB · RSSI 잔차 ${rnum(s.resid_med,1)} · SNR 잔차 ${rnum(s.snr_resid_med,1)} · 마지막 ${s.t||''} <span class="hint">(클릭 = 표 거르기 + 항적)</span>`;
}
async function selectShip(m){
  RM.selShip=m;filterTableByMmsi(m);
  if(RM.mode==='min'){RTRACK=trackFromMinutes(m);}
  else{RTRACK=null;try{const t=await rget('/api/risk_track?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,hour:RM.hour,mmsi:m}));RTRACK=t.points;}catch(e){RTRACK=null;}}
  drawRiskMaps();
}
function clearShip(){RM.selShip=null;RTRACK=null;RT.mmsi=null;drawRiskMaps();loadRiskTable();}
function hoverText(c){
  const el=RQ('#rkHover');if(!el)return;
  if(!c){el.textContent='';return;}
  const LY=layerInfo(RM.layer),L=RS.layers_l[RM.layerL],R=RS.layers_r[RM.layerR];
  const pe=posEffectOf(c.ix,c.iy);
  const v=(k,u)=>k==='pos_effect'?rnum(pe,2)+' dB':(u==='%'?rpct(c[k]):rnum(c[k],2)+(u?' '+u:''));
  const main=LY?`${LY.label} <b>${v(RM.layer,LY.unit)}</b>`:'';
  const others=[RM.layer!==RM.layerL?`${L.label} ${v(RM.layerL,L.unit)}`:'',RM.layer!==RM.layerR?`${R.label} ${v(RM.layerR,R.unit)}`:''].filter(Boolean).join(' · ');
  el.innerHTML=`칸 (${c.ix},${c.iy}) · 배 <b>${c.n_ships}</b>척${c.thin?' <span style="color:var(--no)">표본 부족</span>':''} · 행 ${rfmt(c.n_rows)} · ${main}${others?' · '+others:''}${RM.layer!=='pos_effect'&&pe!=null?` · 위치 효과 ${rnum(pe,2)} dB`:''}`
    +(c.truth_rate!=null?` · 정답 위반 배 비율 ${rpct(c.truth_rate)}`:'')+(c.unknown!=null?` · Unknown ${rpct(c.unknown)}`:'');
}
// 테마별 타일 — 다크는 AISINT_TILE_URL(dark-matter), 라이트는 AISINT_TILE_URL_LIGHT(positron)가 있고 살아 있으면 그것
function tileUrl(){const dark=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;
  return (!dark&&RS.settings.tile_url_light&&RS.tiles_ok_light)?RS.settings.tile_url_light:RS.settings.tile_url;}
function tilesOn(){const dark=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;
  return (!dark&&RS.settings.tile_url_light&&RS.tiles_ok_light)?true:RS.tiles_ok;}
function tileFor(z,x,y){
  const n=Math.pow(2,z);x=((x%n)+n)%n;const k=tileUrl()+'|'+z+'/'+x+'/'+y;
  if(TILES.has(k))return TILES.get(k);
  const im=new Image();im.crossOrigin='anonymous';im._ok=false;im.onload=()=>{im._ok=true;drawRiskMaps();};im.onerror=()=>{im._err=true;};
  im.src=tileUrl().replace('{z}',z).replace('{x}',x).replace('{y}',y);TILES.set(k,im);return im;
}
function drawBackground(M){
  const {ctx,W,H}=M,css=getComputedStyle(document.body);
  ctx.fillStyle=css.getPropertyValue('--bg')||'#fff';ctx.fillRect(0,0,W,H);
  if(tilesOn()){
    const zt=Math.max(6,Math.min(16,Math.floor(VIEW.z))),s=Math.pow(2,VIEW.z-zt),size=TS*s;
    const cx=lon2x(VIEW.lon,VIEW.z),cy=lat2y(VIEW.lat,VIEW.z);
    const x0=Math.floor((cx-W/2)/size),x1=Math.floor((cx+W/2)/size),y0=Math.floor((cy-H/2)/size),y1=Math.floor((cy+H/2)/size);
    for(let tx=x0;tx<=x1;tx++)for(let ty=y0;ty<=y1;ty++){const im=tileFor(zt,tx,ty);
      if(im._ok)ctx.drawImage(im,W/2+tx*size-cx,H/2+ty*size-cy,size+0.5,size+0.5);}
    const dk=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;ctx.fillStyle=dk?'rgba(0,0,0,0.12)':'rgba(255,255,255,0.25)';ctx.fillRect(0,0,W,H);
  }else{
    // 타일 없음 — 바다 격자(0.005°)만 밝게, 나머지(육지)는 회색
    ctx.fillStyle='#a9a9a9';ctx.fillRect(0,0,W,H);
    const m=RS.sea_mask;ctx.fillStyle=css.getPropertyValue('--card')||'#eee';
    const tl=toGeo(0,0,M),br=toGeo(W,H,M);
    for(const s of m.cells){const i=s.indexOf(',');const ix=+s.slice(0,i),iy=+s.slice(i+1);
      const lat=m.lat0+iy*m.cell_deg,lon=m.lon0+ix*m.cell_deg;
      if(lat>tl[0]||lat+m.cell_deg<br[0]||lon+m.cell_deg<tl[1]||lon>br[1])continue;
      const a=toScreen(lat+m.cell_deg,lon,M),b=toScreen(lat,lon+m.cell_deg,M);ctx.fillRect(a[0],a[1],b[0]-a[0]+0.6,b[1]-a[1]+0.6);}
    ctx.fillStyle=css.color;ctx.font='12px sans-serif';ctx.fillText('타일 서버 없음 — 육지 격자(회색)만 표시',8,H-8);
  }
}
function hasTruth(){return !!(RMD&&RMD.meta&&RMD.meta.has_truth);}
function judgeLabel(){return `${RS.judges[RM.judge]}${RM.judge==='rule'?'':' '+RM.version}`;}
function drawRiskMaps(){
  if(!RMD||!MAPS.L)return;
  const css=getComputedStyle(document.body),dk=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;
  const normalCol=dk?'#fff':'#000',truthOk=hasTruth();
  const sw=(bg,extra='')=>`<span class="rsw" style="background:${bg};border-radius:50%${extra}"></span>`;
  const selPart=RM.selShip?` · 선택 배 <b>${RM.selShip}</b> <a href="#" onclick="gotoTable();return false" title="아래 표가 이 배로 걸러져 있습니다">↓ 표</a> <a href="#" onclick="clearShip();return false">×</a>`:'';
  const n=clsCounts(RSHIPS);
  const unitNote=`<b>오탐·미탐 = 현재 필터 안 · 배 × ${RM.mode==='min'?RM.win+'분 창':(RM.hour==='all'?'선택 창(전체 합산)':'1h 시간대')}</b>(판정 1건↑ vs 정답 1건↑) — 📋 행 단위 F1 과 다름`;
  // ── 왼쪽: 격자(고른 층) + 모델 판정 배 점 4색 ──
  {
    const M=MAPS.L,ctx=M.ctx,key=RM.layer,grp=layerGroup(key),cells=sideCells('L');
    const dom=grp?layerDomain(cells,key):null;
    drawBackground(M);
    for(const c of cells){const [x,y,w,h]=cellRect(c,M);if(x+w<0||y+h<0||x>M.W||y>M.H)continue;
      const col=cellColor(c,key,grp,dom);
      ctx.fillStyle=col||'rgb(128,128,128)';ctx.globalAlpha=col?RM.alpha:THIN_ALPHA;ctx.fillRect(x,y,w,h);ctx.globalAlpha=1;
      if(RSEL&&RSEL.cells.has(c.ix+','+c.iy)){ctx.strokeStyle='#2a78d6';ctx.lineWidth=2;ctx.strokeRect(x+1,y+1,w-2,h-2);}
      if(RHOV===c.ix+','+c.iy){ctx.strokeStyle=css.color;ctx.lineWidth=2.5;ctx.strokeRect(x,y,w,h);}}
    drawShips(M);
    const legend=RQ('#rkLegL'),LY=layerInfo(key);
    if(legend){
      let extra='';
      if(key==='snr_low')extra=` — ${RS.settings.snr_note}`;
      if(key==='env_idx')extra=` — 문턱 X = ${RS.settings.resid_x_db} dB (SPOOF_POSITION_RSSI 룰과 같은 값)`;
      if(key==='impact')extra=' — 임시 가중치 H=3·M=2·L=1';
      if(key==='unknown'&&RM.judge!=='knn')extra=' — kNN 판정기일 때만';
      if(key==='pos_effect')extra=` — <b>전체 기간 고정</b>(창을 움직여도 안 변함) · 배 ${RMD.pos_effect_n_ships}척`;
      if(RM.mode==='min'&&grp&&key!=='pos_effect')extra+=' · <b>분 모드 = 배별 분 중앙값의 중앙값</b>';
      const K=filterKind();if(K)extra+=` · 갈래 <b>${K.attr}=${kindLabel(K.code,K.kind)}</b>${K.nonviol?' (<b>위반 아님</b> — 환경 지표·판정 불가. 위반 색이 아니라 "해당 갈래 배 비율")':''}`;
      extra+=realBadges(filterCodes());
      const scale=!grp?'격자 없음(배 점만)':(dom?`${sw(lerpColor(SCALE[grp][0],SCALE[grp][1],0),';border-radius:2px')}${LY.unit==='%'?rpct(grp==='L'&&!LY.higher_is_worse?dom[1]:dom[0]):rnum(grp==='L'&&!LY.higher_is_worse?dom[1]:dom[0],1)+' '+LY.unit}
            → ${sw(lerpColor(SCALE[grp][0],SCALE[grp][1],1),';border-radius:2px')}${LY.unit==='%'?rpct(grp==='L'&&!LY.higher_is_worse?dom[0]:dom[1]):rnum(grp==='L'&&!LY.higher_is_worse?dom[0]:dom[1],1)+' '+LY.unit} (진할수록 나쁨)`:'값 없음')
          +` · <span class="rsw" style="background:rgba(128,128,128,.45)"></span>표본 부족(배 &lt; ${RS.settings.min_ships})`;
      const ships=!RM.ships?'':(truthOk
        ?` · 배 점(정답 대비): ${sw(SHIP_COLORS.tp)}맞게 잡음 TP <b>${rfmt(n.tp)}</b> ${sw(SHIP_COLORS.fp)}오탐 FP <b>${rfmt(n.fp)}</b> ${sw(SHIP_COLORS.fn)}미탐 FN <b>${rfmt(n.fn)}</b> ${sw(normalCol)}맞게 정상 TN <b>${rfmt(n.tn)}</b>척 ${sw('transparent',';border:2px solid #999;width:8px;height:8px')}kNN Unknown${selPart}<br>${unitNote}`
        :` · 배 점: ${sw(SHIP_COLORS.pos)}위반 <b>${rfmt(n.pos)}</b> ${sw(normalCol)}정상 <b>${rfmt(n.neg)}</b>척 ${sw('transparent',';border:2px solid #999;width:8px;height:8px')}kNN Unknown (정답 없음 — 2색)${selPart}`);
      legend.innerHTML=`격자 ${grp?`<b>${LY.label}</b> (${LY.desc})`:'<b>없음</b>'}${extra} · 판정기 <b>${judgeLabel()}</b>${RM.filter!=='all'?' · 필터 <b>'+RM.filter+'</b>':''} · 진하기 ${RM.alpha.toFixed(2)}<br>${scale}${ships}`;
    }
  }
  // ── 오른쪽: 격자 없이 배경 + 정답 배 점(빨강/검정). 정답 없는 벌은 띠만 ──
  {
    const M=MAPS.R,ctx=M.ctx;
    drawBackground(M);
    if(truthOk)drawShips(M);
    else{ctx.fillStyle=dk?'rgba(0,0,0,.55)':'rgba(255,255,255,.75)';ctx.fillRect(0,M.H/2-22,M.W,44);ctx.fillStyle=css.color;ctx.font='bold 14px sans-serif';ctx.textAlign='center';
      ctx.fillText('정답 없음 — 왼쪽 지도만 (실해역은 시뮬레이터 정답지가 없습니다)',M.W/2,M.H/2+5);ctx.textAlign='start';}
    const legend=RQ('#rkLegR');
    if(legend){
      legend.innerHTML=truthOk
        ?`<b>정답지(생성 벌)</b> · 격자 없음${RM.filter!=='all'?' · 필터 <b>'+RM.filter+'</b>':''}${RM.mode==='min'?' · '+RM.win+'분 창':''}<br>`
          +(RM.ships?`배 점: ${sw(SHIP_COLORS.pos)}정답 위반 <b>${rfmt(n.tp+n.fn)}</b> ${sw(normalCol)}정답 정상 <b>${rfmt(n.fp+n.tn)}</b>척 (같은 필터 — 왼쪽과 같은 배 집합)${selPart}`:'배 점 꺼짐')
        :`<b>정답 없음 — 왼쪽 지도만.</b> 실해역은 시뮬레이터 정답지가 없어 오른쪽 배 점·격자를 그리지 않습니다(왼쪽 격자의 위반 묶음이 판정 결과를 보여 줍니다).`;
    }
  }
}
async function loadRiskMap(fit){
  try{
    RMD=await rget('/api/risk_map?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,hour:RM.hour,judge:RM.judge,version:RM.version,filter:RM.filter}));
  }catch(e){RQ('#rkBand').innerHTML=`<div class="band warn"><div class="w">집계 실패: ${e.message}</div></div>`;return;}
  RPOS=new Map(RMD.pos_cells.map(c=>[c.ix+','+c.iy,c.pos_effect]));
  riskBand();
  if(fit)fitBounds(denseBounds(RMD)||RMD.bounds,MAPS.L);
  drawRiskMaps();
}
let RPOS=new Map();                            // 'ix,iy' → 위치 효과(전체 기간 고정)
function posEffectOf(ix,iy){const v=RPOS.get(ix+','+iy);return v==null?null:v;}
// ── 배 점 (§2) ───────────────────────────────────────────────────────
async function loadShips(){
  RSHIPS=null;if(RM.mode==='min')return;
  try{const d=await rget('/api/risk_ships?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,hour:RM.hour,judge:RM.judge,version:RM.version,filter:RM.filter}));
    // 서버가 viol(판정)·truth(정답, 실해역은 null)·cls 를 준다 — cls 는 여기서도 같은 식으로 다시 매겨 둔다(A3 §1-3)
    RSHIPS=d.ships.map(s=>({...s,unk:s.unk!=null&&s.unk>=0.5,cls:shipClass(s.viol,s.truth)}));}catch(e){RSHIPS=null;}
  if(RM.selShip!=null&&RSHIPS&&RSHIPS.some(s=>s.mmsi===RM.selShip))selectShip(RM.selShip);
  drawRiskMaps();
}
// 배 점 — 왼쪽(M.side 'L') = 판정 vs 정답 4색(tp 빨강·fp 주황·fn 보라·tn 검정/흰, 정답 없으면 위반 빨강·정상 검정/흰) ·
// 오른쪽('R') = 정답 2색(정답 위반 빨강·정답 정상 검정/흰). kNN Unknown 회색 고리·선택 배 파란 고리·항적은 양쪽 같다(A3 §2-7·§2-8).
function drawShips(M){
  if(!RM.ships||!RSHIPS)return;const ctx=M.ctx,dk=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;
  const normal=dk?'#ffffff':'#000000',right=M.side==='R';
  if(RTRACK&&RTRACK.length>1&&RM.selShip!=null){ctx.beginPath();RTRACK.forEach((p,i)=>{const q=toScreen(p[0],p[1],M);if(i)ctx.lineTo(q[0],q[1]);else ctx.moveTo(q[0],q[1]);});
    ctx.strokeStyle='#2a78d6';ctx.lineWidth=2;ctx.globalAlpha=.9;ctx.stroke();ctx.globalAlpha=1;}
  // 정상(검정/흰) 점을 먼저, 색 점(TP·FP·FN / 위반)을 나중에 그려 색 점이 묻히지 않게
  const order=RSHIPS.slice().sort((a,b)=>{const ka=right?(a.truth?1:0):(a.cls==='tn'||a.cls==='neg'?0:1),kb=right?(b.truth?1:0):(b.cls==='tn'||b.cls==='neg'?0:1);return ka-kb;});
  for(const s of order){const q=toScreen(s.lat,s.lon,M);if(q[0]<-6||q[1]<-6||q[0]>M.W+6||q[1]>M.H+6)continue;
    const r=(s.mmsi===RM.selShip||s.mmsi===RHOVS)?5.5:3.5;
    const cls=s.cls||shipClass(s.viol,s.truth);
    const col=right?(s.truth?SHIP_COLORS.pos:normal):shipColor(cls,dk);
    const colored=col!==normal;
    ctx.beginPath();ctx.arc(q[0],q[1],r,0,Math.PI*2);ctx.fillStyle=col;ctx.fill();
    if(s.unk){ctx.strokeStyle='#999';ctx.lineWidth=1.8;ctx.stroke();}
    else{ctx.strokeStyle=colored?'rgba(0,0,0,.35)':(dk?'rgba(0,0,0,.6)':'rgba(255,255,255,.7)');ctx.lineWidth=0.8;ctx.stroke();}
    if(s.mmsi===RM.selShip){ctx.strokeStyle='#2a78d6';ctx.lineWidth=2;ctx.beginPath();ctx.arc(q[0],q[1],r+3,0,Math.PI*2);ctx.stroke();}}
}

// ── 칸 상세 ─────────────────────────────────────────────────────────
async function openCell(c){
  const box=RQ('#rkCell');
  if(RM.mode==='min'){RCELL=cellDetailFromMinutes(c.ix,c.iy);if(!RCELL){box.innerHTML='<p class="hint">창 안에 그 칸 행이 없습니다</p>';return;}renderCell(RCELL);return;}
  box.innerHTML='<p class="hint">불러오는 중…</p>';
  try{RCELL=await rget('/api/risk_cell?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,ix:c.ix,iy:c.iy,judge:RM.judge,version:RM.version,filter:RM.filter}));}
  catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;return;}
  renderCell(RCELL);
}
function renderCell(d){
  const box=RQ('#rkCell');
  // 시간별 SNR 중앙값 선 + 배 수 막대
  const W=520,H=170,L=40,Rm=40,T=10,B=28,n=d.hourly.length;
  const xs=i=>L+(n>1?i*(W-L-Rm)/(n-1):0);
  const snr=d.hourly.map(h=>h.snr_med).filter(v=>v!=null);const smin=Math.min(...snr,0),smax=Math.max(...snr,1);
  const nmax=Math.max(...d.hourly.map(h=>h.n_ships),1);
  const ys=v=>T+(H-T-B)*(1-(v-smin)/((smax-smin)||1)),yn=v=>H-B-(H-T-B)*v/nmax;
  const bw=Math.max(4,(W-L-Rm)/Math.max(n,1)*0.5);
  const bars=d.hourly.map((h,i)=>`<rect class="bar" x="${xs(i)-bw/2}" y="${yn(h.n_ships)}" width="${bw}" height="${H-B-yn(h.n_ships)}" opacity=".45"><title>${h.hour} 배 ${h.n_ships}척 (위반 ${h.n_viol}) · 행 ${h.n_rows}</title></rect>`).join('');
  const line=d.hourly.map((h,i)=>h.snr_med==null?'':`${i&&d.hourly[i-1].snr_med!=null?'L':'M'}${xs(i)},${ys(h.snr_med)}`).join(' ');
  const dots=d.hourly.map((h,i)=>h.snr_med==null?'':`<circle cx="${xs(i)}" cy="${ys(h.snr_med)}" r="3" fill="var(--no)"><title>${h.hour} SNR 중앙값 ${h.snr_med} dB</title></circle>`).join('');
  const xl=d.hourly.map((h,i)=>(n<=8||i%Math.ceil(n/8)===0)?`<text x="${xs(i)}" y="${H-10}" text-anchor="middle" class="sub">${h.label||h.hour.slice(11)+'시'}</text>`:'').join('');
  const svg1=`<svg viewBox="0 0 ${W} ${H}" role="img"><line class="axis" x1="${L}" y1="${T}" x2="${L}" y2="${H-B}"/><line class="axis" x1="${L}" y1="${H-B}" x2="${W-Rm}" y2="${H-B}"/>
    ${bars}<path d="${line}" fill="none" stroke="var(--no)" stroke-width="1.8"/>${dots}${xl}
    <text x="4" y="${T+10}" class="sub">SNR dB</text><text x="${W-Rm+4}" y="${T+10}" class="sub">배 수</text>
    <text x="4" y="${ys(smax)+4}" class="sub">${rnum(smax,0)}</text><text x="4" y="${ys(smin)+4}" class="sub">${rnum(smin,0)}</text><text x="${W-Rm+4}" y="${yn(nmax)+4}" class="sub">${nmax}</text></svg>`;
  // 잔차 분포
  const hc=d.resid_hist.counts,hm=Math.max(...hc,1),HW=520,HH=110,hb=(HW-L-10)/hc.length;
  const hbars=hc.map((v,i)=>`<rect class="bar" x="${L+i*hb}" y="${10+(HH-30)*(1-v/hm)}" width="${hb-1}" height="${(HH-30)*v/hm}"><title>${d.resid_hist.edges[i]}~${d.resid_hist.edges[i+1]} dB: ${v}척</title></rect>`).join('');
  const hx=[-30,-20,-10,0,10,20,30].map(v=>`<text x="${L+(v+30)/2*hb}" y="${HH-4}" text-anchor="middle" class="sub">${v}</text>`).join('');
  const zx=L+15*hb;
  const svg2=`<svg viewBox="0 0 ${HW} ${HH}" role="img">${hbars}<line x1="${zx}" y1="8" x2="${zx}" y2="${HH-18}" stroke="var(--no)" stroke-dasharray="3,3"/><line x1="${L+(30-RS.settings.resid_x_db)/2*hb}" y1="8" x2="${L+(30-RS.settings.resid_x_db)/2*hb}" y2="${HH-18}" stroke="var(--accent)" stroke-dasharray="2,2"/>${hx}<text x="4" y="18" class="sub">배 수</text></svg>`;
  const pc=Object.entries(d.per_code).filter(([c,v])=>v.ships>0).sort((a,b)=>b[1].ships-a[1].ships);
  const kindsOf=(c,v)=>v.kinds?Object.entries(v.kinds).map(([a,kk])=>Object.entries(kk).map(([kd,n])=>`<span class="pill ${(((RS.nonviol_kinds||{})[c]||[]).includes(kd))?'pending':'viol'}" title="${a} — ${kindLabel(c,kd)}">${kd} ${n}</span>`).join(' ')).join(' '):'';
  const pcT=pc.length?`<table class="cmp"><thead><tr><th>코드</th><th>위반 배</th><th>행</th><th>갈래(행)</th></tr></thead><tbody>${pc.map(([c,v])=>`<tr><td style="text-align:left">${c}${RS.codes.find(x=>x.code===c)?.provisional?' <span class="pill pending">잠정</span>':''}</td><td>${v.ships}</td><td>${rfmt(v.rows)}</td><td style="text-align:left">${kindsOf(c,v)}</td></tr>`).join('')}</tbody></table>`:'<p class="hint">이 필터·판정기로 위반 배 없음</p>';
  // SNR 잔차 분포(배별 중앙값) — RSSI 잔차 분포와 같은 양식
  const h2=d.snr_resid_hist||{counts:[],n:0},hm2=Math.max(...h2.counts,1);
  const hbars2=h2.counts.map((v,i)=>`<rect class="bar" x="${L+i*hb}" y="${10+(HH-30)*(1-v/hm2)}" width="${hb-1}" height="${(HH-30)*v/hm2}"><title>${d.resid_hist.edges[i]}~${d.resid_hist.edges[i+1]} dB: ${v}척</title></rect>`).join('');
  const svg3=h2.n?`<svg viewBox="0 0 ${HW} ${HH}" role="img">${hbars2}<line x1="${zx}" y1="8" x2="${zx}" y2="${HH-18}" stroke="var(--no)" stroke-dasharray="3,3"/>${d.pos_effect!=null?`<line x1="${L+(d.pos_effect+30)/2*hb}" y1="8" x2="${L+(d.pos_effect+30)/2*hb}" y2="${HH-18}" stroke="var(--accent)" stroke-dasharray="2,2"/>`:''}${hx}<text x="4" y="18" class="sub">배 수</text></svg>`:'<p class="hint">SNR 잔차 없음(표를 다시 만들면 생깁니다)</p>';
  const ships=d.ships.slice(0,60).map(s=>`<tr class="clickable" onclick="selectShip(${s.mmsi})"><td style="text-align:left"><b>${s.mmsi}</b></td><td>${rfmt(s.rows)}</td><td style="text-align:left;font-size:11px">${s.codes.join(', ')||'—'}</td><td>${rnum(s.snr_med,1)}</td><td>${rnum(s.resid_med,1)}</td><td>${rnum(s.snr_resid_med,1)}</td><td>${s.unknown==null?'–':rpct(s.unknown)}</td></tr>`).join('');
  box.innerHTML=`<div class="sum">칸 (${d.ix},${d.iy}) 중심 ${d.lat.toFixed(4)}, ${d.lon.toFixed(4)} · 배 <b>${d.n_ships}</b>척 · 행 ${rfmt(d.n_rows)} · 판정기 ${RS.judges[d.judge]} ${d.version} · 필터 ${RM.filter}${d.window?` · <b>${d.window}</b>`:''}${d.pos_effect!=null?` · 위치 효과 ${rnum(d.pos_effect,2)} dB(전체 기간)`:''}</div>
    <div class="mchart"><b>${d.window?'분별':'시간별'}</b> <span class="hint">선 = 배별 SNR 중앙값의 ${d.window?'분':'시간'} 중앙값 · 막대 = 배 수</span>${svg1}</div>
    <div class="mchart"><b>RSSI 잔차 분포</b> <span class="hint">배별 중앙값(dB, ±30 절단) · 점선 0 · 파란 점선 −${RS.settings.resid_x_db} dB (환경 지수 문턱) · ${d.resid_hist.n}척</span>${svg2}</div>
    <div class="mchart"><b>SNR 잔차 분포</b> <span class="hint">배별 중앙값(dB) · 점선 0 · 파란 점선 = 이 칸의 위치 효과 · ${h2.n}척</span>${svg3}</div>
    <b>코드별 위반 배 수</b>${pcT}
    <b>배 목록</b> <span class="hint">(위반 코드 많은 순, 최대 60척 · 클릭하면 그 배를 선택: 아래 표 거르기 + 항적)</span>
    <div class="tw"><table class="cmp"><thead><tr><th>mmsi</th><th>행</th><th>위반 코드</th><th>SNR 중앙</th><th>RSSI 잔차</th><th>SNR 잔차</th><th>Unknown</th></tr></thead><tbody>${ships}</tbody></table></div>`;
}
// 표를 그 배로 거르기만 한다 — 화면을 표로 내리지 않는다(2026-10-08 사용자: 배를 고른 뒤 메뉴를 바꿀 때마다
// loadShips→selectShip 이 다시 불려 표로 끌려 내려갔다). 표로 가고 싶으면 범례의 "↓ 표" 를 누른다.
function filterTableByMmsi(m){RT.mmsi=m;RT.cells=null;RT.hours=null;RT.page=1;loadRiskTable();}
function gotoTable(){const e=RQ('#rkTblCtl');if(e)e.scrollIntoView({behavior:'smooth'});}

// ── 산점도 ─────────────────────────────────────────────────────────
async function loadScatter(){
  const box=RQ('#rkScatter');if(!box)return;
  if(RM.mode==='min'){scatterFromWindow();drawScatter();return;}
  try{RSC=await rget('/api/risk_scatter?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,judge:RM.judge,version:RM.version,filter:RM.filter,layer_l:RM.layerL,layer_r:RM.layerR}));}
  catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;return;}
  drawScatter();
}
function scatterFromWindow(){                  // 분 모드 — 점 = 창 안 칸(브라우저 계산, 서버 요청 0)
  if(!RWIN){RSC={points:[],n_points:0};return;}
  const lab=minuteLabel();const pts=[];
  for(const c of RWIN.cells){const x=RM.layerL==='pos_effect'?posEffectOf(c.ix,c.iy):c[RM.layerL],y=c[RM.layerR];if(x==null||y==null)continue;
    pts.push({ix:c.ix,iy:c.iy,hour:lab,x,y,n_ships:c.n_ships,thin:c.thin});}
  RSC={points:pts,n_points:pts.length,window:lab};
}
function drawScatter(){
  const box=RQ('#rkScatter'),P=RSC.points.filter(p=>!p.thin),L=RS.layers_l[RM.layerL],R=RS.layers_r[RM.layerR];
  if(!box)return;
  // 축 선택(A3 §2-6): x = 잡음비 층, y = 위반 층 — 왼쪽 격자 선택기와 따로 바꿀 수 있다
  const axisSel=`<div class="rctl" style="margin:0 0 4px"><label>x <select onchange="RM.layerL=this.value;loadScatter()">${Object.entries(RS.layers_l).map(([k,v])=>`<option value="${k}" ${k===RM.layerL?'selected':''}>${v.label}</option>`).join('')}</select></label>
    <label>y <select onchange="RM.layerR=this.value;loadScatter()">${Object.entries(RS.layers_r).filter(([k])=>hasTruth()||!['fp','fn'].includes(k)).map(([k,v])=>`<option value="${k}" ${k===RM.layerR?'selected':''}>${v.label}</option>`).join('')}</select></label> <span class="hint">판정기 ${judgeLabel()}${RM.filter!=='all'?' · 필터 '+RM.filter:''}</span></div>`;
  if(!P.length){box.innerHTML=axisSel+`<p class="hint">표본 충분(배 ≥ ${RS.settings.min_ships})한 ${RSC.window?'창 안 칸':'칸×시간대'}이 없습니다.</p>`;return;}
  const W=560,H=360,ml=56,mr=14,mt=12,mb=40;
  const xs=P.map(p=>p.x),ys=P.map(p=>p.y);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(0,...ys),y1=Math.max(...ys,1e-9);
  const X=v=>ml+(W-ml-mr)*(v-x0)/((x1-x0)||1),Y=v=>mt+(H-mt-mb)*(1-(v-y0)/((y1-y0)||1));
  const pts=P.map(p=>{const sel=RSEL&&RSEL.cells.has(p.ix+','+p.iy)&&RSEL.hours.has(p.hour);
    return `<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="${Math.min(9,2+Math.sqrt(p.n_ships))}" fill="${sel?'var(--no)':'var(--accent)'}" opacity="${sel?.9:.45}"><title>칸 (${p.ix},${p.iy}) ${RSC.window?p.hour:p.hour+'시'} · 배 ${p.n_ships}척 · ${L.label} ${L.unit==='%'?rpct(p.x):rnum(p.x,2)} · ${R.label} ${R.unit==='%'?rpct(p.y):rnum(p.y,2)}</title></circle>`;}).join('');
  const fx=v=>L.unit==='%'?rpct(v):rnum(v,1),fy=v=>R.unit==='%'?rpct(v):rnum(v,2);
  const ticks=[0,.25,.5,.75,1].map(t=>`<text x="${X(x0+(x1-x0)*t)}" y="${H-mb+16}" text-anchor="middle" class="sub">${fx(x0+(x1-x0)*t)}</text><text x="${ml-6}" y="${Y(y0+(y1-y0)*t)+4}" text-anchor="end" class="sub">${fy(y0+(y1-y0)*t)}</text>`).join('');
  box.innerHTML=axisSel+`<div class="mchart"><svg id="rkScSvg" viewBox="0 0 ${W} ${H}" role="img" style="cursor:crosshair;user-select:none">
    <line class="axis" x1="${ml}" y1="${mt}" x2="${ml}" y2="${H-mb}"/><line class="axis" x1="${ml}" y1="${H-mb}" x2="${W-mr}" y2="${H-mb}"/>${ticks}${pts}
    <text x="${(ml+W-mr)/2}" y="${H-6}" text-anchor="middle">${L.label}${L.unit?' ('+L.unit+')':''}</text>
    <text transform="translate(12,${(mt+H-mb)/2}) rotate(-90)" text-anchor="middle">${R.label}${R.unit?' ('+R.unit+')':''}</text>
    <rect id="rkBrush" x="0" y="0" width="0" height="0" fill="var(--accent)" opacity=".15" stroke="var(--accent)"/></svg>
    <p class="hint">점 ${P.length}개(${RSC.window?'창 안 칸 · '+RSC.window:'칸×시간대'}, 배 ≥ ${RS.settings.min_ships}) · 점 크기 = 배 수${RSEL?` · <b>선택 ${RSEL.cells.size}칸 · ${RSEL.hours.size}시간대</b> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="clearSel()">선택 해제</button> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="exportSelCsv()">⬇ 선택 CSV(칸·시간대·배 수)</button> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="exportTableCsv()">⬇ 선택 배 목록 CSV(표 필터분)</button>`:''}</p></div>`;
  const svg=RQ('#rkScSvg'),br=RQ('#rkBrush');let s0=null;
  const pos=e=>{const r=svg.getBoundingClientRect();return[(e.clientX-r.left)*W/r.width,(e.clientY-r.top)*H/r.height];};
  svg.onmousedown=e=>{e.preventDefault();s0=pos(e);};
  svg.onmousemove=e=>{if(!s0)return;const p=pos(e);const x=Math.min(s0[0],p[0]),y=Math.min(s0[1],p[1]);
    br.setAttribute('x',x);br.setAttribute('y',y);br.setAttribute('width',Math.abs(p[0]-s0[0]));br.setAttribute('height',Math.abs(p[1]-s0[1]));};
  svg.onmouseup=e=>{if(!s0)return;const p=pos(e);const x0_=Math.min(s0[0],p[0]),x1_=Math.max(s0[0],p[0]),y0_=Math.min(s0[1],p[1]),y1_=Math.max(s0[1],p[1]);s0=null;
    if(x1_-x0_<4||y1_-y0_<4){br.setAttribute('width',0);return;}
    const cells=new Set(),hours=new Set();
    P.forEach(q=>{const sx=X(q.x),sy=Y(q.y);if(sx>=x0_&&sx<=x1_&&sy>=y0_&&sy<=y1_){cells.add(q.ix+','+q.iy);hours.add(q.hour);}});
    RSEL=cells.size?{cells,hours}:null;
    RT.cells=RSEL?[...cells].join(';'):null;RT.hours=(RSEL&&!RSC.window)?[...hours].map(h=>h.replace('T',' ')).join(','):null;RT.mmsi=null;RT.page=1;
    drawScatter();drawRiskMaps();loadRiskTable();};
  svg.onmouseleave=()=>{s0=null;};
}
function clearSel(){RSEL=null;RT.cells=null;RT.hours=null;RT.page=1;drawScatter();drawRiskMaps();loadRiskTable();}

// ── 내보내기 ───────────────────────────────────────────────────────
function riskCaption(){
  const m=RMD.meta;
  const when=RM.mode==='min'?`분 모드 ${minuteLabel()} (배별 분 중앙값의 중앙값)`:`${RM.date==='all'?'전체 날짜':RM.date} ${RM.hour==='all'?'전체 합산':RM.hour+'시'}`;
  const nships=RM.mode==='min'&&RWIN?RWIN.ships.length:RMD.n_ships;
  const LY=layerInfo(RM.layer),n=clsCounts(RSHIPS);
  const cls=!RM.ships?'':(hasTruth()?` · 배 점 4색(정답 대비, 배×창 단위 — 📋 행 단위 F1 과 다름): TP ${rfmt(n.tp)} · FP ${rfmt(n.fp)} · FN ${rfmt(n.fn)} · TN ${rfmt(n.tn)}척`:` · 배 점: 위반 ${rfmt(n.pos)} · 정상 ${rfmt(n.neg)}척(정답 없음)`);
  return `${RMD.label} · ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 수신소 ${RM.site} · 격자 ${RM.grid} km · ${when} · 왼쪽 격자 ${LY?LY.label:'없음'} · 왼쪽 판정기 ${judgeLabel()} · 오른쪽 ${hasTruth()?'정답(시뮬레이터)':'정답 없음'} · 필터 ${RM.filter} · 배 ${rfmt(nships)}척${cls} · 최소 배 ${RS.settings.min_ships} · 진하기 ${RM.alpha.toFixed(2)} · 커밋 ${m.commit||'?'} · ${new Date().toISOString().slice(0,16).replace('T',' ')}`;
}
function download(name,url){
  if(RM.shot){const d=RQ('#detail');const im=document.createElement('img');im.src=url;im.alt=name;im.style.maxWidth='100%';im.style.border='1px solid var(--line)';d.insertBefore(im,d.firstChild);return;}   // 헤드리스 캡처용
  const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();}
function exportMapsPng(){
  if(!RMD)return;const L=MAPS.L,R=MAPS.R,dpr=window.devicePixelRatio||1;
  const c=document.createElement('canvas');c.width=(L.W+R.W+30)*dpr;c.height=(L.H+92)*dpr;const x=c.getContext('2d');x.scale(dpr,dpr);
  const css=getComputedStyle(document.body),dk=window.matchMedia&&window.matchMedia('(prefers-color-scheme: dark)').matches;x.fillStyle=css.getPropertyValue('--bg')||'#fff';x.fillRect(0,0,c.width,c.height);
  const LY=layerInfo(RM.layer);
  x.fillStyle=css.color;x.font='bold 13px sans-serif';x.fillText(`모델 판정(${judgeLabel()}) — 격자 ${LY?LY.label:'없음'}`,10,18);x.fillText(hasTruth()?'정답(시뮬레이터) — 격자 없음':'정답 없음 — 왼쪽 지도만',L.W+30,18);
  try{x.drawImage(L.cv,10,26,L.W,L.H);x.drawImage(R.cv,L.W+30,26,R.W,R.H);}catch(e){alert('타일 이미지가 다른 출처라 PNG 로 담지 못했습니다(타일 서버 CORS). 타일 없이 다시 시도하세요.');return;}
  // 배 점 범례(4색 / 2색)를 그림에 직접 찍는다(A3 §2-11) — HTML 범례는 캔버스에 안 들어가므로
  if(RM.ships){const n=clsCounts(RSHIPS),normal=dk?'#fff':'#000';let px=14;const y=L.H+40;
    const items=hasTruth()?[[SHIP_COLORS.tp,`맞게 잡음 TP ${rfmt(n.tp)}`],[SHIP_COLORS.fp,`오탐 FP ${rfmt(n.fp)}`],[SHIP_COLORS.fn,`미탐 FN ${rfmt(n.fn)}`],[normal,`맞게 정상 TN ${rfmt(n.tn)}`]]:[[SHIP_COLORS.pos,`위반 ${rfmt(n.pos)}`],[normal,`정상 ${rfmt(n.neg)}`]];
    x.font='11px sans-serif';
    for(const [col,lab] of items){x.beginPath();x.arc(px,y-4,4.5,0,Math.PI*2);x.fillStyle=col;x.fill();x.strokeStyle='rgba(128,128,128,.8)';x.lineWidth=.8;x.stroke();x.fillStyle=css.color;x.fillText(lab,px+8,y);px+=x.measureText(lab).width+26;}
    if(hasTruth()){x.fillStyle=css.color;x.fillText('← 왼쪽 배 점(정답 대비) · 오른쪽 배 점 = 정답 위반 빨강/정상 검정·흰 · 단위 = 필터 안 배×창(📋 행 단위 F1 과 다름)',px,y);}}
  x.font='11px sans-serif';wrapText(x,riskCaption(),10,L.H+60,L.W+R.W+10,14);
  try{download(`risk_map_${RM.dataset}_${RM.grid}km_${RM.mode==='min'?'m'+RM.minute+'_w'+RM.win:RM.hour}.png`,c.toDataURL('image/png'));}
  catch(e){alert('PNG 저장 실패: '+e.message+' — 타일 서버가 CORS 를 허용하지 않으면 타일 없이 저장하세요.');}
}
function wrapText(x,t,x0,y0,w,lh){let line='',y=y0;for(const ch of t){if(x.measureText(line+ch).width>w){x.fillText(line,x0,y);line=ch;y+=lh;}else line+=ch;}x.fillText(line,x0,y);}
function exportScatterPng(){
  const svg=RQ('#rkScSvg');if(!svg)return;
  const css=getComputedStyle(document.body),W=560,H=400,dpr=2;
  let s=new XMLSerializer().serializeToString(svg);
  s=s.replace(/var\(--accent\)/g,'#2a78d6').replace(/var\(--no\)/g,'#b3452f').replace(/var\(--line\)/g,'#999').replace(/class="axis"/g,'stroke="#999"').replace(/class="sub"/g,'fill="#777" font-size="11"');
  s=s.replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" style="font-family:sans-serif;font-size:12px;fill:#222" ');
  const im=new Image();im.onload=()=>{const c=document.createElement('canvas');c.width=W*dpr;c.height=H*dpr;const x=c.getContext('2d');x.scale(dpr,dpr);
    x.fillStyle='#fff';x.fillRect(0,0,W,H);x.drawImage(im,0,0,W,360);x.fillStyle='#222';x.font='10px sans-serif';wrapText(x,riskCaption(),6,372,W-12,12);
    download(`risk_scatter_${RM.dataset}_${RM.layerL}_${RM.layerR}.png`,c.toDataURL('image/png'));};
  im.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(s);
}
function csvOf(rows,head){const esc=v=>v==null?'':/[",\n]/.test(String(v))?'"'+String(v).replace(/"/g,'""')+'"':String(v);
  return '﻿'+[head.map(esc).join(','),...rows.map(r=>r.map(esc).join(','))].join('\n');}
function exportCellsCsv(){
  if(!RMD)return;const g=RMD.grid,keys=['ix','iy','n_ships','n_rows','snr_med','snr_low','resid_med','env_idx','snr_resid_med','pos_effect','viol_rate','impact','unknown','fp','fn','truth_rate','thin'];
  const rows=curCells().map(c=>[c.ix,c.iy,(g.lat0+(c.iy+0.5)*g.dlat).toFixed(5),(g.lon0+(c.ix+0.5)*g.dlon).toFixed(5),...keys.slice(2).map(k=>k==='pos_effect'?posEffectOf(c.ix,c.iy):c[k])]);
  const blob=new Blob([csvOf(rows,['ix','iy','lat_center','lon_center',...keys.slice(2)])+'\n# '+riskCaption()],{type:'text/csv;charset=utf-8'});
  download(`risk_cells_${RM.dataset}_${RM.grid}km_${RM.mode==='min'?'m'+RM.minute+'_w'+RM.win:RM.hour}_${RM.judge}${RM.judge==='rule'?'':RM.version}.csv`,URL.createObjectURL(blob));
}
function exportSelCsv(){
  if(!RSEL||!RSC)return;const rows=RSC.points.filter(p=>RSEL.cells.has(p.ix+','+p.iy)&&RSEL.hours.has(p.hour)).map(p=>[p.ix,p.iy,p.hour,p.n_ships,p.x,p.y]);
  const blob=new Blob([csvOf(rows,['ix','iy','hour','n_ships',RM.layerL,RM.layerR])],{type:'text/csv;charset=utf-8'});download(`risk_selection_${RM.dataset}.csv`,URL.createObjectURL(blob));
}

// ── ML 결과 표 (§e) ─────────────────────────────────────────────────
function tableQuery(extra){
  return rq({dataset:RM.dataset,version:RM.version,judge:RT.judge,threat:RT.threat,code:RT.code,kind:RT.kind,p_min:RT.pmin,p_max:RT.pmax,date:RT.date,hour:RT.hour,grid:RM.grid,
    cell:RT.cells,hours:RT.hours,mmsi:RT.mmsi,diff_only:RT.diff,unreviewed_only:RT.unrev,sort:RT.sort,desc:RT.desc,page:RT.page,size:RT.size,...extra});
}
function exportTableCsv(){window.open('/api/risk_table?'+tableQuery({format:'csv',size:2000}),'_blank');}
async function loadRiskTable(){
  const ctl=RQ('#rkTblCtl'),box=RQ('#rkTbl');if(!ctl)return;
  const ds=RS.datasets[RM.dataset]||{};
  const opt=(list,cur)=>list.map(([k,l])=>`<option value="${k}" ${String(k)===String(cur)?'selected':''}>${l}</option>`).join('');
  ctl.innerHTML=`<div class="rctl">
    <label>판정기 <select onchange="RT.judge=this.value;RT.page=1;loadRiskTable()">${opt([['any','아무거나 양성'],['rule','룰'],['xgb','XGBoost'],['knn','kNN'],...(ds.has_truth?[['truth','정답']]:[])],RT.judge)}</select></label>
    <label>위협 <select onchange="RT.threat=this.value;RT.page=1;loadRiskTable()">${opt([['all','전체'],...RS.threats.filter(t=>t.codes.length).map(t=>['T'+t.rank,`${t.rank} ${t.title}`])],RT.threat)}</select></label>
    <label>코드 <select onchange="RT.code=this.value;RT.kind='all';RT.page=1;loadRiskTable()">${opt([['all','전체'],...RS.codes.map(c=>[c.code,c.code])],RT.code)}</select></label>
    <label>갈래 <select onchange="RT.kind=this.value;RT.page=1;loadRiskTable()" title="코드의 속성(kind). 환경성 유실·미상·대조 불가는 위반이 아니며 이 필터를 걸었을 때만 표에 나온다">${opt([['all','전체'],...(RT.code==='all'?[]:Object.entries(((ds.kinds||{})[RT.code])||{}).flatMap(([a,l])=>l.map(kd=>[`${a}=${kd}`,`${a} = ${kindLabel(RT.code,kd)}`])))],RT.kind)}</select></label>
    <label>XGB 확률 <input type="number" step="0.05" min="0" max="1" value="${RT.pmin}" placeholder="0" style="width:58px" onchange="RT.pmin=this.value;RT.page=1;loadRiskTable()">~<input type="number" step="0.05" min="0" max="1" value="${RT.pmax}" placeholder="1" style="width:58px" onchange="RT.pmax=this.value;RT.page=1;loadRiskTable()"></label>
    <label>날짜 <select onchange="RT.date=this.value;RT.page=1;loadRiskTable()">${opt([['all','전체'],...(ds.days||[]).map(d=>[d,d])],RT.date)}</select></label>
    <label>시간 <select onchange="RT.hour=this.value;RT.page=1;loadRiskTable()">${opt([['all','전체'],...Array.from({length:24},(_,i)=>[i,String(i).padStart(2,'0')+'시'])],RT.hour)}</select></label>
    <label><input type="checkbox" ${RT.diff?'checked':''} onchange="RT.diff=this.checked;RT.page=1;loadRiskTable()"> 룰과 ML 이 다른 것만</label>
    <label><input type="checkbox" ${RT.unrev?'checked':''} onchange="RT.unrev=this.checked;RT.page=1;loadRiskTable()"> 확인 안 한 것만</label>
    ${RT.mmsi?`<span class="pill pending">배 ${RT.mmsi} <a href="#" onclick="RT.mmsi=null;loadRiskTable();return false">×</a></span>`:''}
    ${RT.cells?`<span class="pill pending">산점도 선택 ${RT.cells.split(';').length}칸 <a href="#" onclick="clearSel();return false">×</a></span>`:''}
    <button class="mapbtn" onclick="exportTableCsv()">⬇ CSV (필터 적용분)</button>
  </div>`;
  box.innerHTML='<p class="hint">불러오는 중…</p>';
  try{RTD=await rget('/api/risk_table?'+tableQuery({}));}catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const cols=[['hour_s','시간대'],['mmsi','mmsi'],['code','코드'],['kind','갈래'],['threat','위협'],['impact','등급'],['rule','룰'],['xgb_p','XGB 확률'],['knn_p','kNN 투표'],['unk','Unknown'],...(RTD.has_truth?[['truth','정답']]:[]),['site_id','수신소'],['cell','칸'],['snr_med','SNR 중앙'],['resid_med','RSSI 잔차'],['snr_resid_med','SNR 잔차'],['n_rows','행'],['score','우선 처리 점수'],['review','확인']];
  const th=cols.map(([k,l])=>`<th ${['hour_s','mmsi','code','xgb_p','knn_p','snr_med','resid_med','snr_resid_med','n_rows','unk'].includes(k)?`class="clickable" onclick="RT.sort='${k}';RT.desc=RT.sort==='${k}'?!RT.desc:true;loadRiskTable()"`:''}>${l}${RT.sort===k?(RT.desc?' ▼':' ▲'):''}</th>`).join('');
  const yn=(v,p)=>v==null?'–':v?`<b style="color:var(--pos)">위반</b>${p!=null?' '+rnum(p,2):''}`:`<span class="hint">정상${p!=null?' '+rnum(p,2):''}</span>`;
  const rows=RTD.rows.map(r=>{const prov=RS.codes.find(c=>c.code===r.code)?.provisional;
    const key=`'${r.mmsi}','${r.code}','${r.hour_s}'`;
    const realNote=(RS.datasets[RM.dataset]||{}).real&&r.code==='SPOOF_BASE_STATION'&&String(r.kind||'').includes('VDO_NA')?' <span class="pill pending" title="VDO 없음 — 사칭 대조 불가(위반 아님)">대조 불가</span>':'';
    const roNote=ruleOnlyPill(r.code,RM.judge);
    return `<tr class="${r.review==='wrong'?'rv-wrong':r.review==='correct'?'rv-ok':''}${r.nonviol?' nonviol':''}"><td style="text-align:left">${r.hour_s}</td><td>${r.mmsi}</td><td style="text-align:left">${r.code}${prov?' <span class="pill pending">잠정</span>':''}${r.nonviol?' <span class="pill pending" title="위반 아닌 갈래(환경성 유실·미상·대조 불가)">위반 아님</span>':''}${realNote}${roNote}</td><td style="text-align:left;font-size:11px">${kindPill(r.code,r.kind)}${r.truth_kind&&r.truth_kind!==r.kind?` <span class="hint" title="정답 갈래">(정답 ${r.truth_kind})</span>`:''}</td><td>${r.threat??'–'}</td><td>${r.impact??'–'}</td>
      <td>${yn(r.rule)}</td><td>${yn(r.xgb,r.xgb_p)}</td><td>${yn(r.knn,r.knn_p)}</td><td>${rpct(r.unk)}</td>${RTD.has_truth?`<td>${yn(r.truth)}</td>`:''}<td>${r.site_id}</td><td>${r.cell||'–'}</td><td>${rnum(r.snr_med,1)}</td><td>${rnum(r.resid_med,1)}</td><td>${rnum(r.snr_resid_med,1)}</td><td>${rfmt(r.n_rows)}</td><td class="hint">2단계</td>
      <td style="text-align:left;white-space:nowrap">${r.review?`<b>${{correct:'맞음',wrong:'틀림',hold:'보류'}[r.review]}</b>${r.review_memo?' <span class="hint" title="${r.review_memo}">메모</span>':''} <a href="#" onclick="review(${key},'clear');return false">×</a>`:
        `<a href="#" onclick="review(${key},'correct');return false">맞음</a> · <a href="#" onclick="review(${key},'wrong');return false">틀림</a> · <a href="#" onclick="review(${key},'hold');return false">보류</a>`}</td></tr>`;}).join('');
  const pages=Math.max(1,Math.ceil(RTD.total/RT.size));
  box.innerHTML=`<p class="hint">${rfmt(RTD.total)}행 (확인 표시 ${rfmt(RTD.n_reviewed)}) · ${RTD.page}/${pages}쪽 · 확인 표시는 ${RS.review_file} 에 append-only 로 저장${RM.dataset!=='real'?' · <b>생성 벌의 확인 표시는 보고서 검증용이며 라벨 수정 근거가 아닙니다</b>':''} · "우선 처리 점수"는 2단계(승격 규칙) 자리</p>
    <div class="tw"><table class="cmp"><thead><tr>${th}</tr></thead><tbody>${rows||'<tr><td colspan="19" class="hint">해당 행 없음</td></tr>'}</tbody></table></div>
    <div class="btnrow"><button class="mapbtn" ${RT.page<=1?'disabled':''} onclick="RT.page--;loadRiskTable()">◀ 이전</button><button class="mapbtn" ${RT.page>=pages?'disabled':''} onclick="RT.page++;loadRiskTable()">다음 ▶</button>
      <select onchange="RT.size=+this.value;RT.page=1;loadRiskTable()">${[25,50,100,200].map(n=>`<option ${n===RT.size?'selected':''}>${n}</option>`).join('')}</select><span class="hint">행/쪽</span></div>`;
}
async function review(mmsi,code,hour,verdict){
  let memo='';
  if(verdict!=='clear'){memo=prompt(`${mmsi} · ${code} · ${hour} — ${ {correct:'맞음',wrong:'틀림',hold:'보류'}[verdict]} 메모(선택)`,'');if(memo===null)return;}
  const r=await fetch('/api/risk_review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({dataset:RM.dataset,mmsi:+mmsi,code,hour,verdict,memo,judge:RT.judge,version:RM.version})});
  if(!r.ok){alert('저장 실패: '+JSON.stringify((await r.json()).detail));return;}
  loadRiskTable();
}

// ── 분 모드 (§3, 2026-10-08 후속) — 배×분 요약표를 한 번 받아 브라우저가 창 안을 집계한다(서버 요청 0) ──
// 정의(코디네이터 결정 A): 배 값 = 그 배의 분 중앙값들의 중앙값(snr·잔차) · 위반 = 창 안 어느 분이든 필터 코드 비트가 켜짐 ·
// 영향 = 켜진 코드 최고 가중치의 최댓값 · Unknown = Σ knn_unk / Σ n_rows. 그다음 칸 값은 서버 risk.py cell_level 과 같은 정의.
// 서버 /api/risk_window 가 같은 요약표로 같은 식을 계산한다 — node 검사가 둘을 오차 0 으로 대조한다.
function minutesKey(){return RM.dataset+'|'+RM.site+'|'+RM.date;}
async function loadMinutes(){
  const key=minutesKey();if(RMIN&&RMIN.key===key)return RMIN;
  const band=RQ('#rkBand');if(band)band.innerHTML='<div class="band"><b>배×분 요약표 받는 중…</b> (데이터·수신소·날짜가 바뀔 때만 한 번)</div>';
  const t=performance.now();
  const r=await fetch('/api/risk_minutes?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date}));
  if(!r.ok){const e=await r.json().catch(()=>({}));throw new Error((e.detail&&e.detail.message)||e.detail||('HTTP '+r.status));}
  const txt=await r.text();const d=JSON.parse(txt);
  d.key=key;d.load_ms=performance.now()-t;d.bytes=txt.length;      // bytes = 푼 뒤 글자 수(전송 크기는 서버 로그·CHANGES)
  RMIN=d;return d;
}
async function enterMinuteMode(first){
  try{await loadMinutes();}catch(e){const b=RQ('#rkBand');if(b)b.innerHTML=`<div class="band warn"><div class="w">요약표 실패: ${e.message}</div></div>`;RM.mode='hour';renderRiskControls();return;}
  if(RM.minute==null||RM.minute>=RMIN.n_minutes)RM.minute=Math.floor(RMIN.n_minutes/2);
  renderRiskControls();
  redrawMinute();
  if(RM.sweep>0){const N=RM.sweep,m0=RM.minute;for(let i=1;i<=N;i++){setMinute(Math.max(0,Math.min(RMIN.n_minutes-1,m0+(i%2?i:-i))));}setMinute(m0);RM.sweep=0;}
}
function setMode(m){
  if(m===RM.mode)return;stopPlay();RM.mode=m;
  if(m==='min'){enterMinuteMode(false).then(()=>{loadScatter();});return;}
  RWIN=null;RSHIPS=null;RTRACK=null;renderRiskControls();loadRiskMap(false).then(()=>{loadShips();loadScatter();});
}
function judgeKey(){return RM.judge==='rule'?'rule':RM.judge==='truth'?'truth':RM.judge+'_'+RM.version;}
function filterCodes(){
  if(RM.filter==='all')return RS.codes.map(c=>c.code);
  if(/^T\d+$/.test(RM.filter)){const t=RS.threats.find(t=>'T'+t.rank===RM.filter);return t?t.codes:[];}
  const k=filterKind();if(k)return [k.code];
  return RM.filter.split(',').filter(Boolean);
}
// 속성(kind) 필터 — "CODE:속성=값" (2026-10-09 A2 (d)-11). 위반 아닌 갈래(ENV_LOSS·UNKNOWN·VDO_NA)는 nonviol=true
function filterKind(f){f=f===undefined?RM.filter:f;if(!f||f.indexOf(':')<0)return null;const [code,rest]=f.split(':');const i=rest.indexOf('=');if(i<0)return null;
  const attr=rest.slice(0,i),kind=rest.slice(i+1);return {code,attr,kind,nonviol:((RS.nonviol_kinds||{})[code]||[]).includes(kind)};}
function kindLabel(code,kind){const nv=((RS.nonviol_kinds||{})[code]||[]).includes(kind);const l=(RS.kind_labels||{})[kind];return (l?l+'('+kind+')':kind)+(nv?' — 위반 아님':'');}
function kindOptions(code){const ds=RS.datasets[RM.dataset]||{};const ks=(ds.kinds||{})[code]||{};const out=[];
  for(const [attr,list] of Object.entries(ks))for(const kd of list)out.push([`${code}:${attr}=${kd}`,`   ↳ ${attr} = ${kindLabel(code,kd)}`]);return out;}
// 갈래 알약 — 위반 갈래는 위반 색, 환경성 유실·미상·대조 불가는 중립 색(결정 문서 §2-1)
function kindPill(code,kindStr){if(!kindStr)return '';return String(kindStr).split(' · ').map(kv=>{const i=kv.indexOf('=');const kd=i<0?kv:kv.slice(i+1);const nv=((RS.nonviol_kinds||{})[code]||[]).includes(kd);
  return `<span class="pill ${nv?'pending':'viol'}" title="${kindLabel(code,kd)}">${kd}</span>`;}).join(' ');}
function lowerBound(a,v){let lo=0,hi=a.length;while(lo<hi){const m=(lo+hi)>>1;if(a[m]<v)lo=m+1;else hi=m;}return lo;}
function medianOf(a){if(!a.length)return null;a.sort((x,y)=>x-y);const n=a.length,h=n>>1;return n%2?a[h]:(a[h-1]+a[h])/2;}
function kahanMean(a){   // pandas group_mean 과 같은 보정 합(Kahan) — 서버와 마지막 비트까지 같게
  let s=0,c=0;for(const v of a){const y=v-c;const t=s+y;c=(t-s)-y;s=t;}return s/a.length;}
function aggWindowCells(m0,m1){
  const C=RMIN.columns,g=RMD.grid,minute=C.minute;
  const lo=lowerBound(minute,m0),hi=lowerBound(minute,m1);
  const jk=judgeKey(),J=C[jk],T=C.truth||null,U=RM.judge==='knn'?(C['knn_unk_'+RM.version]||null):null;
  if(!J)throw new Error('요약표에 판정기 '+jk+' 이 없습니다');
  const codesIdx=filterCodes().map(c=>RMIN.codes.indexOf(c)).filter(i=>i>=0);
  let bits=0;for(const i of codesIdx)bits|=(1<<i);
  const w=RMIN.impact_w;
  // 속성(kind) 필터 — 룰 kind 비트(krule_<속성>, ML 도 룰 것을 빌림) · 정답 판정기는 ktruth_<속성>. 서버 risk_window 와 같은 식
  const K=filterKind();const kb=K?(1<<(((RMIN.kinds||{})[K.code]||{})[K.attr]||[]).indexOf(K.kind)):0;
  const KR=K?(C['krule_'+K.attr]||null):null,KT=K?(C['ktruth_'+K.attr]||null):null;
  const KJ=K?(RM.judge==='truth'?KT:KR):null;
  const violOf=(j,ki)=>!K?((j&bits)!==0):(K.nonviol?((ki&kb)!==0):(((j&bits)!==0)&&((ki&kb)!==0)));
  const ships=new Map(),last=new Map();
  for(let i=lo;i<hi;i++){
    const lon=C.lon[i],lat=C.lat[i];const ix=Math.floor((lon-g.lon0)/g.dlon),iy=Math.floor((lat-g.lat0)/g.dlat);
    const mm=C.mmsi[i],key=ix+','+iy+','+mm;let s=ships.get(key);
    if(!s){s={ix,iy,mmsi:mm,n:0,snr:[],res:[],sres:[],viol:false,imp:0,truth:false,unk:0,bitsAll:0,kviol:false};ships.set(key,s);}
    s.n+=C.n_rows[i];
    if(C.snr_med[i]!=null)s.snr.push(C.snr_med[i]);if(C.rssi_resid_med[i]!=null)s.res.push(C.rssi_resid_med[i]);if(C.snr_resid_med[i]!=null)s.sres.push(C.snr_resid_med[i]);
    const j=J[i];s.bitsAll|=j;const vi=violOf(j,KJ?KJ[i]:0);if(vi)s.viol=true;
    if(!K||(vi&&!K.nonviol))for(const ci of codesIdx){if((j>>ci)&1){if(w[ci]>s.imp)s.imp=w[ci];}}
    if(T&&violOf(T[i],KT?KT[i]:0))s.truth=true;
    if(U)s.unk+=U[i];
    // 배 점용 — 창 안 마지막 분의 위치(행은 분 오름차순). 정답(truth 비트·갈래)도 같이 모은다(A3 §1-2: 배 점에 판정·정답 둘 다 보존)
    let L=last.get(mm);if(!L){L={mmsi:mm,n_rows:0,snr:[],res:[],sres:[],bits:0,tbits:0,unk:0,lat,lon,minute:minute[i],kviol:false,ktruth:false};last.set(mm,L);}
    L.lat=lat;L.lon=lon;L.minute=minute[i];L.n_rows+=C.n_rows[i];L.bits|=j;if(U)L.unk+=U[i];if(vi)L.kviol=true;
    if(T){L.tbits|=T[i];if(violOf(T[i],KT?KT[i]:0))L.ktruth=true;}
    if(C.snr_med[i]!=null)L.snr.push(C.snr_med[i]);if(C.rssi_resid_med[i]!=null)L.res.push(C.rssi_resid_med[i]);if(C.snr_resid_med[i]!=null)L.sres.push(C.snr_resid_med[i]);
  }
  const cells=new Map();
  for(const s of ships.values()){const k=s.ix+','+s.iy;let c=cells.get(k);if(!c){c={ix:s.ix,iy:s.iy,ships:[]};cells.set(k,c);}c.ships.push(s);}
  const thr=RS.settings.snr_threshold_db,X=RS.settings.resid_x_db,minShips=RS.settings.min_ships,hasT=!!T,knn=!!U;
  const out=[];
  for(const c of cells.values()){
    const S=c.ships,n=S.length;
    const snrm=S.map(s=>medianOf(s.snr)),resm=S.map(s=>medianOf(s.res)),sresm=S.map(s=>medianOf(s.sres));
    const resOk=resm.filter(v=>v!=null);
    const o={ix:c.ix,iy:c.iy,n_ships:n,n_rows:S.reduce((a,s)=>a+s.n,0),
      snr_med:medianOf(snrm.filter(v=>v!=null)),
      snr_low:thr==null?null:kahanMean(snrm.map(v=>(v!=null&&v<thr)?1:0)),       // NaN < 문턱 은 False(서버와 같게 분모에 들어간다)
      resid_med:medianOf(resOk.slice()),
      env_idx:resOk.length?kahanMean(resOk.map(v=>v<=-X?1:0)):null,
      viol_rate:kahanMean(S.map(s=>s.viol?1:0)),impact:kahanMean(S.map(s=>s.imp)),
      snr_resid_med:medianOf(sresm.filter(v=>v!=null))};
    if(knn)o.unknown=kahanMean(S.map(s=>s.unk/s.n));
    if(hasT){o.fp=kahanMean(S.map(s=>(s.viol&&!s.truth)?1:0));o.fn=kahanMean(S.map(s=>(s.truth&&!s.viol)?1:0));o.truth_rate=kahanMean(S.map(s=>s.truth?1:0));}
    o.thin=n<minShips;out.push(o);
  }
  const t0=new Date(RMIN.t0);
  const shipsOut=[...last.values()].map(L=>{const t=new Date(t0.getTime()+L.minute*60000);
    const viol=K?L.kviol:((L.bits&bits)!==0),truth=T?(K?L.ktruth:((L.tbits&bits)!==0)):null;
    return {mmsi:L.mmsi,lat:L.lat,lon:L.lon,t:String(t.getHours()).padStart(2,'0')+':'+String(t.getMinutes()).padStart(2,'0'),n_rows:L.n_rows,viol,
      codes:codesIdx.filter(ci=>(L.bits>>ci)&1).map(ci=>RMIN.codes[ci]),snr_med:medianOf(L.snr),resid_med:medianOf(L.res),snr_resid_med:medianOf(L.sres),
      truth,truth_codes:T?codesIdx.filter(ci=>(L.tbits>>ci)&1).map(ci=>RMIN.codes[ci]):null,cls:shipClass(viol,truth),
      unk:U?(L.unk/L.n_rows>=0.5):false,unk_rate:U?L.unk/L.n_rows:null};});
  return {cells:out,ships:shipsOut,m0,m1,n_rows:out.reduce((a,c)=>a+c.n_rows,0),n_ship_minutes:hi-lo};
}
function windowRange(){const lo=Math.floor(RM.win/2);return [RM.minute-lo,RM.minute-lo+RM.win];}
function aggWindow(){const [m0,m1]=windowRange();RWIN=aggWindowCells(m0,m1);RSHIPS=RWIN.ships;}
let _cellTimer=null;
function redrawMinute(){
  if(!RMIN||!RMD)return;
  const t=performance.now();
  aggWindow();drawRiskMaps();scatterFromWindow();drawScatter();
  const ms=performance.now()-t;RPERF.last=ms;RPERF.max=Math.max(RPERF.max,ms);RPERF.n++;
  const lab=RQ('#rkMinLab');if(lab)lab.textContent=minuteLabel();
  riskBand();
  if(RM.selShip!=null)RTRACK=trackFromMinutes(RM.selShip);
  if(RCELL&&RCELL.window){clearTimeout(_cellTimer);_cellTimer=setTimeout(()=>{const d=cellDetailFromMinutes(RCELL.ix,RCELL.iy);if(d){RCELL=d;renderCell(d);}},150);}
}
function setMinute(v){RM.minute=Math.max(0,Math.min(RMIN.n_minutes-1,+v));redrawMinute();}
function togglePlay(){if(RPLAY){stopPlay();return;}
  RPLAY=setInterval(()=>{if(RM.minute>=RMIN.n_minutes-1){stopPlay();return;}const sl=RQ('#rkMinSl');setMinute(RM.minute+1);if(sl)sl.value=RM.minute;},1000);
  const b=RQ('#rkPlay');if(b)b.textContent='⏸ 멈춤';}
function stopPlay(){if(RPLAY){clearInterval(RPLAY);RPLAY=null;}const b=RQ('#rkPlay');if(b)b.textContent='▶ 재생(1분/초)';}
function trackFromMinutes(mmsi){
  if(!RMIN)return null;const C=RMIN.columns,[m0,m1]=windowRange(),lo=lowerBound(C.minute,m0),hi=lowerBound(C.minute,m1),pts=[];
  for(let i=lo;i<hi;i++)if(C.mmsi[i]===mmsi)pts.push([C.lat[i],C.lon[i],String(C.minute[i])]);
  return pts;
}
function cellDetailFromMinutes(ix,iy){
  if(!RMIN||!RMD)return null;const C=RMIN.columns,g=RMD.grid,[m0,m1]=windowRange(),lo=lowerBound(C.minute,m0),hi=lowerBound(C.minute,m1);
  const jk=judgeKey(),J=C[jk],U=RM.judge==='knn'?(C['knn_unk_'+RM.version]||null):null;
  const codes=filterCodes(),codesIdx=codes.map(c=>RMIN.codes.indexOf(c));
  const K=filterKind();const kb=K?(1<<(((RMIN.kinds||{})[K.code]||{})[K.attr]||[]).indexOf(K.kind)):0;const KJ=K?(C[(RM.judge==='truth'?'ktruth_':'krule_')+K.attr]||null):null;
  const perMin=new Map(),ships=new Map();let n_rows=0;
  for(let i=lo;i<hi;i++){
    if(Math.floor((C.lon[i]-g.lon0)/g.dlon)!==ix||Math.floor((C.lat[i]-g.lat0)/g.dlat)!==iy)continue;
    const m=C.minute[i],mm=C.mmsi[i],j=J[i];n_rows+=C.n_rows[i];
    let P=perMin.get(m);if(!P){P={minute:m,snr:[],ships:new Set(),viol:new Set(),n_rows:0,sres:[]};perMin.set(m,P);}
    if(C.snr_med[i]!=null)P.snr.push(C.snr_med[i]);if(C.snr_resid_med[i]!=null)P.sres.push(C.snr_resid_med[i]);P.ships.add(mm);P.n_rows+=C.n_rows[i];
    let s=ships.get(mm);if(!s){s={mmsi:mm,rows:0,bits:0,snr:[],res:[],sres:[],unk:0};ships.set(mm,s);}
    s.rows+=C.n_rows[i];s.bits|=j;if(U)s.unk+=U[i];
    if(C.snr_med[i]!=null)s.snr.push(C.snr_med[i]);if(C.rssi_resid_med[i]!=null)s.res.push(C.rssi_resid_med[i]);if(C.snr_resid_med[i]!=null)s.sres.push(C.snr_resid_med[i]);
    const kok=!K||(((KJ?KJ[i]:0)&kb)!==0);
    if(K&&K.nonviol){if(kok){P.viol.add(mm);s.bits|=(1<<codesIdx[0]);}}
    else if(kok)for(const ci of codesIdx)if((j>>ci)&1)P.viol.add(mm);
    if(K&&!K.nonviol&&!kok)s.bits&=~(1<<codesIdx[0]);
  }
  if(!ships.size)return null;
  const t0=new Date(RMIN.t0);const lab=m=>{const t=new Date(t0.getTime()+m*60000);return String(t.getHours()).padStart(2,'0')+':'+String(t.getMinutes()).padStart(2,'0');};
  const hourly=[...perMin.values()].sort((a,b)=>a.minute-b.minute).map(P=>({hour:lab(P.minute),label:lab(P.minute),snr_med:medianOf(P.snr),n_ships:P.ships.size,n_viol:P.viol.size,n_rows:P.n_rows,snr_resid_med:medianOf(P.sres)}));
  const edges=Array.from({length:31},(_,i)=>-30+2*i);
  const hist=a=>{const c=new Array(30).fill(0);for(const v of a){const x=Math.max(-30,Math.min(30,v));c[Math.min(29,Math.floor((x+30)/2))]++;}return c;};
  const sl=[...ships.values()].map(s=>({mmsi:s.mmsi,rows:s.rows,codes:codesIdx.filter(ci=>(s.bits>>ci)&1).map(ci=>RMIN.codes[ci]),snr_med:medianOf(s.snr),resid_med:medianOf(s.res),snr_resid_med:medianOf(s.sres),unknown:U?s.unk/s.rows:null}));
  sl.sort((a,b)=>(b.codes.length-a.codes.length)||(b.rows-a.rows));
  const per_code={};for(const [k,ci] of codes.map((c,i)=>[c,codesIdx[i]])){const sh=sl.filter(s=>(ships.get(s.mmsi).bits>>ci)&1);per_code[k]={ships:sh.length,rows:sh.reduce((a,s)=>a+s.rows,0)};}
  const rm=sl.map(s=>s.resid_med).filter(v=>v!=null),sm=sl.map(s=>s.snr_resid_med).filter(v=>v!=null);
  return {ix,iy,grid:g,judge:RM.judge,version:RM.version,codes,lat:g.lat0+(iy+0.5)*g.dlat,lon:g.lon0+(ix+0.5)*g.dlon,n_rows,n_ships:sl.length,hourly,
    resid_hist:{edges,counts:hist(rm),n:rm.length},snr_resid_hist:{edges,counts:hist(sm),n:sm.length},per_code,ships:sl,window:minuteLabel(),pos_effect:posEffectOf(ix,iy)};
}

// ── 원인 나누기 (§4 (c)(d)) — 서버가 한 번 계산(/api/risk_cause), 여기서는 그린다 ─────────
async function loadCause(){
  const box=RQ('#rkCause');if(!box)return;
  try{RCAUSE=await rget('/api/risk_cause?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid}));}
  catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;RCAUSE=null;return;}
  drawCause();riskBand();
}
function causeHeadline(){
  if(!RCAUSE)return '';const sh=RCAUSE.shares[RM.causeX];if(!sh||sh.pos==null)return 'SNR 저하 분산: 계산 불가(표본 부족)';
  return `<b>SNR 저하 분산: 위치 ${(sh.pos*100).toFixed(1)}% · 혼잡 ${(sh.cong*100).toFixed(1)}% · 나머지 ${(sh.rest*100).toFixed(1)}%</b> (배×분 n=${rfmt(sh.n)} · x = ${RM.causeX==='site_ships'?'수신소 배 수':'반경 '+RCAUSE.near_km+' km 배 수'} · 격자 ${RM.grid} km)`;
}
function drawCause(){
  const box=RQ('#rkCause');if(!box||!RCAUSE)return;const D=RCAUSE,sh=D.shares[RM.causeX],xk=RM.causeX==='site_ships'?'x1':'x2';
  const xlab=RM.causeX==='site_ships'?'그 분에 수신소가 들은 배 수':`같은 분, 반경 ${D.near_km} km 안 배 수`;
  const tog=`<span class="viewbtns" style="margin:0"><button class="vb ${RM.causeX==='site_ships'?'on':''}" onclick="RM.causeX='site_ships';drawCause();riskBand()">수신소 배 수</button><button class="vb ${RM.causeX==='near_ships'?'on':''}" onclick="RM.causeX='near_ships';drawCause();riskBand()">반경 ${D.near_km} km 배 수</button></span>`;
  if(!sh||sh.pos==null){box.innerHTML=`<div class="sum">${causeHeadline()}</div>${tog}<p class="hint">${D.limit_note}</p>`;return;}
  // ① 산점도 + 구간별 중앙값 선·사분위 띠
  const W=560,H=300,ml=50,mr=14,mt=12,mb=40;const P=D.points,xs=P[xk],ys=P.r2;
  const xv=xs.filter(v=>v!=null),yv=ys.filter(v=>v!=null);
  const x0=Math.min(...xv),x1=Math.max(...xv);const yq=yv.slice().sort((a,b)=>a-b);const y0=yq[Math.floor(yq.length*0.01)],y1=yq[Math.floor(yq.length*0.99)];
  const X=v=>ml+(W-ml-mr)*(v-x0)/((x1-x0)||1),Y=v=>mt+(H-mt-mb)*(1-(Math.max(y0,Math.min(y1,v))-y0)/((y1-y0)||1));
  const pts=P.r2.map((y,i)=>xs[i]==null||y==null?'':`<circle cx="${X(xs[i]).toFixed(1)}" cy="${Y(y).toFixed(1)}" r="1.6" fill="var(--accent)" opacity=".18"/>`).join('');
  const B=sh.bins;const band=B.length>1?`<path d="M${B.map(b=>X(b.x_med).toFixed(1)+','+Y(b.q75).toFixed(1)).join(' L')} L${B.slice().reverse().map(b=>X(b.x_med).toFixed(1)+','+Y(b.q25).toFixed(1)).join(' L')} Z" fill="var(--no)" opacity=".18"/>`:'';
  const line=B.length?`<path d="M${B.map(b=>X(b.x_med).toFixed(1)+','+Y(b.med).toFixed(1)).join(' L')}" fill="none" stroke="var(--no)" stroke-width="2"/>`+B.map(b=>`<circle cx="${X(b.x_med).toFixed(1)}" cy="${Y(b.med).toFixed(1)}" r="3.5" fill="var(--no)"><title>배 ${b.x_min}~${b.x_max}척 (n=${b.n}) · r2 중앙 ${b.med.toFixed(2)} dB · 사분위 ${b.q25.toFixed(2)}~${b.q75.toFixed(2)}</title></circle>`).join(''):'';
  const ticks=[0,.25,.5,.75,1].map(t=>`<text x="${X(x0+(x1-x0)*t)}" y="${H-mb+16}" text-anchor="middle" class="sub">${Math.round(x0+(x1-x0)*t)}</text><text x="${ml-6}" y="${Y(y0+(y1-y0)*t)+4}" text-anchor="end" class="sub">${(y0+(y1-y0)*t).toFixed(0)}</text>`).join('');
  const zero=(y0<0&&y1>0)?`<line x1="${ml}" y1="${Y(0)}" x2="${W-mr}" y2="${Y(0)}" stroke="var(--line)" stroke-dasharray="3,3"/>`:'';
  const svg1=`<svg id="rkCauseSvg1" viewBox="0 0 ${W} ${H}" role="img"><line class="axis" x1="${ml}" y1="${mt}" x2="${ml}" y2="${H-mb}"/><line class="axis" x1="${ml}" y1="${H-mb}" x2="${W-mr}" y2="${H-mb}"/>${zero}${ticks}${pts}${band}${line}
    <text x="${(ml+W-mr)/2}" y="${H-6}" text-anchor="middle">${xlab}</text><text transform="translate(12,${(mt+H-mb)/2}) rotate(-90)" text-anchor="middle">r2 = SNR 잔차 − 위치 효과 (dB)</text></svg>`;
  // ② 시간대 선 — 수신소 배 수(왼쪽 축) · r2 10분 이동 중앙값(오른쪽 축)
  const S=D.series,n=S.minute.length,H2=180,mr2=44;
  const sv=S.ships.filter(v=>v!=null),smax=Math.max(1,...sv);const rv=S.r2_roll10.filter(v=>v!=null);const r0=Math.min(0,...rv),r1=Math.max(0,...rv,1e-9);
  const Xt=i=>ml+(W-ml-mr2)*(n>1?i/(n-1):0),Ys=v=>mt+(H2-mt-mb)*(1-v/smax),Yr=v=>mt+(H2-mt-mb)*(1-(v-r0)/((r1-r0)||1));
  const l1=S.ships.map((v,i)=>v==null?'':`${i&&S.ships[i-1]!=null?'L':'M'}${Xt(i).toFixed(1)},${Ys(v).toFixed(1)}`).join(' ');
  const l2=S.r2_roll10.map((v,i)=>v==null?'':`${i&&S.r2_roll10[i-1]!=null?'L':'M'}${Xt(i).toFixed(1)},${Yr(v).toFixed(1)}`).join(' ');
  const t0=new Date(D.t0);const tl=m=>{const t=new Date(t0.getTime()+m*60000);return String(t.getHours()).padStart(2,'0')+':'+String(t.getMinutes()).padStart(2,'0');};
  const xt=[0,.25,.5,.75,1].map(t=>{const i=Math.round((n-1)*t);return `<text x="${Xt(i)}" y="${H2-mb+16}" text-anchor="middle" class="sub">${tl(S.minute[i])}</text>`;}).join('');
  const cur=(RM.mode==='min'&&RM.minute!=null)?`<line x1="${Xt(RM.minute)}" y1="${mt}" x2="${Xt(RM.minute)}" y2="${H2-mb}" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="4,3"/>`:'';
  const svg2=`<svg id="rkCauseSvg2" viewBox="0 0 ${W} ${H2}" role="img"><line class="axis" x1="${ml}" y1="${mt}" x2="${ml}" y2="${H2-mb}"/><line class="axis" x1="${ml}" y1="${H2-mb}" x2="${W-mr2}" y2="${H2-mb}"/>
    ${(r0<0&&r1>0)?`<line x1="${ml}" y1="${Yr(0)}" x2="${W-mr2}" y2="${Yr(0)}" stroke="var(--line)" stroke-dasharray="3,3"/>`:''}
    <path d="${l1}" fill="none" stroke="var(--accent)" stroke-width="1.5"/><path d="${l2}" fill="none" stroke="var(--no)" stroke-width="1.8"/>${cur}${xt}
    <text x="4" y="${mt+10}" class="sub" fill="var(--accent)">배 수</text><text x="${ml-6}" y="${Ys(smax)+4}" text-anchor="end" class="sub">${smax}</text><text x="${ml-6}" y="${Ys(0)+4}" text-anchor="end" class="sub">0</text>
    <text x="${W-mr2+4}" y="${mt+10}" class="sub" fill="var(--no)">r2 dB</text><text x="${W-mr2+4}" y="${Yr(r1)+4}" class="sub">${r1.toFixed(1)}</text><text x="${W-mr2+4}" y="${Yr(r0)+4}" class="sub">${r0.toFixed(1)}</text>
    <text x="${(ml+W-mr2)/2}" y="${H2-6}" text-anchor="middle">시각(분) — 파란 선 = 수신소 배 수 · 붉은 선 = r2 중앙값(10분 이동)${cur?' · 점선 = 지금 창':''}</text></svg>`;
  const other=D.shares[RM.causeX==='site_ships'?'near_ships':'site_ships'];
  box.innerHTML=`<div class="sum">${causeHeadline()}<br><span class="hint">식: ${D.formula}${sh.raw&&(sh.raw.pos<0||sh.raw.cong<0)?' · 음수 몫은 0 으로 표시(raw '+Object.entries(sh.raw).map(([k,v])=>k+' '+(v*100).toFixed(1)+'%').join(' · ')+')':''}${other&&other.pos!=null?` · 다른 x 로는 혼잡 ${(other.cong*100).toFixed(1)}%`:''}</span></div>
    <div class="rctl">${tog}<button class="mapbtn" onclick="exportCausePng()">🖼 패널 PNG</button><button class="mapbtn" onclick="exportCauseCsv()">⬇ 구간별 CSV</button></div>
    <div class="mchart"><b>배 수 ↔ r2</b> <span class="hint">점 = 배×분 표본 ${rfmt(P.r2.length)}개(옅게) · 붉은 선 = 배 수 ${D.bins}구간(분위)별 중앙값 · 띠 = 사분위(25~75%) · y 는 1~99 백분위로 절단</span>${svg1}</div>
    <div class="mchart"><b>시간대</b>${svg2}</div>
    <p class="hint"><b>한계:</b> ${D.limit_note} · 배×분 ${rfmt(D.n_ship_minutes)}행 중 위치 효과가 없는(배 &lt; ${RS.settings.min_ships} 칸) ${rfmt(D.n_excluded_thin)}행 제외 · 위치 효과 = 전체 기간 칸 중앙값(격자 ${RM.grid} km) · 계산 ${D.seconds}s</p>`;
}
function exportCauseCsv(){
  if(!RCAUSE)return;const rows=[];
  for(const [k,sh] of Object.entries(RCAUSE.shares))for(const b of (sh.bins||[]))rows.push([k,b.bin,b.x_min,b.x_max,b.x_med,b.n,b.q25,b.med,b.q75]);
  const head=['x_kind','bin','x_min','x_max','x_med','n','r2_q25','r2_med','r2_q75'];
  const sh=RCAUSE.shares;const cap=`# ${RCAUSE.label} · 격자 ${RM.grid} km · 위치/혼잡/나머지(수신소 배 수) ${sh.site_ships.pos==null?'–':[sh.site_ships.pos,sh.site_ships.cong,sh.site_ships.rest].map(v=>(v*100).toFixed(1)+'%').join('/')} · (반경 ${RCAUSE.near_km} km) ${sh.near_ships.pos==null?'–':[sh.near_ships.pos,sh.near_ships.cong,sh.near_ships.rest].map(v=>(v*100).toFixed(1)+'%').join('/')} · n=${sh.site_ships.n} · 커밋 ${RCAUSE.meta.commit}`;
  const blob=new Blob([csvOf(rows,head)+'\n'+cap],{type:'text/csv;charset=utf-8'});download(`risk_cause_${RM.dataset}_${RM.grid}km.csv`,URL.createObjectURL(blob));
}
function exportCausePng(){
  const a=RQ('#rkCauseSvg1'),b=RQ('#rkCauseSvg2');if(!a||!b)return;
  const fix=svg=>{let s=new XMLSerializer().serializeToString(svg);
    s=s.replace(/var\(--accent\)/g,'#2a78d6').replace(/var\(--no\)/g,'#b3452f').replace(/var\(--line\)/g,'#999').replace(/class="axis"/g,'stroke="#999"').replace(/class="sub"/g,'fill="#777" font-size="11"');
    return s.replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" style="font-family:sans-serif;font-size:12px;fill:#222" ');};
  const W=560,H=300+180+60,dpr=2;const im1=new Image(),im2=new Image();let done=0;
  const fin=()=>{if(++done<2)return;const c=document.createElement('canvas');c.width=W*dpr;c.height=H*dpr;const x=c.getContext('2d');x.scale(dpr,dpr);x.fillStyle='#fff';x.fillRect(0,0,W,H);
    x.drawImage(im1,0,0,W,300);x.drawImage(im2,0,300,W,180);x.fillStyle='#222';x.font='10px sans-serif';
    wrapText(x,causeHeadline().replace(/<[^>]+>/g,'')+' · '+RCAUSE.label+' · '+RCAUSE.limit_note+' · 커밋 '+RCAUSE.meta.commit,6,492,W-12,12);
    download(`risk_cause_${RM.dataset}_${RM.grid}km_${RM.causeX}.png`,c.toDataURL('image/png'));};
  im1.onload=fin;im2.onload=fin;im1.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(fix(a));im2.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(fix(b));
}


// ── 📋 ML 결과 (위협 종별 집계, §f) ────────────────────────────────
// 2026-10-09: 기본 ds_015(평가) · 실해역 → 2026-10-28 A4: 기본 ds_024 → 2026-10-30 A6: 기본 ds_033(평가), ds_024·ds_015 는 비교용으로 남김
const RSM={dataset:RM.dataset,version:'G',model:'xgb'};let RSMD=null;
async function showSummary(){
  try{ if(!RS)RS=await rget('/api/risk_state'); }catch(e){RQ('#detail').innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const dsOpts=Object.entries(RS.datasets).map(([k,v])=>`<option value="${k}" ${k===RSM.dataset?'selected':''}>${v.label}</option>`).join('');
  RQ('#detail').innerHTML=`<h2>📋 ML 결과 — 위협 종별 집계</h2>
    <p class="hint">위협 1~5 × 영향등급 H/M/L 로 탐지 건수(행)·배 수·배 비율을 모읍니다. 생성 벌(ds_015)은 정답지로 위협별 정밀도·재현율·F1, 실해역은 <b>룰 일치율</b>(ML∧룰 ÷ ML∨룰)과 <b>수동 확인 대비</b>(지도 탭 표에서 맞음/틀림으로 표시한 것). 위협 배정이 "잠정"인 코드는 배지로 표시. 코드 15(2026-10-09 재정의) — 코드마다 속성(갈래) 행·배를 아래 코드별 표에 작은 글씨로. 환경성 유실·미상·대조 불가는 위반이 아닙니다.</p>
    <div class="rctl"><label>데이터 <select onchange="RSM.dataset=this.value;showSummary()">${dsOpts}</select></label>
      <label>버전 <select onchange="RSM.version=this.value;showSummary()"><option ${RSM.version==='G'?'selected':''}>G</option><option ${RSM.version==='R'?'selected':''}>R</option></select></label>
      <label>모델 <select onchange="RSM.model=this.value;showSummary()">${[['xgb','XGBoost'],['knn','kNN'],['rule','룰']].map(([k,l])=>`<option value="${k}" ${k===RSM.model?'selected':''}>${l}</option>`).join('')}</select></label>
      <button class="mapbtn" onclick="exportSummaryPng()">🖼 막대 PNG</button><button class="mapbtn" onclick="exportSummaryCsv()">⬇ CSV</button></div>
    <div id="rsBody"><p class="hint">불러오는 중…</p></div>`;
  const ds=RS.datasets[RSM.dataset];
  if(!(ds&&ds.ready)){RQ('#rsBody').innerHTML=`<div class="band warn"><div class="w">${ds?ds.label:RSM.dataset} 지도용 표가 아직 없습니다</div><pre class="cmds">${(ds&&ds.commands||[]).join('\n')}</pre></div>`;return;}
  try{RSMD=await rget('/api/risk_summary?'+rq(RSM));}catch(e){RQ('#rsBody').innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const S=RSMD,m=S.meta;
  const band=`<div class="band">${S.has_truth?'':'<b>정답 없음 — 룰/ML 판정만.</b> '}<b>${m.code_scheme||''}</b> · 데이터 <b>${S.label}</b> · 구간 ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 행 ${rfmt(S.n_rows)} · 선박 ${rfmt(S.n_ships)}척 · 모델 ${ {xgb:'XGBoost',knn:'kNN',rule:'룰'}[S.model]} ${S.model==='rule'?'':S.version}${S.knn_unknown_rate!=null?' · kNN Unknown '+rpct(S.knn_unknown_rate)+'(위반 아님으로 셈)':''} · 표 ${m.created} · 커밋 ${m.commit||'?'}</div>`;
  // 막대: 위협별 배 비율·배 수·행
  const items=S.threats.map(t=>({label:`위협 ${t.threat} (${t.impact})`,value:t.ship_rate,extra:`${t.title} · ${rfmt(t.ships)}척 · ${rfmt(t.rows)}행`}));
  const bars=_hbars(items,{unit:'%',fmtv:v=>v==null?'–':(v*100).toFixed(1),max:1});
  const trs=S.threats.map(t=>{const tr=t.truth,ra=t.rule_agree;
    return `<tr><td style="text-align:left"><b>위협 ${t.threat}</b> ${t.title}<br><span class="hint">${t.codes.map(c=>c+(RS.codes.find(x=>x.code===c)?.provisional?'(잠정)':'')).join(', ')}</span></td><td>${t.impact}</td><td>${rfmt(t.rows)}</td><td>${rfmt(t.ships)}</td><td>${rpct(t.ship_rate)}</td>
      ${S.has_truth?`<td>${rfmt(tr.n_true)}</td><td>${rpct(tr.precision)}</td><td>${rpct(tr.recall)}</td><td class="f1">${rpct(tr.f1)}</td><td class="hint">${rpct(t.truth_by_code_sum.f1)}</td>`:''}
      ${S.model!=='rule'?`<td>${rfmt(ra.both)}</td><td>${rpct(ra.jaccard)}</td><td>${rfmt(ra.ml_only)}</td><td>${rfmt(ra.rule_only)}</td>`:''}</tr>`;}).join('');
  const thead=`<tr><th style="text-align:left">위협</th><th>영향</th><th>탐지 행</th><th>배</th><th>배 비율</th>${S.has_truth?'<th>정답 행</th><th>정밀도</th><th>재현율</th><th>F1(위협 단위)</th><th title="위협 안 코드별 혼동표를 합산한 F1">F1(코드 합산)</th>':''}${S.model!=='rule'?'<th>ML∧룰</th><th>일치율(∧/∨)</th><th>ML 만</th><th>룰 만</th>':''}</tr>`;
  const kindLine=c=>(c.kinds&&c.kinds.length)?`<br><span class="hint">${c.kinds.map(k=>`<span class="pill ${k.nonviolation?'pending':'viol'}" title="${k.attr}${k.nonviolation?' — 위반 아님':''}">${k.kind}</span> ${rfmt(k.rows)}행·${k.ships}척`).join(' · ')}</span>`:'';
  const realBadge=c=>!m.real?'':(c.code==='SPOOF_BASE_STATION'?` <span class="pill pending" title="VDO 없음 — 정식 국 ${m.sbs_vdo_na?m.sbs_vdo_na.stations:'?'}곳 ${m.sbs_vdo_na?rfmt(m.sbs_vdo_na.rows):'?'}행">대조 불가</span>`:c.code==='SPOOF_POSITION_RSSI'&&m.pos_rssi_abs_path===false?' <span class="pill pending" title="(B) 국소 경로만 — 잠정">A 경로 미적용</span>':c.code==='UNAUTH_CONTROL_MSG'?' <span class="pill" title="VDO 없이 판정 가능 — 실해역도 판정">실해역 판정</span>':'');
  const crows=S.by_code.map(c=>`<tr><td style="text-align:left">${c.code}${c.provisional?' <span class="pill pending">잠정</span>':''}${realBadge(c)}${ruleOnlyPill(c.code,S.model,m.rule_only||{})}${kindLine(c)}</td><td>${c.threat??'–'}</td><td>${c.impact??'–'}</td><td>${rfmt(c.rows)}</td><td>${rfmt(c.ships)}</td>
    ${S.has_truth?`<td>${rfmt(c.truth.n_true)}</td><td>${rpct(c.truth.precision)}</td><td>${rpct(c.truth.recall)}</td><td class="f1">${rpct(c.truth.f1)}</td>`:''}
    ${S.model!=='rule'?`<td>${rfmt(c.rule_agree.rule_rows)}</td><td>${rfmt(c.rule_agree.both)}</td><td>${rpct(c.rule_agree.jaccard)}</td><td>${rfmt(c.rule_agree.ml_only)}</td><td>${rfmt(c.rule_agree.rule_only)}</td>`:''}</tr>`).join('');
  const rv=S.review;
  RQ('#rsBody').innerHTML=band+`<h2>위협별 탐지 배 비율 <span class="hint">(배 수 ÷ 전체 ${rfmt(S.n_ships)}척 · 막대 옆 = 배 수 · 행)</span></h2><div class="mchart" id="rsBars">${bars}</div>
    <h2>위협 × 영향등급</h2><div class="tw"><table class="cmp"><thead>${thead}</thead><tbody>${trs}</tbody></table></div>
    <p class="hint">${S.has_truth?'정밀도·재현율·F1 은 행 단위(수신소 1 VDM 1건). "위협 단위" = 위협 안 코드 중 하나라도 양성이면 양성으로 본 뒤 채점, "코드 합산" = 코드별 TP·FP·FN 을 더해 낸 F1.':'룰 일치율 = 같은 행을 ML 과 룰이 함께 위반이라 한 수 ÷ 둘 중 하나라도 위반이라 한 수.'}
    ${S.model!=='rule'?` <b>수동 확인 대비</b>: 확인 ${rv.n}건(맞음 ${rv.correct} · 틀림 ${rv.wrong} · 보류 ${rv.hold}) → 맞음 비율 ${rpct(rv.correct_rate)}${rv.n?'':' — 아직 확인 표시 없음(지도 탭 아래 표에서)'}`:''}</p>
    <h2>코드별</h2><div class="tw"><table class="cmp"><thead><tr><th style="text-align:left">코드</th><th>위협</th><th>영향</th><th>탐지 행</th><th>배</th>${S.has_truth?'<th>정답 행</th><th>정밀도</th><th>재현율</th><th>F1</th>':''}${S.model!=='rule'?'<th>룰 행</th><th>ML∧룰</th><th>일치율</th><th>ML 만</th><th>룰 만</th>':''}</tr></thead><tbody>${crows}</tbody></table></div>`;
}
function exportSummaryCsv(){
  if(!RSMD)return;const S=RSMD;
  const rows=S.by_code.map(c=>[c.code,c.threat,c.impact,c.provisional,c.rows,c.ships,c.truth?c.truth.n_true:'',c.truth?c.truth.precision:'',c.truth?c.truth.recall:'',c.truth?c.truth.f1:'',c.rule_agree?c.rule_agree.rule_rows:'',c.rule_agree?c.rule_agree.both:'',c.rule_agree?c.rule_agree.jaccard:'',c.rule_agree?c.rule_agree.ml_only:'',c.rule_agree?c.rule_agree.rule_only:'']);
  const blob=new Blob([csvOf(rows,['code','threat','impact','provisional','rows','ships','truth_rows','precision','recall','f1','rule_rows','ml_and_rule','jaccard','ml_only','rule_only'])+`\n# ${S.label} ${S.version} ${S.model} · 커밋 ${S.meta.commit}`],{type:'text/csv;charset=utf-8'});
  download(`risk_summary_${S.dataset}_${S.version}_${S.model}.csv`,URL.createObjectURL(blob));
}
function exportSummaryPng(){
  const svg=RQ('#rsBars svg');if(!svg)return;const S=RSMD;
  let s=new XMLSerializer().serializeToString(svg).replace(/class="bar now"/g,'fill="#b3452f"').replace(/class="bar"/g,'fill="#2a78d6"').replace(/class="axis"/g,'stroke="#999"').replace(/class="sub"/g,'fill="#777" font-size="11"');
  s=s.replace('<svg ','<svg xmlns="http://www.w3.org/2000/svg" style="font-family:sans-serif;font-size:12px;fill:#222" ');
  const vb=svg.getAttribute('viewBox').split(' ').map(Number),W=vb[2],H=vb[3]+40,dpr=2;
  const im=new Image();im.onload=()=>{const c=document.createElement('canvas');c.width=W*dpr;c.height=H*dpr;const x=c.getContext('2d');x.scale(dpr,dpr);x.fillStyle='#fff';x.fillRect(0,0,W,H);x.drawImage(im,0,0,W,vb[3]);
    x.fillStyle='#222';x.font='10px sans-serif';wrapText(x,`${S.label} · ${ {xgb:'XGBoost',knn:'kNN',rule:'룰'}[S.model]} ${S.model==='rule'?'':S.version} · 배 ${rfmt(S.n_ships)}척 · 행 ${rfmt(S.n_rows)} · 커밋 ${S.meta.commit}`,6,vb[3]+14,W-12,12);
    download(`risk_summary_${S.dataset}_${S.version}_${S.model}.png`,c.toDataURL('image/png'));};
  im.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(s);
}
