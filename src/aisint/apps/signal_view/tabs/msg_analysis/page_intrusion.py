"""페이지: 슬롯 침범 — 살아있는 예약 슬롯을 다른 선박이 차지한 이벤트.

이벤트를 한 건씩 표로 넘겨봐서는 무엇이 문제인지 알 수 없다. 넓은 데서 좁은
데로 내려가게 탭을 나눈다.
  ① 개관        전체 침범을 시간×슬롯 평면에 뿌려 몰린 자리를 먼저 본다
  ② 피해 선박    많이 당한 선박 → 언제 누구에게 당했는지 한 그림으로
  ③ 가해 선박    상습 침범자와 그가 밀어낸 선박들
  ④ 이벤트 상세  한 건을 골라 슬롯맵 + RSSI 점유 이력으로 확인
"""
import pandas as pd
import streamlit as st

from . import charts, controls
from aisint.engines.rulebase import data

TITLE = "슬롯 침범"

_WIN_MIN = 6            # 이벤트 상세 타임라인 창 (침범 프레임 ± 분)
_VICTIM_KEY = "intr_victim"
_INTRUDER_KEY = "intr_intruder"


def render():
    st.subheader("슬롯 침범 (예약 슬롯 점유 이벤트)")
    st.caption(
        "**정의**: 직전 프레임에 선박 F 가 예약한 슬롯에, 이번 프레임 **다른 선박 G 가 "
        "수신되고 F 는 없는** 경우. SOTDMA 의 예약은 두 가지이고 **둘 다 지켜야 합니다** — "
        "`timeout ≥ 1` 이면 다음 프레임에도 **같은 슬롯**(유지), `timeout = 0` 이면 "
        "sub_message 의 offset 만큼 떨어진 **다른 슬롯**(교체)을 다음 프레임에 씁니다. "
        "F 가 그 순간 실제로 송신했는지는 대개 확정할 수 없으므로 위반 집계와는 분리해 "
        "이벤트로만 둡니다. 다만 증거가 두 등급 있습니다 — **'물리적 충돌 확정'** = F 의 "
        "timeout 카운트다운이 그 프레임을 건너뛰고 이어져(예: 직전 3 → 다음 1) 그 사이에 "
        "timeout 2 로 그 슬롯을 썼음이 규칙상 증명된 경우(가장 강함), **'복귀 확증'** = F 가 "
        "바로 다음 프레임에 같은 슬롯으로 돌아와 예약이 계속 살아 있었음이 확인된 경우."
    )

    sites = controls.site_filter("intrusion")
    intr = controls.filter_sites(data.get_bundle()["intrusions"], sites)
    if intr.empty:
        st.info("침범 이벤트가 없습니다.")
        return

    ev_view = data.get_enriched_view(sites)
    noise = data.noise_frame_df(controls.filter_sites(data.get_noise_floor(), sites))

    t1, t2, t3, t4 = st.tabs(
        ["① 개관", "② 피해 선박", "③ 가해 선박", "④ 이벤트 상세"])
    with t1:
        _render_overview(intr)
    with t2:
        _render_victims(intr, ev_view["df"], noise)
    with t3:
        _render_intruders(intr, ev_view["df"], noise)
    with t4:
        _render_event_detail(intr, ev_view)


def _slot_pick(events, key: str):
    """볼 슬롯 선택. 가로축은 언제나 시간이고, 슬롯은 **필터**로만 쓴다.

    기본값을 '가장 많이 다툰 슬롯'으로 둔다. 전체 슬롯으로 보면 그 배가 같은 분에
    다른 슬롯으로 살아 있어서(실측 89%) 신호 선이 끊기지 않고, 그래서 빼앗긴 것처럼
    보이지 않는다. 슬롯 하나로 좁혀야 선이 끊기고 그 자리에 침범 마커가 놓인다.
    """
    top = events["slot"].value_counts()
    opts = [int(s) for s in top.index[:60]] + [None]
    return st.selectbox(
        "볼 슬롯 (한 자리만 봐야 빼앗긴 순간에 선이 끊깁니다)", opts,
        format_func=lambda s: ("전체 슬롯 (선이 끊기지 않음 — 아래 설명 참고)"
                               if s is None else f"슬롯 {s} — 침범 {int(top[s])}회"),
        key=key,
        help="가로축은 항상 시각입니다. 슬롯은 가로축이 아니라 필터로 씁니다 — "
             "슬롯을 가로축에 놓으면 서로 다른 시각의 수신이 한 점에 겹쳐 "
             "'언제'를 알 수 없게 됩니다.")


