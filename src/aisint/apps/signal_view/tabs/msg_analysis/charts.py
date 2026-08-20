"""보고주기 탭 전용 차트: 정상/위반 원그래프, 채널별 프레임 슬롯맵, 상황 선그래프.

슬롯맵은 참조 이미지 스타일: 숫자 없는 정사각 칸(파랑=정상 수신, 주황=위반, 어두움=빈슬롯),
채널 A/B 를 따로 그린다. 슬롯 번호·상세정보는 hover 로 확인.
"""
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from aisint.engines.rulebase import logic

_TEMPLATE = "plotly_dark"
SLOTS_PER_FRAME = 2250
GRID_COLS, GRID_ROWS = 75, 30      # 75×30 = 2250

# A/B 통합 슬롯맵 색: 채널 A=파랑, 채널 B=청록, 위반=빨강
_CH_COLOR = {"A": "#4D9FEC", "B": "#33C4B3"}
_VIOL_COLOR = "#F2453C"

_PIE_COLORS = {"정상": "#3BA776", "보고주기 위반": "#E8A33D",
               "슬롯 위반": "#D64550", "둘 다 위반": "#8E44AD", "검증 보류": "#7A8290"}
_HOLD_COLOR = "#7A8290"

# 0=빈슬롯(어두움+은은한 격자), 1=정상(파랑), 2=위반(주황) — 참조 이미지 팔레트
_COLORSCALE = [[0.0, "#161B26"], [0.33, "#161B26"],
               [0.34, "#4D9FEC"], [0.66, "#4D9FEC"],
               [0.67, "#F2A33C"], [1.0, "#F2A33C"]]


def category_series(df):
    """메시지별 카테고리 Series (정상/보고주기 위반/슬롯 위반/둘 다 위반/검증 보류).

    '검증 보류'는 위반이 아니라 수신 유실 등으로 선박 탓이라 단정 못하는 경우
    (보고 유실 RI_LOST_* / 슬롯 미수신 SLOT_UNVERIF_*). 위반이 하나라도 있으면
    확정 위반으로 분류한다.
    """
    ri_code = df["ri_reason"].values.astype(str)
    slot_code = df["slot_reason"].values.astype(str)
    ri_viol = np.array([r in logic.RI_VIOLATION_CODES for r in ri_code])
    ri_hold = np.array([r in logic.RI_HOLD_CODES for r in ri_code])
    slot_viol = np.array([s in logic.SLOT_VIOLATION_CODES for s in slot_code])
    slot_hold = np.array([s in logic.SLOT_HOLD_CODES for s in slot_code])
    cat = np.where(ri_viol & slot_viol, "둘 다 위반",
          np.where(ri_viol, "보고주기 위반",
          np.where(slot_viol, "슬롯 위반",
          np.where(ri_hold | slot_hold, "검증 보류", "정상"))))
    return pd.Series(cat, index=df.index)


def compliance_pie(cat_counts: dict):
    """정상/위반 카테고리 원그래프. cat_counts = {카테고리: 건수}."""
    labels = [k for k in ["정상", "보고주기 위반", "슬롯 위반", "둘 다 위반", "검증 보류"]
              if cat_counts.get(k, 0) > 0]
    values = [cat_counts[k] for k in labels]
    fig = go.Figure(go.Pie(
        labels=labels, values=values, hole=0.45,
        marker=dict(colors=[_PIE_COLORS[k] for k in labels]),
        textinfo="label+percent", sort=False))
    fig.update_layout(template=_TEMPLATE, height=340, margin=dict(t=20, b=0, l=0, r=0),
                      showlegend=True, legend=dict(orientation="h", y=-0.05))
    return fig


def channel_slot_map(channel_df, channel: str):
    """한 프레임·한 채널(A/B)의 2,250슬롯 그리드(75×30, 숫자 없음).
    channel_df: 해당 프레임·채널의 행들 (columns=[vsi_slot, mmsi, msg_type,
    is_violation, ri_reason, slot_reason, vsi_rssi, vsi_snr, dist_km]).
    """
    state = np.zeros(SLOTS_PER_FRAME, dtype=int)
    info = np.full(SLOTS_PER_FRAME, "", dtype=object)
    for s in range(SLOTS_PER_FRAME):
        info[s] = f"슬롯 {s} · 빈 슬롯"

    agg = {}
    for r in channel_df.itertuples(index=False):
        s = int(r.vsi_slot)
        if 0 <= s < SLOTS_PER_FRAME:
            agg.setdefault(s, []).append(r)

    for s, rows in agg.items():
        any_viol = any(x.is_violation for x in rows)
        state[s] = 2 if any_viol else 1
        if len(rows) == 1:
            r = rows[0]
            reason = logic.combined_reason_ko(r.ri_reason, r.slot_reason)
            rssi = "-" if pd.isna(r.vsi_rssi) else f"{r.vsi_rssi:.0f}"
            snr = "-" if pd.isna(r.vsi_snr) else f"{r.vsi_snr:.0f}"
            dist = "-" if pd.isna(r.dist_km) else f"{r.dist_km:.2f}km"
            info[s] = (f"슬롯 {s} · MMSI {r.mmsi} · Type{r.msg_type}<br>"
                       f"사유: {reason}<br>RSSI {rssi} · SNR {snr} · 거리 {dist}")
        else:
            info[s] = (f"슬롯 {s} · {len(rows)}개 메시지(충돌 후보) · "
                       + ("위반 포함" if any_viol else "정상"))

    z = state.reshape(GRID_ROWS, GRID_COLS)
    custom = info.reshape(GRID_ROWS, GRID_COLS)

    fig = go.Figure(go.Heatmap(
        z=z, customdata=custom,
        hovertemplate="%{customdata}<extra></extra>",
        colorscale=_COLORSCALE, zmin=0, zmax=2, showscale=False,
        xgap=2, ygap=2,
    ))
    fig.update_yaxes(autorange="reversed", showticklabels=False, showgrid=False,
                     scaleanchor="x", scaleratio=1)   # 정사각 칸
    fig.update_xaxes(showticklabels=False, showgrid=False)
    fig.update_layout(
        template=_TEMPLATE, height=520,
        margin=dict(t=30, b=6, l=6, r=6),
        title=dict(text=f"채널 {channel} · 슬롯 0 ~ 2249 (좌→우, 위→아래 순서)",
                   font=dict(size=13), x=0.01, y=0.99),
        plot_bgcolor="#0E1117",
    )
    return fig


# 통합 슬롯맵 격자: 50×45 = 2250 (정사각에 가까워 셀이 크게 보임)
MAP_COLS, MAP_ROWS = 50, 45


