// 🌊 위험 해역 지도 · 📋 ML 결과 탭 (2026-10-08 지시서 §1 (d)~(f)) — 판정 콘솔 index.html 이 불러 쓴다.
// 외부 라이브러리 없음(사내망). 지도는 canvas 에 직접 그린다 — 웹 메르카토르 투영, 배경 타일은
// 서버가 /api/risk_state 로 알려 준 주소(.env.local AISINT_TILE_URL)에서만 가져오고, 타일이 없으면
// config/sea_mask.json 의 육지 칸을 회색으로 깐다. 두 지도는 같은 보기(중심·확대)를 공유한다.
'use strict';
const RQ=s=>document.querySelector(s);
const rfmt=n=>n==null?'–':Number(n).toLocaleString('ko-KR');
const rpct=v=>v==null?'–':(v*100).toFixed(1)+'%';
const rnum=(v,d=1)=>v==null?'–':Number(v).toFixed(d);
let RS=null;                                   // /api/risk_state
const RM={dataset:'ds_008',site:null,date:'all',grid:1,hour:'all',layerL:'snr_med',layerR:'viol_rate',judge:'rule',version:'G',filter:'all'};
let RMD=null, RSC=null, RCELL=null;            // 칸 집계 · 산점도 · 칸 상세
let RSEL=null;                                 // 산점도 영역 선택 {cells:Set('ix,iy'), hours:Set}
let RHOV=null;                                 // 마우스 올린 칸 'ix,iy'
const VIEW={lat:35.08,lon:129.05,z:11};
const MAPS={};                                 // side → {cv, ctx, W, H}
const TILES=new Map();                         // 타일 이미지 캐시
const RT={judge:'any',threat:'all',code:'all',pmin:'',pmax:'',date:'all',hour:'all',diff:false,unrev:false,sort:'hour_s',desc:true,page:1,size:50,mmsi:null,cells:null,hours:null};
let RTD=null;
// 주소 #risk?dataset=real · #summary?dataset=real — 처음 열 데이터 벌
{const q=new URLSearchParams((location.hash.split('?')[1])||'');const d=q.get('dataset');if(d){RM.dataset=d;}}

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
function cellColor(c,key,side,dom){
  if(c.thin)return null;
  const v=c[key];if(v==null||!dom)return null;
  let t=(v-dom[0])/((dom[1]-dom[0])||1);t=Math.max(0,Math.min(1,t));
  if(side==='L'&&!RS.layers_l[key].higher_is_worse)t=1-t;   // SNR·잔차: 낮을수록 나쁨 → 진하게
  return lerpColor(SCALE[side][0],SCALE[side][1],t);
}

// ── 탭 진입 ─────────────────────────────────────────────────────────
async function showRisk(){
  try{ if(!RS)RS=await rget('/api/risk_state'); }
  catch(e){RQ('#detail').innerHTML=`<p class="hint">위험 해역 상태를 읽지 못했습니다: ${e.message}</p>`;return;}
  const ds=RS.datasets[RM.dataset];
  if(ds&&ds.ready&&ds.sites&&RM.site==null)RM.site=ds.sites[0];
  RQ('#detail').innerHTML=`<h2>🌊 위험 해역 — 수신 상태 지도와 위반 지도를 나란히</h2>
    <p class="hint">왼쪽은 <b>수신 상태</b>(SNR·RSSI 잔차), 오른쪽은 <b>위반</b>(룰·XGBoost·kNN 판정). 같은 격자·같은 보기이고, 칸에 마우스를 올리면 양쪽 같은 칸이 강조됩니다.
    <b>집계는 배 단위</b> — 칸×시간대마다 "그 칸에 있었던 서로 다른 배 수"가 분모이고, 배 ${RS.settings.min_ships}척 미만 칸은 회색(표본 부족). 드래그=이동 · 휠=확대/축소 · 더블클릭=전체 보기 · 칸 클릭=상세.</p>
    <div id="rkCtl"></div><div id="rkBand"></div>
    <div class="rmaps">
      <div class="rmap"><div class="rmhead"><b>수신 상태</b> <span id="rkLegL" class="hint"></span></div><canvas id="rkCvL"></canvas></div>
      <div class="rmap"><div class="rmhead"><b>위반</b> <span id="rkLegR" class="hint"></span></div><canvas id="rkCvR"></canvas></div>
    </div>
    <div id="rkHover" class="hint" style="min-height:1.4em;margin:4px 0"></div>
    <div class="btnrow"><button class="mapbtn" onclick="exportMapsPng()">🖼 지도 두 장 PNG</button><button class="mapbtn" onclick="exportCellsCsv()">⬇ 칸 집계 CSV</button><button class="mapbtn" onclick="exportScatterPng()">🖼 산점도 PNG</button></div>
    <div class="rbelow">
      <div class="rsc"><h3>칸×시간대 산점도 <span class="hint">(점 = 칸×시간대 · x = 수신 상태 층 · y = 위반 층 · 영역 드래그 = 그 칸들 강조 + 아래 표 필터)</span></h3><div id="rkScatter"></div></div>
      <div class="rcell"><h3>칸 상세 <span class="hint">(지도에서 칸을 클릭)</span></h3><div id="rkCell"><p class="hint">칸을 클릭하면 시간별 SNR·배 수, 잔차 분포, 코드별 위반 배 수, 배 목록이 나옵니다.</p></div></div>
    </div>
    <h2 style="margin-top:18px">📄 ML 결과 표 <span class="hint">행 = 배 × 코드 × 시간대 (룰·XGB·kNN·정답 중 하나라도 양성인 것만)</span></h2>
    <div id="rkTblCtl"></div><div id="rkTbl"></div>`;
  renderRiskControls();
  if(!(ds&&ds.ready)){
    RQ('#rkBand').innerHTML=`<div class="band warn"><div class="w">${ds?ds.label:RM.dataset} 지도용 표가 아직 없습니다 — PowerShell 에서 저장소 폴더 기준으로 차례로:</div><pre class="cmds">${(ds&&ds.commands||[]).join('\n')}</pre></div>`;
    return;}
  initMaps();
  await loadRiskMap(true);
  loadScatter();
  loadRiskTable();
}

