"""페이지: 유실 분석 — 보냈지만 수신하지 못한 보고.

유실은 수신 메시지가 아니므로 전체 메시지 수·위반 집계에 포함하지 않는다.
한 화면에 다 쌓지 않고 묻는 질문별로 탭을 나눈다.
  ① 얼마나    총량과 시간대별 추이 (+ 수신기가 잰 CRC 실패를 나란히)
  ② 어디까지  유실이 전파상 어느 단계에서 멈췄나 (우리 로그 / CRC 실패 / 미검출)
  ③ 왜        신호 여유 분포 — 잡음에 묻힌 것과 그렇지 않은 것
  ④ 누가      선박별 순위와 한 척 파고들기
  ⑤ 대조      프레임별 FSR rx_slots vs 우리 로그 (로그 무결성 지표)
"""
import numpy as np
import pandas as pd
import streamlit as st

from . import charts, controls
from aisint.engines.rulebase import data, logic

TITLE = "유실 분석"

_SEL_KEY = "loss_sel_mmsi"


def render():
    st.subheader("유실 분석 (수신하지 못한 보고)")
    st.caption(
        "**유실** = 선박은 규정 주기로 송신했지만 우리 수신국이 받지 못한 보고. "
        "수신 데이터가 아니므로 **전체 메시지 수와 위반 집계에서 제외**하고 여기서 따로 셉니다. "
        "간격이 기대의 정수배(k≥2)로 벌어졌고 그 선박의 달성 최소간격이 규정을 만족할 때 "
        "'유실'로 판정합니다(과소 보고와 구분)."
    )

    sites = controls.site_filter("loss")
    controls.thresholds()
    view, margin = controls.classified_view(sites)
    df = view["df"]

    b = data.get_bundle()
    noise_all = controls.filter_sites(b["noise"], sites)
    losses = controls.filter_sites(b["losses"], sites)
    fs = controls.filter_sites(b["frameslots"], sites)
    # 프레임 하나에 값 하나가 필요한 계산(추정 여유)에는 줄인 잡음층을 쓰고,
    # 그림에는 채널별 원본을 쓴다 — 어느 채널이 나빴는지가 지워지지 않도록.
    noise_map = data.noise_frame_series(noise_all)

    lost_rows = _time_based_losses(df, noise_map)

    _headline(lost_rows, losses, noise_map, margin)

    t1, t2, t3, t4, t5 = st.tabs(
        ["① 얼마나", "② 어디까지 도달했나", "③ 왜 빠졌나", "④ 어느 선박이", "⑤ FSR 대조"])
    with t1:
        _render_trend(lost_rows, noise_all, fs)
    with t2:
        _render_layers(fs, lost_rows)
    with t3:
        _render_cause(lost_rows, noise_all, margin)
    with t4:
        _render_vessels(df, lost_rows, losses, noise_all, noise_map, margin)
    with t5:
        _render_frame_slots(fs)


def _time_based_losses(df, noise_map):
    """시간 기반 유실 행 + 유실 순간의 추정 신호세기·여유.

    유실 신호 세기 추정: 유실 구간의 양옆(직전 행=이 메시지, 직후 행=같은 선박
    다음 수신)의 RSSI 평균. 선박이 한 주기(10~60초) 사이 거의 안 움직이므로
    유실된 보고의 실제 세기에 대한 타당한 근사가 된다.
    """
    rssi_next = df.groupby("mmsi")["vsi_rssi"].shift(-1)
    est_all = (df["vsi_rssi"] + rssi_next) / 2
    mask = df["ri_reason"].isin(list(logic.RI_HOLD_CODES))
    rows = df[mask].assign(est_rssi=est_all[mask])
    return rows.assign(est_margin=rows["est_rssi"] - rows["frame"].map(noise_map))


