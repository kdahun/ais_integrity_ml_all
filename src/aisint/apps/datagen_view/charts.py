"""슬롯맵 그림 — 순수 plotly. streamlit 을 import 하지 않는다.

streamlit 을 안 쓰는 이유는 하나다: **서버를 띄우지 않고도 검증할 수 있어야 한다.**
`tests/datagen_view/smoke_check.py` 가 이 함수를 그대로 불러 trace 수와 점 개수를
확인한다.

격자 규약은 기존 `apps/signal_view/tabs/msg_analysis/charts.py` 와 같게 맞췄다 —
50열 × 45행 = 2,250슬롯, 셀 왼쪽이 채널 A, 오른쪽이 채널 B. 두 화면을 나란히 놓고
봐도 좌표 감각이 어긋나지 않게 하기 위해서다. 다만 **색의 의미는 다르다** —
저쪽은 판정(위반/보류)이고, 여기는 판정을 하지 않는다.

## 칠하는 방식 두 가지

  color_mode="link"   기본. 링크(AIS/ASM)와 채널로 칠한다.
                      **AIS 는 네모, ASM 은 마름모** — 색을 못 가리는 상황에서도
                      기호로 갈린다. 같은 슬롯 번호라도 두 링크는 다른 주파수라
                      겹쳐 보이면 안 되기 때문이다.
  color_mode="truth"  정답지가 붙었을 때. 주입 위반(빨강) · 정상(초록) ·
                      정답지에 없음(회색) 세 갈래. 기호는 그대로 링크를 뜻한다.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from .data import (MAP_COLS, MAP_ROWS, SLOTS_PER_FRAME, TRUTH_CLEAN,
                   TRUTH_INJECTED, TRUTH_MISSING)

# 링크·채널 색. AIS 는 파랑 계열, ASM 은 보라/주황 계열로 멀리서도 갈린다.
LINK_COLOR = {
    ("AIS", "A"): "#4C8DFF", ("AIS", "B"): "#2FBFAE",
    ("ASM", "A"): "#B07BFF", ("ASM", "B"): "#F2A33C",
}
LINK_SYMBOL = {"AIS": "square", "ASM": "diamond"}
LINK_LABEL = {"AIS": "AIS", "ASM": "ASM"}
CH_NOTE = {"AIS": "채널", "ASM": "ASM"}      # ASM 의 A/B 는 ASM1/ASM2 를 뜻한다


def channel_label(link: str, ch: str) -> str:
    """채널 이름. ASM 의 A/B 는 채널이 아니라 ASM1·ASM2(다른 주파수)다."""
    if link == "ASM":
        return {"A": "ASM1", "B": "ASM2"}.get(ch, f"ASM-{ch}")
    return f"채널 {ch}"

TRUTH_COLOR = {TRUTH_INJECTED: "#E4572E", TRUTH_CLEAN: "#3DBE6B",
               TRUTH_MISSING: "#8A93A3"}

EMPTY_COLOR = "rgba(255,255,255,0.06)"
DUP_COLOR = "#FF3B30"
SEL_COLOR = "#FFFFFF"

_OFFSET = {"A": -0.22, "B": +0.22}


def _hover(r) -> str:
    rssi = "-" if pd.isna(r.vsi_rssi) else f"{r.vsi_rssi:.0f}"
    snr = "-" if pd.isna(r.vsi_snr) else f"{r.vsi_snr:.0f}"
    extra = ""
    state = getattr(r, "truth_state", None)
    if state:
        anom = getattr(r, "anomaly_types", "") or "-"
        extra = f"<br>정답지: {state} · {anom}"
    return (f"[{r.link}] 슬롯 {int(r.vsi_slot)} · {channel_label(r.link, r.channel)}"
            f"<br>MMSI {r.mmsi} · Msg {r.msg_type} · {r.sentence_type}"
            f"<br>RSSI {rssi} · SNR {snr} · {int(r.num_slots or 1)}슬롯{extra}")


def slot_map(rows: pd.DataFrame, *, dup_cells: pd.DataFrame | None = None,
             selected_slot: int | None = None, title: str = "",
             color_mode: str = "link") -> go.Figure:
    """한 프레임의 2,250슬롯 격자.

    rows        `data.frame_rows()` 결과 (+ 정답지를 붙였으면 truth_state 포함)
    dup_cells   `data.duplicate_slots()` 결과 — 같은 (링크,채널,슬롯)에 둘 이상
    selected_slot 흰 테두리로 강조할 슬롯 번호
    color_mode  "link" | "truth"

    빈 슬롯도 보이게 하려고 **2,250칸 전부를 먼저 옅게 깔고** 그 위에 점유분을
    올린다. 비어 있는 것과 그리지 않은 것은 다르다.
    """
    fig = go.Figure()

    # ① 바탕 — 슬롯 2,250칸 전부. 이게 있어야 '빈 슬롯'이 눈에 보인다.
    all_slots = list(range(SLOTS_PER_FRAME))
    fig.add_trace(go.Scattergl(
        x=[s % MAP_COLS for s in all_slots],
        y=[s // MAP_COLS for s in all_slots],
        mode="markers", name="빈 슬롯",
        marker=dict(color=EMPTY_COLOR, size=9, symbol="square",
                    line=dict(width=0.5, color="rgba(255,255,255,0.10)")),
        customdata=all_slots,
        hovertemplate="슬롯 %{customdata} (비어 있음)<extra></extra>"))

    # ② 점유 — 링크는 기호로, 채널은 좌/우 위치로 나눈다
    if len(rows):
        if color_mode == "truth" and "truth_state" in rows.columns:
            groups = [(f"{lk} · {st}", sub, TRUTH_COLOR.get(st, "#888"), lk)
                      for (lk, st), sub in rows.groupby(["link", "truth_state"],
                                                        sort=True)]
        else:
            groups = [(f"{LINK_LABEL.get(lk, lk)} {channel_label(lk, ch)} ({len(sub)})",
                       sub, LINK_COLOR.get((lk, ch), "#888"), lk)
                      for (lk, ch), sub in rows.groupby(["link", "channel"], sort=True)]
        for name, sub, color, link in groups:
            if sub.empty:
                continue
            slot = sub["vsi_slot"].astype(int)
            offs = sub["channel"].map(_OFFSET).fillna(0.0)
            fig.add_trace(go.Scattergl(
                x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
                mode="markers", name=name,
                marker=dict(color=color, size=11,
                            symbol=LINK_SYMBOL.get(link, "square"),
                            line=dict(width=0.7, color="#0E1117")),
                customdata=slot.to_numpy(),
                text=[_hover(r) for r in sub.itertuples(index=False)],
                hovertemplate="%{text}<extra></extra>"))

    # ③ 중복 점유 — 정합성 확인의 핵심이라 제일 위에 빨간 테두리로 올린다
    if dup_cells is not None and len(dup_cells):
        slot = dup_cells["vsi_slot"].astype(int)
        offs = dup_cells["channel"].map(_OFFSET).fillna(0.0)
        fig.add_trace(go.Scattergl(
            x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
            mode="markers", name=f"중복 점유 ({len(dup_cells)})",
            marker=dict(color="rgba(0,0,0,0)", size=17, symbol="square",
                        line=dict(width=2.0, color=DUP_COLOR)),
            customdata=slot.to_numpy(),
            text=[f"[{r.link}] 슬롯 {int(r.vsi_slot)} · {r.channel} — {int(r.n)}건 중복"
                  f"<br>MMSI {r.mmsis}" for r in dup_cells.itertuples(index=False)],
            hovertemplate="%{text}<extra></extra>"))

    # ④ 선택 슬롯
    if selected_slot is not None and 0 <= int(selected_slot) < SLOTS_PER_FRAME:
        s = int(selected_slot)
        fig.add_trace(go.Scattergl(
            x=[s % MAP_COLS], y=[s // MAP_COLS],
            mode="markers", name=f"선택: 슬롯 {s}",
            marker=dict(color="rgba(0,0,0,0)", size=22, symbol="square",
                        line=dict(width=2.5, color=SEL_COLOR)),
            hoverinfo="skip"))

    _axes(fig, title)
    return fig


def _axes(fig: go.Figure, title: str) -> None:
    """행=슬롯 시작번호, 열=+0~+49. 슬롯 = 행 라벨 + 열 번호."""
    row_ticks = list(range(0, MAP_ROWS, 5))
    fig.update_layout(
        title=title or "슬롯 = 왼쪽 행번호 + 상단 열번호 · 셀 왼쪽=A, 오른쪽=B · "
                       "네모=AIS, 마름모=ASM",
        height=700, template="plotly_dark",
        margin=dict(l=70, r=20, t=60, b=40),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        dragmode="pan")
    fig.update_xaxes(range=[-0.6, MAP_COLS - 0.4], side="top",
                     tickmode="array", tickvals=list(range(0, MAP_COLS, 5)),
                     ticktext=[f"+{c}" for c in range(0, MAP_COLS, 5)],
                     showgrid=True, gridcolor="rgba(255,255,255,0.12)",
                     zeroline=False, title=None)
    fig.update_yaxes(range=[MAP_ROWS - 0.4, -0.6],
                     tickmode="array", tickvals=row_ticks,
                     ticktext=[str(r * MAP_COLS) for r in row_ticks],
                     showgrid=True, gridcolor="rgba(255,255,255,0.12)",
                     zeroline=False, title="슬롯 시작번호",
                     scaleanchor="x", scaleratio=1)