function renderRiskControls(){
  const dsOpts=Object.entries(RS.datasets).map(([k,v])=>`<option value="${k}" ${k===RM.dataset?'selected':''}>${v.label}${v.ready?'':' (표 없음)'}</option>`).join('');
  const ds=RS.datasets[RM.dataset]||{};
  const sites=(ds.sites||[1]).map(s=>`<option value="${s}" ${s===RM.site?'selected':''}>${s}</option>`).join('');
  const dates=['all',...(ds.days||[])].map(d=>`<option value="${d}" ${d===RM.date?'selected':''}>${d==='all'?'전체':d}</option>`).join('');
  const grids=RS.settings.grids_km.map(g=>`<option value="${g}" ${g===RM.grid?'selected':''}>${g} km</option>`).join('');
  const lL=Object.entries(RS.layers_l).map(([k,v])=>`<option value="${k}" ${k===RM.layerL?'selected':''}>${v.label}</option>`).join('');
  const lR=Object.entries(RS.layers_r).filter(([k])=>ds.has_truth||!['fp','fn'].includes(k)).map(([k,v])=>`<option value="${k}" ${k===RM.layerR?'selected':''}>${v.label}</option>`).join('');
  const judges=Object.entries(RS.judges).filter(([k])=>ds.has_truth||k!=='truth').map(([k,v])=>`<option value="${k}" ${k===RM.judge?'selected':''}>${v}</option>`).join('');
  const filt=[['all','전체'],...RS.threats.filter(t=>t.codes.length).map(t=>['T'+t.rank,`위협 ${t.rank} ${t.title} (${t.impact})`]),...RS.codes.map(c=>[c.code,c.code+(c.provisional?' ·잠정':'')])]
    .map(([k,l])=>`<option value="${k}" ${k===RM.filter?'selected':''}>${l}</option>`).join('');
  const hourOpts=['all',...Array.from({length:24},(_,i)=>i)].map(h=>`<option value="${h}" ${String(h)===String(RM.hour)?'selected':''}>${h==='all'?'전체 합산':String(h).padStart(2,'0')+'시'}</option>`).join('');
  RQ('#rkCtl').innerHTML=`<div class="rctl">
    <label>데이터 <select onchange="RM.dataset=this.value;RM.site=null;RSEL=null;RCELL=null;showRisk()">${dsOpts}</select></label>
    <label>수신소 <select onchange="RM.site=+this.value;reloadRisk()">${sites}</select></label>
    <label>날짜 <select onchange="RM.date=this.value;reloadRisk()">${dates}</select></label>
    <label>격자 <select onchange="RM.grid=+this.value;RSEL=null;reloadRisk()">${grids}</select></label>
    <label>시간대 <input type="range" min="-1" max="23" value="${RM.hour==='all'?-1:RM.hour}" oninput="setHour(this.value)" style="vertical-align:middle;width:140px"> <select id="rkHourSel" onchange="setHour(this.value==='all'?-1:this.value)">${hourOpts}</select></label>
    <label>왼쪽 층 <select onchange="RM.layerL=this.value;drawRiskMaps();loadScatter()">${lL}</select></label>
    <label>오른쪽 층 <select onchange="RM.layerR=this.value;drawRiskMaps();loadScatter()">${lR}</select></label>
    <label>판정기 <select onchange="RM.judge=this.value;reloadRisk()">${judges}</select></label>
    <label>버전 <select onchange="RM.version=this.value;reloadRisk()"><option ${RM.version==='G'?'selected':''}>G</option><option ${RM.version==='R'?'selected':''}>R</option></select></label>
    <label>필터 <select onchange="RM.filter=this.value;reloadRisk()">${filt}</select></label>
  </div>`;
}
function setHour(v){RM.hour=(+v<0)?'all':String(+v);const s=RQ('#rkHourSel');if(s)s.value=RM.hour;loadRiskMap(false);}
async function reloadRisk(){await loadRiskMap(false);loadScatter();loadRiskTable();}