def _headline(lost_rows, losses, noise_map, margin):
    n_time = int(lost_rows["ri_missed_count"].sum())
    n_env = int(lost_rows.loc[lost_rows["ri_reason"] == "RI_LOST_NOISE",
                              "ri_missed_count"].sum())
    l_margin = losses["est_rssi"] - losses["frame"].map(noise_map)
    n_slot = len(losses)
    n_slot_env = int((l_margin < margin).sum())

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("유실 보고 (시간 기반)", f"{n_time:,}",
              help="보고 간격의 정수배 판정으로 센 총 유실 수 — 개수 집계의 기준")
    c2.metric("그중 환경성 추정", f"{n_env:,}" +
              (f" ({100*n_env/n_time:.0f}%)" if n_time else ""),
              help=f"유실 직전 신호여유 < {margin:.0f}dB (잡음에 묻힘)")
    c3.metric("슬롯 특정 유실", f"{n_slot:,} (환경성 {n_slot_env:,})",
              help="timeout 카운트다운이 정확히 이어져 '어느 슬롯이 비었는지'까지 "
                   "아는 부분집합 — 프레임 슬롯맵에 빈 사각형으로 표시")
    c4.metric("슬롯 미상 (근사)", f"{max(n_time - n_slot, 0):,}",
              help="timeout=0(슬롯 교체) 메시지 자체가 유실되면 다음 슬롯을 알 수 "
                   "없음 → 개수만 집계 (시간 기반 − 슬롯 특정, 근사치)")


# ── ① 얼마나 ────────────────────────────────────────────────
def _render_trend(lost_rows, noise_all, fs):
    bucket = st.select_slider("추이 구간(분)", options=[5, 10, 20, 30, 60], value=10,
                              key="loss_bucket")
    li = lost_rows.set_index("frame")
    per = li["ri_missed_count"].resample(f"{bucket}min").sum()
    est_q = (li["est_rssi"].resample(f"{bucket}min")
             .agg(q25=lambda s: s.quantile(.25), q50="median",
                  q75=lambda s: s.quantile(.75)))

    # 수신기가 실제로 잰 값들 — 우리 판정과 나란히 놓아야 서로를 검증할 수 있다.
    ok = fs[fs["status"] == ""]
    crc = (ok.set_index("frame")["crc_fail"].resample(f"{bucket}min").sum()
           if len(ok) else None)
    noise_ch = noise_all[["frame", "channel", "noise_dbm", "noise_src"]]

    st.plotly_chart(
        charts.loss_timeline(per, noise_ch, bucket, est_rssi_q=est_q,
                             crc_per_bucket=crc),
        use_container_width=True, key="loss_tl")

    n_fsr = int((noise_all["noise_src"] == "FSR").sum())
    st.caption(
        f"**잡음층은 수신기 실측(FSR)을 우선으로 씁니다** — 전체 {len(noise_all):,}개 "
        f"(장소·채널·분) 중 {n_fsr:,}개({100*n_fsr/max(len(noise_all),1):.0f}%)가 실측이고, "
        "FSR 이 없는 분만 수신 메시지의 RSSI−SNR 중앙값으로 메웁니다. 추정치는 수신에 "
        "**성공한** 메시지로만 재기 때문에 실측보다 3~4dB 조용하게 나오므로, 범례에 "
        "실측 비율을 적고 실측이 절반 미만인 채널은 점선으로 그립니다.<br>"
        "**빨간 막대(CRC 실패)는 수신기가 직접 센 값**입니다. 주황(우리 유실 판정)과 같이 "
        "오르내리면 그 시간대 유실은 '신호는 왔는데 깨진' 쪽이고, 주황만 오르면 신호가 "
        "약해 검출조차 안 된 쪽입니다.", unsafe_allow_html=True)


