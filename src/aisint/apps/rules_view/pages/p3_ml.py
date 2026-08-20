"""페이지 ③ ML 분석 결과 — HEBSCAN 산출물 열람 + 재실행 (설계서 3장).

탭: HDBSCAN 군집화 / XGBoost / KNN / 지도(10분 스냅숏 슬라이더).
학습·스코어링은 HEBSCAN 파이프라인(subprocess)이 하고 여기서는 산출물만 읽는다.
"""
import time
import urllib.request

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aisint.apps.rules_view import ml_artifacts as ma
from aisint.engines.rulebase import data as d1

st.title("ML 분석 결과")
st.caption("HEBSCAN 파이프라인(HDBSCAN 군집화 → 규칙 라벨링 → XGBoost/KNN 지도학습) "
           "산출물입니다. 라벨: 정상 / 과강 신호 / 과약 신호 / 신호 열화.")

# ── 재실행 컨트롤 ────────────────────────────────────────────
job = ma.running_job()
with st.container(border=True):
    c1, c2, c3 = st.columns([2, 1, 1])
    station = c1.selectbox("재실행 대상 수신국", ["BUSAN_RX_01", "KMOU_RX_01"],
                           help="HEBSCAN config.yaml 의 stations 등록 기준. "
                                "장소를 섞으면 거리·잔차가 오염되어 장소별로 실행합니다.")
    if job is None:
        if c2.button("파이프라인 재실행", type="primary"):
            ma.start_run(station)
            st.rerun()
        c3.caption("군집화→라벨→XGB→KNN 전체 실행 (수 분 소요)")
    else:
        c2.error(f"실행 중 (PID {job['pid']}, {job['station']})")
        if c3.button("중단"):
            ma.stop_run()
            st.rerun()
        with st.expander("진행 로그", expanded=True):
            st.code(ma.log_tail(job), language=None)
        time.sleep(3)
        st.rerun()

runs = ma.list_runs()
if not runs:
    st.info("아직 HEBSCAN 산출물이 없습니다. 위 재실행 버튼으로 파이프라인을 "
            "실행하세요 (또는 HEBSCAN/scripts/run_rf_pipeline.py 수동 실행).")
    st.stop()

run_sel = st.selectbox("실행 결과 선택", runs, format_func=lambda p: p.name)
art = ma.load_run(str(run_sel), run_sel.stat().st_mtime)

tab_h, tab_x, tab_k, tab_m = st.tabs(["HDBSCAN", "XGBoost", "KNN", "지도"])

# ── HDBSCAN ─────────────────────────────────────────────────
with tab_h:
    lm = art["labeled"]
    if lm is None:
        st.info("labeled_messages.parquet 없음")
    else:
        dist = lm["label"].value_counts()
        cols = st.columns(len(dist))
        for c, (lab, n) in zip(cols, dist.items()):
            c.metric(ma.LABEL_KO.get(lab, lab), f"{n:,}")
        # 거리-RSSI 산점도 (라벨 색)
        s = lm if len(lm) <= 40000 else lm.sample(40000, random_state=0)
        fig = go.Figure()
        for lab in dist.index:
            g = s[s["label"] == lab]
            fig.add_trace(go.Scattergl(
                x=g["distance_km"], y=g["rssi"], mode="markers",
                name=ma.LABEL_KO.get(lab, lab),
                marker=dict(color=ma.LABEL_COLOR.get(lab, "#999"), size=3,
                            opacity=0.4)))
        fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117", height=430,
                          margin=dict(t=60, b=10, l=10, r=10),
                          title=dict(text="거리-RSSI (군집 라벨 색) — baseline 위 주황=과강, "
                                          "아래 파랑=과약", font=dict(size=12),
                                     y=0.98, yanchor="top"),
                          xaxis=dict(title="거리 (km)", type="log"),
                          yaxis_title="RSSI (dBm)",
                          legend=dict(orientation="h", y=1.02, yanchor="bottom"))
        st.plotly_chart(fig, use_container_width=True)
    if art["hdbscan_pngs"]:
        names = [p.name for p in art["hdbscan_pngs"]]
        default = [n for n in names if "ship_map" in n][:1] or names[:1]
        pick = st.multiselect("HDBSCAN 그림", names, default=default,
                              key="png_hdb")
        for p in art["hdbscan_pngs"]:
            if p.name in pick:
                st.image(str(p), caption=p.name, use_container_width=True)
    if art["cluster_summary"] is not None:
        st.caption("군집 프로파일 (군집 번호는 실행마다 바뀜 — 라벨로 읽을 것)")
        st.dataframe(art["cluster_summary"].round(2), hide_index=True)
    if art["hdb_verdicts"] is not None:
        st.caption("선박(MMSI) 단위 판정")
        st.dataframe(art["hdb_verdicts"], hide_index=True, height=300)