_FOCUS_CHOICES = {"침범이 몰린 30분": 30, "침범이 몰린 2시간": 120, "전체 기간": None}


def _focus_window(ev, key: str):
    """처음 보여줄 시간 구간. 14시간을 한 번에 그리면 마커가 겹쳐 '언제'가 안 보인다.

    기본은 **침범이 가장 몰린 구간**이다. 아무 데나 잘라 보여주면 조용한 시간대가
    걸려 아무것도 안 보이는 그림이 나온다. 데이터는 전부 들어 있으므로 그래프 아래
    범위 슬라이더를 끌면 그대로 넓어진다.
    """
    label = st.radio("처음 보여줄 구간", list(_FOCUS_CHOICES), horizontal=True, key=key,
                     help="가로축은 항상 시각입니다. 여기서는 처음 보여줄 폭만 정합니다 "
                          "— 그래프 아래 범위 슬라이더로 언제든 넓힐 수 있습니다.")
    minutes = _FOCUS_CHOICES[label]
    if minutes is None or ev.empty:
        return None
    span = ev["frame"].max() - ev["frame"].min()
    if span <= pd.Timedelta(minutes=minutes):
        return None
    # 가장 촘촘한 구간의 중심을 찾는다
    per = ev.set_index("frame").resample(f"{minutes}min").size()
    center = per.idxmax()
    return (center, center + pd.Timedelta(minutes=minutes))


def _event_log(ev, mmsi, role: str, key: str):
    """침범을 **시간 순서대로** 나열한다. 그래프에서 놓친 '언제'를 표로 확인."""
    other = "가해 MMSI" if role == "victim" else "피해 MMSI"
    log = ev.sort_values("frame").copy()
    log["간격"] = log["frame"].diff().dt.total_seconds().div(60).round(0)
    show = log.rename(columns={
        "frame": "시각", "channel": "채널", "slot": "슬롯", "res_kind": "예약",
        "victim_slot_prev": "직전 슬롯",
        "intruder": other, "intruder_rssi": "상대 RSSI",
        "victim_rssi": "내 RSSI", "f_returns": "복귀 확증",
        "victim_proven": "충돌 확정"})
    show["ΔRSSI"] = (show["상대 RSSI"] - show["내 RSSI"]).round(0)
    n_pv = int(log["victim_proven"].sum())
    st.caption(f"MMSI {mmsi} 의 침범 {len(ev):,}건 — **시간 순**입니다. "
               "'앞 침범과의 간격(분)'이 계속 1이면 같은 상황이 여러 프레임 이어진 "
               "것이고, 띄엄띄엄하면 별개의 사건들입니다. "
               f"**충돌 확정 {n_pv:,}건**은 timeout 카운트다운이 그 프레임을 건너뛰고 "
               "이어져, 그때 실제로 송신했음이 증명된 건입니다.")
    st.dataframe(
        show[["시각", "채널", "슬롯", "예약", "직전 슬롯", other, "상대 RSSI",
              "내 RSSI", "ΔRSSI", "충돌 확정", "복귀 확증", "간격"]]
        .rename(columns={"간격": "앞 침범과의 간격(분)"}),
        use_container_width=True, hide_index=True, height=300, key=key)