def combined_slot_map(frame_df, highlight_mmsi=None, losses=None):
    """채널 A/B 를 한 그리드(50×45)에 통합한 슬롯맵. 클릭 선택 지원(scattergl).

    - 채널 A = 파랑, 채널 B = 청록, 위반 = 빨강, 검증 보류 = 회색 (채널 무관)
    - A 마커는 셀 왼쪽(x-0.22), B 마커는 오른쪽(x+0.22)에 찍어 한 슬롯에 두 채널이
      같이 와도 겹치지 않게 구분
    - 격자선(그래프용지식) + 좌표축 라벨(행=슬롯 시작번호, 열=+0~+49)로 슬롯 위치를
      눈으로 바로 읽을 수 있게 함. 슬롯 = 행 라벨 + 열 번호. hover 로 정확한 슬롯 확인.
    - highlight_mmsi 지정 시 그 선박의 슬롯을 크게+흰 테두리로 강조
    - customdata=[mmsi, ...] 로 클릭 시 MMSI 를 회수
    - losses: 이 프레임의 슬롯 특정 유실 rows(columns: slot, channel, mmsi,
      est_rssi, is_env). 빈 사각(테두리만)으로 표시 — 주황=환경성, 회색=원인미상.
    frame_df columns=[vsi_slot, mmsi, msg_type, channel, is_violation,
                      ri_reason, slot_reason, ri_missed_count, vsi_rssi, vsi_snr, dist_km]
    """
    fig = go.Figure()

    def _add(sub, color, name, offset):
        if sub.empty:
            return
        slot = sub["vsi_slot"].astype(int).values
        x = (slot % MAP_COLS) + offset
        y = slot // MAP_COLS
        texts = []
        for r in sub.itertuples(index=False):
            reason = logic.combined_reason_ko(r.ri_reason, r.slot_reason,
                                              getattr(r, "ri_missed_count", 0))
            rssi = "-" if pd.isna(r.vsi_rssi) else f"{r.vsi_rssi:.0f}"
            snr = "-" if pd.isna(r.vsi_snr) else f"{r.vsi_snr:.0f}"
            dist = "-" if pd.isna(r.dist_km) else f"{r.dist_km:.2f}km"
            texts.append(f"슬롯 {int(r.vsi_slot)} · 채널 {r.channel} · MMSI {r.mmsi} "
                         f"· Type{r.msg_type}<br>사유: {reason}<br>"
                         f"RSSI {rssi} · SNR {snr} · 거리 {dist}")
        fig.add_trace(go.Scattergl(
            x=x, y=y, mode="markers", name=name,
            marker=dict(color=color, size=11, symbol="square",
                        line=dict(width=0.7, color="#0E1117")),
            customdata=sub["mmsi"].values, text=texts,
            hovertemplate="%{text}<extra></extra>"))

    hold = frame_df["slot_reason"].isin(list(logic.SLOT_HOLD_CODES)) & ~frame_df["is_violation"]
    viol = frame_df[frame_df["is_violation"]]
    held = frame_df[hold]
    ok = frame_df[~frame_df["is_violation"] & ~hold]
    _add(ok[ok["channel"] == "A"], _CH_COLOR["A"], "채널 A (정상)", -0.22)
    _add(ok[ok["channel"] == "B"], _CH_COLOR["B"], "채널 B (정상)", +0.22)
    # 검증 보류(다음 프레임 미수신)는 회색
    _add(held[held["channel"] == "A"], _HOLD_COLOR, "검증 보류", -0.22)
    _add(held[held["channel"] == "B"], _HOLD_COLOR, "검증 보류", +0.22)
    # 위반은 채널별 위치는 유지하되 색만 빨강
    va = viol[viol["channel"] == "A"]; vb = viol[viol["channel"] == "B"]
    _add(va, _VIOL_COLOR, "위반", -0.22)
    _add(vb, _VIOL_COLOR, "위반", +0.22)

    # 유실(수신 못한 예약 슬롯): 테두리만 있는 빈 사각형
    if losses is not None and len(losses):
        for env, color, name in [(True, "#F2A33C", "유실(환경성 추정)"),
                                 (False, "#9AA3B2", "유실(원인 미상)")]:
            sub = losses[losses["is_env"] == env]
            if sub.empty:
                continue
            slot = sub["slot"].astype(int).values
            offs = np.where(sub["channel"].values == "A", -0.22, 0.22)
            texts = [f"유실 · 슬롯 {int(r.slot)} · 채널 {r.channel} · MMSI {r.mmsi}"
                     f"<br>추정 RSSI {r.est_rssi:.0f} dBm (양옆 수신 평균)"
                     for r in sub.itertuples()]
            fig.add_trace(go.Scattergl(
                x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
                mode="markers", name=name,
                marker=dict(color="rgba(0,0,0,0)", size=10, symbol="square",
                            line=dict(width=1.5, color=color)),
                customdata=sub["mmsi"].values, text=texts,
                hovertemplate="%{text}<extra></extra>"))

    if highlight_mmsi is not None:
        hs = frame_df[frame_df["mmsi"] == highlight_mmsi]
        if not hs.empty:
            slot = hs["vsi_slot"].astype(int).values
            offs = np.where(hs["channel"].values == "A", -0.22, 0.22)
            fig.add_trace(go.Scattergl(
                x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
                mode="markers", name=f"선택: {highlight_mmsi}",
                marker=dict(color="rgba(0,0,0,0)", size=20, symbol="square",
                            line=dict(width=2.5, color="#FFFFFF")),
                hoverinfo="skip", showlegend=True))

    _apply_slotmap_axes(
        fig, "슬롯 = 왼쪽 행번호 + 상단 열번호 (예: 행 500 · 열 +7 → 슬롯 507) · "
             "셀 왼쪽=채널A, 오른쪽=채널B · 드래그로 확대, 슬롯 클릭 시 그 선박 강조")
    return fig


def _apply_slotmap_axes(fig, title, height=680):
    """50×45 슬롯맵 공통 축(그래프용지 격자 + 행/열 라벨)·레이아웃."""
    _grid = dict(showgrid=True, gridcolor="rgba(255,255,255,0.12)", gridwidth=1,
                 minor=dict(dtick=1, showgrid=True,
                            gridcolor="rgba(255,255,255,0.05)", gridwidth=1))
    # y축(행): 라벨 = 그 행의 시작 슬롯 번호(행×50), 2행마다 → 0,100,...,2200
    fig.update_yaxes(
        range=[MAP_ROWS - 0.5, -0.5], scaleanchor="x", scaleratio=1, zeroline=False,
        tickmode="array", tickvals=list(range(0, MAP_ROWS, 2)),
        ticktext=[str(r * MAP_COLS) for r in range(0, MAP_ROWS, 2)],
        tickfont=dict(size=9), ticks="outside", ticklen=3, **_grid)
    # x축(열): +0 ~ +49, 10칸마다 라벨
    fig.update_xaxes(
        range=[-0.7, MAP_COLS - 0.3], zeroline=False,
        tickmode="array", tickvals=list(range(0, MAP_COLS, 10)),
        ticktext=[f"+{c}" for c in range(0, MAP_COLS, 10)],
        tickfont=dict(size=9), ticks="outside", ticklen=3, **_grid)
    fig.update_layout(
        template=_TEMPLATE, height=height, margin=dict(t=30, b=6, l=6, r=6),
        plot_bgcolor="#0E1117", clickmode="event+select",
        legend=dict(orientation="h", y=1.03),
        title=dict(text=title, font=dict(size=11), x=0.01, y=0.995))


