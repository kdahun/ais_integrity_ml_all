"""페이지 ② RSSI/SNR 비교 분석 — 여러 선박을 나란히 (설계서 2장).

분포(violin) · 시계열 오버레이(10분 중앙값+IQR 밴드) · 거리-RSSI 산점도+baseline.
baseline 은 기존 dashboard 의 core/signal_model.build_baseline 을 그대로 재사용한다.
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

# (이관) bridge sys.path 해킹 제거 — 패키지 import 로 대체
from aisint.engines.rulebase import data as d1
from aisint.engines.rulebase.signal_model import build_baseline  # dashboard/core (bridge 가 경로 준비)

PALETTE = ["#4D9FEC", "#F2A33C", "#5BC98C", "#F2453C", "#B78BF2",
           "#E8D44D", "#5BC8C8", "#F28CB0"]

st.title("RSSI/SNR 비교 분석")
st.caption("여러 선박의 수신 신호 특성을 나란히 비교합니다. 거리-RSSI 탭의 baseline 은 "
           "선택한 장소 전체 트래픽으로 만든 경험적 기준선(로그거리 구간 중앙값)입니다.")

b = d1.get_bundle()
df_all = b["enriched"]
sites = b["sites"]

with st.sidebar:
    st.subheader("필터")
    opts = {int(r.site_id): f"{r.code} — {r.name}" for r in sites.itertuples()}
    sel_sites = st.multiselect("수집 장소", list(opts), format_func=opts.get,
                               placeholder="전체 장소")
    ch = st.radio("채널", ["전체", "A", "B"], horizontal=True)

df = df_all
if sel_sites:
    df = df[df["site_id"].isin(sel_sites)]
if ch != "전체":
    df = df[df["channel"] == ch]

counts = df.groupby("mmsi").size().sort_values(ascending=False)
top = counts.head(30)
fmt = {m: f"{m} ({c:,}건)" for m, c in top.items()}
default = list(top.index[:4])
sel = st.multiselect("비교할 선박 (수신 건수 상위 30척 중 선택)", list(top.index),
                     default=default, format_func=lambda m: fmt.get(m, str(m)))
if not sel:
    st.info("선박을 1척 이상 선택하세요.")
    st.stop()

d = df[df["mmsi"].isin(sel)]
color = {m: PALETTE[i % len(PALETTE)] for i, m in enumerate(sel)}

# 요약 표
summ = (d.groupby("mmsi")
        .agg(수신건수=("vsi_rssi", "size"), RSSI중앙값=("vsi_rssi", "median"),
             RSSI표준편차=("vsi_rssi", "std"), SNR중앙값=("vsi_snr", "median"),
             거리중앙값km=("dist_km", "median"))
        .round(1).reindex(sel).reset_index())
st.dataframe(summ, hide_index=True)

tab_dist, tab_ts, tab_scatter = st.tabs(["분포 비교", "시계열 비교", "거리-RSSI"])

with tab_dist:
    c1, c2 = st.columns(2)
    for col, metric, title in ((c1, "vsi_rssi", "RSSI (dBm)"),
                               (c2, "vsi_snr", "SNR (dB)")):
        fig = go.Figure()
        for m in sel:
            g = d[d["mmsi"] == m]
            fig.add_trace(go.Violin(
                y=g[metric], name=str(m), line_color=color[m],
                box_visible=True, meanline_visible=True, opacity=0.8))
        fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117",
                          height=380, margin=dict(t=50, b=10, l=10, r=10),
                          showlegend=False,
                          title=dict(text=f"{title} 분포 — 상자=사분위, 선=평균",
                                     font=dict(size=12), y=0.98, yanchor="top"))
        col.plotly_chart(fig, use_container_width=True)
    st.caption("폭이 넓은 구간 = 값이 몰린 구간. 두 봉우리(쌍봉)면 서로 다른 상태"
               "(예: 정박/항해, 근거리/원거리)가 섞인 것.")

with tab_ts:
    metric = st.radio("지표", ["RSSI", "SNR"], horizontal=True, key="ts_metric")
    colname = "vsi_rssi" if metric == "RSSI" else "vsi_snr"
    band = st.toggle("25~75% 밴드 표시", value=len(sel) <= 4)
    fig = go.Figure()
    for m in sel:
        g = d[d["mmsi"] == m].set_index("vsi_time")[colname].resample("10min")
        med, q1, q3 = g.median(), g.quantile(0.25), g.quantile(0.75)
        if band:
            fig.add_trace(go.Scatter(x=q3.index, y=q3.values, mode="lines",
                                     line=dict(width=0), showlegend=False,
                                     hoverinfo="skip"))
            rgb = tuple(int(color[m][i:i+2], 16) for i in (1, 3, 5))
            fig.add_trace(go.Scatter(
                x=q1.index, y=q1.values, mode="lines", line=dict(width=0),
                fill="tonexty", fillcolor=f"rgba{(*rgb, 0.15)}",
                showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(
            x=med.index, y=med.values, mode="lines", name=str(m),
            line=dict(color=color[m], width=1.8),
            hovertemplate=f"{m}<br>%{{x}}<br>{metric} %{{y:.1f}}<extra></extra>"))
    fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117", height=420,
                      margin=dict(t=70, b=10, l=10, r=10),
                      title=dict(text=f"{metric} 10분 중앙값 추이 — 밴드는 25~75% 구간",
                                 font=dict(size=12), y=0.98, yanchor="top"),
                      yaxis_title="dBm" if metric == "RSSI" else "dB",
                      legend=dict(orientation="h", y=1.02, yanchor="bottom"))
    st.plotly_chart(fig, use_container_width=True)

with tab_scatter:
    base_src = df[df["dist_km"].notna() & df["vsi_rssi"].notna()]
    if len(base_src) < 500:
        st.info("baseline 을 만들 표본이 부족합니다 (거리 계산 가능한 메시지 < 500건).")
    else:
        scored, baseline, reg = build_baseline(
            base_src.assign(dist_m=base_src["dist_km"] * 1000)
                    [["dist_m", "vsi_rssi"]])
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=baseline["bin_center_km"], y=baseline["rssi_median"] + 2 * baseline["rssi_std"],
            mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(
            x=baseline["bin_center_km"], y=baseline["rssi_median"] - 2 * baseline["rssi_std"],
            mode="lines", line=dict(width=0), fill="tonexty",
            fillcolor="rgba(139,148,158,0.15)", name="baseline ±2σ",
            hoverinfo="skip"))
        fig.add_trace(go.Scatter(
            x=baseline["bin_center_km"], y=baseline["rssi_median"], mode="lines",
            line=dict(color="#8B949E", width=2), name="장소 baseline(중앙값)",
            hovertemplate="%{x:.1f}km baseline %{y:.0f}dBm<extra></extra>"))
        for m in sel:
            g = d[(d["mmsi"] == m) & d["dist_km"].notna()]
            if len(g) > 4000:
                g = g.sample(4000, random_state=0)
            fig.add_trace(go.Scatter(
                x=g["dist_km"], y=g["vsi_rssi"], mode="markers", name=str(m),
                marker=dict(color=color[m], size=4, opacity=0.35),
                hovertemplate=f"{m}<br>%{{x:.1f}}km %{{y:.0f}}dBm<extra></extra>"))
        fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117", height=460,
                          margin=dict(t=70, b=10, l=10, r=10),
                          title=dict(text="거리-RSSI — 회색 선(장소 전체 baseline) 위쪽 "
                                          "지속 = 과강, 아래쪽 지속 = 과약 (ML 페이지 "
                                          "residual 과 같은 개념)",
                                     font=dict(size=12), y=0.98, yanchor="top"),
                          xaxis=dict(title="거리 (km)", type="log"),
                          yaxis_title="RSSI (dBm)",
                          legend=dict(orientation="h", y=1.02, yanchor="bottom"))
        st.plotly_chart(fig, use_container_width=True)
        st.caption(f"baseline 회귀: 기울기 {reg['slope']:.1f} dB/decade, "
                   f"R²={reg['r2']:.2f} — 선택한 장소·채널의 전체 트래픽 기준. "
                   "장소를 섞으면 baseline 도 섞이므로 장소별 비교는 사이드바에서 "
                   "장소를 하나만 선택하세요.")
