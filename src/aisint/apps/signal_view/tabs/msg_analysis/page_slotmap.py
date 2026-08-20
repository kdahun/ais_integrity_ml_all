"""페이지: 프레임 슬롯맵 — 1분(2,250슬롯) 단위로 무슨 일이 있었는지 눈으로 본다.

화면을 세 걸음으로 나눈다. 표에 숫자만 늘어놓으면 무엇이 이상한지 알 수 없어서,
**그림 → 순위 → 원인** 순으로 좁혀 들어가게 했다.
  ① 슬롯맵      이 1분의 슬롯 2,250칸에 무엇이 찼고 무엇이 비었나 (+ 슬롯 예산 막대)
  ② 선박 순위    이 시간대에 많이 빠진 선박 순 — 한 척을 고르면
  ③ 선박 진단    그 선박이 왜 빠졌나 (슬롯 궤적 · RSSI vs 잡음층 · 거리)
  ④ 주변 상황    같은 시간대 전체 선박의 신호 환경 (배경 비교용)

프레임 이동은 탭 바깥에 두어 어느 탭에서 보든 같은 1분을 가리키게 한다.
"""
import numpy as np
import pandas as pd
import streamlit as st

from . import charts, controls
from aisint.engines.rulebase import data, logic

TITLE = "프레임 슬롯맵"

_SEL_KEY = "slotmap_sel_mmsi"     # ①②③ 이 공유하는 '지금 보고 있는 선박'


def render():
    st.subheader("프레임 슬롯맵 (채널 A/B 통합 · 2,250슬롯/1분)")
    sites = controls.site_filter("slotmap")
    controls.thresholds()
    view, margin = controls.classified_view(sites)
    df = view["df"]

    b = data.get_bundle()
    # 잡음층은 (장소·채널·프레임) 단위. 프레임 하나에 값 하나가 필요한 화면에서는
    # 표시용으로 줄여 쓴다.
    noise_all = controls.filter_sites(data.get_noise_floor(), sites)
    noise_df = data.noise_frame_df(noise_all)
    losses_all = controls.filter_sites(b["losses"], sites)
    frameslots = controls.filter_sites(b["frameslots"], sites)

    frames = view["frames"]
    if len(frames) == 0:
        st.info("표시할 프레임이 없습니다. 수집 장소 선택을 확인하세요.")
        return

    sel_ts = _frame_navigator(frames)
    fdf = data.frame_slice(view, sel_ts)
    flo = _frame_losses(losses_all, noise_df, sel_ts, margin)

    if fdf.empty:
        st.info(f"{sel_ts:%m-%d %H:%M} 프레임에는 수신된 메시지가 없습니다.")
        return

    # ③④ 가 쓰는 시간창. 한 프레임만 보면 표본이 너무 적어 원인을 못 가른다.
    win_min = st.slider("분석 시간 창 (현재 프레임 ± 분) — ②③④ 탭에 적용",
                        2, 60, 10, key="slotmap_win")
    lo = sel_ts - pd.Timedelta(minutes=win_min)
    hi = sel_ts + pd.Timedelta(minutes=win_min + 1)
    wdf = df[df["vsi_time"].between(lo, hi)]
    wlo = losses_all[losses_all["frame"].between(lo, hi)]

    t_map, t_rank, t_diag, t_ctx = st.tabs(
        ["① 슬롯맵", "② 많이 빠진 선박", "③ 선박 진단", "④ 주변 상황"])

    with t_map:
        _render_map(fdf, flo, frameslots, noise_df, sel_ts, margin)
    with t_rank:
        _render_ranking(wdf, wlo, noise_df, margin, win_min, sel_ts)
    with t_diag:
        _render_diagnosis(wdf, wlo, noise_df, margin, sel_ts, win_min)
    with t_ctx:
        _render_context(wdf, fdf, noise_df, sel_ts, margin, win_min)


# ── 프레임 이동 ──────────────────────────────────────────────
def _frame_navigator(frames) -> pd.Timestamp:
    n = len(frames)
    if "rc_frame_idx" not in st.session_state:
        st.session_state.rc_frame_idx = 0
    st.session_state.rc_frame_idx = min(st.session_state.rc_frame_idx, n - 1)

    def _clamp(i):
        return max(0, min(n - 1, i))

    b1, b2, b3 = st.columns([1, 5, 1])
    with b1:
        if st.button("◀ 이전 프레임", key="rc_prev", use_container_width=True):
            st.session_state.rc_frame_idx = _clamp(st.session_state.rc_frame_idx - 1)
    with b3:
        if st.button("다음 프레임 ▶", key="rc_next", use_container_width=True):
            st.session_state.rc_frame_idx = _clamp(st.session_state.rc_frame_idx + 1)
    with b2:
        st.slider("프레임 인덱스 (드래그해서 이동)", 0, max(n - 1, 1),
                  key="rc_frame_idx", format=f"%d / {n-1}",
                  disabled=(n == 1))
    return pd.Timestamp(frames[st.session_state.rc_frame_idx])