# ── XGBoost / KNN 공통 렌더러 ───────────────────────────────
def _method_tab(key: str, name: str):
    m = art[key]
    met = m.get("metrics")
    if met:
        # 핵심 지표는 test 블록에 있다 (accuracy/balanced_accuracy/macro_f1 등)
        flat = {k: v for k, v in met.get("test", met).items()
                if isinstance(v, (int, float))}
        if flat:
            cols = st.columns(min(4, len(flat)))
            for i, (k, v) in enumerate(list(flat.items())[:4]):
                cols[i].metric(k, f"{v:.3f}" if isinstance(v, float) else f"{v:,}")
        with st.expander("전체 지표 (metrics json)"):
            st.json(met)
    if m["pngs"]:
        pick = st.multiselect(f"{name} 평가 그림", [p.name for p in m["pngs"]],
                              default=[p.name for p in m["pngs"][:2]], key=f"png_{key}")
        for p in m["pngs"]:
            if p.name in pick:
                st.image(str(p), caption=p.name, use_container_width=True)
    if m["verdicts"] is not None:
        st.caption(f"{name} 선박 단위 판정")
        st.dataframe(m["verdicts"], hide_index=True, height=280)
    if not met and not m["pngs"]:
        st.info(f"{name} 산출물이 아직 없습니다 — 재실행 후 생성됩니다.")

with tab_x:
    _method_tab("xgb", "XGBoost")

