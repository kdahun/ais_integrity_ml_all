"""생성 데이터 슬롯 뷰어 — streamlit 화면.

실행 (직접 띄울 것):
    .\\run_datagen_view.ps1
  또는
    set PYTHONPATH=<repo>\\src  &&  venv\\Scripts\\streamlit run
        src\\aisint\\apps\\datagen_view\\app.py --server.port 8503

이 화면은 **판정을 하지 않는다.** 색은 링크(AIS/ASM)·채널, 또는 정답지 상태만 뜻한다.
위반·유실·슬롯예산 같은 판정 지표를 보려면 기존 `apps/signal_view` 를 쓰되,
생성 데이터에서는 그 지표들이 성립하지 않는다는 점을 알고 볼 것
(이유는 `data.py` 모듈 docstring).

기존 `apps/signal_view`·`engines`·`core` 는 건드리지 않았고,
`src/aisint/data_cache/` 의 parquet 은 읽지도 쓰지도 지우지도 않는다.
"""
from __future__ import annotations

import datetime as _dt
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="생성 데이터 슬롯 뷰어", page_icon="🧭", layout="wide")

from aisint.apps.datagen_view import charts, data  # noqa: E402

_FRAME_IDX = "dv_frame_idx"


# ── 캐시 ──────────────────────────────────────────────────────
#
# **구간을 통째로 한 번만 읽는다.** 전에는 프레임마다 `frame_rows()` +
# `frame_link_counts()` 로 DB 를 두 번씩 왕복해 슬라이더를 끌 때마다 화면이 끊겼다.
# 지금은 고른 시간 범위를 한 번 읽어 캐시하고, 프레임 전환은 pandas 필터로만 한다.
# 그래서 색 기준 셋을 미리 다 그려 둬도 메모리 안에서만 돌아 전환이 즉시다.
@st.cache_data(ttl=600, show_spinner=False)
def _sites():
    return data.list_sites()


@st.cache_data(ttl=600, show_spinner="구간을 한 번에 읽는 중... (프레임 전환은 이후 즉시)")
def _window(site_id: int, start, end, links):
    return data.window_rows(site_id, start, end, links)


@st.cache_data(ttl=600, show_spinner=False)
def _window_counts(site_id: int, start, end):
    return data.window_link_counts(site_id, start, end)


@st.cache_data(ttl=300, show_spinner=False)
def _msg_detail(source_id: int, link: str, msg_type: int):
    return data.message_detail(source_id, link, msg_type)


@st.cache_data(ttl=600, show_spinner="정답지 읽는 중...")
def _truth(paths: tuple[str, ...], shift: float):
    return data.load_truth(list(paths), shift_hours=shift)


@st.cache_data(ttl=120, show_spinner="정답지 스캔 중...")
def _inventory(site_id: int | None, extra_dirs: tuple[str, ...]):
    return data.run_inventory(site_id, list(extra_dirs))


def main() -> None:
    st.title("🧭 생성 데이터 슬롯 뷰어")
    c = data.dsn()
    st.caption(f"DB `{c['dbname']}` @ {c['host']}:{c['port']} · **읽기 전용** · "
               "판정 없음 — DB 에 적재된 원문만 그린다")

    site_id, start, end, links, run, inv = _picker()
    if start is None:
        return
    truth, truth_note = _truth_for_run(inv, run)

    span = data.window_span_hours(start, end)
    if span > data.WINDOW_MAX_HOURS:
        st.error(f"시간 범위가 **{span:.1f}시간**입니다 — "
                 f"{data.WINDOW_MAX_HOURS:.0f}시간까지만 읽습니다. 범위를 좁혀 주세요.")
        return
    if span > data.WINDOW_WARN_HOURS:
        st.warning(f"시간 범위가 **{span:.1f}시간**입니다. "
                   f"{data.WINDOW_CHUNK_HOURS:.0f}시간씩 나눠 읽으므로 첫 조회가 "
                   "오래 걸립니다(그 뒤 프레임 전환은 즉시). 1~2시간을 권합니다.",
                   icon="⏳")

    try:
        win = _window(site_id, start, end, links)
        counts = _window_counts(site_id, start, end)
    except ValueError as e:
        st.error(str(e))
        return

    if win.empty:
        st.info("이 장소·이 구간·이 링크에는 슬롯이 찍힌 메시지가 없습니다. "
                "범위나 링크 토글을 확인하세요.")
        return

    frames = data.frames_of_window(win)
    st.caption(f"구간 적재 완료 — 프레임 {len(frames):,}개 · 행 {len(win):,}개를 "
               "메모리에 올렸습니다. 프레임을 넘겨도 DB 를 다시 읽지 않습니다.")

    # 요약은 화면 위에, **프레임 이동은 지도 바로 위에** 둔다. 자리를 먼저 잡아 두고
    # 프레임을 정한 뒤에 채운다 — 이동 버튼이 지표 6개 위에 있으면 다음 프레임을
    # 보려고 매번 스크롤을 올려야 한다.
    summary_box = st.container()

    sel_frame = _frame_navigator(frames)
    rows = data.slice_frame(win, sel_frame)
    if rows.empty:
        st.warning(f"{sel_frame:%Y-%m-%d %H:%M} 프레임에 행이 없습니다.")
        return

    tstats = None
    if truth is not None and not truth.empty:
        rows, tstats = data.attach_truth(rows, truth, frame=sel_frame)

    dup = data.duplicate_slots(rows)
    with summary_box:
        _summary(rows, dup, data.slice_link_counts(counts, sel_frame),
                 tstats, truth_note)
    _map_and_detail(rows, dup, sel_frame, has_truth=tstats is not None,
                    win=win)
    _contradictions(rows)