def _frame_losses(losses_all, noise_df, sel_ts, margin):
    """이 프레임의 슬롯 특정 유실 + 환경성 여부(신호여유 < margin)."""
    flo = losses_all[losses_all["frame"] == sel_ts]
    if not len(flo):
        return flo
    noise_now = noise_df.set_index("frame")["noise_dbm"].get(sel_ts)
    return flo.assign(is_env=(flo["est_rssi"] - noise_now < margin)
                      if noise_now is not None else False)


# ── ① 슬롯맵 ────────────────────────────────────────────────
def _render_map(fdf, flo, frameslots, noise_df, sel_ts, margin):
    """이 1분의 슬롯 예산 막대 + 슬롯맵. 숫자가 아니라 그림으로 먼저 보여준다."""
    fs = frameslots[frameslots["frame"] == sel_ts]
    status = set(fs["status"]) - {""} if len(fs) else {"메시지 없음"}
    used = float(fs["used_slots"].sum(skipna=True)) if len(fs) else float(len(fdf))
    rx = float(fs["rx_slots"].sum(skipna=True)) if len(fs) else np.nan
    crc = float(fs["crc_fail"].sum(skipna=True)) if len(fs) else 0.0
    # 구간의 첫/마지막 프레임은 그 1분을 통째로 받지 못했다. 그런 프레임의
    # rx_slots − used_slots 를 '로그에서 빠졌다'로 읽으면 수백 개가 손실인 것처럼
    # 보이는데, 실제로는 우리가 그 분의 일부만 켜져 있었던 것뿐이다.
    trustworthy = not status
    log_gap = max(rx - used, 0) if (trustworthy and not np.isnan(rx)) else 0.0
    # '검출조차 안 됨'은 우리가 센 유실 중 CRC 실패로 설명되지 않는 몫이다.
    undetected = max(len(flo) - crc, 0) if trustworthy else 0.0

    st.plotly_chart(
        charts.frame_budget_bar([used, log_gap, crc, undetected],
                                title=f"{sel_ts:%Y-%m-%d %H:%M} 이 1분의 슬롯 행방"),
        use_container_width=True, key="slotmap_budget")
    if "구간 시작/종료" in status:
        st.warning("**이 프레임은 연속 수신 구간의 첫/마지막 분입니다.** 그 1분을 통째로 "
                   "받지 못했으므로 원래 많이 비어 보입니다 — 여기서 '못 받은 슬롯'을 "
                   "유실로 읽으면 안 됩니다. 옆 프레임으로 이동해 비교하세요.")
    elif "FSR 없음" in status:
        st.warning("**이 프레임은 수신기 상태문(FSR)이 없습니다.** 장비는 정상 수신 중이지만 "
                   "상태 출력만 끊긴 구간이라, CRC 실패·장비 수신 슬롯 수를 알 수 없습니다. "
                   "파란 칸(우리 로그)만 실측입니다.")

    viol = int(fdf["is_violation"].sum())
    n_a = int((fdf["channel"] == "A").sum())
    n_b = int((fdf["channel"] == "B").sum())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("수신 메시지", f"{len(fdf):,}", help=f"채널 A {n_a} · 채널 B {n_b}")
    c2.metric("위반", f"{viol:,}")
    c3.metric("슬롯 특정 유실", f"{len(flo):,}",
              help="어느 슬롯이 비었는지까지 아는 유실 — 아래 맵에 빈 사각형")
    c4.metric("CRC 실패", "-" if np.isnan(crc) or not len(fs) else f"{int(crc):,}",
              help="신호는 검출됐지만 깨져서 못 읽은 슬롯 수 (수신기 FSR)")

    sel_mmsi = _vessel_select(sorted(fdf["mmsi"].unique().tolist()))

    fig = charts.combined_slot_map(fdf, highlight_mmsi=sel_mmsi,
                                   losses=flo if len(flo) else None)
    event = st.plotly_chart(fig, use_container_width=True,
                            key=f"rc_map_{st.session_state.rc_frame_idx}",
                            on_select="rerun", selection_mode="points")
    _apply_map_click(event, sel_mmsi)

    st.caption("파랑=채널A · 청록=채널B · 빨강=위반 · 회색=검증 보류 · "
               "빈 사각형=유실(주황은 잡음에 묻힌 환경성 추정, 회색은 원인 미상). "
               "슬롯을 클릭하면 그 선박이 강조되고 **③ 선박 진단** 탭이 그 선박으로 맞춰집니다.")

    _render_frame_table(fdf, noise_df, margin, sel_mmsi)