with tab_k:
    _method_tab("knn", "KNN")

    # ── 공정 비교: 같은 배(test 선박)·같은 기준(min 10회)으로 3자 대조 ──
    # xgb/knn 지도의 선박 집합은 '학습에 안 쓴 시험용 선박'이라 HDBSCAN 지도
    # (전체 선박)와 다르게 보이는 것이 정상이다. 여기서는 그 차이를 제거하고
    # 순수하게 '모델이 뭘 다르게 판정했나'만 남긴다.
    xv, kv, tp = art["xgb"]["verdicts"], art["knn"]["verdicts"], art["train_points"]
    if xv is not None and kv is not None and tp is not None \
            and "mmsi" in xv and "mmsi" in kv:
        st.subheader("공정 비교 — 같은 배·같은 데이터 (test 선박)")
        st.caption("xgb/knn 지도의 선박은 '학습에 안 쓴 시험용 선박'(선박 단위 분할)이라 "
                   "HDBSCAN 지도(전체 선박)와 다르게 보이는 게 정상입니다. 아래는 그 "
                   "선박들에 대해 HDBSCAN 라벨 판정을 같은 데이터(신뢰도 필터 통과 "
                   "포인트)·같은 기준(최소 10회)으로 다시 계산해 순수 판정 차이만 "
                   "남긴 것입니다.")
        test_ships = set(xv["mmsi"]) | set(kv["mmsi"])
        hdb = ma.verdicts_from_points(tp, test_ships, min_points=10)
        cmp = (hdb[["mmsi", "verdict", "dominant_frac", "anomaly_frac", "n"]]
               .rename(columns={"verdict": "HDBSCAN(기준)"})
               .merge(xv[["mmsi", "verdict"]].rename(columns={"verdict": "XGBoost"}),
                      on="mmsi", how="left")
               .merge(kv[["mmsi", "verdict"]].rename(columns={"verdict": "KNN"}),
                      on="mmsi", how="left"))
        judged = cmp[cmp["HDBSCAN(기준)"] != "INSUFFICIENT"].copy()
        agree_x = (judged["HDBSCAN(기준)"] == judged["XGBoost"]).mean()
        agree_k = (judged["HDBSCAN(기준)"] == judged["KNN"]).mean()
        c1, c2, c3 = st.columns(3)
        c1.metric("비교 선박(판정 가능)", f"{len(judged):,}척")
        c2.metric("XGBoost 판정 일치율", f"{agree_x:.0%}")
        c3.metric("KNN 판정 일치율", f"{agree_k:.0%}")

        diff = judged[(judged["HDBSCAN(기준)"] != judged["XGBoost"])
                      | (judged["HDBSCAN(기준)"] != judged["KNN"])].copy()
        if len(diff):
            # 불일치 원인 분류 — 어디를 고쳐야 하는지가 표에서 바로 보이게.
            # 백스톱: HDBSCAN 라벨은 '군집 중앙값 잔차' 기준인데 모델 판정의 규칙
            # 백스톱은 '개별 포인트 잔차 ≥12dB'를 강제 → 자연 변동(±8dB)이 큰
            # 배는 정상 군집이어도 일부 포인트가 넘어서 과강/SUSPECT 로 상향된다.
            border = diff["dominant_frac"].between(0.4, 0.6)
            deg = diff[["HDBSCAN(기준)", "XGBoost", "KNN"]].apply(
                lambda r: "SIGNAL_DEGRADING" in set(r.dropna()), axis=1)
            strong_up = (((diff["XGBoost"] == "OVER_STRONG_SIGNAL")
                          | (diff["KNN"] == "OVER_STRONG_SIGNAL"))
                         & diff["HDBSCAN(기준)"].isin(["NORMAL", "SUSPECT"]))
            sus_up = (((diff["XGBoost"] == "SUSPECT") | (diff["KNN"] == "SUSPECT"))
                      & (diff["HDBSCAN(기준)"] == "NORMAL"))
            diff["불일치 원인(추정)"] = np.select(
                [border, deg, strong_up, sus_up],
                ["판정 임계(50%) 경계선 — 포인트 몇 개 차이",
                 "열화 라벨 관여(라벨 신뢰 낮음 — F1 0.44)",
                 "규칙 백스톱 상향(포인트 잔차 기준 vs 군집 중앙값 기준)",
                 "예측이 이상 확대(SUSPECT 임계 20% 초과)"],
                default="기타 모델 오차")
            st.caption(f"판정 불일치 {len(diff):,}척")
            st.dataframe(diff.sort_values("불일치 원인(추정)"),
                         hide_index=True, height=280,
                         column_config={
                             "dominant_frac": st.column_config.NumberColumn(
                                 "지배 이상 비율", format="%.2f"),
                             "anomaly_frac": st.column_config.NumberColumn(
                                 "이상 합계 비율", format="%.2f")})
            reason_sum = diff["불일치 원인(추정)"].value_counts()
            st.caption(" · ".join(f"{k}: {v}척" for k, v in reason_sum.items()))
        else:
            st.success("판정 가능 선박 전체에서 세 판정이 일치합니다.")