# ── ② 어디까지 도달했나 ─────────────────────────────────────
def _render_layers(fs: pd.DataFrame, lost_rows: pd.DataFrame):
    """유실을 3단계로 나눠 본다 — 우리 로그 / 검출 실패 / 미검출.

    FSR 이 알려주는 세계와 우리가 보는 세계가 다르다.
      ① 장비가 정상 디코딩       rx_slots      → 그중 우리 로그에 남은 것 used_slots
      ② 장비가 검출했으나 실패     crc_fail      ← 진짜 유실. 충돌 쪽
      ③ 장비가 검출조차 못 함      어디에도 없음   ← 진짜 유실. 약신호
    """
    norm = fs[(fs["status"] == "") & fs["crc_fail"].notna()]
    if norm.empty:
        st.info("FSR 이 있는 프레임이 없어 분해할 수 없습니다.")
        return

    per = (lost_rows.groupby(["site_id", "channel", "frame"])["ri_missed_count"]
           .sum().rename("our_lost").reset_index())
    m = norm.merge(per, on=["site_id", "channel", "frame"], how="left")
    m["our_lost"] = m["our_lost"].fillna(0)
    m["detect_rate"] = m["rx_slots"] / (m["rx_slots"] + m["crc_fail"]) * 100

    used = float(m["used_slots"].sum())
    gap = float((m["rx_slots"] - m["used_slots"]).clip(lower=0).sum())
    crc = float(m["crc_fail"].sum())
    undet = float((m["our_lost"] - m["crc_fail"]).clip(lower=0).sum())
    st.plotly_chart(
        charts.frame_budget_bar([used, gap, crc, undet],
                                title="비교 가능한 전 프레임 합계 — 신호가 어디까지 왔나"),
        use_container_width=True, key="loss_stage_bar")

    c1, c2, c3 = st.columns(3)
    c1.metric("장비 검출 성공률", f"{m['detect_rate'].median():.1f}%",
              help="rx_slots / (rx_slots + crc_fail) — 검출된 신호 중 디코딩까지 성공한 비율")
    c2.metric("프레임당 CRC 실패", f"{m['crc_fail'].median():.0f}개",
              help="신호는 검출됐는데 깨져서 못 읽은 건수 — 충돌이거나 중간 세기 잡음")
    c3.metric("검출조차 안 된 유실(추정)",
              f"{(m['our_lost'] - m['crc_fail']).clip(lower=0).median():.0f}개",
              help="우리가 센 유실에서 CRC 실패분을 뺀 나머지 — 신호가 너무 약해 "
                   "장비가 존재조차 모르는 것")

    st.caption(
        "**CRC 실패는 '신호는 왔다'는 증거**입니다. 아예 약해서 검출조차 안 된 것은 "
        "이 통계에도 잡히지 않으므로, 우리가 센 유실 중 CRC 실패로 설명되는 몫이 "
        "곧 '충돌 등으로 깨진' 상한이고 나머지는 약신호로 봅니다."
    )

    tbl = (m.groupby(["site_id", "channel"])
            .agg(프레임=("frame", "size"),
                 수신슬롯=("rx_slots", "median"),
                 CRC실패=("crc_fail", "median"),
                 검출성공률=("detect_rate", "median"),
                 우리유실=("our_lost", "median"),
                 잡음=("noise_dbm", "median"))
            .round(1).reset_index()
            .rename(columns={"site_id": "장소", "channel": "채널"}))
    st.dataframe(tbl, use_container_width=True, hide_index=True)

    a = m[m["channel"] == "A"]["detect_rate"].median()
    bb = m[m["channel"] == "B"]["detect_rate"].median()
    if pd.notna(a) and pd.notna(bb) and abs(a - bb) >= 3:
        worse, better = ("A", "B") if a < bb else ("B", "A")
        st.warning(
            f"**채널 {worse} 의 검출 성공률이 채널 {better} 보다 눈에 띄게 낮습니다** "
            f"({min(a,bb):.1f}% vs {max(a,bb):.1f}%). 두 채널의 수신량은 비슷하므로 "
            f"트래픽 차이로는 설명되지 않습니다. 안테나·수신 경로나 해당 대역의 "
            f"간섭원을 의심할 만합니다.")

    st.caption(
        "참고 — 잡음이 **낮은** 프레임에서 오히려 CRC 실패가 많습니다(장소 안에서 볼 때 "
        "상관 −0.37 ~ −0.39). 조용하면 약한 신호까지 '검출'은 되어 CRC 실패로 잡히고, "
        "시끄러우면 그 신호들이 아예 검출되지 않아 통계에서 사라지기 때문입니다. "
        "그래서 CRC 실패 건수 자체를 수신 품질의 나쁨 지표로 바로 읽으면 안 됩니다."
    )


