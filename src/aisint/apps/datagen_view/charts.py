"""슬롯 격자 — 순수 plotly. streamlit 을 import 하지 않는다.

streamlit 을 안 쓰는 이유는 하나다: **서버를 띄우지 않고도 검증할 수 있어야 한다.**
`tests/datagen_view/smoke_check.py` 가 이 함수를 그대로 불러 격자 모양과 칠해진 칸
수를 확인한다.

## 배치 — 100열 × 23행, 채널 A/B 를 위아래 두 격자로 (2026-09-04 변경)

    x = 슬롯 % 100          열 100개 (0 … 99)
    y = 슬롯 // 100         행  23개 (0 … 22)
    슬롯 = y × 100 + x

2,250 ÷ 100 = 22.5 이라 **마지막 행은 절반(슬롯 2250~2299 자리)이 빈다.** 그 자리는
바탕도 그리지 않아 "없는 칸"임이 눈에 보인다.

한 칸이 슬롯 하나에 정확히 대응하고 **정사각형**이라 슬롯 번호를 세기 쉽다. 행 눈금은
그 행의 시작 슬롯(0·100·200…), 열 눈금은 10칸마다 찍는다.

**채널 A 와 B 는 위아래 두 격자다.** 전에는 한 격자에서 셀을 좌/우로 쪼개 A/B 를
넣었는데, 그러면 한 칸이 슬롯의 절반이라 번호를 세기 어려웠다. 위아래로 나누면 같은
슬롯 번호가 같은 x 자리에 오므로 A 와 B 를 세로로 바로 비교할 수 있다. x축은 두
격자가 공유한다(`matches`) — 한쪽을 확대하면 다른 쪽도 같은 구간을 본다.

칸 안에는 **글자를 넣지 않는다.** 4,600칸이라 어차피 읽을 수 없다. 대신 hover 첫 줄에
슬롯 번호를 넣었다.

## 제목과 범례가 겹치던 문제

축 제목과 legend 를 둘 다 `y=1.02` 에 두어 글자가 겹쳤다. 지금은 **축 위에 제목을 두지
않는다** — 제목은 화면(streamlit) 쪽 마크다운이 맡고, 여기서는 legend 에게 그 자리를
통째로 준다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .data import (SLOTS_PER_FRAME, TRUTH_CLEAN, TRUTH_INJECTED, TRUTH_MISSING)

GRID_COLS = 100                                   # 한 줄에 슬롯 100개
GRID_ROWS = -(-SLOTS_PER_FRAME // GRID_COLS)      # 23행 (마지막 행은 절반이 빈다)
CHANNELS = ("A", "B")

LINK_LABEL = {"AIS": "AIS", "ASM": "ASM"}


def channel_label(link: str, ch: str) -> str:
    """채널 이름. ASM 의 A/B 는 채널이 아니라 ASM1·ASM2(다른 주파수)다."""
    if link == "ASM":
        return {"A": "ASM1", "B": "ASM2"}.get(ch, f"ASM-{ch}")
    return f"채널 {ch}"


# ── 색 기준 세 가지 ──────────────────────────────────────────
TRUTH_COLORS = {TRUTH_INJECTED: "#E4572E", TRUTH_CLEAN: "#3DBE6B",
                TRUTH_MISSING: "#8A93A3"}

LINK_COLORS = {
    "AIS 채널 A": "#4C8DFF", "AIS 채널 B": "#2FBFAE",
    "ASM ASM1": "#B07BFF", "ASM ASM2": "#F2A33C",
}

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
EMPTY_BG = "rgba(255,255,255,0.045)"

COLOR_MODES = ("truth", "link", "msgtype")
MODE_LABEL = {"truth": "정답지 상태", "link": "링크·채널", "msgtype": "메시지 종류"}

DEFAULT_CELL_PX = 13
"""칸 한 변(px) 기본. 100칸 × 13px = 1,300px — 보통 화면에 거의 맞는다."""


def cell_xy(slot, channel=None):
    """슬롯 → 격자 좌표 (x, y). 채널은 어느 격자(위/아래)인지를 뜻한다."""
    s = int(slot)
    return s % GRID_COLS, s // GRID_COLS


def xy_to_cell(x: float, y: float, channel: str = "A") -> tuple[int, str]:
    """격자 좌표 → (슬롯, 채널). `cell_xy` 의 역함수 — 클릭 처리에 쓴다."""
    xi = max(0, min(GRID_COLS - 1, int(round(x))))
    yi = max(0, min(GRID_ROWS - 1, int(round(y))))
    slot = min(SLOTS_PER_FRAME - 1, yi * GRID_COLS + xi)
    return slot, ("B" if str(channel).upper() == "B" else "A")


def grid_height(cell_px: int = DEFAULT_CELL_PX) -> int:
    """두 격자를 정사각형 칸으로 그릴 때 필요한 세로 길이(px)."""
    return int(2 * GRID_ROWS * cell_px + 210)


def _category_of(row, mode: str) -> str:
    if mode == "truth":
        return str(row.get("truth_state") or TRUTH_MISSING)
    if mode == "msgtype":
        return f"Msg {int(row['msg_type'])}"
    return f"{LINK_LABEL.get(row['link'], row['link'])} " \
           f"{channel_label(row['link'], row['channel'])}"


def _palette(mode: str, cats: list[str]) -> dict:
    base = {"truth": TRUTH_COLORS, "link": LINK_COLORS, "msgtype": MSG_COLORS}[mode]
    return {c: base.get(c, MSG_FALLBACK) for c in cats}


def _blank_layers():
    """한 채널 격자의 빈 판. z 는 NaN, 메타는 슬롯 번호로 채운다."""
    z = np.full((GRID_ROWS, GRID_COLS), np.nan)
    bg = np.zeros((GRID_ROWS, GRID_COLS))
    slot_at = np.zeros((GRID_ROWS, GRID_COLS), dtype=int)
    n_at = np.zeros((GRID_ROWS, GRID_COLS), dtype=int)
    lab = np.empty((GRID_ROWS, GRID_COLS), dtype=object)
    who = np.empty((GRID_ROWS, GRID_COLS), dtype=object)
    for y in range(GRID_ROWS):
        for x in range(GRID_COLS):
            s = y * GRID_COLS + x
            slot_at[y, x] = s if s < SLOTS_PER_FRAME else -1
            lab[y, x] = ""
            who[y, x] = ""
            if s >= SLOTS_PER_FRAME:
                bg[y, x] = np.nan          # 2,250 을 넘는 자리는 아예 없는 칸이다
    return z, bg, slot_at, n_at, lab, who


def slot_grid(rows: pd.DataFrame, *, color_mode: str = "link",
              selected_slot: int | None = None,
              selected_channel: str | None = None,
              dup_cells: pd.DataFrame | None = None,
              uirevision: str = "grid",
              height: int | None = None,
              cell_px: int | None = None) -> go.Figure:
    """한 프레임의 슬롯 격자 — 채널 A(위) · B(아래), 각각 100열 × 23행.

    cell_px 를 주면 칸 한 변을 그 픽셀로 고정한다(가로가 화면보다 넓어지면
    브라우저가 가로 스크롤을 낸다). None 이면 폭에 맞추되 칸은 정사각형을 지킨다.
    """
    cats: list[str] = []
    cat_series = None
    if len(rows):
        cat_series = rows.apply(lambda r: _category_of(r, color_mode), axis=1)
        key = ((lambda c: int(c.split()[1])) if color_mode == "msgtype" else None)
        cats = sorted(set(cat_series), key=key)
    idx = {c: i for i, c in enumerate(cats)}
    pal = _palette(color_mode, cats)

    colorscale, n = [], max(len(cats), 1)
    for i, c in enumerate(cats):
        colorscale += [[i / n, pal[c]], [(i + 1) / n, pal[c]]]
    if not cats:
        colorscale = [[0, EMPTY_BG], [1, EMPTY_BG]]

    fig = make_subplots(
        rows=2, cols=1, vertical_spacing=0.07,
        subplot_titles=[f"채널 A  ({(rows['channel'] == 'A').sum() if len(rows) else 0}건)",
                        f"채널 B  ({(rows['channel'] == 'B').sum() if len(rows) else 0}건)"])

    for r_i, ch in enumerate(CHANNELS, start=1):
        z, bg, slot_at, n_at, lab, who = _blank_layers()
        sub_ch = rows[rows["channel"] == ch] if len(rows) else rows
        if len(sub_ch):
            for (slot,), g in sub_ch.assign(_cat=cat_series[sub_ch.index]).groupby(
                    ["vsi_slot"], sort=False):
                s = int(slot)
                if not (0 <= s < SLOTS_PER_FRAME):
                    continue
                x, y = cell_xy(s)
                z[y, x] = idx[g["_cat"].iloc[0]]
                n_at[y, x] = len(g)
                lab[y, x] = " / ".join(sorted(set(g["_cat"])))
                who[y, x] = " · ".join(
                    f"{t.link} Msg{int(t.msg_type)} MMSI {t.mmsi} (수신소 {t.site_id})"
                    for t in g.head(4).itertuples(index=False))
                if len(g) > 4:
                    who[y, x] += f" 외 {len(g) - 4}건"

        ch_at = np.full((GRID_ROWS, GRID_COLS), ch, dtype=object)
        custom = np.dstack([slot_at, ch_at, n_at, lab, who])

        # ① 바탕 — 빈 칸의 '자리'가 보여야 슬롯 번호를 세지 않는다
        fig.add_trace(go.Heatmap(
            z=bg, colorscale=[[0, EMPTY_BG], [1, EMPTY_BG]], showscale=False,
            xgap=1, ygap=1, customdata=custom,
            hovertemplate=("<b>슬롯 %{customdata[0]}</b> · 채널 %{customdata[1]}"
                           "<br>비어 있음<extra></extra>")),
            row=r_i, col=1)

        # ② 데이터 — NaN 인 칸은 그려지지 않아 바탕이 그대로 보인다
        fig.add_trace(go.Heatmap(
            z=z, zmin=-0.5, zmax=max(len(cats) - 0.5, 0.5),
            colorscale=colorscale, showscale=False, xgap=1, ygap=1,
            customdata=custom,
            hovertemplate=("<b>슬롯 %{customdata[0]}</b> · 채널 %{customdata[1]}"
                           "<br>%{customdata[2]}건 · %{customdata[3]}"
                           "<br>%{customdata[4]}<extra></extra>")),
            row=r_i, col=1)

        # ③ 중복 점유 — 테두리만
        if dup_cells is not None and len(dup_cells):
            d = dup_cells[dup_cells["channel"] == ch]
            if len(d):
                xy = [cell_xy(int(v)) for v in d["vsi_slot"]]
                fig.add_trace(go.Scatter(
                    x=[p[0] for p in xy], y=[p[1] for p in xy], mode="markers",
                    name=f"중복 점유 {ch} ({len(xy)})", showlegend=(r_i == 1),
                    marker=dict(color="rgba(0,0,0,0)", size=11, symbol="square",
                                line=dict(width=2, color=DUP_COLOR)),
                    hoverinfo="skip"), row=r_i, col=1)

        # ④ 선택 칸 — 고른 채널만 흰 테두리
        if (selected_slot is not None and 0 <= int(selected_slot) < SLOTS_PER_FRAME
                and (selected_channel or "A") == ch):
            x, y = cell_xy(int(selected_slot))
            fig.add_trace(go.Scatter(
                x=[x], y=[y], mode="markers",
                name=f"선택: 슬롯 {int(selected_slot)} {ch}", showlegend=True,
                marker=dict(color="rgba(0,0,0,0)", size=13, symbol="square",
                            line=dict(width=2.5, color=SEL_COLOR)),
                hoverinfo="skip"), row=r_i, col=1)

    # ⑤ 범례 — Heatmap 은 범례를 못 만든다. 보이지 않는 점으로 항목만 세운다.
    for c in cats:
        fig.add_trace(go.Scatter(
            x=[None], y=[None], mode="markers", name=c, showlegend=True,
            marker=dict(size=12, symbol="square", color=pal[c],
                        line=dict(width=0.5, color="#0E1117")),
            hoverinfo="skip"), row=1, col=1)

    _axes(fig, uirevision, height, cell_px)
    return fig


def _axes(fig: go.Figure, uirevision: str, height: int | None,
          cell_px: int | None) -> None:
    """행=시작 슬롯(0·100·200…), 열=10칸마다. 축 위에 제목을 두지 않는다."""
    xt = list(range(0, GRID_COLS, 10))
    yt = list(range(GRID_ROWS))
    yl = [str(r * GRID_COLS) for r in yt]

    layout = dict(
        template="plotly_dark",
        margin=dict(l=76, r=24, t=76, b=44),
        legend=dict(orientation="h", yanchor="bottom", y=1.035, x=0,
                    font=dict(size=11), bgcolor="rgba(0,0,0,0)"),
        dragmode="pan", uirevision=uirevision, hovermode="closest",
        plot_bgcolor="#0E1117", paper_bgcolor="rgba(0,0,0,0)")
    if cell_px:
        # 칸 크기를 고정한다 — 가로가 화면보다 넓으면 브라우저가 스크롤을 낸다.
        layout["width"] = int(GRID_COLS * cell_px + 100)
        layout["height"] = int(height or grid_height(cell_px))
    else:
        layout["height"] = int(height or grid_height(DEFAULT_CELL_PX))
    fig.update_layout(**layout)

    for i, ax in enumerate(("x", "x2"), start=1):
        fig.update_xaxes(
            range=[-0.5, GRID_COLS - 0.5], title=None, side="bottom",
            tickmode="array", tickvals=xt, ticktext=[f"+{c}" for c in xt],
            tickfont=dict(size=10), showgrid=False, zeroline=False,
            constrain="domain", matches=("x" if ax == "x2" else None),
            row=i, col=1)
        fig.update_yaxes(
            range=[GRID_ROWS - 0.5, -0.5], title="시작 슬롯",
            tickmode="array", tickvals=yt, ticktext=yl, tickfont=dict(size=10),
            showgrid=False, zeroline=False, constrain="domain",
            scaleanchor=("x" if i == 1 else "x2"), scaleratio=1,
            row=i, col=1)
    for a in fig.layout.annotations:              # subplot 제목
        a.font.size = 13