# ── ① 범위 고르기 — 장소·링크는 SQL WHERE 절로 간다 ──────────
def _scan_settings() -> tuple[str, ...]:
    """정답지 스캔 경로를 더 준다. **평소에는 건드릴 필요가 없다** — 기본 두 자리
    (`output/datagen/truth` · 생성기 `out`)와 환경변수를 이미 본다."""
    with st.expander("정답지 스캔 설정 (평소엔 열 필요 없음)", expanded=False):
        st.caption("기본 스캔 자리 — 아래 목록. 환경변수 "
                   f"`{data.TRUTH_SCAN_ENV}`(경로 여럿, `;` 구분) 로 통째로 "
                   f"갈아끼우거나 `AISINT_TRUTH`·`{data.GENERATOR_OUT_ENV}` 로 "
                   "하나씩 바꿀 수 있다.")
        for d in data.truth_scan_dirs():
            st.code(f"{'✔' if d.exists() else '✘'} {d}", language="text")
        extra = st.text_input("추가로 훑을 경로 (`;` 로 여럿)", value="",
                              key="dv_scan_extra")
        st.number_input(
            "시각 보정 (시간) — 정답지 UTC → DB KST",
            value=float(data.TRUTH_UTC_TO_KST_HOURS), step=1.0, key="dv_truth_shift",
            help="to_txt.py 는 TXT 에는 KST 를 쓰지만 정답지 parquet 에는 UTC 를 "
                 "그대로 남긴다. 매칭률이 0에 가까우면 이 값을 의심하라.")
    return tuple(x.strip() for x in extra.split(";") if x.strip())


def _truth_banner(inv: pd.DataFrame) -> bool:
    """**상단 안내**와 '정답지 없는 벌도 보기' 토글. 반환값이 곧 그 토글이다.

    정답지가 하나도 없으면(지금 이 PC 가 그렇다) 안내를 띄우고 전체를 보여준다.
    하나라도 있으면 기본은 있는 벌만 보이고, 토글을 켜야 없는 것도 나온다.
    """
    in_db = inv[inv["in_db"].fillna(False)]
    has = in_db[in_db["has_truth"].fillna(False)]
    no = in_db[~in_db["has_truth"].fillna(False)]
    orphan = inv[~inv["in_db"].fillna(False)]

    if has.empty:
        st.info(
            f"**정답지 없음** — 적재된 벌 {len(in_db)}개 중 정답지가 있는 것이 "
            "하나도 없어 주입 위반/정상 구분은 꺼져 있습니다. **전체 벌을 보여줍니다.** "
            "정답지는 설계상 DB 에 넣지 않고 "
            "`output/datagen/truth/<RUN_ID>.parquet` 으로 격리하므로, 그 파일이 "
            "생기면 여기서 자동으로 잡습니다(경로를 손으로 넣을 필요 없습니다). "
            "나머지 기능은 정상 동작합니다.", icon="ℹ️")
        show_all = True
    else:
        st.success(f"**정답지 있는 벌 {len(has)}개** — "
                   f"{', '.join(has['run_id'].astype(str))}. 고르면 오버레이가 "
                   "자동으로 붙습니다.", icon="✅")
        show_all = st.checkbox(
            f"정답지 없는 벌도 보기 ({len(no)}개)", value=False, key="dv_show_all",
            help=f"정답지가 있는 벌 {len(has)}개만 보는 것이 기본이다. "
                 "정답지가 붙는 벌만 봐야 주입 위반/정상 구분을 쓸 수 있다.")

    if len(orphan):
        st.warning(f"**정답지만 있고 DB 에 없는 벌 {len(orphan)}개** — "
                   f"{', '.join(orphan['run_id'].astype(str))}. 적재가 빠졌을 수 있다.")
    return bool(show_all)


def _run_choice(inv: pd.DataFrame, show_all: bool):
    """벌 선택 상자. 정답지 있는 벌이 먼저 오고 ✅ 로 표시된다."""
    in_db = inv[inv["in_db"].fillna(False)]
    pool = in_db if show_all else in_db[in_db["has_truth"].fillna(False)]
    opts = pool["run_id"].tolist()
    if show_all and len(opts) > 1:
        opts = ["(전체)"] + opts

    label = {"(전체)": "▫️ (전체) — 모든 벌"}
    for r in in_db.itertuples():
        mark = "✅" if bool(r.has_truth) else "▫️"
        label[r.run_id] = (f"{mark} {r.run_id} — "
                           f"{'정답지 있음' if r.has_truth else '정답지 없음'}")

    return st.selectbox("적재 벌(RUN_ID)", opts, index=0, key="dv_run",
                        format_func=lambda v: label.get(v, str(v)),
                        help="src_file 에서 유도한 적재 단위. ✅ 는 이 PC 에 "
                             "정답지가 있는 벌 — 고르면 오버레이가 자동으로 붙는다.")