# ── ① 개관 ──────────────────────────────────────────────────
def _render_overview(intr):
    stronger = (intr["intruder_rssi"] > intr["victim_rssi"])
    both = set(intr["intruder"]) & set(intr["victim"])
    allv = set(intr["intruder"]) | set(intr["victim"])

    kind = intr["res_kind"].value_counts()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("침범 이벤트", f"{len(intr):,}",
              help=f"쓰던 슬롯을 빼앗김(유지) {int(kind.get('유지', 0)):,} · "
                   f"교체 예고한 자리를 빼앗김(교체) {int(kind.get('교체', 0)):,}")
    c2.metric("물리적 충돌 확정", f"{int(intr['victim_proven'].sum()):,}",
              help="피해자의 timeout 카운트다운이 그 프레임을 건너뛰고 그대로 이어져, "
                   "그때 실제로 송신했음이 규칙상 확정된 건 — 두 배가 같은 슬롯에 "
                   "동시에 쏜 진짜 충돌")
    c3.metric("침범자가 더 강한 신호", f"{stronger.mean()*100:.0f}%")
    c4.metric("관련 선박", f"{len(allv)}척",
              help=f"가해 {intr['intruder'].nunique()} · 피해 {intr['victim'].nunique()} "
                   f"— 겹치는 {len(both)}척은 양쪽 모두")

    pv = intr[intr["victim_proven"]]
    if len(pv):
        st.success(
            f"**{len(pv):,}건은 물리적 충돌로 확정됩니다.** 피해자의 timeout 카운트다운이 "
            "그 프레임을 건너뛰고 이어지면(예: 직전 3 → 다음 1) 규칙상 그 사이 프레임에 "
            "timeout 2 로 그 슬롯을 썼다는 뜻이라, **두 배가 같은 슬롯에 동시에 송신**한 것이 "
            "증명됩니다. 우리 수신기는 그중 하나만 디코딩했습니다.\n\n"
            f"이 확정 건에서는 침범자가 더 강한 비율이 "
            f"**{100*(pv['intruder_rssi']>pv['victim_rssi']).mean():.0f}%** 로, 전체 평균"
            f"({stronger.mean()*100:.0f}%)보다 높습니다 — 실제 충돌에서는 강한 신호가 약한 "
            "신호를 덮는다는 포획 효과가 그대로 나타납니다. 나머지 건은 '피해자가 그때 "
            "송신했는지'를 확정할 수 없어 이벤트로만 둡니다.\n\n"
            "교체 예약은 구조적으로 이 확정이 거의 불가능합니다"
            f"({int((intr['res_kind']=='교체').sum()):,}건 중 "
            f"{int(pv['res_kind'].eq('교체').sum())}건) — 새 슬롯에서는 timeout 이 "
            "새로 시작해 카운트다운으로 감쌀 수가 없기 때문입니다.",
            icon="🔬")

    if "교체" in kind.index:
        sw = intr[intr["res_kind"] == "교체"]
        kp = intr[intr["res_kind"] == "유지"]
        st.success(
            f"**슬롯 교체 예고(timeout=0) 자리도 이제 지킵니다 — {len(sw):,}건.** "
            "예전에는 `timeout ≥ 1` 의 '같은 슬롯 유지'만 예약으로 봐서, 선박이 "
            "'다음 프레임엔 저 슬롯을 쓰겠다'고 예고한 자리는 무방비였습니다. "
            f"이 유형은 침범자가 더 강한 비율이 **{100*(sw['intruder_rssi']>sw['victim_rssi']).mean():.0f}%** 로 "
            f"유지형({100*(kp['intruder_rssi']>kp['victim_rssi']).mean():.0f}%)보다 높습니다 — "
            "이미 강한 국이 자리 잡은 슬롯으로 옮겨 들어가다 묻힌 모습이라 "
            "물리적 충돌로 설명이 됩니다.")

    # 가해/피해 선박 수가 비슷해 보이는 것은 중복이 아니다. 실제로 같은 배들이
    # 역할을 바꿔 가며 나타난다 — 그 사실을 숨기지 말고 숫자로 보여준다.
    pairs = set(zip(intr["intruder"], intr["victim"]))
    recip = sum(1 for a, v in pairs if (v, a) in pairs)
    st.info(
        f"**가해와 피해가 같은 선박 무리입니다.** 관련 {len(allv)}척 중 "
        f"**{len(both)}척**이 가해와 피해 양쪽에 다 나옵니다. 가해-피해 조합 "
        f"{len(pairs):,}개 중 **{recip:,}개**는 반대 방향(서로 밀어낸 관계)도 "
        f"함께 있습니다. 가해자 수({intr['intruder'].nunique()})와 피해자 수"
        f"({intr['victim'].nunique()})가 비슷한 것은 이벤트가 중복돼서가 아니라, "
        "혼잡한 해역에서 같은 배들이 서로의 슬롯을 번갈아 차지하기 때문입니다.")

    n_site = intr["site_id"].nunique()
    if n_site > 1:
        dup = intr.groupby(["channel", "slot", "frame", "victim", "intruder"]).size()
        n_dup = int((dup > 1).sum())
        st.caption(
            f"장소를 넘어 같은 (채널·슬롯·분·가해·피해)로 겹치는 이벤트는 "
            f"**{n_dup}건**입니다. 두 수신국이 같은 침범을 각자 본 경우가 여기 "
            "해당하는데, 이 데이터에서는 두 장소의 수집 시간대가 겹치지 않아 "
            "0 이 정상입니다.")

    st.plotly_chart(charts.intrusion_overview(intr), use_container_width=True,
                    key="intr_overview")


