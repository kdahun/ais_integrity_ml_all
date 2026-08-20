"""페이지 ① 보고주기 분석 — 선박 중심: 누가, 무엇을, 왜 위배했나.

드릴다운(설계서 1.4): 규칙 설명(ⓘ) → 전체 현황 → 선박 상세 → 이벤트 상세.
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from aisint.engines.rulebase import registry, rules

st.title("보고주기 분석")
st.caption("Class A 동적 보고(msg 1/3) 검증 — R1-1 간격 · R1-2 슬롯 체인 · "
           "R1-3 예약 침범 · R5 채널 교차. 위반과 보류(유실 등 선박 탓이 아닌 것)를 "
           "분리해 집계합니다.")

# ── 사이드바: 필터 + 임계값 ──────────────────────────────────
D = registry.DEFAULTS
with st.sidebar:
    st.subheader("판정 임계값")
    grid_tol = st.slider("격자 허용오차(±비율)", 0.05, 0.40, D["grid_tol"], 0.05,
                         help="정수배 격자 허용오차. SOTDMA 선택구간(±0.2·NI) 근거로 "
                              "0.2 가 표준의 허용 폭과 일치합니다.")
    fast_factor = st.slider("과도 보고 기준(기대의 배수 미만)", 0.1, 0.9,
                            D["fast_factor"], 0.05)
    decode_margin = st.slider("환경성 유실 신호여유(dB)", 3.0, 20.0,
                              D["decode_margin"], 1.0)
    with st.expander("R5 채널 교차 임계값"):
        r5_min_pairs = st.number_input("최소 증거 쌍", 5, 200, D["r5_min_pairs"])
        r5_same_thr = st.slider("같은채널 비율 임계", 0.05, 0.9, D["r5_same_thr"], 0.05)
        r5_skew_thr = st.slider("단일 채널 쏠림 임계", 0.8, 1.0, D["r5_skew_thr"], 0.01)

res = rules.get_results(grid_tol, fast_factor, decode_margin,
                        int(r5_min_pairs), r5_same_thr, r5_skew_thr)
sites = res["sites"]

with st.sidebar:
    st.subheader("필터")
    opts = {int(r.site_id): f"{r.code} — {r.name}" for r in sites.itertuples()}
    sel_sites = st.multiselect("수집 장소", list(opts), format_func=opts.get,
                               placeholder="전체 장소")
    grp_names = [f"{g} {n}" for g, n in registry.GROUPS.items()]
    sel_groups = st.multiselect("규칙 그룹", list(registry.GROUPS),
                                format_func=lambda g: f"{g} {registry.GROUPS[g]}",
                                placeholder="전체 규칙")
    with st.expander("ⓘ 규칙 설명"):
        for code, r in registry.RULES.items():
            kind_ko = {"violation": "위반", "hold": "보류", "info": "참고"}[r.kind]
            st.markdown(f"**{r.group} · {r.name}** ({kind_ko})\n\n"
                        f"{r.what}\n\n판정: {r.how}\n\n근거: {r.standard}")
            st.divider()

ev = res["events"]
vessels = res["vessels"]
if sel_sites:
    ev = ev[ev["site_id"].isin(sel_sites)]
    vessels = vessels[vessels["site_id"].isin(sel_sites)]
if sel_groups:
    ev = ev[ev["group"].isin(sel_groups)]

if 7 in (sel_sites or list(opts)):
    st.info("site 7 은 수신기 슬롯 동기 의심(선박 96% 불일치)으로 슬롯번호(SLOT_NUM) "
            "계열 판정을 보류 처리합니다 — 설계서 8-3.", icon="⚠️")

# ── (1) 전체 현황 ────────────────────────────────────────────
viol = ev[ev["kind"] == "violation"]
hold = ev[ev["kind"] == "hold"]
vc = vessels["판정"].value_counts()
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("분석 선박", f"{vessels['mmsi'].nunique():,}척")
c2.metric("위반 판정", f"{vc.get('위반', 0):,}척",
          help=f"위반 메시지율 ≥ {registry.DEFAULTS['v_viol_rate']:.0%} 이고 위반 이벤트 "
               f"≥ {registry.DEFAULTS['v_min_events']}건인 선박. 이벤트 한두 건으로는 "
               "위반 선박이 되지 않습니다.")
c3.metric("관찰 대상", f"{vc.get('관찰', 0):,}척",
          help=f"위반 메시지율 ≥ {registry.DEFAULTS['v_obs_rate']:.0%} 또는 이벤트 ≥ 5건")
c4.metric("위반 이벤트", f"{len(viol):,}건")
c5.metric("보류 이벤트", f"{len(hold):,}건",
          help="선박 탓으로 단정할 수 없어 위반에서 제외한 것 — 아래 '보류란?' 참고")

with st.expander("ⓘ 보류(hold)란? — 어떤 상황에서 왜 보류로 처리했나"):
    st.markdown(
        "**보류 = 규칙 위반처럼 보이지만, 수신 전용 환경에서 '선박이 안 지킨 것'과 "
        "'우리가 못 받은 것'을 구분할 수 없어 위반 통계에서 뺀 이벤트**입니다. "
        "위반율·위반 판정에 포함되지 않습니다.")
    hsum = (hold.groupby(["code", "name"]).size().rename("건수").reset_index()
            .sort_values("건수", ascending=False))
    hsum["보류 사유"] = hsum["code"].map(
        lambda c: registry.RULES[c].how if c in registry.RULES else "")
    st.dataframe(hsum[["name", "건수", "보류 사유"]], hide_index=True,
                 use_container_width=True)

by_rule = (viol.groupby(["group", "name"])["mmsi"].nunique()
           .sort_values().reset_index())
if len(by_rule):
    fig = go.Figure(go.Bar(
        x=by_rule["mmsi"], y=by_rule["group"] + " " + by_rule["name"],
        orientation="h", marker_color="#F2A33C",
        hovertemplate="%{y}: 위반 선박 %{x}척<extra></extra>"))
    fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117",
                      height=80 + 28 * len(by_rule),
                      margin=dict(t=40, b=10, l=10, r=10),
                      title=dict(text="규칙별 위반 선박 수 (건수가 아니라 선박 수 — "
                                      "한 척의 다발 위반이 왜곡하지 않게)",
                                 font=dict(size=12), x=0.01),
                      xaxis_title="선박 수")
    st.plotly_chart(fig, use_container_width=True)

# ── 선박 목록 ────────────────────────────────────────────────
st.subheader("선박 목록")
st.caption("위반율 = 위반이 붙은 메시지 수 ÷ 수신 건수 (한 메시지의 중복 코드는 1로 셈). "
           "위반건수는 이벤트 단위라 수신건수보다 클 수 있습니다. 행을 선택하면 상세가 열립니다.")
q = st.text_input("MMSI 검색", placeholder="예: 4400")
vt = vessels
if q.strip():
    vt = vt[vt["mmsi"].astype(str).str.contains(q.strip())]
if sel_groups:
    vt = vt[vt["위반규칙"].fillna("").apply(
        lambda s: any(g in s for g in sel_groups)) | (vt["위반건수"] == 0)]

show_cols = ["mmsi", "판정", "수신건수", "위반규칙", "위반건수", "위반율(%)",
             "보류건수", "보류사유(상위)", "침범피해", "첫수신", "마지막수신"]
sel = st.dataframe(
    vt[show_cols], hide_index=True, height=380,
    on_select="rerun", selection_mode="single-row",
    column_config={
        "mmsi": st.column_config.NumberColumn("MMSI", format="%d"),
        "첫수신": st.column_config.DatetimeColumn(format="MM-DD HH:mm"),
        "마지막수신": st.column_config.DatetimeColumn(format="MM-DD HH:mm"),
    })

rows = sel.selection.rows if sel and sel.selection else []
if not rows:
    st.info("위 표에서 선박을 선택하면 위반 이벤트·타임라인·채널 사용을 보여줍니다.")
    st.stop()

mmsi = int(vt.iloc[rows[0]]["mmsi"])

# ── (2) 선박 상세 ────────────────────────────────────────────
st.divider()
st.subheader(f"선박 상세 — MMSI {mmsi}")

df = res["df"]
dfv = df[df["mmsi"] == mmsi].sort_values("vsi_time")
evv = ev[ev["mmsi"] == mmsi].copy()

# 규칙별 요약 카드
summ = (evv.groupby(["group", "name", "kind"])
        .agg(건수=("time", "size"), 첫발생=("time", "min"), 마지막=("time", "max"))
        .reset_index()
        .assign(구분=lambda d: d["kind"].map(
            {"violation": "위반", "hold": "보류", "info": "참고"}))
        .sort_values(["kind", "건수"], ascending=[True, False]))
st.dataframe(summ[["group", "name", "구분", "건수", "첫발생", "마지막"]],
             hide_index=True,
             column_config={
                 "첫발생": st.column_config.DatetimeColumn(format="MM-DD HH:mm:ss"),
                 "마지막": st.column_config.DatetimeColumn(format="MM-DD HH:mm:ss")})

tab_ev, tab_gap, tab_ch = st.tabs(["이벤트 목록", "보고 간격 타임라인", "채널 사용"])

with tab_ev:
    fc1, fc2 = st.columns([2, 1])
    kinds = fc1.multiselect("구분", ["위반", "보류", "참고"], default=["위반"],
                            key="ev_kind")
    kmap = {"위반": "violation", "보류": "hold", "참고": "info"}
    sub_all = evv[evv["kind"].isin([kmap[k] for k in kinds])].sort_values("time")
    collapse = fc2.toggle("지속 발생 묶어 보기", value=len(sub_all) > 500,
                          help="같은 규칙이 연속(공백 10분 미만)으로 반복되면 한 줄의 "
                               "에피소드로 묶습니다. 2초 간격 과다 송신처럼 수만 건이 "
                               "쏟아지는 지속 조건을 읽을 수 있게.")
    if collapse and len(sub_all):
        eps = []
        for code, g in sub_all.groupby("code", sort=False):
            g = g.sort_values("time")
            brk = (g["time"].diff() > pd.Timedelta(minutes=10)).cumsum()
            for _, e in g.groupby(brk):
                first = e.iloc[0]
                eps.append({
                    "시작": e["time"].iloc[0], "끝": e["time"].iloc[-1],
                    "group": first["group"], "name": first["name"],
                    "건수": len(e),
                    "설명(첫 이벤트 기준)": rules.add_explanations(e.head(1)).iloc[0]
                        + (f" — 이후 {len(e) - 1:,}건 지속" if len(e) > 1 else "")})
        epdf = pd.DataFrame(eps).sort_values("시작")
        st.caption(f"이벤트 {len(sub_all):,}건 → 에피소드 {len(epdf):,}줄")
        st.dataframe(epdf, hide_index=True, height=320,
                     column_config={
                         "시작": st.column_config.DatetimeColumn(format="MM-DD HH:mm:ss"),
                         "끝": st.column_config.DatetimeColumn(format="MM-DD HH:mm:ss")})
        st.download_button(
            "에피소드 CSV 다운로드", epdf.to_csv(index=False).encode("utf-8-sig"),
            file_name=f"episodes_{mmsi}.csv", mime="text/csv")

    sub = sub_all if not collapse else sub_all.iloc[0:0]
    if len(sub) > 2000:
        st.caption(f"{len(sub):,}건 중 최근 2,000건만 표시")
        sub = sub.tail(2000)
    if sub.empty and not collapse:
        st.info("해당 구분의 이벤트가 없습니다.")
    elif len(sub):
        sub = sub.assign(설명=rules.add_explanations(sub))
        ev_sel = st.dataframe(
            sub[["time", "group", "name", "설명"]], hide_index=True, height=320,
            on_select="rerun", selection_mode="single-row",
            column_config={"time": st.column_config.DatetimeColumn(
                "시각", format="MM-DD HH:mm:ss")})
        st.download_button(
            "이벤트 CSV 다운로드",
            sub[["mmsi", "time", "code", "group", "name", "설명"]]
                .to_csv(index=False).encode("utf-8-sig"),
            file_name=f"events_{mmsi}.csv", mime="text/csv")

        # 이벤트 문맥 시각화
        erows = ev_sel.selection.rows if ev_sel and ev_sel.selection else []
        if erows:
            e = sub.iloc[erows[0]]
            t0 = e["time"]
            if e["group"] in ("R1-1", "R5"):
                w = dfv[(dfv["vsi_time"] >= t0 - pd.Timedelta(minutes=10))
                        & (dfv["vsi_time"] <= t0 + pd.Timedelta(minutes=10))]
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=w["vsi_time"], y=w["expected_interval"], mode="lines",
                    line=dict(color="#4D9FEC", shape="hv", width=1.5),
                    name="기대 주기"))
                fig.add_trace(go.Scatter(
                    x=w["vsi_time"], y=w["actual_gap"], mode="markers",
                    marker=dict(color="#F2A33C", size=6), name="실제 간격"))
                fig.add_vline(x=t0, line_color="#F2453C", line_dash="dash")
                fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117",
                                  height=260, margin=dict(t=40, b=10, l=10, r=10),
                                  title=dict(text="이벤트 전후 ±10분 — 실제 간격(점) vs "
                                                  "기대 주기(계단선)", font=dict(size=12)),
                                  yaxis_title="초",
                                  legend=dict(orientation="h", y=1.02,
                                              yanchor="bottom"))
                st.plotly_chart(fig, use_container_width=True)
            elif e["group"] in ("R1-2", "R1-3") and not pd.isna(e.get("slot")):
                fr = t0.floor("min")
                ctx = df[(df["channel"] == e["channel"])
                         & (df["vsi_slot"] == e["slot"])
                         & (df["frame"] >= fr - pd.Timedelta(minutes=3))
                         & (df["frame"] <= fr + pd.Timedelta(minutes=3))]
                ctx = ctx[["frame", "mmsi", "vsi_slot", "slot_timeout",
                           "sub_message", "vsi_rssi"]].sort_values("frame")
                st.caption(f"채널 {e['channel']} 슬롯 {int(e['slot'])} 의 전후 ±3 프레임 "
                           "점유 이력 — 누가 언제 이 슬롯을 썼나")
                st.dataframe(ctx, hide_index=True,
                             column_config={"frame": st.column_config.DatetimeColumn(
                                 format="MM-DD HH:mm")})

with tab_gap:
    w = dfv
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=w["vsi_time"], y=w["expected_interval"], mode="lines",
        line=dict(color="#4D9FEC", shape="hv", width=1.2), name="기대 주기"))
    viol_mask = res["viol_mask"].reindex(w.index).fillna(False)
    fig.add_trace(go.Scatter(
        x=w.loc[~viol_mask, "vsi_time"], y=w.loc[~viol_mask, "actual_gap"],
        mode="markers", marker=dict(color="#8B949E", size=4, opacity=0.5),
        name="실제 간격(정상/보류)"))
    fig.add_trace(go.Scatter(
        x=w.loc[viol_mask, "vsi_time"], y=w.loc[viol_mask, "actual_gap"],
        mode="markers", marker=dict(color="#F2453C", size=6), name="위반"))
    fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117", height=340,
                      margin=dict(t=60, b=10, l=10, r=10),
                      title=dict(text="보고 간격 전체 추이 — 점이 계단선(기대 주기) 또는 "
                                      "그 정수배 위에 있으면 정상", font=dict(size=12),
                                 y=0.98, yanchor="top"),
                      yaxis_title="간격(초)", yaxis_type="log",
                      legend=dict(orientation="h", y=1.02, yanchor="bottom"))
    st.plotly_chart(fig, use_container_width=True)
    st.caption("세로축은 로그 — 유실(2배·3배 간격)이 위쪽 평행선으로 보입니다. "
               "SOG 변화로 기대 주기가 바뀌는 지점은 계단선이 움직입니다.")

with tab_ch:
    w = dfv[dfv["channel"].isin(("A", "B"))]
    fig = go.Figure()
    for chn, color in (("A", "#FF5C5C"), ("B", "#E8A33D")):
        g = w[w["channel"] == chn]
        fig.add_trace(go.Scatter(
            x=g["vsi_time"], y=[chn] * len(g), mode="markers",
            marker=dict(color=color, size=5, symbol="line-ns-open"), name=f"채널 {chn}"))
    fig.update_layout(template="plotly_dark", plot_bgcolor="#0E1117", height=200,
                      margin=dict(t=40, b=10, l=10, r=10),
                      title=dict(text="채널 사용 스트립 — 정상이면 A/B 가 교대로 "
                                      "촘촘히 섞여야 함", font=dict(size=12)),
                      yaxis=dict(categoryorder="array", categoryarray=["B", "A"]))
    st.plotly_chart(fig, use_container_width=True)
    r5ev = evv[evv["group"] == "R5"]
    if len(r5ev):
        st.warning("이 선박은 채널 교차 판정에 걸렸습니다: "
                   + " / ".join(rules.add_explanations(r5ev)))
    else:
        st.caption("채널 교차 판정: 이상 없음 (또는 증거 쌍 부족)")

# 침범 상세 (피해·가해 모두)
intr = res["intrusions"]
mine = intr[(intr["victim"] == mmsi) | (intr["intruder"] == mmsi)]
if len(mine):
    st.subheader("예약 슬롯 침범 상세")
    role = np.where(mine["victim"] == mmsi, "피해", "가해")
    show = mine.assign(역할=role)[
        ["frame", "역할", "verdict", "channel", "slot", "res_kind",
         "victim", "intruder", "ship_dist", "victim_rssi", "intruder_rssi",
         "victim_proven"]].rename(columns={"ship_dist": "선박간거리(km)"})
    st.dataframe(show.sort_values("frame"), hide_index=True,
                 column_config={"frame": st.column_config.DatetimeColumn(
                     format="MM-DD HH:mm")})
    st.caption("verdict — 침범: 선착순으로 가해 확정 / 후발예약: 점유자 체인이 먼저 "
               "시작(피해측 슬롯 선택 문제 가능) / 동시선택보류: 같은 프레임에 시작해 "
               "단정 불가. victim_proven=True 는 timeout 카운트다운으로 물리 충돌 확정.")