def _picker():
    sites = _sites()
    if sites.empty:
        st.error("rx_sites 가 비어 있습니다. 적재를 먼저 확인하세요.")
        return None, None, None, None, None, None

    extra_dirs = _scan_settings()
    # 안내는 화면 **맨 위**에 와야 한다. 그런데 정답지 재고는 장소를 고른 뒤에야
    # 알 수 있으므로, 자리를 먼저 잡아 두고 나중에 채운다.
    banner = st.container()

    c1, c2, c3 = st.columns([2, 2, 2])
    with c1:
        # 기본은 한 장소만이다. 여러 장소를 섞으면 같은 슬롯을 서로 다른 수신국이
        # 받은 것이 한 칸에 겹쳐 '중복 점유'가 가짜로 부풀어 오른다.
        # '전체' 를 기본으로 둔다. 이 뷰어는 판정을 하지 않으므로 수신소를 합쳐도
        # 안전하다 — signal_view 가 수신소를 SQL 에서 걸러야 했던 이유(구간 파편화)는
        # 여기에 없다. 오히려 합쳐 봐야 하는 것이 있다: 해안국 Msg 4 는 3곳 × 6회 =
        # 프레임당 18개인데 한 곳만 보면 6개만 보여 "데이터가 빠졌다"고 오해한다.
        opts = [None] + [int(s) for s in sites["site_id"]]
        tot_ais = int(sites["n_ais"].sum())
        tot_asm = int(sites["n_asm"].sum())
        label = {None: f"전체 {len(sites)}곳 합침 "
                       f"(AIS {tot_ais:,} · ASM {tot_asm:,})"}
        label.update({int(r.site_id):
                      f"{r.code} (AIS {int(r.n_ais):,} · ASM {int(r.n_asm):,})"
                      for r in sites.itertuples()})
        site_id = st.selectbox(
            "수신 장소", opts, index=0,
            format_func=lambda i: label.get(i, str(i)), key="dv_site",
            help="전체를 고르면 수신소를 합쳐 본다 — 한 송신이 수신소 수만큼 행으로 "
                 "잡히므로 칸 상세 표의 `수신소` 열로 구분한다. 해안국 Msg 4 처럼 "
                 "여러 곳이 받는 것을 빠짐없이 보려면 전체가 맞다.")

    inv = _inventory(site_id, extra_dirs)
    with banner:
        show_all = _truth_banner(inv)
    with c2:
        run = _run_choice(inv, show_all)

    with c3:
        # 링크 토글 — 안 볼 링크는 조회하지도 않는다(SQL 단계에서 빠진다).
        picked = st.multiselect(
            "링크 (AIS / ASM)", list(data.LINKS), default=list(data.LINKS),
            key="dv_links",
            help="AIS 는 161.975/162.025MHz, ASM 은 161.950/162.000MHz 로 "
                 "다른 주파수다. 같은 슬롯 번호라도 링크가 다르면 다른 자원이라 "
                 "중복 점유도 링크별로 센다. 네모=AIS, 마름모=ASM.")
    links = tuple(picked) or data.LINKS

    with st.expander(f"적재 벌 × 정답지 대조표 ({len(inv)}개)", expanded=False):
        st.dataframe(data.inventory_table(inv), hide_index=True)
        st.caption("`정답지 행 수` — parquet 은 푸터 메타데이터에서 공짜로 읽고, "
                   f"manifest 는 {data.MANIFEST_COUNT_MAX_BYTES // 1024 // 1024}MB "
                   "를 넘으면 줄을 세지 않는다(벌당 81MB라 화면이 멈춘다). "
                   "manifest 줄 수에는 유실분(`received:false`)이 섞여 있어 "
                   "실제 조인 가능한 행보다 크다.")

    if run != "(전체)":
        r = inv[inv["run_id"] == run].iloc[0]
        lo, hi = pd.Timestamp(r["lo"]), pd.Timestamp(r["hi"])
    else:
        lo, hi = data.time_bounds(site_id)
        lo, hi = pd.Timestamp(lo), pd.Timestamp(hi)

    lo = lo.floor("min").to_pydatetime()
    hi = (hi.ceil("min") + pd.Timedelta(minutes=1)).to_pydatetime()
    default_end = min(lo + _dt.timedelta(hours=1), hi)

    start, end = st.slider(
        "시간 범위 (이 안의 프레임을 훑는다)", min_value=lo, max_value=hi,
        value=(lo, default_end), step=_dt.timedelta(minutes=1),
        format="MM-DD HH:mm", key="dv_range",
        help="범위를 넓히면 프레임 목록 조회가 느려진다. 1~2시간 단위를 권한다.")
    return site_id, start, end, links, run, inv


# ── ①-2 정답지 — 고른 벌의 것을 자동으로 붙인다 ──────────────
def _truth_for_run(inv: pd.DataFrame, run: str):
    """고른 벌의 정답지를 **자동으로** 읽는다. 경로를 손으로 입력할 필요가 없다.

    `(전체)` 를 골랐으면 정답지가 있는 벌 전부를 합쳐 읽는다.
    """
    if inv is None or inv.empty:
        return None, None
    shift = float(st.session_state.get("dv_truth_shift",
                                       data.TRUTH_UTC_TO_KST_HOURS))

    if run == "(전체)":
        hit = inv[inv["has_truth"].fillna(False)]
        paths = [str(p) for p in hit["truth_path"].tolist()]
        who = f"{len(paths)}개 벌"
    else:
        p = data.truth_for_run(inv, run)
        paths = [p] if p else []
        who = f"`{run}`"

    if not paths:
        return None, None
    try:
        t = _truth(tuple(paths), shift)
    except Exception as e:                      # 파일이 깨졌어도 화면은 살린다
        st.warning(f"정답지를 읽지 못했습니다 ({type(e).__name__}: {e}). "
                   "오버레이 없이 계속합니다.")
        return None, None
    st.success(f"**정답지 자동 연결** — {who} · {len(t):,}행 "
               f"(보정 {shift:+.0f}h) · `{Path(paths[0]).name}`"
               + (f" 외 {len(paths) - 1}개" if len(paths) > 1 else ""), icon="✅")
    return t, f"{len(paths)}개 파일 · {len(t):,}행 (보정 {shift:+.0f}h)"


# ── ② 프레임 이동 — 이전/다음 버튼 + 슬라이더 ────────────────
def _frame_navigator(frames: pd.DataFrame) -> pd.Timestamp:
    n = len(frames)
    st.session_state.setdefault(_FRAME_IDX, 0)
    st.session_state[_FRAME_IDX] = max(0, min(st.session_state[_FRAME_IDX], n - 1))

    b1, b2, b3 = st.columns([1, 6, 1])
    with b1:
        if st.button("◀ 이전 프레임", key="dv_prev"):
            st.session_state[_FRAME_IDX] = max(0, st.session_state[_FRAME_IDX] - 1)
    with b3:
        if st.button("다음 프레임 ▶", key="dv_next"):
            st.session_state[_FRAME_IDX] = min(n - 1, st.session_state[_FRAME_IDX] + 1)
    with b2:
        st.slider(f"프레임 (전체 {n:,}개)", 0, max(n - 1, 1), key=_FRAME_IDX,
                  format=f"%d / {n - 1}", disabled=(n == 1))

    i = st.session_state[_FRAME_IDX]
    row = frames.iloc[i]
    st.markdown(f"### {pd.Timestamp(row['frame']):%Y-%m-%d %H:%M}  "
                f"<span style='font-size:0.6em;opacity:.7'>"
                f"({i + 1} / {n} 번째 프레임)</span>", unsafe_allow_html=True)
    return pd.Timestamp(row["frame"])