# ── ③ 왜 빠졌나 ─────────────────────────────────────────────
def _render_cause(lost_rows, noise_all, margin):
    st.plotly_chart(charts.loss_margin_hist(lost_rows["est_margin"], margin),
                    use_container_width=True, key="loss_hist")
    st.caption("유실 '구간'(연속 유실 묶음) 단위 분포입니다. 수신한계 여유 슬라이더를 "
               "움직이면 한계선이 함께 이동합니다.")

    # 판정과 같은 기준으로 센다. 위 히스토그램은 '양옆 보간 RSSI − 프레임 중앙
    # 잡음층'이라 판정(그 메시지 RSSI − 그 장소·채널의 잡음층)과 조금 다르다.
    # 두 숫자가 화면에서 어긋나 보이지 않도록, 개수는 판정 결과로 통일한다.
    env = lost_rows[lost_rows["ri_reason"] == "RI_LOST_NOISE"]
    oth = lost_rows[lost_rows["ri_reason"] != "RI_LOST_NOISE"]
    c1, c2 = st.columns(2)
    c1.metric("환경성 (잡음에 묻힘)", f"{int(env['ri_missed_count'].sum()):,}건",
              help=f"판정 기준: 유실 직전 메시지의 RSSI − 그 장소·채널 잡음층 "
                   f"< {margin:.0f}dB · 평균 거리 {env['dist_km'].mean():.1f} km")
    c2.metric("신호는 충분했는데 유실", f"{int(oth['ri_missed_count'].sum()):,}건",
              help=f"여유 ≥ {margin:.0f}dB 또는 잡음층을 몰라 판정 보류 · "
                   f"평균 거리 {oth['dist_km'].mean():.1f} km")
    st.caption(
        "위 히스토그램과 이 두 숫자는 재는 방법이 약간 다릅니다. 히스토그램은 유실 "
        "**구간**마다 양옆 수신 RSSI 를 보간해 프레임 중앙 잡음층과 비교한 것이고, "
        "여기 개수는 실제 판정(유실 직전 메시지의 RSSI − **그 장소·채널의** 잡음층)을 "
        "그대로 센 **보고 수**입니다. 판정 쪽이 채널까지 맞춰 보므로 더 정확합니다.")

    if len(env) and len(oth):
        st.caption(
            f"환경성 유실은 평균 **{env['dist_km'].mean():.1f} km**, 그렇지 않은 유실은 "
            f"평균 **{oth['dist_km'].mean():.1f} km** 에서 났습니다. 환경성 쪽이 더 멀면 "
            "거리에 따른 신호 약화가 실제로 유실을 만들고 있다는 뜻이고, 둘이 비슷하면 "
            "거리보다 그때그때의 잡음·혼잡이 원인입니다.")

    both = noise_all[noise_all["noise_fsr"].notna()]
    if len(both):
        d = (both["noise_est"] - both["noise_fsr"]).mean()
        st.caption(
            f"이 판정에 쓰인 잡음층은 실측(FSR)이 있으면 실측입니다. 같은 프레임에서 "
            f"우리 추정치는 실측보다 평균 **{d:+.1f} dB** 나옵니다 — 추정만 쓰면 신호 여유를 "
            f"그만큼 크게 봐서 환경성 유실이 '원인 미상'으로 넘어갑니다. "
            "(자세한 비교는 데이터 품질 페이지)")