def _vessel_select(vessels):
    """①②③ 이 공유하는 선박 선택. 슬롯 클릭으로도 바뀐다."""
    if "slotmap_pending_sel" in st.session_state:
        st.session_state[_SEL_KEY] = st.session_state.pop("slotmap_pending_sel")
    cur = st.session_state.get(_SEL_KEY)
    opts = [None] + vessels
    if cur is not None and cur not in vessels:
        opts = [None, cur] + vessels          # 창 밖 선박도 선택을 유지한다
    return st.selectbox(
        "강조·진단할 선박 (슬롯을 클릭해도 선택됩니다)", opts,
        format_func=lambda m: "(선택 안 함)" if m is None else f"MMSI {m}",
        key=_SEL_KEY)


def _apply_map_click(event, sel_mmsi):
    try:
        pts = (event.get("selection") or {}).get("points", []) if event else []
    except AttributeError:
        pts = []
    if not pts:
        return
    cd = pts[0].get("customdata")
    clicked = cd[0] if isinstance(cd, (list, tuple)) else cd
    if clicked is not None and int(clicked) != (sel_mmsi if sel_mmsi is not None else -1):
        st.session_state["slotmap_pending_sel"] = int(clicked)
        st.rerun()


def _render_frame_table(fdf, noise_df, margin, sel_mmsi):
    """선박을 골랐으면 그 선박 전체, 아니면 이 프레임의 위반만."""
    noise_map = noise_df.set_index("frame")["noise_dbm"]
    if sel_mmsi is not None:
        rows = fdf[fdf["mmsi"] == sel_mmsi]
        title = f"선택 선박 MMSI {sel_mmsi} 의 이 프레임 메시지 ({len(rows)}건)"
    else:
        rows = fdf[fdf["is_violation"]]
        title = None

    if not len(rows):
        if sel_mmsi is not None:
            st.info(f"MMSI {sel_mmsi} 는 이 프레임에 메시지가 없습니다.")
        return

    with st.expander("이 프레임 상세 표", expanded=False):
        show = rows.copy()
        show["사유"] = [logic.combined_reason_ko(r, s, m)
                       for r, s, m in zip(show["ri_reason"], show["slot_reason"],
                                          show["ri_missed_count"])]
        show["변침"] = show["changing_course"].map({True: "예", False: "아니오"})
        show["잡음여유(dB)"] = show["vsi_rssi"] - show["frame"].map(noise_map)
        show["환경요인?"] = show["잡음여유(dB)"].lt(margin).map(
            {True: "예(수신한계 근접)", False: ""})
        show = show[["vsi_time", "mmsi", "msg_type", "channel", "vsi_slot", "사유",
                     "환경요인?", "잡음여유(dB)", "speed", "heading", "변침",
                     "vsi_rssi", "vsi_snr", "dist_km"]].rename(columns={
            "vsi_time": "시각", "mmsi": "MMSI", "msg_type": "타입", "channel": "채널",
            "vsi_slot": "슬롯", "speed": "속력(kn)", "heading": "HDG",
            "vsi_rssi": "RSSI", "vsi_snr": "SNR", "dist_km": "거리(km)"})
        show = show.sort_values(["채널", "슬롯"]).round({"거리(km)": 2, "잡음여유(dB)": 0})
        if title:
            st.caption(title)
        else:
            env_n = int((show["환경요인?"] != "").sum())
            st.caption(f"이 프레임의 위반 {len(show)}건 (그중 수신한계 근접 {env_n}건)")
        st.dataframe(show, use_container_width=True, hide_index=True)