# ── ③ 프레임 요약 ────────────────────────────────────────────
def _summary(rows, dup, lc, tstats, truth_note) -> None:
    s = data.frame_summary(rows)
    c = st.columns(6)
    c[0].metric("수신 메시지", f"{s['n_msgs']:,}",
                help=" · ".join(f"{k} {v:,}" for k, v in s["by_link"].items()))
    c[1].metric("점유 슬롯", f"{s['n_slots']:,}",
                help=f"(링크,채널,슬롯) 기준. 채널 A/B 합 {data.SLOTS_PER_FRAME * 2:,}칸 "
                     f"중 {s['occupancy_pct']}%")
    c[2].metric("빈 슬롯", f"{s['n_empty']:,}")
    c[3].metric("채널 A / B", f"{s['n_A']:,} / {s['n_B']:,}")
    c[4].metric("선박 수", f"{s['n_vessels']:,}", help="이 프레임의 고유 MMSI 수")
    c[5].metric("중복 점유 칸", f"{s['n_dup_cells']:,}",
                delta=None if not s["n_dup_cells"] else f"{s['n_dup_msgs']:,}건",
                delta_color="inverse",
                help="같은 (링크, 채널, 슬롯)에 둘 이상. 정합성 확인의 핵심")

    # 링크별 개수 — VDO 는 슬롯이 없으므로 별도 줄로 보여준다.
    # 구간을 통째로 읽어 둔 것에서 잘라 쓴다 — 프레임마다 DB 를 다시 부르지 않는다.
    if lc is not None and len(lc):
        st.markdown("**링크·문장별 개수** (VDO 는 유선 사본이라 슬롯이 없다 — "
                    "`n_with_slot = 0` 이 정상이고, 슬롯 점유로 세지 않는다)")
        st.dataframe(lc.rename(columns={
            "link": "링크", "sentence_type": "문장", "n": "건수",
            "n_with_slot": "슬롯 있는 건수"}), hide_index=True)

    mt = ", ".join(f"{lk} Msg{m} {v:,}" for (lk, m), v in s["msg_types"].items())
    st.caption(f"메시지 구성 — {mt}  ·  ⚠ ASM 의 Msg 번호는 AIS 와 뜻이 다르다"
               "(ASM 1 = Scheduled Broadcast, AIS 1 = 위치보고)")

    if tstats:
        _truth_metrics(tstats, truth_note)

    if s["n_dup_cells"]:
        st.warning(f"**중복 점유 {s['n_dup_cells']}칸** — 같은 링크·채널의 같은 슬롯을 "
                   "둘 이상이 썼다. 실제 슬롯 충돌(주입된 침범)일 수도, 적재 중복이나 "
                   "파싱 오류일 수도 있으므로 아래 목록에서 원문을 확인할 것.")
        with st.expander(f"중복 점유 목록 ({len(dup)}칸)", expanded=True):
            st.dataframe(dup.rename(columns={
                "link": "링크", "channel": "채널", "vsi_slot": "슬롯", "n": "건수",
                "mmsis": "MMSI 들", "msg_types": "Msg 들"}), hide_index=True)
    else:
        st.success("이 프레임에는 중복 점유가 없다 — 링크·채널·슬롯마다 한 국(局)씩이다.")


def _truth_metrics(t: dict, note: str | None) -> None:
    st.markdown(f"**정답지 오버레이** — {note or ''}")
    c = st.columns(4)
    c[0].metric("매칭률", f"{t['match_pct']}%",
                help=f"{t['matched']:,} / {t['total']:,} 행이 정답지에 붙었다. "
                     "낮으면 조인 키나 시각 보정이 어긋난 것이고, 그 자체가 신호다.")
    c[1].metric("주입 위반", f"{t['injected']:,}")
    c[2].metric("정상", f"{t['clean']:,}")
    c[3].metric("정답지에 없음", f"{t['total'] - t['matched']:,}",
                delta_color="inverse")
    if t["match_pct"] < 50:
        st.error(f"**매칭률 {t['match_pct']}%** — 절반도 안 붙었다. 조인 키 다섯"
                 f"(`{'`, `'.join(data.JOIN_KEYS)}`) 중 하나가 어긋났거나 시각 보정"
                 "(기본 +9h)이 틀렸을 가능성이 높다. 이 프레임의 정답지 행 수는 "
                 f"{t['truth_rows_in_frame']:,}개다 — 0이면 시각 축이 어긋난 것이다.")


# ── ④ 슬롯 격자 + 칸 상세 ────────────────────────────────────
_MODE_KEY = "dv_color_mode"