# ── 지도 (10분 스냅숏 슬라이더) ──────────────────────────────
with tab_m:
    TILE = "http://192.168.50.9:8080/styles/dark-matter/{z}/{x}/{y}.png"

    @st.cache_data(ttl=60, show_spinner=False)
    def _tiles_ok() -> bool:
        try:  # 실제 타일 하나를 받아본다 — /health 엔드포인트 유무에 의존하지 않게
            urllib.request.urlopen(TILE.format(z=0, x=0, y=0), timeout=3)
            return True
        except Exception:
            return False

    tiles_ok = _tiles_ok()
    if not tiles_ok:
        st.warning("타일서버(192.168.50.9:8080)에 연결되지 않습니다 — 배경 지도 없이 "
                   "점만 표시됩니다.", icon="🗺️")

    lm = art["labeled"]
    if lm is None or "lat" not in lm.columns:
        st.info("이 실행에 위치 데이터(labeled_messages)가 없습니다.")
        st.stop()

    # 데이터 소스 = 이 실행의 labeled_messages 그대로 →
    # xgb/knn/hdbscan_ship_map.png 와 같은 선박·같은 기간이 표시된다.
    src = st.radio("선박 색칠 기준",
                   ["HDBSCAN 판정(선박)", "XGBoost 예측(선박)", "KNN 예측(선박)",
                    "포인트 라벨(메시지 단위)"], horizontal=True)
    vmap = {"HDBSCAN 판정(선박)": art["hdb_verdicts"],
            "XGBoost 예측(선박)": art["xgb"]["verdicts"],
            "KNN 예측(선박)": art["knn"]["verdicts"]}.get(src)
    verdict_of = {}
    if vmap is not None and "mmsi" in vmap.columns and "verdict" in vmap.columns:
        verdict_of = dict(zip(vmap["mmsi"].astype(np.int64), vmap["verdict"]))
    elif src != "포인트 라벨(메시지 단위)":
        st.warning(f"{src} 판정 파일이 없어 포인트 라벨로 표시합니다.")
        src = "포인트 라벨(메시지 단위)"

    lm = lm[lm["lon"].between(-180, 180) & lm["lat"].between(-90, 90)]
    t10 = pd.to_datetime(lm["rx_time"]).dt.floor("10min")
    frames = sorted(t10.unique())
    snap = st.select_slider(
        "스냅숏 시각 (10분 단위 — 이 실행의 데이터 기간)", options=frames,
        value=frames[len(frames) // 2],
        format_func=lambda t: pd.Timestamp(t).strftime("%m-%d %H:%M"))
    w = lm[t10 == snap]
    last = w.sort_values("rx_time").groupby("mmsi").tail(1).copy()
    if src == "포인트 라벨(메시지 단위)":
        last["_color_lab"] = last["label"]
    else:
        last["_color_lab"] = last["mmsi"].map(
            lambda m: verdict_of.get(int(m), "INSUFFICIENT"))

    fig = go.Figure()
    for lab in [l for l in ma.LABEL_COLOR if l in set(last["_color_lab"])]:
        g = last[last["_color_lab"] == lab]
        fig.add_trace(go.Scattermap(
            lat=g["lat"], lon=g["lon"], mode="markers",
            name=f"{ma.LABEL_KO.get(lab, lab)} ({len(g)})",
            marker=dict(size=6 if lab in ("NORMAL", "INSUFFICIENT",
                                          "NOISE_POINTS") else 10,
                        color=ma.LABEL_COLOR.get(lab, "#999")),
            text=[f"MMSI {int(m)}" for m in g["mmsi"]],
            hovertemplate="%{text}<extra>" + ma.LABEL_KO.get(lab, lab) + "</extra>"))
    sites = d1.get_bundle()["sites"]
    fig.add_trace(go.Scattermap(
        lat=sites["lat"], lon=sites["lon"], mode="markers+text", name="수집 장소",
        marker=dict(size=14, color="#5BC98C"),
        text=sites["code"], textposition="top center",
        hovertemplate="%{text}<extra>수집 장소</extra>"))
    layers = [dict(sourcetype="raster", source=[TILE], below="traces")] \
        if tiles_ok else []
    center = dict(lat=float(last["lat"].median() if len(last) else 35.1),
                  lon=float(last["lon"].median() if len(last) else 129.05))
    fig.update_layout(template="plotly_dark", height=560,
                      margin=dict(t=10, b=10, l=10, r=10),
                      map=dict(style="white-bg" if tiles_ok else "carto-darkmatter",
                               layers=layers, center=center, zoom=10),
                      legend=dict(orientation="h", y=1.02, yanchor="bottom"))
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f"{pd.Timestamp(snap):%m-%d %H:%M} ~ +10분, 이 실행({art['run']})의 "
               f"labeled_messages 기준 {len(last):,}척 — ship_map PNG 와 같은 데이터. "
               f"색 = {src}. 슬라이더로 시간 흐름을 넘겨 보세요.")