# ── ② 피해 선박 ─────────────────────────────────────────────
def _render_victims(intr, enriched, noise):
    st.caption("빼앗긴 횟수가 많은 선박 순 — **행을 클릭하면** 그 선박의 신호 세기 "
               "선 그래프 위에 침범 순간이 표시됩니다.")
    tbl = (intr.groupby("victim")
               .agg(빼앗긴횟수=("victim", "size"),
                    가해선박수=("intruder", "nunique"),
                    충돌확정=("victim_proven", "sum"),
                    복귀확증=("f_returns", "sum"),
                    평균RSSI=("victim_rssi", "mean"),
                    다툰슬롯수=("slot", "nunique"))
               .sort_values("빼앗긴횟수", ascending=False)
               .reset_index().rename(columns={"victim": "피해 MMSI"})
               .round({"평균RSSI": 0}))
    tbl["복귀확증"] = tbl["복귀확증"].astype(int)
    tbl["충돌확정"] = tbl["충돌확정"].astype(int)
    tbl["교체 예약"] = (intr[intr["res_kind"] == "교체"].groupby("victim").size()
                    .reindex(tbl["피해 MMSI"]).fillna(0).astype(int).values)
    _rank_drilldown(tbl, "피해 MMSI", _VICTIM_KEY, "intr_victim_rank")

    mmsi = st.session_state.get(_VICTIM_KEY)
    if mmsi is None:
        st.info("표에서 선박을 클릭하세요.")
        return
    ev = intr[intr["victim"] == mmsi]
    own = enriched[enriched["mmsi"] == mmsi]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("빼앗긴 횟수", f"{len(ev):,}")
    c2.metric("가해 선박", f"{ev['intruder'].nunique()}척")
    stronger = (ev["intruder_rssi"] > ev["victim_rssi"]).mean() * 100
    c3.metric("가해자가 더 강했던 비율", f"{stronger:.0f}%")
    c4.metric("물리적 충돌 확정", f"{int(ev['victim_proven'].sum()):,}",
              help="timeout 카운트다운이 그 프레임을 건너뛰고 이어져, 이 선박이 "
                   "그때 실제로 그 슬롯에 송신했음이 증명된 건")

    if stronger < 20 and len(ev) >= 50:
        st.warning(
            f"이 선박은 침범당한 {len(ev):,}회 중 가해자가 더 강했던 경우가 "
            f"**{stronger:.0f}%** 뿐입니다(평균 수신 {ev['victim_rssi'].mean():.0f} dBm 로 "
            "아주 강한 신호). 더 강한 신호가 약한 신호에 묻혀 사라지는 것은 물리적으로 "
            "잘 일어나지 않으므로, 이 이벤트들은 **충돌이 아니라 이 선박이 그 프레임에 "
            "실제로 송신하지 않았을(예약을 일찍 놓았을) 가능성**이 큽니다. 예약 규칙 "
            "위반 쪽으로 읽어야 하는 사례입니다.")

    p1, p2 = st.columns([1, 1.3])
    with p1:
        slot = _slot_pick(ev, "intr_victim_slot")
    ev_v, own_v, others = _scope(ev, own, enriched, mmsi, slot)
    with p2:
        focus = _focus_window(ev_v, "intr_victim_focus")
    st.plotly_chart(
        charts.intrusion_signal_lines(own_v, ev_v, mmsi, others=others, slot=slot,
                                      noise_df=noise, focus=focus),
        use_container_width=True, key="intr_victim_lines")
    _lines_caption(slot)

    _event_log(ev_v, mmsi, "victim", "intr_victim_log")

    with st.expander("같은 내용을 슬롯 궤적으로 보기 (x=시간, y=슬롯 번호)"):
        st.plotly_chart(charts.intrusion_victim_timeline(ev_v, own_v, mmsi),
                        use_container_width=True, key="intr_victim_tl")