# ── 선택 상태 — 클릭과 입력칸이 같은 것을 본다 ───────────────
#
# 문제였던 것: 격자 클릭과 '슬롯 번호로 바로 가기' 입력칸이 각자 상태를 들고 있어
# 클릭해도 입력칸 숫자가 안 따라왔다. 지금 보고 있는 슬롯이 몇 번인지 입력칸에서
# 확인할 수 없고, 클릭한 뒤 그 번호를 손으로 다시 쳐야 했다.
#
# 고친 방식 — **정본(canonical) 하나 + 위젯 키는 따로.**
#
#   dv_slot / dv_ch          정본. 격자·상세·클릭 판정이 전부 이것만 본다.
#   dv_slot_w{n} / dv_ch_w{n}  위젯 키. n(nonce)은 **클릭으로 값이 바뀔 때만** 오른다.
#
# 위젯 키에 nonce 를 붙이는 이유: streamlit 은 같은 key 의 위젯이 이미 있으면
# `value=` 를 무시하고 **자기가 들고 있던 값**을 다시 그린다. 그래서 프로그램이
# 바꾼 값이 화면에 반영되지 않는다. key 를 바꾸면 새 위젯이라 `value=` 가 먹는다.
# 사용자가 직접 타이핑할 때는 nonce 를 올리지 않으므로 위젯이 새로 만들어지지 않고,
# 커서·포커스도 그대로 남는다.
#
# **무한 rerun 방지** — 차트의 선택 상태는 클릭 뒤에도 계속 남아 있다. 그대로 두면
# 사용자가 입력칸에 다른 번호를 쳐도 다음 rerun 에서 옛 클릭이 다시 적용돼 값을
# 되돌린다(그리고 그 되돌림이 또 rerun 을 부른다). 그래서 **한 번 반영한 선택은
# 지문(dv_click_sig)으로 기억해 두 번 적용하지 않는다.** 타이핑하면 그 지문을 지워
# 같은 칸을 다시 클릭하는 것은 또 먹게 한다.
_SLOT_KEY = "dv_slot"          # 정본 (위젯 키가 아니다)
_CH_KEY = "dv_ch"
_NONCE_KEY = "dv_sel_nonce"
_SIG_KEY = "dv_click_sig"


def _sel_init() -> None:
    st.session_state.setdefault(_SLOT_KEY, 0)
    st.session_state.setdefault(_CH_KEY, "A")
    st.session_state.setdefault(_NONCE_KEY, 0)


def sel_slot() -> int:
    return int(st.session_state.get(_SLOT_KEY, 0))


def sel_channel() -> str:
    return str(st.session_state.get(_CH_KEY, "A"))


def _select_cell(slot: int, channel: str) -> bool:
    """클릭 등으로 선택을 옮긴다. 값이 실제로 바뀌었으면 True.

    위젯을 만들기 **전에만** 부른다 — streamlit 은 위젯이 만들어진 뒤 그 key 를
    건드리면 예외를 던진다. 여기서는 정본만 쓰고 위젯 키는 nonce 로 새로 만든다.
    """
    slot = max(0, min(data.SLOTS_PER_FRAME - 1, int(slot)))
    channel = "B" if str(channel).upper() == "B" else "A"
    if (slot, channel) == (sel_slot(), sel_channel()):
        return False
    st.session_state[_SLOT_KEY] = slot
    st.session_state[_CH_KEY] = channel
    st.session_state[_NONCE_KEY] = int(st.session_state.get(_NONCE_KEY, 0)) + 1
    return True


def _on_slot_typed() -> None:
    """입력칸 콜백 — 위젯 값을 정본으로 옮긴다. nonce 는 올리지 않는다.

    지문(dv_click_sig)은 **지우지 않는다.** 차트의 선택 상태는 클릭 뒤에도 계속
    남아 있어서, 지문을 지우면 다음 rerun 에서 그 옛 클릭이 다시 적용돼 방금 친
    숫자를 덮어쓴다. 지문을 남겨 두면 "이미 반영한 선택"으로 걸러진다.
    """
    k = f"dv_slot_w{st.session_state.get(_NONCE_KEY, 0)}"
    if k in st.session_state:
        st.session_state[_SLOT_KEY] = int(st.session_state[k])


def _on_ch_typed() -> None:
    k = f"dv_ch_w{st.session_state.get(_NONCE_KEY, 0)}"
    if k in st.session_state:
        st.session_state[_CH_KEY] = str(st.session_state[k])


def _selector_widgets() -> None:
    """슬롯 번호 입력칸 + 채널 라디오. 값은 언제나 정본에서 온다."""
    n = int(st.session_state.get(_NONCE_KEY, 0))
    c1, c2 = st.columns([2, 1])
    c1.number_input(
        f"슬롯 번호로 바로 가기 (0 ~ {data.SLOTS_PER_FRAME - 1:,})",
        min_value=0, max_value=data.SLOTS_PER_FRAME - 1, step=1,
        value=sel_slot(), key=f"dv_slot_w{n}", on_change=_on_slot_typed,
        help="격자에서 칸을 클릭해도 이 값이 따라온다 — 두 경로가 같은 상태를 쓴다.")
    c2.radio("채널", ["A", "B"], index=(1 if sel_channel() == "B" else 0),
             key=f"dv_ch_w{n}", on_change=_on_ch_typed, horizontal=True)



def _msg_filter(rows: pd.DataFrame) -> set:
    """메시지 번호 체크박스. 켜 둔 종류만 격자에 남는다(상세 표는 전부 보여준다)."""
    kinds = (rows[["link", "msg_type"]].drop_duplicates()
             .sort_values(["link", "msg_type"]))
    keys = [(r.link, int(r.msg_type)) for r in kinds.itertuples(index=False)]
    if not keys:
        return set()

    with st.expander(f"메시지 종류 필터 ({len(keys)}종) — 켠 것만 격자에 그린다",
                     expanded=False):
        b1, b2, _ = st.columns([1, 1, 6])
        if b1.button("전부 켜기", key="dv_mf_all"):
            for lk, mt in keys:
                st.session_state[f"dv_mf_{lk}_{mt}"] = True
        if b2.button("전부 끄기", key="dv_mf_none"):
            for lk, mt in keys:
                st.session_state[f"dv_mf_{lk}_{mt}"] = False

        cols = st.columns(min(len(keys), 6))
        picked = set()
        for i, (lk, mt) in enumerate(keys):
            n = int(((rows["link"] == lk) & (rows["msg_type"] == mt)).sum())
            on = cols[i % len(cols)].checkbox(
                f"{lk} Msg {mt} ({n:,})", value=True, key=f"dv_mf_{lk}_{mt}")
            if on:
                picked.add((lk, mt))
    return picked