function riskBand(){
  const m=RMD.meta, st=RMD.settings, ds=RS.datasets[RM.dataset];
  const note=m.real?`<b>정답 없음 — 룰/ML 판정만.</b>`:`<b>생성기 RSSI·SNR 은 거리+잡음만 — 수신 상태 지도가 평평한 것이 정상.</b>`;
  const tiles=tilesOn()?` · 타일 ${tileUrl().split('/styles/')[1]||tileUrl()}`:' · <span style="color:var(--no)">타일 서버 없음 — 육지 격자만 회색</span>';
  RQ('#rkBand').innerHTML=`<div class="band">${note} 데이터 <b>${RMD.label}</b> · 구간 ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 수신소 ${RM.site} · 행 ${rfmt(m.rows)}(위치 있는 행 ${rfmt(m.rows_with_pos)}) · 선박 ${rfmt(m.n_mmsi)}척(위치 ${rfmt(m.mmsi_with_pos)}) · 위치 조인율 ${rpct(m.latlon_rate_all)} (위치 메시지 ${rpct(m.latlon_rate_pos)})<br>
    표 만든 시각 ${m.created} · 커밋 ${m.commit||'?'} · 예측 G ${m.preds&&m.preds.G?m.preds.G.created:'없음'} / R ${m.preds&&m.preds.R?m.preds.R.created:'없음'}${tiles}<br>
    이번 보기: ${RM.date==='all'?'전체 날짜':RM.date} · ${RM.hour==='all'?'전체 합산':RM.hour+'시'} · 격자 ${RM.grid} km · 칸 ${rfmt(RMD.n_cells)}(표본 부족 ${rfmt(RMD.cells.filter(c=>c.thin).length)}) · 배 ${rfmt(RMD.n_ships)}척 · 행 ${rfmt(RMD.n_rows)} · 집계 ${RMD.seconds}s</div>`;
}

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
      const c=cellAt(p,M);const key=c?c.ix+','+c.iy:null;
      if(key!==RHOV){RHOV=key;drawRiskMaps();hoverText(c);}};
    cv.onmouseleave=()=>{drag=null;if(RHOV){RHOV=null;drawRiskMaps();hoverText(null);}};
    cv.onmouseup=()=>{drag=null;};
    cv.onwheel=e=>{e.preventDefault();const p=pos(e),g=toGeo(p[0],p[1],M);const nz=Math.max(6,Math.min(16,VIEW.z+(e.deltaY<0?0.25:-0.25)));
      VIEW.z=nz;const q=toScreen(g[0],g[1],M);
      VIEW.lon=x2lon(lon2x(VIEW.lon,nz)+(q[0]-p[0]),nz);VIEW.lat=y2lat(lat2y(VIEW.lat,nz)+(q[1]-p[1]),nz);drawRiskMaps();};
    cv.ondblclick=()=>{fitBounds(RMD&&(denseBounds(RMD)||RMD.bounds),M);drawRiskMaps();};
    cv.onclick=e=>{if(moved)return;const c=cellAt(pos(e),M);if(c)openCell(c);};
  }
}
function cellRect(c,M){
  const g=RMD.grid;const lat0=g.lat0+c.iy*g.dlat,lat1=lat0+g.dlat,lon0=g.lon0+c.ix*g.dlon,lon1=lon0+g.dlon;
  const a=toScreen(lat1,lon0,M),b=toScreen(lat0,lon1,M);return [a[0],a[1],b[0]-a[0],b[1]-a[1]];
}
function cellAt(p,M){
  if(!RMD)return null;const g=RMD.grid,[lat,lon]=toGeo(p[0],p[1],M);
  const ix=Math.floor((lon-g.lon0)/g.dlon),iy=Math.floor((lat-g.lat0)/g.dlat);
  return RMD.cells.find(c=>c.ix===ix&&c.iy===iy)||null;
}
function hoverText(c){
  const el=RQ('#rkHover');if(!el)return;
  if(!c){el.textContent='';return;}
  const L=RS.layers_l[RM.layerL],R=RS.layers_r[RM.layerR];
  const v=(k,u)=>u==='%'?rpct(c[k]):rnum(c[k],2)+(u?' '+u:'');
  el.innerHTML=`칸 (${c.ix},${c.iy}) · 배 <b>${c.n_ships}</b>척${c.thin?' <span style="color:var(--no)">표본 부족</span>':''} · 행 ${rfmt(c.n_rows)} · ${L.label} <b>${v(RM.layerL,L.unit)}</b> · ${R.label} <b>${v(RM.layerR,R.unit)}</b>`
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
function drawRiskMaps(){
  if(!RMD||!MAPS.L)return;
  const css=getComputedStyle(document.body);
  for(const side of ['L','R']){
    const M=MAPS[side],ctx=M.ctx,key=side==='L'?RM.layerL:RM.layerR;
    const dom=layerDomain(RMD.cells,key);
    drawBackground(M);
    for(const c of RMD.cells){const [x,y,w,h]=cellRect(c,M);if(x+w<0||y+h<0||x>M.W||y>M.H)continue;
      const col=cellColor(c,key,side,dom);
      ctx.fillStyle=col||'rgba(128,128,128,0.35)';ctx.globalAlpha=col?0.82:1;ctx.fillRect(x,y,w,h);ctx.globalAlpha=1;
      if(RSEL&&RSEL.cells.has(c.ix+','+c.iy)){ctx.strokeStyle='#2a78d6';ctx.lineWidth=2;ctx.strokeRect(x+1,y+1,w-2,h-2);}
      if(RHOV===c.ix+','+c.iy){ctx.strokeStyle=css.color;ctx.lineWidth=2.5;ctx.strokeRect(x,y,w,h);}}
    // 수신소 표시
    const sc=M.W/2;ctx.fillStyle=css.color;ctx.font='11px sans-serif';
    const legend=RQ('#rkLeg'+side),LY=side==='L'?RS.layers_l[key]:RS.layers_r[key];
    if(legend){
      let extra='';
      if(key==='snr_low')extra=` — ${RS.settings.snr_note}`;
      if(key==='env_idx')extra=` — 문턱 X = ${RS.settings.resid_x_db} dB (SPOOF_POSITION_RSSI 룰과 같은 값)`;
      if(key==='impact')extra=' — 임시 가중치 H=3·M=2·L=1';
      if(key==='unknown'&&RM.judge!=='knn')extra=' — kNN 판정기일 때만';
      legend.innerHTML=`${LY.label} (${LY.desc})${extra} · 판정기 ${RS.judges[RM.judge]} ${RM.version} · 필터 ${RM.filter}<br>`
        +(dom?`<span class="rsw" style="background:${lerpColor(SCALE[side][0],SCALE[side][1],0)}"></span>${LY.unit==='%'?rpct(side==='L'&&!LY.higher_is_worse?dom[1]:dom[0]):rnum(side==='L'&&!LY.higher_is_worse?dom[1]:dom[0],1)+' '+LY.unit}
            → <span class="rsw" style="background:${lerpColor(SCALE[side][0],SCALE[side][1],1)}"></span>${LY.unit==='%'?rpct(side==='L'&&!LY.higher_is_worse?dom[0]:dom[1]):rnum(side==='L'&&!LY.higher_is_worse?dom[0]:dom[1],1)+' '+LY.unit} (진할수록 나쁨)`:'값 없음')
        +` · <span class="rsw" style="background:rgba(128,128,128,.45)"></span>표본 부족(배 &lt; ${RS.settings.min_ships})`;
    }
  }
}
async function loadRiskMap(fit){
  try{
    RMD=await rget('/api/risk_map?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,hour:RM.hour,judge:RM.judge,version:RM.version,filter:RM.filter}));
  }catch(e){RQ('#rkBand').innerHTML=`<div class="band warn"><div class="w">집계 실패: ${e.message}</div></div>`;return;}
  riskBand();
  if(fit)fitBounds(denseBounds(RMD)||RMD.bounds,MAPS.L);
  drawRiskMaps();
}

// ── 칸 상세 ─────────────────────────────────────────────────────────
async function openCell(c){
  const box=RQ('#rkCell');box.innerHTML='<p class="hint">불러오는 중…</p>';
  try{RCELL=await rget('/api/risk_cell?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,ix:c.ix,iy:c.iy,judge:RM.judge,version:RM.version,filter:RM.filter}));}
  catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const d=RCELL;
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
  const xl=d.hourly.map((h,i)=>(n<=8||i%Math.ceil(n/8)===0)?`<text x="${xs(i)}" y="${H-10}" text-anchor="middle" class="sub">${h.hour.slice(11)}시</text>`:'').join('');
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
  const pcT=pc.length?`<table class="cmp"><thead><tr><th>코드</th><th>위반 배</th><th>행</th></tr></thead><tbody>${pc.map(([c,v])=>`<tr><td style="text-align:left">${c}${RS.codes.find(x=>x.code===c)?.provisional?' <span class="pill pending">잠정</span>':''}</td><td>${v.ships}</td><td>${rfmt(v.rows)}</td></tr>`).join('')}</tbody></table>`:'<p class="hint">이 필터·판정기로 위반 배 없음</p>';
  const ships=d.ships.slice(0,60).map(s=>`<tr class="clickable" onclick="filterTableByMmsi(${s.mmsi})"><td style="text-align:left"><b>${s.mmsi}</b></td><td>${rfmt(s.rows)}</td><td style="text-align:left;font-size:11px">${s.codes.join(', ')||'—'}</td><td>${rnum(s.snr_med,1)}</td><td>${rnum(s.resid_med,1)}</td><td>${s.unknown==null?'–':rpct(s.unknown)}</td></tr>`).join('');
  box.innerHTML=`<div class="sum">칸 (${d.ix},${d.iy}) 중심 ${d.lat.toFixed(4)}, ${d.lon.toFixed(4)} · 배 <b>${d.n_ships}</b>척 · 행 ${rfmt(d.n_rows)} · 판정기 ${RS.judges[d.judge]} ${d.version} · 필터 ${RM.filter}</div>
    <div class="mchart"><b>시간별</b> <span class="hint">선 = 배별 SNR 중앙값의 시간 중앙값 · 막대 = 배 수</span>${svg1}</div>
    <div class="mchart"><b>RSSI 잔차 분포</b> <span class="hint">배별 중앙값(dB, ±30 절단) · 점선 0 · 파란 점선 −${RS.settings.resid_x_db} dB (환경 지수 문턱) · ${d.resid_hist.n}척</span>${svg2}</div>
    <b>코드별 위반 배 수</b>${pcT}
    <b>배 목록</b> <span class="hint">(위반 코드 많은 순, 최대 60척 · 클릭하면 아래 표가 그 배로 걸러집니다)</span>
    <div class="tw"><table class="cmp"><thead><tr><th>mmsi</th><th>행</th><th>위반 코드</th><th>SNR 중앙</th><th>잔차 중앙</th><th>Unknown</th></tr></thead><tbody>${ships}</tbody></table></div>`;
}
function filterTableByMmsi(m){RT.mmsi=m;RT.cells=null;RT.hours=null;RT.page=1;loadRiskTable();RQ('#rkTblCtl').scrollIntoView({behavior:'smooth'});}

// ── 산점도 ─────────────────────────────────────────────────────────
async function loadScatter(){
  const box=RQ('#rkScatter');if(!box)return;
  try{RSC=await rget('/api/risk_scatter?'+rq({dataset:RM.dataset,site:RM.site,date:RM.date,grid:RM.grid,judge:RM.judge,version:RM.version,filter:RM.filter,layer_l:RM.layerL,layer_r:RM.layerR}));}
  catch(e){box.innerHTML=`<p class="hint">${e.message}</p>`;return;}
  drawScatter();
}
function drawScatter(){
  const box=RQ('#rkScatter'),P=RSC.points.filter(p=>!p.thin),L=RS.layers_l[RM.layerL],R=RS.layers_r[RM.layerR];
  if(!P.length){box.innerHTML='<p class="hint">표본 충분(배 ≥ 3)한 칸×시간대가 없습니다.</p>';return;}
  const W=560,H=360,ml=56,mr=14,mt=12,mb=40;
  const xs=P.map(p=>p.x),ys=P.map(p=>p.y);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(0,...ys),y1=Math.max(...ys,1e-9);
  const X=v=>ml+(W-ml-mr)*(v-x0)/((x1-x0)||1),Y=v=>mt+(H-mt-mb)*(1-(v-y0)/((y1-y0)||1));
  const pts=P.map(p=>{const sel=RSEL&&RSEL.cells.has(p.ix+','+p.iy)&&RSEL.hours.has(p.hour);
    return `<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="${Math.min(9,2+Math.sqrt(p.n_ships))}" fill="${sel?'var(--no)':'var(--accent)'}" opacity="${sel?.9:.45}"><title>칸 (${p.ix},${p.iy}) ${p.hour}시 · 배 ${p.n_ships}척 · ${L.label} ${L.unit==='%'?rpct(p.x):rnum(p.x,2)} · ${R.label} ${R.unit==='%'?rpct(p.y):rnum(p.y,2)}</title></circle>`;}).join('');
  const fx=v=>L.unit==='%'?rpct(v):rnum(v,1),fy=v=>R.unit==='%'?rpct(v):rnum(v,2);
  const ticks=[0,.25,.5,.75,1].map(t=>`<text x="${X(x0+(x1-x0)*t)}" y="${H-mb+16}" text-anchor="middle" class="sub">${fx(x0+(x1-x0)*t)}</text><text x="${ml-6}" y="${Y(y0+(y1-y0)*t)+4}" text-anchor="end" class="sub">${fy(y0+(y1-y0)*t)}</text>`).join('');
  box.innerHTML=`<div class="mchart"><svg id="rkScSvg" viewBox="0 0 ${W} ${H}" role="img" style="cursor:crosshair;user-select:none">
    <line class="axis" x1="${ml}" y1="${mt}" x2="${ml}" y2="${H-mb}"/><line class="axis" x1="${ml}" y1="${H-mb}" x2="${W-mr}" y2="${H-mb}"/>${ticks}${pts}
    <text x="${(ml+W-mr)/2}" y="${H-6}" text-anchor="middle">${L.label}${L.unit?' ('+L.unit+')':''}</text>
    <text transform="translate(12,${(mt+H-mb)/2}) rotate(-90)" text-anchor="middle">${R.label}${R.unit?' ('+R.unit+')':''}</text>
    <rect id="rkBrush" x="0" y="0" width="0" height="0" fill="var(--accent)" opacity=".15" stroke="var(--accent)"/></svg>
    <p class="hint">점 ${P.length}개(칸×시간대, 배 ≥ ${RS.settings.min_ships}) · 점 크기 = 배 수${RSEL?` · <b>선택 ${RSEL.cells.size}칸 · ${RSEL.hours.size}시간대</b> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="clearSel()">선택 해제</button> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="exportSelCsv()">⬇ 선택 CSV(칸·시간대·배 수)</button> <button class="mapbtn" style="padding:1px 8px;font-size:11px" onclick="exportTableCsv()">⬇ 선택 배 목록 CSV(표 필터분)</button>`:''}</p></div>`;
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
    RT.cells=RSEL?[...cells].join(';'):null;RT.hours=RSEL?[...hours].map(h=>h.replace('T',' ')).join(','):null;RT.mmsi=null;RT.page=1;
    drawScatter();drawRiskMaps();loadRiskTable();};
  svg.onmouseleave=()=>{s0=null;};
}
function clearSel(){RSEL=null;RT.cells=null;RT.hours=null;RT.page=1;drawScatter();drawRiskMaps();loadRiskTable();}

// ── 내보내기 ───────────────────────────────────────────────────────
function riskCaption(){
  const m=RMD.meta;
  return `${RMD.label} · ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 수신소 ${RM.site} · 격자 ${RM.grid} km · ${RM.date==='all'?'전체 날짜':RM.date} ${RM.hour==='all'?'전체 합산':RM.hour+'시'} · 왼쪽 ${RS.layers_l[RM.layerL].label} / 오른쪽 ${RS.layers_r[RM.layerR].label} (${RS.judges[RM.judge]} ${RM.version}, 필터 ${RM.filter}) · 배 ${rfmt(RMD.n_ships)}척 · 최소 배 ${RS.settings.min_ships} · 커밋 ${m.commit||'?'} · ${new Date().toISOString().slice(0,16).replace('T',' ')}`;
}
function download(name,url){const a=document.createElement('a');a.href=url;a.download=name;document.body.appendChild(a);a.click();a.remove();}
function exportMapsPng(){
  if(!RMD)return;const L=MAPS.L,R=MAPS.R,dpr=window.devicePixelRatio||1;
  const c=document.createElement('canvas');c.width=(L.W+R.W+30)*dpr;c.height=(L.H+70)*dpr;const x=c.getContext('2d');x.scale(dpr,dpr);
  const css=getComputedStyle(document.body);x.fillStyle=css.getPropertyValue('--bg')||'#fff';x.fillRect(0,0,c.width,c.height);
  x.fillStyle=css.color;x.font='bold 13px sans-serif';x.fillText('수신 상태 — '+RS.layers_l[RM.layerL].label,10,18);x.fillText('위반 — '+RS.layers_r[RM.layerR].label,L.W+30,18);
  try{x.drawImage(L.cv,10,26,L.W,L.H);x.drawImage(R.cv,L.W+30,26,R.W,R.H);}catch(e){alert('타일 이미지가 다른 출처라 PNG 로 담지 못했습니다(타일 서버 CORS). 타일 없이 다시 시도하세요.');return;}
  x.font='11px sans-serif';wrapText(x,riskCaption(),10,L.H+44,L.W+R.W+10,14);
  try{download(`risk_map_${RM.dataset}_${RM.grid}km_${RM.hour}.png`,c.toDataURL('image/png'));}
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
  if(!RMD)return;const g=RMD.grid,keys=['ix','iy','n_ships','n_rows','snr_med','snr_low','resid_med','env_idx','viol_rate','impact','unknown','fp','fn','truth_rate','thin'];
  const rows=RMD.cells.map(c=>[c.ix,c.iy,(g.lat0+(c.iy+0.5)*g.dlat).toFixed(5),(g.lon0+(c.ix+0.5)*g.dlon).toFixed(5),...keys.slice(2).map(k=>c[k])]);
  const blob=new Blob([csvOf(rows,['ix','iy','lat_center','lon_center',...keys.slice(2)])+'\n# '+riskCaption()],{type:'text/csv;charset=utf-8'});
  download(`risk_cells_${RM.dataset}_${RM.grid}km_${RM.hour}_${RM.judge}${RM.version}.csv`,URL.createObjectURL(blob));
}
function exportSelCsv(){
  if(!RSEL||!RSC)return;const rows=RSC.points.filter(p=>RSEL.cells.has(p.ix+','+p.iy)&&RSEL.hours.has(p.hour)).map(p=>[p.ix,p.iy,p.hour,p.n_ships,p.x,p.y]);
  const blob=new Blob([csvOf(rows,['ix','iy','hour','n_ships',RM.layerL,RM.layerR])],{type:'text/csv;charset=utf-8'});download(`risk_selection_${RM.dataset}.csv`,URL.createObjectURL(blob));
}

// ── ML 결과 표 (§e) ─────────────────────────────────────────────────
function tableQuery(extra){
  return rq({dataset:RM.dataset,version:RM.version,judge:RT.judge,threat:RT.threat,code:RT.code,p_min:RT.pmin,p_max:RT.pmax,date:RT.date,hour:RT.hour,grid:RM.grid,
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
    <label>코드 <select onchange="RT.code=this.value;RT.page=1;loadRiskTable()">${opt([['all','전체'],...RS.codes.map(c=>[c.code,c.code])],RT.code)}</select></label>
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
  const cols=[['hour_s','시간대'],['mmsi','mmsi'],['code','코드'],['threat','위협'],['impact','등급'],['rule','룰'],['xgb_p','XGB 확률'],['knn_p','kNN 투표'],['unk','Unknown'],...(RTD.has_truth?[['truth','정답']]:[]),['site_id','수신소'],['cell','칸'],['snr_med','SNR 중앙'],['resid_med','잔차 중앙'],['n_rows','행'],['score','우선 처리 점수'],['review','확인']];
  const th=cols.map(([k,l])=>`<th ${['hour_s','mmsi','code','xgb_p','knn_p','snr_med','resid_med','n_rows','unk'].includes(k)?`class="clickable" onclick="RT.sort='${k}';RT.desc=RT.sort==='${k}'?!RT.desc:true;loadRiskTable()"`:''}>${l}${RT.sort===k?(RT.desc?' ▼':' ▲'):''}</th>`).join('');
  const yn=(v,p)=>v==null?'–':v?`<b style="color:var(--pos)">위반</b>${p!=null?' '+rnum(p,2):''}`:`<span class="hint">정상${p!=null?' '+rnum(p,2):''}</span>`;
  const rows=RTD.rows.map(r=>{const prov=RS.codes.find(c=>c.code===r.code)?.provisional;
    const key=`'${r.mmsi}','${r.code}','${r.hour_s}'`;
    return `<tr class="${r.review==='wrong'?'rv-wrong':r.review==='correct'?'rv-ok':''}"><td style="text-align:left">${r.hour_s}</td><td>${r.mmsi}</td><td style="text-align:left">${r.code}${prov?' <span class="pill pending">잠정</span>':''}</td><td>${r.threat??'–'}</td><td>${r.impact??'–'}</td>
      <td>${yn(r.rule)}</td><td>${yn(r.xgb,r.xgb_p)}</td><td>${yn(r.knn,r.knn_p)}</td><td>${rpct(r.unk)}</td>${RTD.has_truth?`<td>${yn(r.truth)}</td>`:''}<td>${r.site_id}</td><td>${r.cell||'–'}</td><td>${rnum(r.snr_med,1)}</td><td>${rnum(r.resid_med,1)}</td><td>${rfmt(r.n_rows)}</td><td class="hint">2단계</td>
      <td style="text-align:left;white-space:nowrap">${r.review?`<b>${{correct:'맞음',wrong:'틀림',hold:'보류'}[r.review]}</b>${r.review_memo?' <span class="hint" title="${r.review_memo}">메모</span>':''} <a href="#" onclick="review(${key},'clear');return false">×</a>`:
        `<a href="#" onclick="review(${key},'correct');return false">맞음</a> · <a href="#" onclick="review(${key},'wrong');return false">틀림</a> · <a href="#" onclick="review(${key},'hold');return false">보류</a>`}</td></tr>`;}).join('');
  const pages=Math.max(1,Math.ceil(RTD.total/RT.size));
  box.innerHTML=`<p class="hint">${rfmt(RTD.total)}행 (확인 표시 ${rfmt(RTD.n_reviewed)}) · ${RTD.page}/${pages}쪽 · 확인 표시는 ${RS.review_file} 에 append-only 로 저장${RM.dataset==='ds_008'?' · <b>ds_008 의 확인 표시는 보고서 검증용이며 라벨 수정 근거가 아닙니다</b>':''} · "우선 처리 점수"는 2단계(승격 규칙) 자리</p>
    <div class="tw"><table class="cmp"><thead><tr>${th}</tr></thead><tbody>${rows||'<tr><td colspan="17" class="hint">해당 행 없음</td></tr>'}</tbody></table></div>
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

// ── 📋 ML 결과 (위협 종별 집계, §f) ────────────────────────────────
const RSM={dataset:RM.dataset,version:'G',model:'xgb'};let RSMD=null;
async function showSummary(){
  try{ if(!RS)RS=await rget('/api/risk_state'); }catch(e){RQ('#detail').innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const dsOpts=Object.entries(RS.datasets).map(([k,v])=>`<option value="${k}" ${k===RSM.dataset?'selected':''}>${v.label}</option>`).join('');
  RQ('#detail').innerHTML=`<h2>📋 ML 결과 — 위협 종별 집계</h2>
    <p class="hint">위협 1~5 × 영향등급 H/M/L 로 탐지 건수(행)·배 수·배 비율을 모읍니다. ds_008 은 정답지로 위협별 정밀도·재현율·F1, 실해역은 <b>룰 일치율</b>(ML∧룰 ÷ ML∨룰)과 <b>수동 확인 대비</b>(지도 탭 표에서 맞음/틀림으로 표시한 것). 위협 배정이 "잠정"인 코드는 배지로 표시.</p>
    <div class="rctl"><label>데이터 <select onchange="RSM.dataset=this.value;showSummary()">${dsOpts}</select></label>
      <label>버전 <select onchange="RSM.version=this.value;showSummary()"><option ${RSM.version==='G'?'selected':''}>G</option><option ${RSM.version==='R'?'selected':''}>R</option></select></label>
      <label>모델 <select onchange="RSM.model=this.value;showSummary()">${[['xgb','XGBoost'],['knn','kNN'],['rule','룰']].map(([k,l])=>`<option value="${k}" ${k===RSM.model?'selected':''}>${l}</option>`).join('')}</select></label>
      <button class="mapbtn" onclick="exportSummaryPng()">🖼 막대 PNG</button><button class="mapbtn" onclick="exportSummaryCsv()">⬇ CSV</button></div>
    <div id="rsBody"><p class="hint">불러오는 중…</p></div>`;
  const ds=RS.datasets[RSM.dataset];
  if(!(ds&&ds.ready)){RQ('#rsBody').innerHTML=`<div class="band warn"><div class="w">${ds?ds.label:RSM.dataset} 지도용 표가 아직 없습니다</div><pre class="cmds">${(ds&&ds.commands||[]).join('\n')}</pre></div>`;return;}
  try{RSMD=await rget('/api/risk_summary?'+rq(RSM));}catch(e){RQ('#rsBody').innerHTML=`<p class="hint">${e.message}</p>`;return;}
  const S=RSMD,m=S.meta;
  const band=`<div class="band">${S.has_truth?'':'<b>정답 없음 — 룰/ML 판정만.</b> '}데이터 <b>${S.label}</b> · 구간 ${m.t_min?m.t_min.slice(0,16):m.since} ~ ${m.t_max?m.t_max.slice(0,16):m.until} KST · 행 ${rfmt(S.n_rows)} · 선박 ${rfmt(S.n_ships)}척 · 모델 ${ {xgb:'XGBoost',knn:'kNN',rule:'룰'}[S.model]} ${S.model==='rule'?'':S.version}${S.knn_unknown_rate!=null?' · kNN Unknown '+rpct(S.knn_unknown_rate)+'(위반 아님으로 셈)':''} · 표 ${m.created} · 커밋 ${m.commit||'?'}</div>`;
  // 막대: 위협별 배 비율·배 수·행
  const items=S.threats.map(t=>({label:`위협 ${t.threat} (${t.impact})`,value:t.ship_rate,extra:`${t.title} · ${rfmt(t.ships)}척 · ${rfmt(t.rows)}행`}));
  const bars=_hbars(items,{unit:'%',fmtv:v=>v==null?'–':(v*100).toFixed(1),max:1});
  const trs=S.threats.map(t=>{const tr=t.truth,ra=t.rule_agree;
    return `<tr><td style="text-align:left"><b>위협 ${t.threat}</b> ${t.title}<br><span class="hint">${t.codes.map(c=>c+(RS.codes.find(x=>x.code===c)?.provisional?'(잠정)':'')).join(', ')}</span></td><td>${t.impact}</td><td>${rfmt(t.rows)}</td><td>${rfmt(t.ships)}</td><td>${rpct(t.ship_rate)}</td>
      ${S.has_truth?`<td>${rfmt(tr.n_true)}</td><td>${rpct(tr.precision)}</td><td>${rpct(tr.recall)}</td><td class="f1">${rpct(tr.f1)}</td><td class="hint">${rpct(t.truth_by_code_sum.f1)}</td>`:''}
      ${S.model!=='rule'?`<td>${rfmt(ra.both)}</td><td>${rpct(ra.jaccard)}</td><td>${rfmt(ra.ml_only)}</td><td>${rfmt(ra.rule_only)}</td>`:''}</tr>`;}).join('');
  const thead=`<tr><th style="text-align:left">위협</th><th>영향</th><th>탐지 행</th><th>배</th><th>배 비율</th>${S.has_truth?'<th>정답 행</th><th>정밀도</th><th>재현율</th><th>F1(위협 단위)</th><th title="위협 안 코드별 혼동표를 합산한 F1">F1(코드 합산)</th>':''}${S.model!=='rule'?'<th>ML∧룰</th><th>일치율(∧/∨)</th><th>ML 만</th><th>룰 만</th>':''}</tr>`;
  const crows=S.by_code.map(c=>`<tr><td style="text-align:left">${c.code}${c.provisional?' <span class="pill pending">잠정</span>':''}</td><td>${c.threat??'–'}</td><td>${c.impact??'–'}</td><td>${rfmt(c.rows)}</td><td>${rfmt(c.ships)}</td>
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