def _lines_caption(slot):
    st.caption(
        "가로축이 시각이므로 **표시된 자리가 곧 침범이 일어난 시점**입니다. "
        "파란/청록 선 = 이 선박의 RSSI, 색 마름모·삼각형 = 그 자리를 차지한 선박의 "
        "RSSI(**색 = 가해 선박**, 마름모 = 쓰던 슬롯(timeout≥1), 삼각형 = 교체 예고"
        "(timeout=0 의 offset) 자리), 둘을 잇는 붉은 세로선 = ΔRSSI, 주황 빈 동그라미 = "
        "예약 당시 내 세기입니다. 같은 색이 시간축을 따라 반복되면 그 배와 계속 "
        "부딪히고 있다는 뜻입니다.")
    if slot is None:
        st.warning(
            "**지금은 전체 슬롯을 겹쳐 보고 있어서, 침범이 나도 신호 선이 끊기지 "
            "않습니다.** 이 배는 1분에 여러 슬롯을 쓰기 때문입니다(전체 선박·프레임의 "
            "86%가 2슬롯 이상). 슬롯 하나를 빼앗긴 순간에도 나머지 슬롯으로는 계속 "
            "수신되므로 — 실제로 침범 이벤트의 **89%가 같은 분에 다른 슬롯으로는 "
            "수신**됐습니다 — 선만 보면 멀쩡해 보입니다. **위에서 슬롯 하나를 고르면** "
            "그 자리의 이력만 남아 빼앗긴 분에 선이 끊깁니다.")
    else:
        st.info(
            f"**슬롯 {slot} 만 보고 있습니다.** 선이 끊긴 분이 이 배가 그 자리에서 "
            "사라진 때이고, 그 자리에 찍힌 마커가 대신 들어온 배입니다. 회색·색 "
            "동그라미는 침범으로 잡히지 않은 다른 배의 점유까지 포함하므로, 이 자리가 "
            "원래 얼마나 붐비는 슬롯인지도 같이 읽을 수 있습니다.")


def _scope(ev, own, enriched, mmsi, slot):
    """슬롯 필터 적용. 슬롯을 고르면 그 자리를 쓴 '다른 배들'까지 같이 돌려준다."""
    if slot is None:
        return ev, own, None
    ev_s = ev[ev["slot"] == slot]
    chans = set(ev_s["channel"])
    own_s = own[(own["vsi_slot"] == slot) & own["channel"].isin(chans)]
    others = enriched[(enriched["vsi_slot"] == slot)
                      & enriched["channel"].isin(chans)
                      & (enriched["mmsi"] != mmsi)]
    return ev_s, own_s, others[["vsi_time", "mmsi", "vsi_rssi"]]

    top = (ev.assign(d=ev["intruder_rssi"] - ev["victim_rssi"])
             .groupby("intruder")
             .agg(횟수=("d", "size"), 평균ΔRSSI=("d", "mean"),
                  첫침범=("frame", "min"), 마지막침범=("frame", "max"))
             .round({"평균ΔRSSI": 0})
             .sort_values("횟수", ascending=False)
             .reset_index().rename(columns={"intruder": "가해 MMSI"}))
    st.caption(f"MMSI {mmsi} 를 밀어낸 선박들 — ΔRSSI 가 크게 양수면 그 선박이 "
               "훨씬 강한 신호로 들어와 이쪽이 묻힌 것입니다.")
    st.dataframe(top, use_container_width=True, hide_index=True, height=260)


