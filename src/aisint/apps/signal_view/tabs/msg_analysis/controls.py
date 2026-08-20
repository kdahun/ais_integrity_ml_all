"""메시지 분석 페이지 공용 컨트롤 — 수집 장소 선택 + 판정 임계값 슬라이더.

**장소 선택은 페이지마다 따로 둔다.** 사이드바에 하나만 두면 어떤 화면은 그 선택을
반영하고 어떤 화면은 무시해서(장소 개념이 없는 집계도 있다) 지금 보는 숫자가 무엇을
가리키는지 알 수 없었다. 페이지 위에 그 페이지가 실제로 쓰는 선택만 보여준다.

판정 임계값은 반대로 **모든 페이지가 같은 값을 공유한다**(같은 session_state 키).
같은 데이터에 대한 판정 기준이 화면마다 다르면 숫자를 맞춰 볼 수 없기 때문이다.
"""
import streamlit as st

from aisint.engines.rulebase import data


def site_filter(prefix: str, label: str = "수집 장소") -> tuple:
    """이 페이지에서 볼 수집 장소 선택. 반환: site_id 튜플(빈 튜플 = 전체).

    두 장소는 수신국 위치·안테나·주변 지형이 달라 RSSI 절대값을 직접 비교할 수
    없다. 장소를 섞어 본 숫자는 '평균적으로 이렇다' 이상을 말해 주지 못하므로,
    원인을 좁힐 때는 한 장소씩 봐야 한다.
    """
    sites = data.get_bundle()["sites"]
    if sites.empty:
        return ()
    n_by = data.get_bundle()["enriched"]["site_id"].value_counts()
    opts = [int(s) for s in sites["site_id"]]
    name = {int(r.site_id): f"{r.code} ({int(n_by.get(int(r.site_id), 0)):,}건)"
            for r in sites.itertuples()}
    picked = st.multiselect(label, opts, key=f"{prefix}_sites",
                            format_func=lambda i: name.get(i, str(i)),
                            help="선택하지 않으면 전체 장소를 합쳐서 봅니다. "
                                 "장소마다 안테나·지형이 달라 RSSI 절대값 비교는 "
                                 "한 장소 안에서만 뜻이 있습니다.")
    return tuple(int(p) for p in picked)


def thresholds(expanded: bool = False):
    """판정 임계값 expander. (grid_tol, fast_factor, decode_margin) 반환."""
    with st.expander("판정 임계값 조절", expanded=expanded):
        c1, c2, c3 = st.columns(3)
        grid_tol = c1.slider("보고주기 격자 허용오차", 0.0, 0.5, 0.2, 0.02, key="rc_grid",
                             help="실제간격/기대간격 비율이 정수배(격자)에서 이 값 이내면 "
                                  "'격자 위'로 봄. 0=엄격(정확한 정수배만 정상 → 지터까지 위반). "
                                  "이동 선박만 적용(SOTDMA 선택구간 ±0.2·NI 근거), "
                                  "정박(주기>60초)은 ±3초 절대 허용오차로 고정")
        fast = c2.slider("과도 보고 배율 (기대×N 미만 시 위반)", 0.1, 0.9, 0.5, 0.05,
                         key="rc_fast", help="예: 기대 10초, 배율 0.5 → 5초 미만 시 '과도한 보고'")
        margin = c3.slider("수신한계 여유 (dB)", 3.0, 20.0, 10.0, 1.0, key="rc_margin",
                           help="선박 RSSI가 잡음층+이 값 미만이면 '수신한계 근접'으로 판정. "
                                "미수신·유실의 '환경성'과 '원인 미상'을 나누는 기준. "
                                "기본 10dB 근거: IEC 61993-2 동일채널 보호비 10dB(@20%PER) + "
                                "GMSK 복조 임계 ~8.6dB(≈10% 패킷실패)")
    return grid_tol, fast, margin


def params() -> tuple:
    """현재 임계값 (grid_tol, fast_factor, decode_margin)."""
    return (st.session_state.get("rc_grid", 0.2),
            st.session_state.get("rc_fast", 0.5),
            st.session_state.get("rc_margin", 10.0))


def classified_view(sites: tuple = ()) -> tuple:
    """현재 임계값·장소로 좁힌 뷰와 여유값. 반환: (view, decode_margin).

    view 는 dict(df, frames, frame_idx) — df 와 인덱스가 항상 같은 짝이다.
    판정 자체는 전체 데이터로 미리 끝나 있고, 여기서는 보여줄 범위만 좁힌다.
    """
    g, f, m = params()
    return data.get_view(g, f, m, sites), m


def filter_sites(df, sites: tuple):
    """주어진 장소로 행을 좁힌다. 선택이 없으면 그대로 돌려준다."""
    if not sites or "site_id" not in getattr(df, "columns", []):
        return df
    return df[df["site_id"].isin([int(s) for s in sites])]