def _map_and_detail(rows, dup, frame, has_truth: bool, win=None) -> None:
    _sel_init()

    picked = _msg_filter(rows)
    shown = rows[[(lk, int(mt)) in picked
                  for lk, mt in zip(rows["link"], rows["msg_type"])]] \
        if picked else rows.iloc[0:0]
    dup_shown = data.duplicate_slots(shown) if len(shown) else dup.iloc[0:0]

    modes = (["truth", "link", "msgtype"] if has_truth else ["link", "msgtype"])
    st.session_state.setdefault(_MODE_KEY, modes[0])
    if st.session_state[_MODE_KEY] not in modes:
        st.session_state[_MODE_KEY] = modes[0]

    # 슬롯맵은 폭을 다 쓰고, 메시지 내용은 **그 아래**에 둔다(사용자 요청).
    # 슬롯맵을 보면서 바로 아래에서 내용을 확인하는 흐름이다.
    with st.container():
        # 탭처럼 보이되 **차트는 하나만** 둔다. st.tabs 로 나누면 탭마다 별개의
        # 차트가 되어 확대·이동 상태가 서로 공유되지 않는다. 요구사항 중
        # "확대 상태를 공유" 가 더 본질이라 이쪽을 택했다.
        seg = getattr(st, "segmented_control", None)
        if seg is not None:
            seg("색 기준", modes, key=_MODE_KEY, label_visibility="collapsed",
                format_func=lambda m: charts.MODE_LABEL[m])
        else:                                   # 구버전 streamlit 폴백
            st.radio("색 기준", modes, key=_MODE_KEY, horizontal=True,
                     label_visibility="collapsed",
                     format_func=lambda m: charts.MODE_LABEL[m])
        mode = st.session_state[_MODE_KEY] or modes[0]

        # 격자가 100열 × 23행 두 장으로 바뀌었으므로 세로 기본값도 다시 잡는다.
        # 칸 크기(px)를 정하면 세로는 거기서 따라 나온다 — 칸이 정사각형이라
        # 100칸 × 칸크기가 가로, 2 × 23행 × 칸크기가 세로다.
        h1, h2 = st.columns([1, 1])
        cell_px = h1.slider("칸 크기(px)", 6, 26,
                            st.session_state.get("dv_cell_px",
                                                 charts.DEFAULT_CELL_PX),
                            key="dv_cell_px",
                            help="칸 한 변의 길이. 100칸이라 크게 잡으면 가로가 "
                                 "화면보다 넓어져 가로 스크롤이 생긴다.")
        map_h = h2.slider("슬롯맵 세로 길이(px)", 400, 2400,
                          st.session_state.get("dv_map_h",
                                               charts.grid_height(cell_px)),
                          step=50, key="dv_map_h",
                          help="두 격자(A·B)를 합친 높이. 기본은 칸 크기에서 계산한다.")

        fig = charts.slot_grid(
            shown, color_mode=mode,
            selected_slot=sel_slot(),
            selected_channel=sel_channel(),
            dup_cells=dup_shown,
            # 프레임이 같으면 확대·이동이 유지된다. 색 기준을 바꿔도 같은 자리를 본다.
            uirevision=f"frame-{pd.Timestamp(frame):%Y%m%d%H%M}",
            height=map_h, cell_px=cell_px)
        ev = st.plotly_chart(fig, key="dv_grid", on_select="rerun",
                             selection_mode="points",
                             use_container_width=False)
        _apply_click(ev)
        st.caption(
            f"한 줄 = 슬롯 {charts.GRID_COLS}개 · {charts.GRID_ROWS}행 · "
            "위 격자가 채널 A, 아래가 B다(ASM 은 ASM1/ASM2). 마지막 행은 "
            "2,250이 100의 배수가 아니라 절반이 빈다. 칸을 클릭하면 **아래에** "
            "그 칸의 메시지와 통신상태 해석이 뜬다. 빨간 테두리 = 중복 점유 · "
            f"흰 테두리 = 선택한 칸. 지금 켠 종류 {len(picked)}종 · "
            f"격자에 그린 행 {len(shown):,}개.")

    st.markdown("---")
    _selector_widgets()
    _cell_detail(rows, sel_slot(), sel_channel(), win=win)


def _click_target(ev):
    """차트 선택 이벤트 → (슬롯, 채널, 지문). 선택이 없으면 None.

    지문은 "같은 클릭을 두 번 반영하지 않기" 위한 것이다. 차트의 선택 상태는
    클릭 뒤에도 계속 남아 있어서, 지문 없이 매 rerun 마다 적용하면 사용자가
    입력칸에 친 값을 옛 클릭이 계속 되돌린다(그리고 그 되돌림이 또 rerun 을 부른다).
    """
    try:
        pts = (ev.get("selection") or {}).get("points", []) if ev else []
    except AttributeError:
        pts = []
    if not pts:
        return None
    p = pts[0]
    cd = p.get("customdata")
    if isinstance(cd, (list, tuple)) and len(cd) >= 2:
        slot, ch = int(cd[0]), str(cd[1])
    else:
        x, y = p.get("x"), p.get("y")
        if x is None or y is None:
            return None
        # 격자가 채널별로 갈렸으므로 curve 번호로 어느 격자인지 가른다.
        cn = p.get("curve_number")
        ch = "B" if (cn is not None and int(cn) >= 2) else "A"
        slot, ch = charts.xy_to_cell(float(x), float(y), ch)
    return int(slot), str(ch), (int(slot), str(ch),
                                p.get("curve_number"), p.get("point_index"))