# ── ④ 어느 선박이 ───────────────────────────────────────────
def _render_vessels(df, lost_rows, losses, noise_all, noise_map, margin):
    g = lost_rows.groupby("mmsi")
    tbl = pd.DataFrame({
        "유실 보고 수": g["ri_missed_count"].sum(),
        "유실 구간 수": g.size(),
        "유실 추정 RSSI": g["est_rssi"].median().round(0),
        "추정 여유(dB)": g["est_margin"].median().round(0),
        "평균 거리(km)": g["dist_km"].mean().round(1),
    })
    tbl["수신 메시지"] = df.groupby("mmsi").size()
    tbl["유실률(%)"] = (tbl["유실 보고 수"]
                     / (tbl["유실 보고 수"] + tbl["수신 메시지"]) * 100).round(1)
    tbl["원인 추정"] = np.where(tbl["추정 여유(dB)"] < margin,
                             "환경성 (잡음에 묻힘)", "신호는 충분 — 다른 원인")
    tbl = (tbl.reset_index().sort_values("유실 보고 수", ascending=False)
           [["mmsi", "유실 보고 수", "유실률(%)", "원인 추정", "추정 여유(dB)",
             "유실 구간 수", "수신 메시지", "유실 추정 RSSI", "평균 거리(km)"]])

    st.caption("유실이 많은 선박 순 — **행을 클릭하면** 아래에 그 선박의 슬롯 궤적과 "
               f"신호 여유가 나옵니다. 추정 여유가 {margin:.0f}dB 미만이면 환경성, "
               "여유가 큰데 유실이 많으면 다른 원인(혼잡/충돌 등)입니다.")
    ev = st.dataframe(tbl, use_container_width=True, hide_index=True, height=330,
                      on_select="rerun", selection_mode="single-row", key="loss_rank")
    rows = (ev.get("selection") or {}).get("rows", []) if ev else []
    if rows:
        st.session_state[_SEL_KEY] = int(tbl.iloc[rows[0]]["mmsi"])

    mmsi = st.session_state.get(_SEL_KEY)
    if mmsi is None:
        st.info("표에서 선박을 클릭하면 그 선박만 파고듭니다.")
        return

    msgs = df[df["mmsi"] == mmsi]
    los = losses[losses["mmsi"] == mmsi]
    if msgs.empty:
        st.warning(f"MMSI {mmsi} 의 수신 메시지가 없습니다.")
        return

    st.markdown(f"#### MMSI {mmsi} 파고들기 "
                f"({msgs['vsi_time'].min():%m-%d %H:%M} ~ "
                f"{msgs['vsi_time'].max():%m-%d %H:%M})")
    st.plotly_chart(charts.vessel_slot_track(msgs, los, mmsi),
                    use_container_width=True, key="loss_vtrack")
    st.plotly_chart(
        charts.vessel_signal_track(msgs, data.noise_frame_df(noise_all), margin,
                                   loss_frames=los["frame"].tolist()),
        use_container_width=True, key="loss_vsignal")


