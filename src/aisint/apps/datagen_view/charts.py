"""슬롯 격자 — 순수 plotly. streamlit 을 import 하지 않는다.

streamlit 을 안 쓰는 이유는 하나다: **서버를 띄우지 않고도 검증할 수 있어야 한다.**
`tests/datagen_view/smoke_check.py` 가 이 함수를 그대로 불러 격자 모양과 칠해진 칸
수를 확인한다.

## 점이 아니라 표다 (2026-09-04 변경)

전에는 `Scattergl` 로 점을 찍었다. 점은 칸 경계가 없어서 "몇 번째 슬롯인가"를 눈으로
세어야 했다. 지금은 **Heatmap** 이다 — 칸마다 고유한 자리를 갖고, `xgap`/`ygap` 이
칸 사이에 실선 간격을 넣어 경계가 또렷하다. 데이터가 없는 칸은 `NaN` 이라 아예
칠해지지 않는다(빈 칸이 비어 보인다).

## 격자 규약 — 한 칸 = (슬롯, 채널)

    x = 슬롯%50 × 2 + (채널 A → 0, B → 1)      열 100개
    y = 슬롯//50                                 행 45개
    슬롯 = y × 50 + x//2

채널을 칸으로 나눈 이유는 **채널 A 와 B 가 다른 주파수**여서다. 한 칸에 겹쳐 그리면
서로 다른 물리 자원이 충돌한 것처럼 보인다. 나뉘어 있으므로 한 칸에 둘 이상이 오는
경우는 링크(AIS/ASM)가 다르거나 VDM·VDO 사본일 때뿐이다 — `data.cell_verdict()` 참조.

칸 안에는 **글자를 넣지 않는다.** 4,500칸이라 어차피 읽을 수 없고, 넣으면 그리는 데만
몇 초가 걸린다. 대신 hover 첫 줄에 슬롯 번호를 넣었다.

## 제목과 범례가 겹치던 문제

축 제목과 legend 를 둘 다 `y=1.02` 에 두어 글자가 겹쳤다. 지금은 **축 위에 제목을 두지
않는다** — 제목은 화면(streamlit) 쪽 마크다운이 맡고, 여기서는 legend 에게 그 자리를
통째로 준다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .data import (MAP_COLS, MAP_ROWS, SLOTS_PER_FRAME, TRUTH_CLEAN,
                   TRUTH_INJECTED, TRUTH_MISSING)

GRID_COLS = MAP_COLS * 2          # 슬롯 열 50개 × 채널 2 = 100
GRID_ROWS = MAP_ROWS              # 45

LINK_LABEL = {"AIS": "AIS", "ASM": "ASM"}


def channel_label(link: str, ch: str) -> str:
    """채널 이름. ASM 의 A/B 는 채널이 아니라 ASM1·ASM2(다른 주파수)다."""
    if link == "ASM":
        return {"A": "ASM1", "B": "ASM2"}.get(ch, f"ASM-{ch}")
    return f"채널 {ch}"


# ── 색 기준 세 가지 ──────────────────────────────────────────
# 각 기준은 (범례이름 → 색) 사전 하나로 정의된다. 칸의 z 값은 그 사전의 인덱스다.

TRUTH_COLORS = {
    TRUTH_INJECTED: "#E4572E",
    TRUTH_CLEAN: "#3DBE6B",
    TRUTH_MISSING: "#8A93A3",
}

LINK_COLORS = {
    "AIS 채널 A": "#4C8DFF", "AIS 채널 B": "#2FBFAE",
    "ASM ASM1": "#B07BFF", "ASM ASM2": "#F2A33C",
}

# 메시지 종류 색 — 위치보고(1·3)는 파랑 계열, 기지국·제어는 따뜻한 계열.
MSG_COLORS = {
    "Msg 1": "#4C8DFF", "Msg 3": "#2FBFAE", "Msg 4": "#F2C14E",
    "Msg 5": "#9AD1D4", "Msg 6": "#C77DFF", "Msg 7": "#7F7EFF",
    "Msg 10": "#59C3C3", "Msg 11": "#52B788", "Msg 12": "#E07A5F",
    "Msg 13": "#F4A261", "Msg 15": "#FF4D6D", "Msg 16": "#D62828",
    "Msg 20": "#E4572E", "Msg 22": "#B5838D", "Msg 23": "#6D6875",
}
MSG_FALLBACK = "#8A93A3"

DUP_COLOR = "#FF3B30"
SEL_COLOR = "#FFFFFF"
EMPTY_BG = "rgba(255,255,255,0.035)"      # 빈 칸 바탕 (칸 자리는 보이되 비어 보이게)

COLOR_MODES = ("truth", "link", "msgtype")
MODE_LABEL = {"truth": "정답지 상태", "link": "링크·채널", "msgtype": "메시지 종류"}


def cell_xy(slot, channel):
    """(슬롯, 채널) → 격자 좌표 (x, y)."""
    ch = 0 if channel == "A" else 1
    return (slot % MAP_COLS) * 2 + ch, slot // MAP_COLS


def xy_to_cell(x: float, y: float) -> tuple[int, str]:
    """격자 좌표 → (슬롯, 채널). `cell_xy` 의 역함수 — 클릭 처리에 쓴다."""
    xi, yi = int(round(x)), int(round(y))
    xi = max(0, min(GRID_COLS - 1, xi))
    yi = max(0, min(GRID_ROWS - 1, yi))
    return yi * MAP_COLS + xi // 2, ("A" if xi % 2 == 0 else "B")


def _category_of(row, mode: str) -> str:
    if mode == "truth":
        return str(row.get("truth_state") or TRUTH_MISSING)
    if mode == "msgtype":
        return f"Msg {int(row['msg_type'])}"
    return f"{LINK_LABEL.get(row['link'], row['link'])} " \
           f"{channel_label(row['link'], row['channel'])}"


def _palette(mode: str, cats: list[str]) -> dict:
    base = {"truth": TRUTH_COLORS, "link": LINK_COLORS,
            "msgtype": MSG_COLORS}[mode]
    return {c: base.get(c, MSG_FALLBACK) for c in cats}


def slot_grid(rows: pd.DataFrame, *, color_mode: str = "link",
              selected_slot: int | None = None,
              selected_channel: str | None = None,
              dup_cells: pd.DataFrame | None = None,
              uirevision: str = "grid",
              height: int | None = None) -> go.Figure:
    """한 프레임의 슬롯 격자 (45행 × 100열 = 슬롯 2,250 × 채널 2).

    rows          `data.frame_rows()`/`slice_frame()` 결과 (+ truth_state 선택)
    color_mode    "truth" | "link" | "msgtype"
    selected_slot 흰 테두리로 강조할 슬롯
    dup_cells     `data.duplicate_slots()` — 빨간 테두리
    uirevision    이 값이 같으면 **확대·이동 상태가 유지된다.** 탭을 오가도 같은
                  자리를 보게 하려고 색 기준이 아니라 프레임으로 정한다.
    """
    z = np.full((GRID_ROWS, GRID_COLS), np.nan)
    n_at = np.zeros((GRID_ROWS, GRID_COLS), dtype=int)
    slot_at = np.zeros((GRID_ROWS, GRID_COLS), dtype=int)
    ch_at = np.empty((GRID_ROWS, GRID_COLS), dtype=object)
    label_at = np.empty((GRID_ROWS, GRID_COLS), dtype=object)
    who_at = np.empty((GRID_ROWS, GRID_COLS), dtype=object)

    for y in range(GRID_ROWS):
        for x in range(GRID_COLS):
            slot_at[y, x] = y * MAP_COLS + x // 2
            ch_at[y, x] = "A" if x % 2 == 0 else "B"
            label_at[y, x] = ""
            who_at[y, x] = ""

    cats: list[str] = []
    if len(rows):
        cat_series = rows.apply(lambda r: _category_of(r, color_mode), axis=1)
        # 메시지 종류는 글자순이 아니라 번호순이어야 한다 (Msg 3 이 Msg 20 앞)
        key = ((lambda c: int(c.split()[1])) if color_mode == "msgtype" else None)
        cats = sorted(set(cat_series), key=key)
        idx = {c: i for i, c in enumerate(cats)}
        for (slot, ch), sub in rows.assign(_cat=cat_series).groupby(
                ["vsi_slot", "channel"], sort=False):
            x, y = cell_xy(int(slot), ch)
            if not (0 <= x < GRID_COLS and 0 <= y < GRID_ROWS):
                continue
            # 한 칸에 여러 건이면 첫 범주로 칠하고 건수를 hover 에 적는다
            z[y, x] = idx[sub["_cat"].iloc[0]]
            n_at[y, x] = len(sub)
            label_at[y, x] = " / ".join(sorted(set(sub["_cat"])))
            who_at[y, x] = " · ".join(
                f"{r.link} Msg{int(r.msg_type)} MMSI {r.mmsi}"
                for r in sub.head(4).itertuples(index=False))
            if len(sub) > 4:
                who_at[y, x] += f" 외 {len(sub) - 4}건"

    pal = _palette(color_mode, cats)
    fig = go.Figure()

    # ① 바탕 — 4,500칸 전부. 빈 칸도 '자리'가 보여야 몇 번째 슬롯인지 세지 않는다.
    fig.add_trace(go.Heatmap(
        z=np.zeros((GRID_ROWS, GRID_COLS)),
        colorscale=[[0, EMPTY_BG], [1, EMPTY_BG]],
        showscale=False, xgap=1, ygap=1, hoverinfo="skip", name="빈 칸"))

    # ② 데이터 — NaN 인 칸은 그려지지 않아 바탕이 그대로 보인다
    colorscale, n = [], max(len(cats), 1)
    for i, c in enumerate(cats):
        colorscale += [[i / n, pal[c]], [(i + 1) / n, pal[c]]]
    if not cats:
        colorscale = [[0, EMPTY_BG], [1, EMPTY_BG]]

    custom = np.dstack([slot_at, ch_at, n_at, label_at, who_at])
    fig.add_trace(go.Heatmap(
        z=z, zmin=-0.5, zmax=max(len(cats) - 0.5, 0.5),
        colorscale=colorscale, showscale=False, xgap=1, ygap=1,
        customdata=custom,
        hovertemplate=("<b>슬롯 %{customdata[0]}</b> · 채널 %{customdata[1]}"
                       "<br>%{customdata[2]}건 · %{customdata[3]}"
                       "<br>%{customdata[4]}<extra></extra>")))

    # ③ 범례 — Heatmap 은 범례를 못 만든다. 보이지 않는 점으로 항목만 세운다.
    for c in cats:
        fig.add_trace(go.Scatter(
            x=[None], y=[None], mode="markers", name=c, showlegend=True,
            marker=dict(size=12, symbol="square", color=pal[c],
                        line=dict(width=0.5, color="#0E1117")),
            hoverinfo="skip"))

    # ④ 중복 점유 — 테두리만. 정합성 확인의 핵심이라 제일 위에 올린다.
    if dup_cells is not None and len(dup_cells):
        xs, ys = [], []
        for r in dup_cells.itertuples(index=False):
            x, y = cell_xy(int(r.vsi_slot), r.channel)
            xs.append(x)
            ys.append(y)
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="markers", name=f"중복 점유 ({len(xs)})",
            marker=dict(color="rgba(0,0,0,0)", size=13, symbol="square",
                        line=dict(width=2, color=DUP_COLOR)),
            hoverinfo="skip"))

    # ⑤ 선택 칸
    if selected_slot is not None and 0 <= int(selected_slot) < SLOTS_PER_FRAME:
        chans = [selected_channel] if selected_channel else ["A", "B"]
        xs = [cell_xy(int(selected_slot), c)[0] for c in chans]
        ys = [cell_xy(int(selected_slot), c)[1] for c in chans]
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="markers", name=f"선택: 슬롯 {int(selected_slot)}",
            marker=dict(color="rgba(0,0,0,0)", size=15, symbol="square",
                        line=dict(width=2.5, color=SEL_COLOR)),
            hoverinfo="skip"))

    _axes(fig, uirevision, height)
    return fig


def _axes(fig: go.Figure, uirevision: str, height: int | None = None) -> None:
    """행=슬롯 시작번호, 열=+0…+49. **축 위에 제목을 두지 않는다**(범례 자리)."""
    # 열 눈금 — 5칸마다. 한 슬롯이 두 열(A|B)을 쓰므로 x = 슬롯칼럼×2 + 0.5 가 가운데다.
    xt = [c * 2 + 0.5 for c in range(0, MAP_COLS, 5)]
    xl = [f"+{c}" for c in range(0, MAP_COLS, 5)]
    # 행 눈금 — 촘촘히(2행마다 = 슬롯 100칸마다)
    yt = list(range(0, GRID_ROWS, 2))
    yl = [str(r * MAP_COLS) for r in yt]

    fig.update_layout(
        # 칸 하나가 최소 14px 는 되게 — 안 그러면 납작해서 못 읽는다
        height=int(height or max(760, GRID_ROWS * 14 + 140)), template="plotly_dark",
        margin=dict(l=78, r=24, t=64, b=28),
        legend=dict(orientation="h", yanchor="bottom", y=1.015, x=0,
                    font=dict(size=11), bgcolor="rgba(0,0,0,0)"),
        dragmode="pan", uirevision=uirevision, hovermode="closest",
        plot_bgcolor="#0E1117", paper_bgcolor="rgba(0,0,0,0)")
    fig.update_xaxes(
        range=[-0.5, GRID_COLS - 0.5], side="bottom", title=None,
        tickmode="array", tickvals=xt, ticktext=xl, tickfont=dict(size=10),
        showgrid=False, zeroline=False, constrain="domain")
    fig.update_yaxes(
        range=[GRID_ROWS - 0.5, -0.5], title="슬롯 시작번호",
        tickmode="array", tickvals=yt, ticktext=yl, tickfont=dict(size=10),
        showgrid=False, zeroline=False,
        scaleanchor="x", scaleratio=0.5, constrain="domain")