def _apply_click(ev) -> None:
    """격자 클릭을 선택 상태에 반영한다. Heatmap 은 축 좌표로 오므로 역산한다.

    한 번 반영한 선택은 다시 적용하지 않는다 — 그래야 입력칸 타이핑이 살아남고
    클릭↔입력이 서로를 갱신하는 고리가 생기지 않는다.
    """
    hit = _click_target(ev)
    if hit is None:
        return
    slot, ch, sig = hit
    if st.session_state.get(_SIG_KEY) == sig:
        return                              # 이미 반영한 클릭이다
    st.session_state[_SIG_KEY] = sig
    if _select_cell(slot, ch):
        # 위젯은 아직 만들어지지 않았지만(오른쪽 컬럼은 아래다) nonce 가 바뀌었으므로
        # 새 key 로 다시 만들어져야 값이 반영된다. 그래서 이 run 은 버린다.
        st.rerun()


_CELL_COLS = ["site_id", "link", "sentence_type", "msg_type", "mmsi", "vsi_time",
              "vsi_slot", "cs_timeout", "cs_sub", "num_slots", "vsi_rssi",
              "vsi_snr", "src_file"]
_CELL_KO = {"site_id": "수신소", "link": "링크", "sentence_type": "문장",
            "msg_type": "Msg", "mmsi": "MMSI", "vsi_time": "VSI 시각",
            "vsi_slot": "슬롯", "cs_timeout": "slot_timeout", "cs_sub": "sub_message",
            "num_slots": "점유슬롯수", "vsi_rssi": "RSSI", "vsi_snr": "SNR",
            "src_file": "원본파일", "truth_state": "정답지",
            "anomaly_types": "anomaly_types", "vessel_labels": "vessel_labels"}


def _cell_detail(rows: pd.DataFrame, slot: int, channel: str, win=None) -> None:
    """클릭한 칸의 메시지 전부 + 정상/중복 판정 + comm state 해석 + 궤적."""
    cell = rows[(rows["vsi_slot"] == slot) & (rows["channel"] == channel)]
    other = rows[(rows["vsi_slot"] == slot) & (rows["channel"] != channel)]

    st.markdown(f"### 슬롯 {slot} · 채널 {channel}")
    if len(other):
        st.caption(f"같은 슬롯의 다른 채널에 {len(other)}건이 더 있다 — "
                   "채널이 다르면 다른 주파수라 충돌이 아니다.")

    if cell.empty:
        st.info(f"슬롯 {slot} 채널 {channel} 은 이 프레임에서 **비어 있다**.")
        return

    ok, reason, why = data.cell_verdict(cell)
    head = f"**{len(cell)}건** — {reason}"
    if ok:
        st.success(f"{head}\n\n{why}", icon="✅")
    else:
        st.error(f"{head}\n\n{why}", icon="🚨")

    n_sites = cell["site_id"].nunique()
    if n_sites > 1:
        st.caption(f"수신소 {n_sites}곳이 같은 송신을 받았다 — `수신소` 열로 구분한다. "
                   "수신소를 합쳐 보면 한 송신이 수신소 수만큼 행으로 잡힌다.")

    cols = [c for c in _CELL_COLS if c in cell.columns]
    if "truth_state" in cell.columns:
        cols += ["truth_state", "anomaly_types"]
    show = cell[cols].rename(columns=_CELL_KO).reset_index(drop=True)

    ev = st.dataframe(show, hide_index=True, on_select="rerun",
                      selection_mode="single-row", key=f"dv_cell_{slot}_{channel}")
    picked = (ev.get("selection") or {}).get("rows", []) if ev else []
    i = picked[0] if picked else 0
    r = cell.iloc[i]

    _comm_state_block(r, win)

    left, right = st.columns(2)
    with left:
        st.markdown(f"##### 전체 필드 — [{r['link']}] Msg {int(r['msg_type'])} · "
                    f"MMSI {r['mmsi']}")
        det = _msg_detail(int(r["source_id"]), str(r["link"]), int(r["msg_type"]))
        if det.empty:
            st.info("타입별 테이블에 이 행이 없다 — 생성기가 만들지 않는 종류이거나 "
                    "파싱에서 빠진 것이다.")
        else:
            st.dataframe(det[["필드", "값"]], hide_index=True)
    with right:
        st.markdown("##### 원문")
        st.code(f"{r['ais_raw']}\n{r['vsi_raw'] or '(VSI 원문 없음)'}",
                language="text")

    _track_block(r, win)


def _comm_state_block(r, win) -> None:
    """SOTDMA communication state 해석 — 이 화면의 핵심.

    ITU-R M.1371-6 §A2-3.3.7.2.2 Table 19. sub_message 의 뜻이 slot_timeout 에 따라
    달라지므로, 머릿속으로 계산하지 않도록 화면이 대신 풀고 실제와 대조한다.
    """
    st.markdown("##### 통신상태 (SOTDMA communication state)")
    v = data.verify_comm_state(r, win)
    it = v["interp"]

    to = r.get("cs_timeout")
    sub = r.get("cs_sub")
    c = st.columns(4)
    c[0].metric("slot_timeout", "-" if pd.isna(to) else f"{int(to)}")
    c[1].metric("sub_message", "-" if pd.isna(sub) else f"{int(sub):,}")
    c[2].metric("해석", it["kind"])
    c[3].metric("판정", data.verdict_mark(v["verdict"]).split()[-1]
                if v["verdict"] != data.VERDICT_NA else "—")

    st.markdown(it["text"] or "_해석할 comm state 가 없다._")

    if v["verdict"] == data.VERDICT_OK:
        if it["kind"] == data.CS_OFFSET:
            st.success(f"**예고 {it['predicted']} · 실제 {v['actual']} → 일치** "
                       f"(차이 {data.fmt_diff(v['diff'])})", icon="✅")
        elif it["kind"] == data.CS_SLOTNUM:
            st.success(f"**예고 {it['expect']} · 실제 {v['actual']} → 일치**", icon="✅")
        else:
            eh, em = it["expect"]
            ah, am = v["actual"]
            st.success(f"**comm state {eh:02d}:{em:02d} · 프레임 {ah:02d}:{am:02d} "
                       "(UTC) → 일치**", icon="✅")
    elif v["verdict"] == data.VERDICT_BAD:
        if it["kind"] == data.CS_OFFSET:
            st.error(f"**예고 {it['predicted']} · 실제 {v['actual']} → 불일치 "
                     f"(차이 {data.fmt_diff(v['diff'])})**", icon="🚨")
        elif it["kind"] == data.CS_SLOTNUM:
            st.error(f"**예고 {it['expect']} · 실제로 실린 슬롯 {v['actual']} → "
                     f"불일치 (차이 {data.fmt_diff(v['diff'])})** — SLOT_NUM_MISMATCH",
                     icon="🚨")
        else:
            eh, em = it["expect"]
            ah, am = v["actual"]
            st.error(f"**comm state {eh:02d}:{em:02d} · 프레임 {ah:02d}:{am:02d} "
                     f"(UTC) → 불일치 (차이 {data.fmt_diff(v['diff'])}분)** — "
                     "SLOT_SYNC_OFFSET", icon="🚨")
    elif v["verdict"] == data.VERDICT_UNKNOWN:
        st.warning(v["note"], icon="⚠️")

    st.caption(v["note"])