# ── ③ 가해 선박 ─────────────────────────────────────────────
def _render_intruders(intr, enriched, noise):
    st.caption("남의 예약 슬롯을 차지한 횟수가 많은 선박 순 — **행을 클릭하면** "
               "그 선박이 언제 어느 슬롯에서 누구를 밀어냈는지 보여줍니다.")
    tbl = (intr.groupby("intruder")
               .agg(가해횟수=("intruder", "size"),
                    피해선박수=("victim", "nunique"),
                    평균RSSI=("intruder_rssi", "mean"),
                    다툰슬롯수=("slot", "nunique"))
               .sort_values("가해횟수", ascending=False)
               .reset_index().rename(columns={"intruder": "가해 MMSI"})
               .round({"평균RSSI": 0}))
    _rank_drilldown(tbl, "가해 MMSI", _INTRUDER_KEY, "intr_intruder_rank")

    mmsi = st.session_state.get(_INTRUDER_KEY)
    if mmsi is None:
        st.info("표에서 선박을 클릭하세요.")
        return
    ev = intr[intr["intruder"] == mmsi].rename(
        columns={"victim": "intruder", "intruder": "victim",
                 "victim_rssi": "intruder_rssi", "intruder_rssi": "victim_rssi"})
    own = enriched[enriched["mmsi"] == mmsi]
    st.caption(f"※ 아래 그림은 관점을 뒤집어 그립니다 — 파란/청록 선이 MMSI {mmsi} "
               "자신의 신호, 색 표시는 그가 밀어낸 상대의 신호입니다. 가로축은 "
               "시각이므로 표시된 자리가 곧 밀어낸 시점입니다.")
    p1, p2 = st.columns([1, 1.3])
    with p1:
        slot = _slot_pick(ev, "intr_intruder_slot")
    ev_v, own_v, others = _scope(ev, own, enriched, mmsi, slot)
    with p2:
        focus = _focus_window(ev_v, "intr_intruder_focus")
    st.plotly_chart(
        charts.intrusion_signal_lines(own_v, ev_v, mmsi, others=others, slot=slot,
                                      noise_df=noise, focus=focus),
        use_container_width=True, key="intr_intruder_lines")
    _lines_caption(slot)

    _event_log(ev_v, mmsi, "intruder", "intr_intruder_log")

    with st.expander("같은 내용을 슬롯 궤적으로 보기 (x=시간, y=슬롯 번호)"):
        st.plotly_chart(charts.intrusion_victim_timeline(ev_v, own_v, mmsi),
                        use_container_width=True, key="intr_intruder_tl")

    n_both = int(((intr["victim"] == mmsi)).sum())
    if n_both:
        st.info(f"MMSI {mmsi} 는 {len(ev):,}회 남의 슬롯을 차지했지만, 반대로 "
                f"**{n_both:,}회는 자기 슬롯을 빼앗겼습니다.** 일방적인 가해자가 "
                "아니라 혼잡한 슬롯 대역을 같이 쓰는 배들 중 하나입니다.")


def _rank_drilldown(tbl, mmsi_col, state_key, widget_key):
    ev = st.dataframe(tbl, use_container_width=True, hide_index=True, height=300,
                      on_select="rerun", selection_mode="single-row", key=widget_key)
    rows = (ev.get("selection") or {}).get("rows", []) if ev else []
    if rows:
        st.session_state[state_key] = int(tbl.iloc[rows[0]][mmsi_col])