# ── ⑤ FSR 대조 ──────────────────────────────────────────────
def _render_frame_slots(fs: pd.DataFrame):
    """수신기가 받았다는 슬롯 수(FSR)와 우리 로그에 남은 슬롯 수를 프레임별로 대조.

    여기서 세는 '못 받은 슬롯'은 전파상 유실이 아니다. FSR 의 rx_slots 는 장비가
    이미 디코딩에 성공한 슬롯이라, 우리 로그에 없다는 건 장비 출력과 파일 기록
    사이에서 빠졌다는 뜻이다. 그래서 유실량이 아니라 **로그 무결성 지표**로 읽는다.
    """
    st.caption(
        "수신기는 1분마다 '이 프레임에서 슬롯 몇 개가 찼다'(**rx_slots**)를 알려줍니다. "
        "이 값을 우리가 실제로 기록한 슬롯 수와 비교합니다. **rx_slots 는 이미 디코딩에 "
        "성공한 슬롯**이므로, 차이는 전파상 유실이 아니라 장비 출력과 파일 기록 사이의 "
        "손실입니다. 진짜 유실은 옆의 **CRC 실패**(신호는 검출됐으나 디코딩 실패)와 "
        "아예 검출되지 않은 것입니다.<br>"
        "슬롯 수는 메시지 건수와 다릅니다 — Type 5 같은 2파트 메시지는 슬롯을 2개 "
        "차지하므로, 메시지 건수가 아니라 **VDM 파트 수**를 셉니다.",
        unsafe_allow_html=True)

    norm = fs[(fs["status"] == "") & fs["missing_slots"].notna()]
    if norm.empty:
        st.info("비교할 수 있는 프레임이 없습니다.")
        return

    exact = int((norm["missing_slots"] == 0).sum())
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("비교 가능한 프레임", f"{len(norm):,}",
              help="구간 시작·종료 프레임과 FSR 이 없는 프레임은 제외했습니다")
    c2.metric("하나도 안 놓친 프레임", f"{exact:,} ({100*exact/len(norm):.0f}%)")
    c3.metric("프레임당 못 받은 슬롯", f"{norm['missing_slots'].median():.0f}개",
              help="1분에 400개 남짓 들어오는 중 몇 개가 우리 로그에 없는지")
    c4.metric("CRC 실패 (진짜 유실)", f"{int(norm['crc_fail'].sum()):,}",
              help="신호는 검출됐으나 디코딩에 실패한 건수 — 충돌이나 잡음")

    # 구간별 프레임 수 — '보통 1~2개' 같은 감을 잡는 용도
    bins = [-10**6, -1, 0, 2, 5, 10, 10**6]
    names = ["우리가 더 받음", "0개 (안 놓침)", "1~2개", "3~5개", "6~10개", "11개 이상"]
    cut = pd.cut(norm["missing_slots"], bins=bins, labels=names)
    dist = (cut.value_counts().reindex(names).rename_axis("못 받은 슬롯")
            .reset_index(name="프레임 수"))
    dist["비율(%)"] = (dist["프레임 수"] / len(norm) * 100).round(1)
    st.dataframe(dist, use_container_width=True, hide_index=True)

    only_bad = st.checkbox("많이 빠진 프레임만 보기 (6개 이상)", value=False,
                           key="loss_fs_only_bad")
    view = fs if not only_bad else fs[fs["missing_slots"] >= 6]
    show = view.rename(columns={
        "frame": "프레임", "channel": "채널", "rx_slots": "FSR 슬롯수",
        "used_slots": "우리 로그", "missing_slots": "못 받은 슬롯",
        "msgs": "메시지 수", "crc_fail": "CRC 실패",
        "strong_slots": "강신호 슬롯", "noise_dbm": "잡음(dBm)", "status": "상태",
    })[["프레임", "채널", "FSR 슬롯수", "우리 로그", "못 받은 슬롯", "메시지 수",
        "CRC 실패", "강신호 슬롯", "잡음(dBm)", "상태"]]
    st.dataframe(show.sort_values("프레임"), use_container_width=True,
                 hide_index=True, height=360)
    st.caption(
        "**강신호 슬롯** = 그 프레임에서 잡음보다 10dB 이상 강하게 검출된 슬롯 수입니다. "
        "**상태**가 '구간 시작/종료'면 그 1분을 통째로 받지 못해 원래 많이 비어 보이고, "
        "'FSR 없음'이면 장비가 수신은 하는데 상태 문장만 내지 않은 구간이라 비교할 수 "
        "없습니다.")