# ── ② 많이 빠진 선박 ────────────────────────────────────────
def _render_ranking(wdf, wlo, noise_df, margin, win_min, sel_ts):
    """이 시간창에서 유실이 많은 선박 순. 행을 클릭하면 ③ 이 그 선박으로 바뀐다."""
    st.markdown(f"#### {sel_ts:%m-%d %H:%M} ±{win_min}분 — 보고를 많이 빠뜨린 선박")
    st.caption(
        "**유실 보고 수**는 보고 간격이 기대의 정수배로 벌어진 만큼 센 값입니다 — "
        "간격의 **시작이 이 창 안에 있으면** 그 간격 전체를 셉니다. 창 밖까지 이어진 "
        "긴 침묵도 통째로 잡히므로, 이 창의 수신 메시지 수보다 훨씬 클 수 있습니다"
        "(그 자체가 '오래 사라졌다'는 신호입니다). "
        "**슬롯 특정 유실**은 그중 어느 슬롯이 비었는지까지 확인된 부분집합입니다. "
        "**추정 여유**(유실 순간 추정 RSSI − 잡음층)가 낮으면 잡음에 묻힌 것이고, "
        f"여유가 {margin:.0f}dB 넘게 남는데도 많이 빠졌다면 신호 세기가 아닌 "
        "다른 원인(혼잡·충돌)입니다. **행을 클릭하면 ③ 선박 진단 탭이 그 선박으로 맞춰집니다.**")

    lost = wdf[wdf["ri_reason"].isin(list(logic.RI_HOLD_CODES))]
    if lost.empty and wlo.empty:
        st.success("이 시간창에는 유실로 판정된 보고가 없습니다.")
        return

    noise_map = noise_df.set_index("frame")["noise_dbm"]
    g = lost.groupby("mmsi")
    tbl = pd.DataFrame({
        "유실 보고 수": g["ri_missed_count"].sum(),
        "유실 구간 수": g.size(),
        "유실 추정 RSSI": g["vsi_rssi"].median().round(0),
    })
    tbl["슬롯 특정 유실"] = wlo.groupby("mmsi").size()
    tbl["수신 메시지"] = wdf.groupby("mmsi").size()
    tbl = tbl.fillna({"슬롯 특정 유실": 0, "수신 메시지": 0})
    tbl["유실률(%)"] = (tbl["유실 보고 수"]
                     / (tbl["유실 보고 수"] + tbl["수신 메시지"]) * 100).round(1)
    tbl["추정 여유(dB)"] = (
        lost.assign(mg=lost["vsi_rssi"] - lost["frame"].map(noise_map))
            .groupby("mmsi")["mg"].median().round(0))
    tbl["평균 거리(km)"] = wdf.groupby("mmsi")["dist_km"].mean().round(1)
    tbl["원인 추정"] = np.where(
        tbl["추정 여유(dB)"] < margin, "환경성 (잡음에 묻힘)", "신호는 충분 — 다른 원인")

    tbl = (tbl.reset_index().sort_values("유실 보고 수", ascending=False)
           .astype({"슬롯 특정 유실": int, "수신 메시지": int})
           [["mmsi", "유실 보고 수", "유실률(%)", "슬롯 특정 유실", "수신 메시지",
             "추정 여유(dB)", "원인 추정", "유실 추정 RSSI", "평균 거리(km)"]])

    ev = st.dataframe(tbl, use_container_width=True, hide_index=True, height=420,
                      on_select="rerun", selection_mode="single-row",
                      key="slotmap_rank")
    rows = (ev.get("selection") or {}).get("rows", []) if ev else []
    if rows:
        picked = int(tbl.iloc[rows[0]]["mmsi"])
        if st.session_state.get(_SEL_KEY) != picked:
            st.session_state["slotmap_pending_sel"] = picked
            st.rerun()

    env = int((tbl["추정 여유(dB)"] < margin).sum())
    st.caption(f"유실이 있는 선박 {len(tbl)}척 중 **{env}척**이 환경성(잡음에 묻힘)으로, "
               f"**{len(tbl)-env}척**은 신호 여유가 남는데도 빠뜨렸습니다.")