def intrusion_slot_map(frame_df, frame_events, sel_slot=None, sel_channel=None):
    """침범 전용 슬롯맵: 그 프레임의 일반 수신은 흐린 회색, 침범 슬롯만 강조.

    frame_events: 이 프레임의 침범 이벤트 rows
      (columns: channel, slot, victim, victim_rssi, intruder, intruder_rssi)
    sel_slot/sel_channel: 선택된 이벤트 슬롯 → 흰 테두리 강조
    """
    fig = go.Figure()

    # 배경: 이 프레임의 모든 수신(흐리게) — 침범이 어디서 일어났는지 맥락
    if len(frame_df):
        slot = frame_df["vsi_slot"].astype(int).values
        offs = np.where(frame_df["channel"].values == "A", -0.22, 0.22)
        fig.add_trace(go.Scattergl(
            x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
            mode="markers", name="일반 수신",
            marker=dict(color="rgba(120,130,150,0.30)", size=8, symbol="square"),
            hoverinfo="skip"))

    # 침범 슬롯: 빨강 큰 마커, hover 에 피해자↔침범자 RSSI 비교
    if len(frame_events):
        slot = frame_events["slot"].astype(int).values
        offs = np.where(frame_events["channel"].values == "A", -0.22, 0.22)
        texts = [f"슬롯 {int(r.slot)} · 채널 {r.channel}<br>"
                 f"침범자 MMSI {r.intruder} ({r.intruder_rssi:.0f} dBm)<br>"
                 f"← 피해자 MMSI {r.victim} ({r.victim_rssi:.0f} dBm, "
                 f"직전 프레임 예약)"
                 for r in frame_events.itertuples()]
        fig.add_trace(go.Scattergl(
            x=(slot % MAP_COLS) + offs, y=slot // MAP_COLS,
            mode="markers", name="침범 슬롯",
            marker=dict(color=_VIOL_COLOR, size=13, symbol="square",
                        line=dict(width=1, color="#FFFFFF")),
            text=texts, hovertemplate="%{text}<extra></extra>"))

    if sel_slot is not None:
        off = -0.22 if sel_channel == "A" else 0.22
        fig.add_trace(go.Scattergl(
            x=[(int(sel_slot) % MAP_COLS) + off], y=[int(sel_slot) // MAP_COLS],
            mode="markers", name="선택 이벤트",
            marker=dict(color="rgba(0,0,0,0)", size=22, symbol="square",
                        line=dict(width=2.5, color="#FFFFFF")),
            hoverinfo="skip"))

    _apply_slotmap_axes(fig, "이 프레임의 침범 슬롯(빨강) · 회색=일반 수신 · "
                             "흰 테두리=선택한 이벤트", height=620)
    return fig


_LEGEND_SHIPS = 6        # 가해자/점유자를 개별 색·범례로 보여줄 상한


def _per_frame_line(sub):
    """프레임(분) 격자에 맞춘 RSSI 시리즈. 수신 없는 분은 NaN → 선이 끊긴다."""
    s = sub.set_index("frame")["vsi_rssi"].groupby(level=0).mean()
    full = pd.date_range(s.index.min(), s.index.max(), freq="min")
    return s.reindex(full)


def intrusion_signal_lines(own, events, mmsi, others=None, slot=None,
                           noise_df=None, focus=None):
    """한 선박의 신호 세기 선 그래프 위에 침범을 **시각 위치에** 찍는다.

    **가로축은 언제나 시간이다.** 슬롯 번호를 가로축으로 쓰면 14시간에 걸친 서로 다른
    시각의 수신이 같은 x 한 점에 겹쳐서, 정작 알고 싶은 '언제 침범당했나'가 사라진다.
    슬롯은 가로축이 아니라 **필터**로 쓴다 — 슬롯 하나를 고르면 그 슬롯의 시간 이력만
    남으므로 '이 자리를 언제 누가 차지했나'가 시간 순서대로 보인다.

    세로축은 RSSI(dBm). 침범은 **침범자의 RSSI 자리**에 찍고(마름모=유지 예약,
    삼각형=교체 예약), 피해자 수준까지 세로선을 그어 ΔRSSI 를 눈으로 읽게 한다.
    선이 위로 뻗으면 더 센 신호가 들어와 묻힌 것이고, 아래로 뻗으면 더 약한 신호에
    자리를 내준 것이라 물리적 충돌보다 예약을 놓았을 가능성이 크다.

    침범자는 **가해 MMSI 별로 색을 나눈다**(많이 한 순 상위 _LEGEND_SHIPS 척).
    같은 색이 시간축을 따라 반복해서 나타나면 그 배와 계속 부딪히고 있다는 뜻이다.

    own    : 이 선박의 수신 rows (vsi_time, vsi_slot, vsi_rssi, channel)
    events : 이 선박이 피해자인 침범 rows
             (frame, slot, victim_rssi, intruder, intruder_rssi, res_kind, f_returns)
    others : 슬롯을 골랐을 때, 그 (채널·슬롯)을 쓴 **다른 배들의 수신** rows
             (vsi_time, mmsi, vsi_rssi) — 침범 이벤트로 잡히지 않은 점유까지 보인다
    slot   : 고른 슬롯 번호(None = 전체)
    noise_df: columns=[frame, noise_dbm] — 배경 잡음층(선택)
    focus  : (lo, hi) 처음 보여줄 시간 구간. 데이터는 전부 들어 있고 화면만 좁힌
             것이라 아래 범위 슬라이더를 끌면 그대로 넓어진다. 14시간을 한 번에
             그리면 마커가 서로 겹쳐 '언제'가 안 보이므로 기본값을 좁혀 준다.
    """
    import plotly.express as px
    fig = go.Figure()

    if noise_df is not None and len(noise_df):
        nd = noise_df.sort_values("frame")
        fig.add_trace(go.Scatter(
            x=nd["frame"], y=nd["noise_dbm"], mode="lines", name="잡음층",
            line=dict(color="#FF5C5C", width=1.2, dash="dash"),
            hovertemplate="잡음층 %{y:.0f} dBm<extra></extra>"))

    # ── 이 선박의 신호 (시간 순) ─────────────────────────────
    # 슬롯을 골랐을 때는 **프레임마다 한 칸씩** 채워 선을 그린다. 그래야 그 슬롯에서
    # 수신이 없던 분에 선이 끊기고, 끊긴 자리에 침범 마커가 놓인다 — '빼앗겼다'가
    # 그림으로 보이는 유일한 방법이다. 전체 슬롯 모드에서는 그 배가 같은 분에 다른
    # 슬롯으로 살아 있으므로(실측 89%) 선이 이어져, 오히려 안 빼앗긴 것처럼 보인다.
    for ch, color in _CH_COLOR.items():
        sub = own[own["channel"] == ch].sort_values("vsi_time")
        if sub.empty:
            continue
        if slot is None:
            fig.add_trace(go.Scattergl(
                x=sub["vsi_time"], y=sub["vsi_rssi"], mode="lines+markers",
                name=f"MMSI {mmsi} 전체 슬롯 (채널 {ch})",
                line=dict(color=color, width=1.2), marker=dict(size=4),
                customdata=sub["vsi_slot"],
                hovertemplate="%{x|%m-%d %H:%M:%S} · 슬롯 %{customdata}<br>"
                              "%{y:.0f} dBm<extra></extra>"))
        else:
            s = _per_frame_line(sub)
            fig.add_trace(go.Scatter(
                x=s.index, y=s.values, mode="lines+markers", connectgaps=False,
                name=f"MMSI {mmsi} · 슬롯 {slot} (채널 {ch})",
                line=dict(color=color, width=1.6), marker=dict(size=6),
                hovertemplate="%{x|%m-%d %H:%M} · 슬롯 " + str(slot) +
                              "<br>%{y:.0f} dBm<extra></extra>"))

    palette = px.colors.qualitative.Plotly

    # ── 슬롯을 골랐을 때: 그 슬롯을 쓴 다른 배들의 점유 이력 ──
    if others is not None and len(others):
        top = others["mmsi"].value_counts().head(_LEGEND_SHIPS)
        for i, m in enumerate(top.index):
            g = others[others["mmsi"] == m].sort_values("vsi_time")
            fig.add_trace(go.Scattergl(
                x=g["vsi_time"], y=g["vsi_rssi"], mode="markers",
                name=f"이 슬롯 점유: {m} ({len(g)}회)",
                marker=dict(color=palette[i % len(palette)], size=6,
                            symbol="circle", opacity=0.7),
                hovertemplate=f"MMSI {m}<br>%{{x|%m-%d %H:%M:%S}}<br>"
                              "%{y:.0f} dBm<extra></extra>"))
        rest = others[~others["mmsi"].isin(top.index)]
        if len(rest):
            fig.add_trace(go.Scattergl(
                x=rest["vsi_time"], y=rest["vsi_rssi"], mode="markers",
                name=f"그 밖의 점유 {rest['mmsi'].nunique()}척",
                marker=dict(color="rgba(122,130,144,0.5)", size=5),
                customdata=rest["mmsi"],
                hovertemplate="MMSI %{customdata}<br>%{x|%m-%d %H:%M:%S}<br>"
                              "%{y:.0f} dBm<extra></extra>"))

    if events is None or not len(events):
        return _finish_signal_lines(fig, mmsi, 0, slot, 0, focus)

    ev = events.sort_values("frame")
    # 프레임(분) 한복판에 찍는다 — 침범은 그 1분 안에서 일어난 일이다
    ex = ev["frame"] + pd.Timedelta(seconds=30)

    # ── ΔRSSI 세로선: 피해자 수준 → 침범자 수준 ───────────────
    xs, ys = [], []
    for x, v, g in zip(ex, ev["victim_rssi"], ev["intruder_rssi"]):
        xs += [x, x, None]
        ys += [v, g, None]
    fig.add_trace(go.Scattergl(
        x=xs, y=ys, mode="lines", name="ΔRSSI (내 신호↔침범자)",
        line=dict(color="rgba(242,69,60,0.45)", width=1), hoverinfo="skip"))

    # ── 침범자: 가해 MMSI 별 **색**, 예약 종류별 **모양** ──────
    # 색×모양으로 trace 를 쪼개면 범례가 스무 줄이 넘어 제목을 덮는다. 모양은 점마다
    # 지정할 수 있으므로 가해 선박 하나당 trace 하나 = 범례 한 줄로 유지한다.
    top_g = ev["intruder"].value_counts().head(_LEGEND_SHIPS)
    symbol_of = {"유지": "diamond", "교체": "triangle-up"}
    for m in list(top_g.index) + [None]:
        sub = (ev[ev["intruder"] == m] if m is not None
               else ev[~ev["intruder"].isin(top_g.index)])
        if sub.empty:
            continue
        label = (f"가해 {m} ({len(sub)}회)" if m is not None
                 else f"그 밖의 가해 {sub['intruder'].nunique()}척 ({len(sub)}회)")
        color = (palette[list(top_g.index).index(m) % len(palette)]
                 if m is not None else "#9AA3B2")
        # 물리적 충돌이 확정된 건은 흰 테두리를 굵게 — 증거 등급이 다르다
        proven = sub["victim_proven"].fillna(False).astype(bool)
        fig.add_trace(go.Scatter(
            x=sub["frame"] + pd.Timedelta(seconds=30), y=sub["intruder_rssi"],
            mode="markers", name=label,
            marker=dict(color=color, size=12,
                        symbol=[symbol_of.get(k, "circle") for k in sub["res_kind"]],
                        line=dict(width=np.where(proven, 3.0, 1.0),
                                  color="#FFFFFF")),
            customdata=np.stack([sub["intruder"], sub["slot"], sub["res_kind"],
                                 sub["intruder_rssi"] - sub["victim_rssi"],
                                 sub["f_returns"],
                                 np.where(proven, "예 (timeout 카운트다운으로 확정)",
                                          "아니오")], axis=-1),
            hovertemplate="<b>침범 %{x|%m-%d %H:%M}</b><br>"
                          "가해 MMSI %{customdata[0]} · 슬롯 %{customdata[1]}<br>"
                          "가해 %{y:.0f} dBm (Δ%{customdata[3]:+.0f} dB)<br>"
                          "예약 %{customdata[2]} · 복귀확증 %{customdata[4]}<br>"
                          "내가 그때 송신함: %{customdata[5]}<extra></extra>"))

    # ── 빼앗긴 순간의 내 신호 수준 ────────────────────────────
    fig.add_trace(go.Scattergl(
        x=ex, y=ev["victim_rssi"], mode="markers", name="예약 당시 내 신호",
        marker=dict(color="#E8A33D", size=8, symbol="circle-open",
                    line=dict(width=1.8)),
        customdata=np.stack([ev["slot"], ev["victim_slot_prev"],
                             ev["res_kind"]], axis=-1),
        hovertemplate="예약 당시 내 RSSI %{y:.0f} dBm<br>"
                      "직전 슬롯 %{customdata[1]} → 예약 슬롯 %{customdata[0]} "
                      "(%{customdata[2]})<extra></extra>"))

    # 모양·테두리가 무슨 뜻인지 범례에 몇 줄로만 알린다(색은 가해 선박용이라 회색).
    for kind, symbol in symbol_of.items():
        if (ev["res_kind"] == kind).any():
            fig.add_trace(go.Scatter(
                x=[None], y=[None], mode="markers",
                name=f"모양: {kind} 예약",
                marker=dict(color="#CFD6E4", size=11, symbol=symbol,
                            line=dict(width=1, color="#FFFFFF")),
                hoverinfo="skip"))
    if ev["victim_proven"].fillna(False).any():
        fig.add_trace(go.Scatter(
            x=[None], y=[None], mode="markers", name="굵은 테두리: 충돌 확정",
            marker=dict(color="#CFD6E4", size=11, symbol="diamond",
                        line=dict(width=3, color="#FFFFFF")),
            hoverinfo="skip"))

    return _finish_signal_lines(fig, mmsi, len(ev), slot,
                                ev["intruder"].nunique(), focus)


def _finish_signal_lines(fig, mmsi, n_ev, slot, n_intruder, focus=None):
    """범례는 **오른쪽 세로**로 뺀다. 가로로 깔면 가해 선박 수만큼 줄이 늘어나
    제목 위로 접혀 올라가 글자가 겹친다."""
    scope = ("전체 슬롯 — 선은 다른 슬롯 수신도 포함하므로 끊기지 않는다"
             if slot is None else f"슬롯 {slot} 만 — 선이 끊긴 자리가 빼앗긴 분이다")
    fig.update_layout(
        template=_TEMPLATE, height=520, margin=dict(t=64, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", hovermode="closest",
        legend=dict(orientation="v", x=1.01, xanchor="left", y=1,
                    font=dict(size=10), bgcolor="rgba(0,0,0,0)"),
        title=dict(text=f"MMSI {mmsi} · 침범 {n_ev:,}회 / 가해 {n_intruder}척<br>"
                        f"<span style='font-size:11px;color:#9AA3B2'>{scope}</span>",
                   font=dict(size=13), x=0.01, y=0.97, yanchor="top"),
        xaxis_title="시각", yaxis_title="RSSI (dBm)")
    fig.update_xaxes(rangeslider=dict(visible=True, thickness=0.07),
                     range=list(focus) if focus else None)
    return fig


def intrusion_rssi_timeline(hist_df, victim, intruder, ev_frame, slot, channel):
    """한 (채널,슬롯)의 점유 이력에서 침범 순간을 보여주는 RSSI 타임라인.

    hist_df: 그 (채널,슬롯)의 ±수분 수신 rows (columns: vsi_time, mmsi, vsi_rssi,
             slot_timeout). 피해자=파란 선+점, 침범자=빨간 큰 점, 기타=회색 점.
    ev_frame: 침범 프레임(Timestamp) → 주황 세로 밴드.
    """
    fig = go.Figure()
    hist_df = hist_df.sort_values("vsi_time")

    others = hist_df[~hist_df["mmsi"].isin([victim, intruder])]
    if len(others):
        fig.add_trace(go.Scatter(
            x=others["vsi_time"], y=others["vsi_rssi"], mode="markers",
            name="기타 선박", marker=dict(color="#7A8290", size=7),
            customdata=others["mmsi"],
            hovertemplate="MMSI %{customdata}<br>%{y:.0f} dBm<extra></extra>"))

    v = hist_df[hist_df["mmsi"] == victim]
    if len(v):
        to_txt = ["" if pd.isna(t) else f" · timeout {int(t)}"
                  for t in v["slot_timeout"]]
        fig.add_trace(go.Scatter(
            x=v["vsi_time"], y=v["vsi_rssi"], mode="lines+markers",
            name=f"피해자 {victim}",
            line=dict(color="#4D9FEC", width=1.5),
            marker=dict(color="#4D9FEC", size=10),
            text=to_txt,
            hovertemplate=f"피해자 MMSI {victim}<br>%{{y:.0f}} dBm%{{text}}<extra></extra>"))

    g = hist_df[hist_df["mmsi"] == intruder]
    if len(g):
        fig.add_trace(go.Scatter(
            x=g["vsi_time"], y=g["vsi_rssi"], mode="markers",
            name=f"침범자 {intruder}",
            marker=dict(color=_VIOL_COLOR, size=16, symbol="diamond",
                        line=dict(width=1.5, color="#FFFFFF")),
            hovertemplate=f"침범자 MMSI {intruder}<br>%{{y:.0f}} dBm<extra></extra>"))

    fig.add_vrect(x0=ev_frame, x1=ev_frame + pd.Timedelta(minutes=1),
                  fillcolor="rgba(242,163,60,0.15)", line_width=0,
                  annotation_text="침범 프레임", annotation_position="top left",
                  annotation_font=dict(size=11, color="#F2A33C"))

    fig.update_layout(
        template=_TEMPLATE, height=380, margin=dict(t=40, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", legend=dict(orientation="h", y=1.12),
        title=dict(text=f"채널 {channel} · 슬롯 {slot} 점유 이력 — 피해자(파랑)가 "
                        "지키던 슬롯에 침범자(빨강 다이아)가 더 강한 신호로 등장",
                   font=dict(size=12), x=0.01),
        yaxis_title="RSSI (dBm)", xaxis_title="수신 시각")
    return fig


def intrusion_overview(intr: pd.DataFrame):
    """침범 전체를 시간×슬롯 평면에 뿌린다 — 언제 어느 슬롯 대역이 다퉜는가.

    한 건씩 표로 넘겨보면 몰려 있는 자리가 안 보인다. 세로로 줄이 서면 그 순간
    여러 슬롯이 한꺼번에 다툰 것이고, 가로로 줄이 서면 특정 슬롯이 계속 다툼의
    대상이었다는 뜻이다. 색은 ΔRSSI — 붉을수록 침범자가 세게 밀어냈다.
    """
    fig = go.Figure(go.Scattergl(
        x=intr["frame"], y=intr["slot"], mode="markers",
        marker=dict(
            size=7,
            color=(intr["intruder_rssi"] - intr["victim_rssi"]),
            colorscale="RdBu_r", cmid=0, showscale=True,
            colorbar=dict(title=dict(text="ΔRSSI<br>(가해−피해)", font=dict(size=10)),
                          thickness=12, len=0.7)),
        customdata=np.stack([intr["victim"], intr["intruder"],
                             intr["channel"]], axis=-1),
        hovertemplate="%{x|%m-%d %H:%M} · 슬롯 %{y} · 채널 %{customdata[2]}<br>"
                      "피해 %{customdata[0]} ← 가해 %{customdata[1]}<extra></extra>"))
    fig.update_layout(
        template=_TEMPLATE, height=420, margin=dict(t=40, b=10, l=10, r=10),
        plot_bgcolor="#0E1117",
        title=dict(text="침범 이벤트 전체 — 세로줄=그 순간 여러 슬롯이 한꺼번에 다툼, "
                        "가로줄=그 슬롯이 계속 다툼의 대상",
                   font=dict(size=12), x=0.01),
        xaxis_title="시각", yaxis_title="슬롯 번호 (0~2249)")
    return fig


def intrusion_victim_timeline(events, own_msgs, mmsi, max_legend=10):
    """한 피해 선박이 **언제 어느 슬롯을 누구에게** 빼앗겼는지.

    회색 점 = 그 선박이 정상적으로 쓰던 슬롯(배경). 그 위에 침범을 가해자별 색으로
    올린다. 회색 줄이 끊긴 자리에 색점이 있으면 '그때 그 슬롯을 빼앗겼다'가 그림
    하나로 보인다. 테두리 있는 점 = 다음 프레임에 그 슬롯으로 복귀(예약이 살아
    있었다는 확증).
    """
    import plotly.express as px
    fig = go.Figure()

    if own_msgs is not None and len(own_msgs):
        fig.add_trace(go.Scattergl(
            x=own_msgs["frame"], y=own_msgs["vsi_slot"], mode="markers",
            name="이 선박이 쓰던 슬롯",
            marker=dict(color="rgba(122,130,144,0.55)", size=5, symbol="square"),
            hovertemplate="%{x|%m-%d %H:%M} · 슬롯 %{y}<extra></extra>"))

    top = events["intruder"].value_counts()
    named = list(top.index[:max_legend])
    palette = px.colors.qualitative.Plotly
    for i, g_mmsi in enumerate(named):
        sub = events[events["intruder"] == g_mmsi]
        fig.add_trace(go.Scattergl(
            x=sub["frame"], y=sub["slot"], mode="markers",
            name=f"가해 {g_mmsi} ({len(sub)}회)",
            marker=dict(color=palette[i % len(palette)], size=11, symbol="x",
                        line=dict(width=1)),
            customdata=np.stack([sub["intruder_rssi"] - sub["victim_rssi"],
                                 sub["f_returns"]], axis=-1),
            hovertemplate=f"가해 {g_mmsi}<br>%{{x|%m-%d %H:%M}} · 슬롯 %{{y}}<br>"
                          "ΔRSSI %{customdata[0]:+.0f} dB · "
                          "복귀확증 %{customdata[1]}<extra></extra>"))

    rest = events[~events["intruder"].isin(named)]
    if len(rest):
        fig.add_trace(go.Scattergl(
            x=rest["frame"], y=rest["slot"], mode="markers",
            name=f"그 밖의 가해 {rest['intruder'].nunique()}척",
            marker=dict(color="#9AA3B2", size=9, symbol="x"),
            customdata=rest["intruder"],
            hovertemplate="가해 %{customdata}<br>%{x|%m-%d %H:%M} · 슬롯 %{y}"
                          "<extra></extra>"))

    fig.update_layout(
        template=_TEMPLATE, height=440, margin=dict(t=44, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", legend=dict(orientation="h", y=1.13),
        title=dict(text=f"MMSI {mmsi} 가 언제 어느 슬롯을 누구에게 빼앗겼나 — "
                        "회색=이 선박이 쓰던 슬롯, X=침범",
                   font=dict(size=12), x=0.01),
        xaxis_title="시각", yaxis_title="슬롯 번호")
    return fig


def loss_timeline(loss_per_bucket: pd.Series, noise_ch, bucket_min: int,
                  est_rssi_q=None, crc_per_bucket=None):
    """시간대별 유실 추이(막대) + 잡음층·유실 추정 RSSI(보조축, dBm).

    유실 신호의 추정 RSSI(양옆 수신 보간)가 잡음층에 붙으면 '신호가 잡음에
    묻혀 유실'(환경성), 잡음층보다 훨씬 위면 신호 세기 문제가 아님을 뜻한다.

    **잡음층은 채널별로 따로 그린다.** A/B 는 서로 다른 잡음 환경이라(FSR 실측 기준
    수 dB 차이) 하나로 뭉개면 어느 채널이 나빴는지가 사라진다. 선의 실선/점선으로
    실측(FSR)인지 추정인지도 구분한다 — 추정은 수신 성공한 메시지로만 재서 조용한
    쪽으로 치우쳐 있으므로 같은 무게로 읽으면 안 된다.

    loss_per_bucket: index=bucket 시각, value=유실 보고 수
    noise_ch : columns=[frame, channel, noise_dbm, noise_src]
    est_rssi_q: DataFrame(index=bucket, columns=[q25, q50, q75]) — 유실 추정 RSSI 분위
    crc_per_bucket: index=bucket, value=CRC 실패 슬롯 수 (FSR 실측, 없으면 None)
    """
    from plotly.subplots import make_subplots
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(go.Bar(
        x=loss_per_bucket.index, y=loss_per_bucket.values, name="유실 보고 수(우리 판정)",
        marker_color="#F2A33C", opacity=0.75,
        hovertemplate="%{x}<br>유실 %{y}건<extra></extra>"), secondary_y=False)

    # CRC 실패(FSR 실측) — '신호는 왔는데 깨졌다'는 증거. 우리 유실과 겹쳐 보면
    # 그 시간대 유실이 충돌 쪽인지 약신호 쪽인지 감이 잡힌다.
    if crc_per_bucket is not None and len(crc_per_bucket):
        fig.add_trace(go.Bar(
            x=crc_per_bucket.index, y=crc_per_bucket.values,
            name="CRC 실패(수신기 FSR 실측)", marker_color="#F2453C", opacity=0.6,
            hovertemplate="%{x}<br>CRC 실패 %{y}개<extra></extra>"), secondary_y=False)

    # 유실 추정 RSSI: 중앙값 선 + 25~75% 밴드 (dBm 축)
    if est_rssi_q is not None and len(est_rssi_q):
        eq = est_rssi_q.dropna(subset=["q50"])
        fig.add_trace(go.Scatter(
            x=eq.index, y=eq["q75"], mode="lines", showlegend=False,
            line=dict(width=0), hoverinfo="skip"), secondary_y=True)
        fig.add_trace(go.Scatter(
            x=eq.index, y=eq["q25"], mode="lines", name="유실 추정 RSSI 25~75%",
            line=dict(width=0), fill="tonexty",
            fillcolor="rgba(77,159,236,0.18)", hoverinfo="skip"), secondary_y=True)
        fig.add_trace(go.Scatter(
            x=eq.index, y=eq["q50"], mode="lines",
            name="유실 신호 추정 RSSI(중앙값)",
            line=dict(color="#4D9FEC", width=1.8),
            hovertemplate="%{x}<br>유실 추정 RSSI %{y:.0f} dBm<extra></extra>"),
            secondary_y=True)

    if noise_ch is not None and len(noise_ch):
        for ch, color in (("A", "#FF5C5C"), ("B", "#E8A33D")):
            g = noise_ch[noise_ch["channel"] == ch]
            if g.empty:
                continue
            nb = (g.set_index("frame")["noise_dbm"]
                   .resample(f"{bucket_min}min").median().dropna())
            fsr_share = (g["noise_src"] == "FSR").mean() * 100
            solid = fsr_share >= 50
            fig.add_trace(go.Scatter(
                x=nb.index, y=nb.values,
                name=f"잡음층 채널 {ch} ({'FSR 실측' if solid else '추정'} "
                     f"{fsr_share:.0f}%)",
                line=dict(color=color, width=1.6,
                          dash="solid" if solid else "dot"),
                hovertemplate=f"채널 {ch} 잡음층 %{{y:.0f}} dBm<extra></extra>"),
                secondary_y=True)

    # 제목은 최상단, 범례는 플롯 바로 위 — 위 여백(t)을 넉넉히 줘서 서로 겹치지 않게.
    # 막대/선이 무엇인지는 범례가 이미 말해주므로 제목에는 해석 포인트만 남긴다.
    fig.update_layout(
        barmode="group",
        template=_TEMPLATE, height=420, margin=dict(t=90, b=10, l=10, r=10),
        plot_bgcolor="#0E1117",
        legend=dict(orientation="h", y=1.02, yanchor="bottom"),
        title=dict(text=f"{bucket_min}분 단위 유실 추이 — 파란 선(유실 추정 RSSI)이 "
                        "잡음층 선에 붙을수록 신호가 잡음에 묻힌 환경성 유실",
                   font=dict(size=12), x=0.01, y=0.98, yanchor="top"))
    fig.update_yaxes(title_text="건수 / 슬롯 수", secondary_y=False)
    fig.update_yaxes(title_text="dBm (추정 RSSI · 잡음층)", secondary_y=True,
                     showgrid=False)
    return fig


def loss_margin_hist(margins: pd.Series, decode_margin: float):
    """유실 순간의 추정 신호여유(추정 RSSI − 잡음층) 분포 히스토그램.

    decode_margin 왼쪽(수신한계 미만) = 환경성 유실 — 잡음에 묻혀 못 받은 것.
    오른쪽으로 멀수록 신호는 충분했는데 유실된 것(혼잡/충돌 등 다른 원인).
    """
    m = margins.dropna()
    env = m[m < decode_margin]
    fig = go.Figure()
    fig.add_trace(go.Histogram(
        x=m.values, xbins=dict(size=2), name="유실 구간",
        marker_color="#4D9FEC", opacity=0.85,
        hovertemplate="여유 %{x} dB<br>%{y}건<extra></extra>"))
    fig.add_vline(x=decode_margin, line=dict(color="#FF5C5C", width=2, dash="dash"),
                  annotation_text=f"수신한계 여유 {decode_margin:.0f}dB",
                  annotation_position="top right",
                  annotation_font=dict(color="#FF5C5C", size=11))
    fig.add_vrect(x0=float(m.min()) - 1 if len(m) else -1, x1=decode_margin,
                  fillcolor="rgba(255,92,92,0.08)", line_width=0)
    fig.update_layout(
        template=_TEMPLATE, height=300, margin=dict(t=34, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", showlegend=False, bargap=0.05,
        title=dict(text=f"유실 순간 추정 신호여유 분포 — 한계선 왼쪽(붉은 음영) "
                        f"{len(env):,}건({100*len(env)/max(len(m),1):.0f}%)이 환경성(잡음에 묻힘)",
                   font=dict(size=12), x=0.01),
        xaxis_title="추정 신호여유 = 추정 RSSI − 잡음층 (dB)", yaxis_title="유실 구간 수")
    return fig


# ── 프레임 슬롯 예산: 이 1분에 슬롯이 어디로 갔는가 ───────────
# 표에 숫자를 늘어놓는 대신 한 줄 막대로 보여준다. '406개 받았다'보다
# '406개 받고 37개는 깨졌고 12개는 존재조차 몰랐다'가 훨씬 읽기 쉽다.
_BUDGET_STEPS = [
    ("우리 로그에 남음", "#4D9FEC",
     "장비가 디코딩에 성공했고 파일에도 기록된 슬롯"),
    ("장비는 받았는데 로그에 없음", "#7A8290",
     "FSR rx_slots − 우리 로그. 전파 유실이 아니라 장비 출력과 파일 기록 사이의 손실"),
    ("CRC 실패 (깨져서 못 읽음)", "#F2453C",
     "신호는 검출됐지만 디코딩 실패 — 충돌이거나 중간 세기 잡음"),
    ("검출조차 안 됨 (추정)", "#3A4152",
     "우리가 센 유실에서 CRC 실패분을 뺀 나머지 — 신호가 너무 약해 장비가 존재조차 모름"),
]


def frame_budget_bar(values, title=""):
    """한 프레임의 슬롯 예산 스택바. values = _BUDGET_STEPS 순서의 4개 정수."""
    fig = go.Figure()
    total = max(sum(v for v in values if v > 0), 1)
    for (label, color, why), v in zip(_BUDGET_STEPS, values):
        if v is None or v <= 0:
            continue
        fig.add_trace(go.Bar(
            x=[int(v)], y=[""], orientation="h", name=label, marker_color=color,
            text=f"{label}<br>{int(v):,}", textposition="inside",
            insidetextanchor="middle", textfont=dict(size=11),
            hovertemplate=f"<b>{label}</b> {int(v):,}개 "
                          f"({v/total*100:.1f}%)<br>{why}<extra></extra>"))
    fig.update_layout(
        barmode="stack", template=_TEMPLATE, height=150,
        margin=dict(t=34, b=6, l=6, r=6), plot_bgcolor="#0E1117",
        showlegend=False, bargap=0.35,
        xaxis=dict(title="슬롯 수", showgrid=False),
        yaxis=dict(showticklabels=False),
        title=dict(text=title, font=dict(size=12), x=0.01))
    return fig


# ── 선박 하나로 파고들기 ──────────────────────────────────────
def vessel_slot_track(msgs, losses, mmsi, frame_ts=None):
    """한 선박이 분마다 어느 슬롯을 썼는지 — x=프레임, y=슬롯번호.

    채워진 점 = 수신, 빈 점 = 유실(그 슬롯으로 송신한 게 확실한데 못 받음),
    빨간 X = 위반. 점이 가로로 이어지면 같은 슬롯을 지킨 것이고, 세로로 튀면
    슬롯을 옮긴 것이다. 빈 점이 줄지어 있으면 그 구간을 통째로 놓친 것이다.

    msgs   : 그 선박의 수신 rows (vsi_time, frame, vsi_slot, channel, is_violation,
             vsi_rssi, ri_reason, slot_reason)
    losses : 그 선박의 슬롯 특정 유실 rows (frame, slot, channel, est_rssi)
    """
    fig = go.Figure()
    for ch, color in _CH_COLOR.items():
        sub = msgs[(msgs["channel"] == ch) & ~msgs["is_violation"]]
        if sub.empty:
            continue
        fig.add_trace(go.Scattergl(
            x=sub["frame"], y=sub["vsi_slot"], mode="markers", name=f"수신 (채널 {ch})",
            marker=dict(color=color, size=8, symbol="square"),
            customdata=sub["vsi_rssi"],
            hovertemplate="%{x|%H:%M} · 슬롯 %{y}<br>RSSI %{customdata:.0f} dBm"
                          "<extra></extra>"))

    v = msgs[msgs["is_violation"]]
    if len(v):
        fig.add_trace(go.Scattergl(
            x=v["frame"], y=v["vsi_slot"], mode="markers", name="위반",
            marker=dict(color=_VIOL_COLOR, size=11, symbol="x",
                        line=dict(width=1)),
            text=[logic.combined_reason_ko(r.ri_reason, r.slot_reason,
                                           getattr(r, "ri_missed_count", 0))
                  for r in v.itertuples()],
            hovertemplate="%{x|%H:%M} · 슬롯 %{y}<br>%{text}<extra></extra>"))

    if losses is not None and len(losses):
        fig.add_trace(go.Scattergl(
            x=losses["frame"], y=losses["slot"], mode="markers", name="유실(미수신)",
            marker=dict(color="rgba(0,0,0,0)", size=10, symbol="square",
                        line=dict(width=1.6, color="#F2A33C")),
            customdata=losses["est_rssi"],
            hovertemplate="%{x|%H:%M} · 슬롯 %{y}<br>유실 — 추정 RSSI "
                          "%{customdata:.0f} dBm<extra></extra>"))

    if frame_ts is not None:
        fig.add_vrect(x0=frame_ts, x1=frame_ts + pd.Timedelta(minutes=1),
                      fillcolor="#E8A33D", opacity=0.22, line_width=0)

    fig.update_layout(
        template=_TEMPLATE, height=340, margin=dict(t=42, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", legend=dict(orientation="h", y=1.14),
        title=dict(text=f"MMSI {mmsi} 의 슬롯 사용 궤적 — 가로로 이어지면 같은 슬롯 "
                        "유지, 세로로 튀면 슬롯 교체, 빈 사각형이 줄지어 있으면 "
                        "그만큼 통째로 못 받은 것",
                   font=dict(size=12), x=0.01),
        xaxis_title="프레임(분)", yaxis_title="슬롯 번호 (0~2249)")
    return fig


def vessel_signal_track(msgs, noise_df, decode_margin, loss_frames=None,
                        frame_ts=None):
    """한 선박의 신호 여유와 거리 — 유실이 '왜' 났는지 보는 그림.

    위: RSSI + 잡음층(빨간 점선) + 수신한계 밴드. 선이 밴드에 들어간 구간에서
        유실(주황 세로선)이 몰리면 환경성이고, 밴드 한참 위에서 유실이 나면
        신호 세기 문제가 아니다(충돌 등).
    아래: 수신 장소 기준 거리 — 멀어짐이 신호 약화를 설명하는지 확인.
    """
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.62, 0.38],
                        vertical_spacing=0.08,
                        subplot_titles=("RSSI 와 수신한계 (dBm)",
                                        "수신 장소까지 거리 (km)"))

    if noise_df is not None and len(noise_df):
        nd = noise_df.sort_values("frame")
        fig.add_trace(go.Scatter(
            x=nd["frame"], y=nd["noise_dbm"], mode="lines", name="잡음층",
            line=dict(color="#FF5C5C", width=1.4, dash="dash"),
            hovertemplate="잡음층 %{y:.0f} dBm<extra></extra>"), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=nd["frame"], y=nd["noise_dbm"] + decode_margin, mode="lines",
            name=f"수신한계(잡음층+{decode_margin:.0f}dB)",
            line=dict(color="rgba(255,92,92,0.5)", width=0.5),
            fill="tonexty", fillcolor="rgba(255,92,92,0.15)",
            hovertemplate="수신한계 %{y:.0f} dBm<extra></extra>"), row=1, col=1)

    m = msgs.sort_values("vsi_time")
    fig.add_trace(go.Scattergl(
        x=m["vsi_time"], y=m["vsi_rssi"], mode="lines+markers", name="이 선박 RSSI",
        line=dict(color="#4D9FEC", width=1.6), marker=dict(size=4),
        hovertemplate="%{x|%H:%M:%S}<br>RSSI %{y:.0f} dBm<extra></extra>"),
        row=1, col=1)
    fig.add_trace(go.Scattergl(
        x=m["vsi_time"], y=m["dist_km"], mode="lines", name="거리",
        line=dict(color="#33C4B3", width=1.4),
        hovertemplate="%{x|%H:%M:%S}<br>%{y:.2f} km<extra></extra>"), row=2, col=1)

    # 유실 시점: 주황 세로선. 밴드 안쪽에 몰리는지 눈으로 바로 보라는 것.
    for i, f in enumerate(sorted(set(loss_frames or []))):
        fig.add_vline(x=f, row=1, col=1,
                      line=dict(color="rgba(242,163,60,0.55)", width=1))
        if i > 400:                    # 너무 많으면 그림이 주황으로 덮인다
            break

    if frame_ts is not None:
        fig.add_vline(x=frame_ts, line=dict(color="#E8A33D", width=1.5, dash="dash"))

    fig.update_layout(
        template=_TEMPLATE, height=430, margin=dict(t=50, b=10, l=10, r=10),
        plot_bgcolor="#0E1117", legend=dict(orientation="h", y=1.10))
    fig.update_xaxes(title_text="수신 시각", row=2, col=1)
    return fig


_METRICS = [("vsi_rssi", "RSSI"), ("vsi_snr", "SNR"), ("dist_km", "거리 (km, 수신 장소 기준)")]


def _merged_line(sub_df, col, color, name, showlegend):
    """여러 MMSI 의 궤적을 None 구분자로 이어붙인 단일 trace (수백 척도 가볍게 렌더).
    hover 에 MMSI 표시."""
    xs, ys, cds = [], [], []
    for m, g in sub_df.groupby("mmsi"):
        g = g.sort_values("vsi_time")
        xs.extend(g["vsi_time"].tolist()); xs.append(None)
        ys.extend(g[col].tolist()); ys.append(None)
        cds.extend([m] * len(g)); cds.append(None)
    return go.Scattergl(
        x=xs, y=ys, customdata=cds, mode="lines", name=name,
        legendgroup=name, showlegend=showlegend,
        line=dict(color=color, width=1),
        hovertemplate="MMSI %{customdata}<br>%{y}<extra></extra>")


def context_lines_frame(window_df, frame_ts, violator_mmsis, max_legend=12,
                        noise_df=None, decode_margin=10.0):
    """현재 프레임에서 송신한 선박 전체의 RSSI/SNR/거리 시간추이 (프레임 주변 시간창).

    - 일반 선박: 얇은 반투명 파란 선(배경 = 주변 신호 환경 전체 상황)
    - 이 프레임에서 위반한 선박: 주황 강조 (max_legend 이하면 개별 색+범례)
    - 잡음층(noise_df, 분 단위 RSSI−SNR 중앙값): RSSI 패널에 빨간 점선 +
      '수신한계(잡음층+decode_margin dB)' 음영 밴드. 선박 RSSI 가 이 밴드에
      들어오면 물리적으로 수신이 불안정한 상태(환경 요인 후보)
    - 현재 프레임 시점: 주황 세로선/영역
    window_df: columns=[vsi_time, mmsi, vsi_rssi, vsi_snr, dist_km]
    noise_df: columns=[frame, noise_dbm] (이미 시간창으로 잘려 있다고 가정)
    """
    from plotly.subplots import make_subplots
    import plotly.express as px

    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        subplot_titles=tuple(t for _, t in _METRICS))

    # 잡음층 + 수신한계 밴드를 먼저 깔아 배경으로 (RSSI 패널)
    if noise_df is not None and len(noise_df):
        nd = noise_df.sort_values("frame")
        fig.add_trace(go.Scatter(
            x=nd["frame"], y=nd["noise_dbm"], mode="lines",
            name="잡음층(RSSI−SNR 중앙값)",
            line=dict(color="#FF5C5C", width=1.5, dash="dash"),
            hovertemplate="잡음층 %{y:.0f} dBm<extra></extra>"), row=1, col=1)
        fig.add_trace(go.Scatter(
            x=nd["frame"], y=nd["noise_dbm"] + decode_margin, mode="lines",
            name=f"수신한계(잡음층+{decode_margin:.0f}dB)",
            line=dict(color="rgba(255,92,92,0.5)", width=0.5),
            fill="tonexty", fillcolor="rgba(255,92,92,0.15)",
            hovertemplate="수신한계 %{y:.0f} dBm<extra></extra>"), row=1, col=1)
        # SNR 관점의 같은 기준선: SNR < decode_margin 이면 수신 불안정
        fig.add_hline(y=decode_margin, row=2, col=1,
                      line=dict(color="#FF5C5C", width=1, dash="dash"))

    normal = window_df[~window_df["mmsi"].isin(violator_mmsis)]
    viol = window_df[window_df["mmsi"].isin(violator_mmsis)]

    for row, (col, _title) in enumerate(_METRICS, start=1):
        if len(normal):
            fig.add_trace(_merged_line(normal, col, "rgba(77,159,236,0.35)",
                                       "정상 선박(주변 환경)", showlegend=(row == 1)),
                          row=row, col=1)

    v_list = sorted(viol["mmsi"].unique())
    if len(v_list) <= max_legend:
        palette = px.colors.qualitative.Plotly
        for i, m in enumerate(v_list):
            sub = viol[viol["mmsi"] == m].sort_values("vsi_time")
            color = palette[i % len(palette)]
            for row, (col, _t) in enumerate(_METRICS, start=1):
                fig.add_trace(go.Scattergl(
                    x=sub["vsi_time"], y=sub[col], mode="lines+markers",
                    name=f"위반: {m}", legendgroup=str(m), showlegend=(row == 1),
                    line=dict(color=color, width=2), marker=dict(size=4)),
                    row=row, col=1)
    elif len(v_list):
        for row, (col, _t) in enumerate(_METRICS, start=1):
            fig.add_trace(_merged_line(viol, col, "#F2A33C",
                                       f"위반 선박 {len(v_list)}척", showlegend=(row == 1)),
                          row=row, col=1)

    fig.add_vrect(x0=frame_ts, x1=frame_ts + pd.Timedelta(minutes=1),
                  fillcolor="#E8A33D", opacity=0.25, line_width=0)
    fig.add_vline(x=frame_ts, line=dict(color="#E8A33D", width=1.5, dash="dash"))

    fig.update_xaxes(title_text="수신시각 (VSI 기준)", row=3, col=1)
    fig.update_layout(template=_TEMPLATE, height=620,
                      margin=dict(t=40, b=0, l=0, r=0),
                      legend=dict(orientation="h", y=1.05))
    return fig


def noise_est_vs_fsr(noise: pd.DataFrame):
    """잡음층 추정 vs 수신기 실측(FSR) — 위: 시계열, 아래: 차이 분포.

    noise: columns=[site_id, channel, frame, noise_est, noise_fsr, ...]
           실측이 있는 프레임만 넘긴다.
    두 선이 붙어 있으면 추정이 잘 맞는 것이고, 추정선이 아래로 벌어질수록
    잡음을 실제보다 조용하게 봐서 신호 여유를 크게 잡고 있다는 뜻이다.
    """
    from plotly.subplots import make_subplots
    d = noise.sort_values("frame")
    fig = make_subplots(rows=2, cols=1, row_heights=[0.62, 0.38], vertical_spacing=0.12,
                        subplot_titles=("프레임별 잡음층 (dBm)",
                                        "차이 분포 (추정 − 실측, dB)"))

    # 채널별로 선을 나눈다 — A/B 는 서로 다른 잡음 환경이다
    for ch, color in (("A", "#4C9BE8"), ("B", "#E8A33D")):
        g = d[d["channel"] == ch]
        if g.empty:
            continue
        fig.add_trace(go.Scatter(x=g["frame"], y=g["noise_fsr"], mode="lines",
                                 name=f"실측 {ch}", legendgroup=ch,
                                 line=dict(color=color, width=1.4)), row=1, col=1)
        fig.add_trace(go.Scatter(x=g["frame"], y=g["noise_est"], mode="lines",
                                 name=f"추정 {ch}", legendgroup=ch,
                                 line=dict(color=color, width=1.1, dash="dot"),
                                 opacity=0.75), row=1, col=1)

    diff = (d["noise_est"] - d["noise_fsr"]).dropna()
    fig.add_trace(go.Histogram(x=diff, nbinsx=60, name="차이",
                               marker_color="#7FB069", showlegend=False), row=2, col=1)
    fig.add_vline(x=0, row=2, col=1, line=dict(color="#AAAAAA", width=1, dash="dash"),
                  annotation_text="일치", annotation_position="top")
    if len(diff):
        fig.add_vline(x=float(diff.mean()), row=2, col=1,
                      line=dict(color="#FF5C5C", width=2),
                      annotation_text=f"평균 {diff.mean():+.1f}dB",
                      annotation_position="top left")

    fig.update_yaxes(title_text="dBm", row=1, col=1)
    fig.update_xaxes(title_text="추정 − 실측 (dB) · 음수 = 추정이 더 조용",
                     row=2, col=1)
    fig.update_yaxes(title_text="프레임 수", row=2, col=1)
    fig.update_layout(template=_TEMPLATE, height=560,
                      margin=dict(t=50, b=10, l=10, r=10),
                      legend=dict(orientation="h", y=1.06))
    return fig


def collection_timeline(segments: pd.DataFrame, half_runs: pd.DataFrame,
                        site_label: dict):
    """수집 이력을 한 줄짜리 간트로 — 언제 어디서 무슨 일이 있었는지.

    행 구성 (위→아래)
      장소       장소별 색 막대. 사이가 비어 있으면 그때 이동했거나 꺼져 있었다
      구간       연속 수신 구간. 막대 사이의 틈이 곧 장비 중단
      장비 상태   정상(초록) / 반쪽 가동(주황, 메시지는 있는데 FSR 만 없음)

    segments:  [segment_id, site_id, code, start, end, gap_sec, gap_reason]
    half_runs: [site_id, channel, start, end, n_frames, n_msg]
    """
    fig = go.Figure()
    ROWS = {"장소": 2, "구간": 1, "장비 상태": 0}
    site_colors = {}
    palette = ["#4D9FEC", "#33C4B3", "#E8A33D", "#B07FE8"]

    # trace 는 범주당 1개다(막대들을 None 구분자로 이은 단일 Scatter). 구간마다
    # trace 를 만들면 저통행 장소에서 구간이 수천 개로 쪼개질 때(여수 호텔 3,540개)
    # trace 1만 개가 되어 브라우저 렌더가 사실상 멈춘다 — 실제로 그렇게 멈췄다.
    def bars(y, spans, color, name, width=0.34):
        """spans=[(x0, x1, hover_text), ...] 를 단일 trace 로 그린다."""
        xs, ys, ts = [], [], []
        for x0, x1, text in spans:
            xs += [x0, x1, None]
            ys += [y, y, None]
            ts += [text, text, ""]
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode="lines",
            line=dict(color=color, width=18 * width * 2),
            name=name, legendgroup=name,
            text=ts, hovertemplate="%{text}<extra></extra>"))

    for site_id, g in segments.groupby("site_id", sort=False):
        c = site_colors.setdefault(site_id, palette[len(site_colors) % len(palette)])
        label = site_label.get(site_id, f"site {site_id}")
        bars(ROWS["장소"],
             [(r.start, r.end, f"{label}<br>{r.start:%m-%d %H:%M} ~ {r.end:%m-%d %H:%M}")
              for r in g.itertuples()], c, label)

    def seg_text(r):
        gap = "" if pd.isna(r.gap_sec) else f"<br>앞 공백 {r.gap_sec:,.0f}초 ({r.gap_reason})"
        return (f"구간 {r.segment_id} · {r.n_msg:,}건<br>"
                f"{r.start:%m-%d %H:%M} ~ {r.end:%m-%d %H:%M}{gap}")

    bars(ROWS["구간"], [(r.start, r.end, seg_text(r)) for r in segments.itertuples()],
         "#7A8290", "구간")
    bars(ROWS["장비 상태"],
         [(r.start, r.end, f"정상 가동<br>{r.start:%m-%d %H:%M} ~ {r.end:%m-%d %H:%M}")
          for r in segments.itertuples()], "#3BA776", "정상 가동")

    # 반쪽 가동 구간을 장비 상태 행 위에 덧그린다 (채널 무관하게 합쳐서 표시)
    if len(half_runs):
        merged = half_runs[["start", "end"]].drop_duplicates()
        bars(ROWS["장비 상태"],
             [(r.start, r.end + pd.Timedelta(minutes=1),
               f"반쪽 가동 — 메시지는 정상, 상태 문장만 끊김<br>"
               f"{r.start:%m-%d %H:%M} ~ {r.end:%m-%d %H:%M}")
              for r in merged.itertuples()], "#F2A33C", "반쪽 가동(FSR 없음)")

    # 장소 이동은 본질적으로 몇 곳뿐이라 항상 표시한다. 장비 중단 점선은 저통행
    # 장소에서 수천 개가 될 수 있어(vline 은 layout shape 라 개수에 그대로 비례해
    # 느려진다) 적을 때만 그린다 — 많을 때는 어차피 선이 그림 전체를 덮는다.
    gaps = segments[segments["gap_sec"] > 0]
    for r in gaps[gaps["gap_reason"] == "장소 이동"].itertuples():
        fig.add_vline(x=r.start, line=dict(color="#F2453C", width=1.5, dash="dot"))
    stops = gaps[gaps["gap_reason"] != "장소 이동"]
    if len(stops) <= 60:
        for r in stops.itertuples():
            fig.add_vline(x=r.start, line=dict(color="#9AA3B2", width=1.5, dash="dot"))

    fig.update_yaxes(tickmode="array", tickvals=list(ROWS.values()),
                     ticktext=list(ROWS.keys()), range=[-0.6, 2.6])
    fig.update_xaxes(title_text="시각 (KST)")
    fig.update_layout(template=_TEMPLATE, height=300,
                      margin=dict(t=30, b=10, l=10, r=10),
                      legend=dict(orientation="h", y=1.18),
                      hovermode="closest")
    return fig