# ── ④ 이벤트 상세 ───────────────────────────────────────────
def _render_event_detail(intr, ev_view):
    f1, f2, f3 = st.columns([1, 1, 2])
    only_bracket = f1.toggle("복귀 확증만", value=True, key="in_bracket",
                             help="피해자가 다음 프레임에 같은 슬롯으로 복귀한, "
                                  "예약 지속이 확증된 이벤트만")
    ch_pick = f2.radio("채널", ["전체", "A", "B"], horizontal=True, key="in_ch")
    kind_pick = f2.radio("예약 종류", ["전체", "유지", "교체"], horizontal=True,
                         key="in_kind",
                         help="유지=timeout≥1 로 쓰던 슬롯 · 교체=timeout=0 의 "
                              "offset 으로 예고한 슬롯")
    mmsi_pool = sorted(set(intr["intruder"]) | set(intr["victim"]))
    mmsi_pick = f3.selectbox("MMSI 필터 (가해 또는 피해)", [None] + mmsi_pool,
                             format_func=lambda m: "(전체)" if m is None else f"MMSI {m}",
                             key="in_mmsi")

    view = intr
    if only_bracket:
        view = view[view["f_returns"]]
    if ch_pick != "전체":
        view = view[view["channel"] == ch_pick]
    if kind_pick != "전체":
        view = view[view["res_kind"] == kind_pick]
    if mmsi_pick is not None:
        view = view[(view["intruder"] == mmsi_pick) | (view["victim"] == mmsi_pick)]
    if view.empty:
        st.info("조건에 맞는 이벤트가 없습니다.")
        return

    show = view.copy()
    show["ΔRSSI(dB)"] = (show["intruder_rssi"] - show["victim_rssi"]).round(0)
    show = show.rename(columns={
        "frame": "프레임", "channel": "채널", "slot": "슬롯",
        "res_kind": "예약", "victim_slot_prev": "직전 슬롯",
        "victim": "피해 MMSI", "victim_rssi": "피해 RSSI",
        "intruder": "가해 MMSI", "intruder_rssi": "가해 RSSI",
        "f_returns": "복귀 확증"})
    cols = ["프레임", "채널", "슬롯", "예약", "직전 슬롯", "피해 MMSI", "피해 RSSI",
            "가해 MMSI", "가해 RSSI", "ΔRSSI(dB)", "복귀 확증"]
    st.caption(f"침범 이벤트 {len(show):,}건 — 행을 클릭하면 아래에 상세가 표시됩니다 "
               "(ΔRSSI>0 이면 침범자가 더 강함)")
    ev = st.dataframe(show[cols], use_container_width=True, hide_index=True,
                      height=280, on_select="rerun", selection_mode="single-row",
                      key="in_events")

    sel_rows = (ev.get("selection") or {}).get("rows", []) if ev else []
    if sel_rows:
        e = view.iloc[sel_rows[0]]
    else:
        e = view.iloc[0]          # 기본: 첫 이벤트 (행 클릭 시 교체)
        st.caption("→ 아래는 **첫 이벤트** 상세입니다. 표에서 행을 클릭하면 바뀝니다.")

    st.divider()
    st.markdown(f"#### {pd.Timestamp(e['frame']):%Y-%m-%d %H:%M} · 채널 {e['channel']} · "
                f"슬롯 {int(e['slot'])} — 피해 {e['victim']} ← 가해 {e['intruder']}")

    d1, d2, d3 = st.columns(3)
    d1.metric(f"피해자 {e['victim']} RSSI", f"{e['victim_rssi']:.0f} dBm",
              help="직전 프레임(예약 시점)의 수신 세기")
    d2.metric(f"침범자 {e['intruder']} RSSI", f"{e['intruder_rssi']:.0f} dBm",
              delta=f"{e['intruder_rssi']-e['victim_rssi']:+.0f} dB vs 피해자")
    back = (f"{e['victim_rssi_after']:.0f} dBm" if pd.notna(e["victim_rssi_after"])
            else "미복귀")
    d3.metric("피해자 복귀 RSSI (다음 프레임)", back,
              help="복귀했다면 예약이 계속 살아있었다는 확증(브라킷)")

    enriched = ev_view["df"]
    lo = pd.Timestamp(e["frame"]) - pd.Timedelta(minutes=_WIN_MIN)
    hi = pd.Timestamp(e["frame"]) + pd.Timedelta(minutes=_WIN_MIN + 1)
    hist = enriched[(enriched["channel"] == e["channel"])
                    & (enriched["vsi_slot"] == e["slot"])
                    & (enriched["vsi_time"].between(lo, hi))]
    st.plotly_chart(
        charts.intrusion_rssi_timeline(hist, e["victim"], e["intruder"],
                                       pd.Timestamp(e["frame"]),
                                       int(e["slot"]), e["channel"]),
        use_container_width=True, key="in_timeline")

    fdf = data.frame_slice(ev_view, e["frame"])
    fev = intr[intr["frame"] == e["frame"]]
    st.plotly_chart(
        charts.intrusion_slot_map(fdf, fev, sel_slot=int(e["slot"]),
                                  sel_channel=e["channel"]),
        use_container_width=True, key="in_map")