# ── ③ 선박 진단 ─────────────────────────────────────────────
def _render_diagnosis(wdf, wlo, noise_df, margin, sel_ts, win_min):
    mmsi = st.session_state.get(_SEL_KEY)
    if mmsi is None:
        st.info("① 슬롯맵에서 슬롯을 클릭하거나 ② 표에서 선박을 고르면 "
                "여기에 그 선박의 진단이 나옵니다.")
        return

    msgs = wdf[wdf["mmsi"] == mmsi]
    los = wlo[wlo["mmsi"] == mmsi]
    if msgs.empty:
        st.warning(f"MMSI {mmsi} 는 이 시간창(±{win_min}분)에 수신이 없습니다. "
                   "시간 창을 넓혀 보세요.")
        return

    st.markdown(f"#### MMSI {mmsi} — {sel_ts:%m-%d %H:%M} ±{win_min}분")

    nm = noise_df.set_index("frame")["noise_dbm"]
    marg = (msgs["vsi_rssi"] - msgs["frame"].map(nm)).dropna()
    n_lost = int(msgs["ri_missed_count"].sum())
    n_viol = int(msgs["is_violation"].sum())
    near = int((marg < margin).sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("수신 메시지", f"{len(msgs):,}")
    c2.metric("유실 보고", f"{n_lost:,}",
              help="이 창 안에서 시작된 간격이 기대의 몇 배로 벌어졌는지로 센 값. "
                   "창 밖까지 이어진 침묵도 통째로 들어가므로 수신 건수보다 클 수 있다")
    c3.metric("위반", f"{n_viol:,}")
    c4.metric("수신한계 근접 메시지", f"{near:,} / {len(marg):,}",
              help=f"RSSI − 잡음층 < {margin:.0f}dB 인 수신 건수")

    if len(marg):
        med = float(marg.median())
        if med < margin:
            st.warning(
                f"이 선박은 여유 중앙값이 **{med:.0f}dB** 로 수신한계({margin:.0f}dB) "
                f"아래입니다. {len(msgs):,}건 중 {near:,}건이 한계 안쪽에서 들어왔고 "
                f"유실 {n_lost:,}건이 났습니다 — 신호가 잡음에 묻혀 못 받은 쪽입니다. "
                "아래 거리 패널이 같이 멀어지고 있으면 거리가 원인입니다.")
        elif n_lost:
            st.info(
                f"이 선박은 여유 중앙값이 **{med:.0f}dB** 로 수신한계보다 충분히 "
                f"위인데도 {n_lost:,}건을 빠뜨렸습니다. 신호 세기로는 설명되지 "
                "않으므로 같은 슬롯을 노린 다른 국과의 충돌·혼잡을 의심할 만합니다 "
                "(슬롯 침범 페이지에서 이 MMSI 를 필터해 보세요).")

    st.plotly_chart(charts.vessel_slot_track(msgs, los, mmsi, sel_ts),
                    use_container_width=True, key="slotmap_vtrack")
    st.plotly_chart(
        charts.vessel_signal_track(msgs, noise_df, margin,
                                   loss_frames=los["frame"].tolist(), frame_ts=sel_ts),
        use_container_width=True, key="slotmap_vsignal")

    reasons = pd.concat([
        msgs["ri_reason"].map(lambda c: logic.reason_ko(c) if c else None),
        msgs["slot_reason"].map(lambda c: logic.reason_ko(c) if c else None),
    ]).dropna().value_counts()
    if len(reasons):
        st.caption("이 선박에 붙은 판정 사유 (건수)")
        st.dataframe(reasons.rename_axis("사유").reset_index(name="건수"),
                     use_container_width=True, hide_index=True)


# ── ④ 주변 상황 ─────────────────────────────────────────────
def _render_context(wdf, fdf, noise_df, sel_ts, margin, win_min):
    st.markdown("#### 같은 시간대 전체 선박의 신호 환경")
    vessels_in_frame = fdf["mmsi"].unique()
    window_df = wdf[wdf["mmsi"].isin(vessels_in_frame)]
    violators = set(fdf.loc[fdf["is_violation"], "mmsi"])
    lo = sel_ts - pd.Timedelta(minutes=win_min)
    hi = sel_ts + pd.Timedelta(minutes=win_min + 1)
    noise_win = noise_df[noise_df["frame"].between(lo, hi)]

    st.caption(
        f"현재 프레임({sel_ts:%m-%d %H:%M})에서 송신한 **{len(vessels_in_frame)}척 전체**의 "
        f"±{win_min}분 추이입니다. 한 선박이 나쁜 것인지 그때 환경 전체가 나빴던 것인지 "
        f"가르는 배경 화면으로 씁니다. 파란 반투명 선=정상 선박, 색/주황 선=이 프레임 "
        f"위반 선박({len(violators)}척). 빨간 점선=잡음층, 그 위 음영=수신한계 영역."
    )
    st.plotly_chart(
        charts.context_lines_frame(window_df, sel_ts, violators,
                                   noise_df=noise_win, decode_margin=margin),
        use_container_width=True, key="rc_context_lines")