def _track_block(r, win) -> None:
    """그 배의 슬롯 궤적 — 예고에서 실제로 이어지는 사슬이 맞는지 한눈에."""
    st.markdown(f"##### MMSI {r['mmsi']} 슬롯 궤적")
    if win is None or not len(win):
        st.info("구간 데이터가 없어 궤적을 만들 수 없다.")
        return

    c1, c2 = st.columns([1, 3])
    span = c1.number_input("앞뒤 프레임", min_value=1, max_value=30, value=5,
                           step=1, key="dv_track_span",
                           help="이 프레임을 가운데 두고 앞뒤로 몇 분을 볼지.")
    same_ch = c2.checkbox(f"채널 {r['channel']} 만 보기", value=False,
                          key="dv_track_ch",
                          help="끄면 A·B 를 모두 본다. SOTDMA 는 채널을 번갈아 쓰므로 "
                               "기본은 둘 다 보는 쪽이다.")

    tr = data.vessel_track(win, r["mmsi"], r["frame"], span=int(span),
                           channel=(r["channel"] if same_ch else None),
                           link=str(r["link"]))
    if tr.empty:
        st.info("이 구간에 이 배의 송신이 없다.")
        return

    n_ok = int(tr["판정"].str.contains("일치").sum() -
               tr["판정"].str.contains("불일치").sum())
    n_bad = int(tr["판정"].str.contains("불일치").sum())
    st.caption(f"{len(tr)}행 · 일치 {n_ok} · **불일치 {n_bad}** · "
               "예고(다음 슬롯 오프셋)에서 실제로 이어지는 사슬을 위에서 아래로 읽는다.")
    st.dataframe(tr.rename(columns=data.TRACK_KO), hide_index=True,
                 use_container_width=True)
    if n_bad:
        st.error(f"이 배의 궤적에서 **{n_bad}건이 예고와 어긋난다.** "
                 "`차이` 열이 예고 대비 몇 슬롯 벗어났는지다.", icon="🚨")


# ── ⑤ 정답지 없이도 잡히는 물리적 모순 ───────────────────────
def _contradictions(rows: pd.DataFrame) -> None:
    st.markdown("---")
    st.markdown("### 정답지 없이 잡히는 물리적 모순")
    st.caption("판정 엔진을 부르지 않는다. DB 원문과 규격의 산술만 쓴다.")

    a, b = st.columns(2)

    with a:
        st.markdown("#### 한 MMSI 가 많은 슬롯을 먹었나")
        load = data.mmsi_slot_load(rows)
        st.caption(
            f"정상 선박은 1분·1채널에 1~3칸이다. ITU-R M.1371 Class A 의 가장 빠른 "
            f"보고 주기가 2초이므로 **1분에 {data.CLASS_A_MAX_BURSTS_PER_MIN}버스트가 "
            "산술적 상한**이고, 그 위는 규격을 따르는 장비로 설명되지 않는다. "
            "이건 판정이 아니라 참고선이다.")
        st.dataframe(load.rename(columns={
            "link": "링크", "channel": "채널", "mmsi": "MMSI",
            "n_slots": "점유 칸", "over_limit": "상한 초과", "slots": "슬롯들"}),
            hide_index=True)

    with b:
        st.markdown("#### 슬롯 번호와 VSI 시각이 맞나")
        bad = data.slot_time_mismatch(rows)
        st.caption(
            f"슬롯 k 는 그 분의 k × {data.SLOT_SEC * 1000:.4f}ms 지점에서 시작한다. "
            f"수신기가 찍은 초와 이 값의 차가 {data.SLOT_TIME_TOL_SEC * 1000:.0f}ms 를 "
            "넘으면 슬롯 번호나 시각 중 하나가 틀린 것이다. 순수 산술 검사다.")
        if bad.empty:
            st.success("어긋난 행 없음 — 슬롯 번호와 시각이 일치한다.")
        else:
            st.warning(f"**{len(bad)}행**이 어긋난다.")
            st.dataframe(bad.rename(columns={
                "link": "링크", "channel": "채널", "mmsi": "MMSI",
                "msg_type": "Msg", "vsi_slot": "슬롯", "slot_sec": "슬롯 기준(초)",
                "obs_sec": "관측(초)", "resid_sec": "차(초)"}), hide_index=True)

    n_no_vsi = int(rows["vsi_raw"].isna().sum())
    if n_no_vsi:
        st.warning(f"**VSI 원문이 없는 행 {n_no_vsi}건** — 무선으로 받은 문장(VDM·ADM)은 "
                   "VSI 짝이 있어야 한다. 짝이 없으면 적재 중 짝짓기가 어긋난 것이다.")


main()
