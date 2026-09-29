"""dashboard2 규칙 엔진 — 기존 검증 로직 위에 설계서 1.2 의 보강을 얹는다.

계층:
  bridge.data.get_classified()   기존 enrich+classify (R1-1 간격, R1-2 원판정)
  refine 단계 (여기)             f+2 체인 복원 · SLOT_NUM 패턴 분류 · site 보류
  intrusion 단계 (여기)          선착순 가해/피해 확정 · msg20 FATDMA 침범
  R5 (여기)                      채널 교차 — 유실 없는 쌍만 증거
  events / vessels (여기)        이벤트 목록(근거값) · 선박 요약

이벤트 설명문은 여기서 만들지 않는다 — 선박 상세에서 보이는 부분만
registry.explain() 으로 지연 생성한다(전체 30만+ 행 문자열 생성 방지).
"""
import numpy as np
import pandas as pd
from .cache import st
from sqlalchemy import text

from . import registry
from . import data as d1, logic as lg
from .db import get_engine

AB = ("A", "B")
ONE_MIN = pd.Timedelta(minutes=1)
VESSEL_MMSI_MIN = 100_000_000     # 9자리 = 선박국. 그 미만은 기지국 등(00 접두)

# ──────────────────────────────────────────────────────────────
# 파라미터 무관 테이블 (enriched 기반 — 한 번만 계산)
# ──────────────────────────────────────────────────────────────

@st.cache_resource(show_spinner="슬롯 점유 테이블 준비 중...")
def _occupancy() -> pd.DataFrame:
    """Type1/2 슬롯 점유: [site_id, channel, slot, frame, mmsi, timeout, run_start].

    run_start = 같은 (site,ch,slot,mmsi)의 연속 프레임 체인이 시작된 프레임.
    R1-3 선착순('먼저 예약한 사람이 임자') 판정의 기준 시각이다.
    """
    df = d1.get_bundle()["enriched"]
    t1 = df[df["msg_type"].isin((1, 2)) & df["slot_timeout"].notna()
            & df["vsi_slot"].notna() & df["channel"].isin(AB)]
    occ = pd.DataFrame({
        "site_id": t1["site_id"].values, "channel": t1["channel"].values,
        "slot": t1["vsi_slot"].astype(int).values, "frame": t1["frame"].values,
        "mmsi": t1["mmsi"].values, "timeout": t1["slot_timeout"].astype(int).values,
    }).sort_values(["site_id", "channel", "slot", "mmsi", "frame"])
    grp = ["site_id", "channel", "slot", "mmsi"]
    gap = occ.groupby(grp)["frame"].diff()
    run_id = (gap != ONE_MIN).cumsum()          # 그룹 경계에서 diff=NaT → 항상 새 런
    occ["run_start"] = occ.groupby(run_id)["frame"].transform("min")
    return occ.reset_index(drop=True)


@st.cache_resource(show_spinner=False)
def intrusion_verdicts() -> pd.DataFrame:
    """기존 detect_intrusions 결과에 선착순 가해/피해 확정을 붙인다.

    verdict:
      침범        : 점유자가 예약 근거 없이(또는 늦게) 차지 → 가해 확정
      후발예약     : 점유자 체인이 먼저 시작 — '피해자'가 이미 쓰이는 슬롯을 예약
      동시선택보류 : 두 체인 시작이 같은 프레임 — 단정 불가
    """
    b = d1.get_bundle()
    ev = b["intrusions"].copy()
    if ev.empty:
        ev["verdict"] = []
        return ev
    occ = _occupancy()
    key = ["site_id", "channel", "slot", "mmsi", "frame"]
    starts = occ[key + ["run_start"]]

    # 침범자의 체인 시작: 점유 프레임이 속한 런의 시작
    ev = ev.merge(
        starts.rename(columns={"mmsi": "intruder", "run_start": "intruder_start"}),
        left_on=["site_id", "channel", "slot", "intruder", "frame"],
        right_on=["site_id", "channel", "slot", "intruder", "frame"], how="left")

    # 피해자의 체인 시작: '유지' 예약은 frame−1 시점의 런 시작,
    # '교체' 예약은 새 슬롯에 막 옮겨 오는 참이라 주장 시작 = 침범 프레임 자신.
    prev = ev["frame"] - ONE_MIN
    vkey = pd.DataFrame({
        "site_id": ev["site_id"], "channel": ev["channel"], "slot": ev["slot"],
        "mmsi": ev["victim"], "frame": prev})
    vstart = vkey.merge(starts, on=["site_id", "channel", "slot", "mmsi", "frame"],
                        how="left")["run_start"].values
    ev["victim_start"] = np.where(ev["res_kind"].values == "유지",
                                  vstart, ev["frame"].values)
    ev["victim_start"] = pd.to_datetime(ev["victim_start"])
    # 유지 예약인데 직전 런을 못 찾는 경우(이론상 없음)는 frame−1 로 폴백
    ev["victim_start"] = ev["victim_start"].fillna(ev["frame"] - ONE_MIN)

    i_start = ev["intruder_start"].fillna(ev["frame"])
    ev["verdict"] = np.select(
        [i_start < ev["victim_start"], i_start > ev["victim_start"]],
        ["후발예약", "침범"], default="동시선택보류")
    ev["drssi"] = ev["intruder_rssi"] - ev["victim_rssi"]

    # 선박 간 실거리 — '서로 들리는 거리였나'가 침범 유책성의 핵심 판별자다.
    # 피해자는 frame−1(예약 근거 시점), 침범자는 frame 의 보고 위치를 쓴다.
    e = d1.get_bundle()["enriched"]
    valid = (e["lon"].between(-180, 180) & e["lat"].between(-90, 90)
             & (e["lon"] != 181) & (e["lat"] != 91))
    pos = e[valid].groupby(["mmsi", "frame"])[["lat", "lon"]].median()
    vic = pos.reindex(pd.MultiIndex.from_arrays(
        [ev["victim"], ev["frame"] - ONE_MIN]))
    itd = pos.reindex(pd.MultiIndex.from_arrays([ev["intruder"], ev["frame"]]))
    lat1, lon1 = np.radians(vic["lat"].values), np.radians(vic["lon"].values)
    lat2, lon2 = np.radians(itd["lat"].values), np.radians(itd["lon"].values)
    a = (np.sin((lat2 - lat1) / 2) ** 2
         + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2)
    ev["ship_dist"] = 6371.0 * 2 * np.arcsin(np.sqrt(a))
    return ev


_MSG20_SQL = """
SELECT m20.mmsi AS station, m.site_id,
       split_part(m.ais_raw, ',', 5) AS channel,
       date_trunc('minute', m20.recv_time) AS frame,
       offset1, number1, timeout1, increment1,
       offset2, number2, timeout2, increment2,
       offset3, number3, timeout3, increment3,
       offset4, number4, timeout4, increment4
FROM ais_msg_20 m20
JOIN ais_messages m ON m.id = m20.source_id
"""


@st.cache_resource(show_spinner=False)
def fatdma_intrusions() -> pd.DataFrame:
    """msg 20 예약 블록을 펼쳐 '선박이 기지국 FATDMA 슬롯을 쓴' 이벤트를 찾는다.

    반환: [mmsi(선박), site_id, channel, slot, frame, station]
    """
    cols = ["mmsi", "site_id", "channel", "slot", "frame", "station"]
    try:
        with get_engine().connect() as conn:
            m20 = pd.read_sql(text(_MSG20_SQL), conn)
    except Exception:
        return pd.DataFrame(columns=cols)
    m20 = m20[m20["channel"].isin(AB)]
    if m20.empty:
        return pd.DataFrame(columns=cols)

    rows = []                                    # (site, ch, slot, frame, station)
    for r in m20.itertuples(index=False):
        for i in (1, 2, 3, 4):
            off = getattr(r, f"offset{i}"); num = getattr(r, f"number{i}")
            tmo = getattr(r, f"timeout{i}"); inc = getattr(r, f"increment{i}")
            if pd.isna(off) or pd.isna(num) or num == 0:
                continue
            off, num = int(off), int(num)
            inc = int(inc) if not pd.isna(inc) else 0
            tmo = int(tmo) if not pd.isna(tmo) else 0
            slots = set()
            j = 0
            while True:                          # 블록 반복(increment 간격)
                base = off + j * inc
                if base >= 2250 or len(slots) > 2250:
                    break
                slots.update((base + k) % 2250 for k in range(num))
                j += 1
                if inc == 0:
                    break
            for t in range(0, tmo + 1):          # timeout 분 동안 유효
                fr = r.frame + pd.Timedelta(minutes=t)
                rows.extend((r.site_id, r.channel, s, fr, r.station) for s in slots)
    if not rows:
        return pd.DataFrame(columns=cols)
    res = (pd.DataFrame(rows, columns=["site_id", "channel", "slot", "frame", "station"])
             .drop_duplicates(["site_id", "channel", "slot", "frame"]))

    occ = _occupancy()
    hit = occ[occ["mmsi"] >= VESSEL_MMSI_MIN].merge(
        res, on=["site_id", "channel", "slot", "frame"], how="inner")
    return hit[cols].drop_duplicates().reset_index(drop=True)


# ──────────────────────────────────────────────────────────────
# refine — f+2 체인 복원 + SLOT_NUM 패턴 분류 (설계서 1.2 R1-2 보강)
# ──────────────────────────────────────────────────────────────

def _refine_slot_codes(df: pd.DataFrame) -> pd.DataFrame:
    """classify 의 slot_reason 을 보강해 slot_code/근거 컬럼을 얹은 복사본 일부 반환.

    반환: df 와 같은 인덱스의 DataFrame
      [slot_code, pred, t2, delta, delta_sec, dom_frac]
    """
    n = len(df)
    code = df["slot_reason"].to_numpy(dtype=object).copy()
    pred = np.full(n, np.nan)
    t2v = np.full(n, np.nan)
    delta = np.full(n, np.nan)
    delta_sec = np.full(n, np.nan)
    dom_frac = np.full(n, np.nan)

    occ = _occupancy()
    okey = ["site_id", "channel", "slot", "frame", "mmsi"]

    # ① 교체 예고 불일치 → f+2 에 재초기화 체인이 이어지면 '첫 발 유실' 보류
    sw = df.index[(code == "SLOT_SWITCH_MISSING")]
    if len(sw):
        s = df.loc[sw]
        p = (s["vsi_slot"].astype(int) + s["sub_message"].astype(int)) % lg.SLOTS_PER_FRAME
        pred[df.index.get_indexer(sw)] = p.values
        look = pd.DataFrame({
            "site_id": s["site_id"].values, "channel": s["channel"].values,
            "slot": p.values, "frame": (s["frame"] + 2 * ONE_MIN).values,
            "mmsi": s["mmsi"].values, "_row": df.index.get_indexer(sw)})
        m = look.merge(occ[okey + ["timeout"]], on=okey, how="left")
        ok = m["timeout"].between(2, 6)          # 재초기화 3~7 이 한 프레임 지나 2~6
        t2v[m["_row"].values] = m["timeout"].values
        code[m.loc[ok, "_row"].values] = "SLOT_SWITCH_FIRSTLOST"

    # ② 반복 누락 → f+2 에 timeout−2 로 이어지면 '한 발 유실' 보류
    rp = df.index[(code == "SLOT_REPEAT_MISSING")]
    if len(rp):
        s = df.loc[rp]
        to = s["slot_timeout"].astype(int)
        look = pd.DataFrame({
            "site_id": s["site_id"].values, "channel": s["channel"].values,
            "slot": s["vsi_slot"].astype(int).values,
            "frame": (s["frame"] + 2 * ONE_MIN).values,
            "mmsi": s["mmsi"].values, "_row": df.index.get_indexer(rp),
            "_exp": (to - 2).values})
        m = look.merge(occ[okey + ["timeout"]], on=okey, how="left")
        ok = (m["_exp"] >= 0) & (m["timeout"] == m["_exp"])
        t2v[m["_row"].values] = m["timeout"].values
        code[m.loc[ok, "_row"].values] = "SLOT_REPEAT_FIRSTLOST"

        # 유실 레이어 브라킷(더 긴 간격의 timeout 일관 복원)으로도 확인
        losses = d1.get_bundle()["losses"]
        if len(losses):
            lk = losses[["mmsi", "channel", "slot", "frame"]].drop_duplicates() \
                       .assign(_lost=True)
            look2 = pd.DataFrame({
                "mmsi": s["mmsi"].values, "channel": s["channel"].values,
                "slot": s["vsi_slot"].astype(int).values,
                "frame": (s["frame"] + ONE_MIN).values,
                "_row": df.index.get_indexer(rp)})
            m2 = look2.merge(lk, on=["mmsi", "channel", "slot", "frame"], how="left")
            code[m2.loc[m2["_lost"].notna(), "_row"].values] = "SLOT_REPEAT_FIRSTLOST"

    # ②-2 그래도 남은 반복/교체 누락은 '한 발 미수신과 구분 불가' → 보류.
    # 개별 이벤트로는 판정 불가하고, 선박 단위 비율(SLOT_CHAIN_BAD)로만 위반을 매긴다.
    code[code == "SLOT_REPEAT_MISSING"] = "SLOT_REPEAT_UNVERIFIED"
    code[code == "SLOT_SWITCH_MISSING"] = "SLOT_SWITCH_UNVERIFIED"

    # ③ SLOT_NUM_MISMATCH → 장소 보류 / UTC 동기 오프셋 / 진짜 불일치 3분류
    nm = df.index[(code == "SLOT_NUM_MISMATCH")]
    if len(nm):
        s = df.loc[nm]
        d = (s["sub_message"].astype(int) - s["vsi_slot"].astype(int)) % lg.SLOTS_PER_FRAME
        rows = df.index.get_indexer(nm)
        delta[rows] = d.values
        # 37.5 슬롯 = 1초. ±2250/2 를 넘는 값은 음수(−초)로 접어 표기
        signed = np.where(d.values > 1125, d.values - 2250, d.values)
        delta_sec[rows] = signed / 37.5

        stat = pd.DataFrame({"mmsi": s["mmsi"].values, "delta": d.values})
        g = stat.groupby("mmsi")["delta"]
        dom = g.agg(lambda x: x.value_counts().index[0]).rename("dom")
        frac = g.agg(lambda x: x.value_counts().iloc[0] / len(x)).rename("frac")
        cnt = g.size().rename("n")
        vs = pd.concat([dom, frac, cnt], axis=1)
        near = (vs["dom"].where(vs["dom"] <= 1125, vs["dom"] - 2250) / 37.5).round()
        int_sec = (np.abs(vs["dom"].where(vs["dom"] <= 1125, vs["dom"] - 2250)
                          - near * 37.5) <= registry.SYNC_SLOT_TOL) & (near != 0)
        vs["sync"] = ((vs["n"] >= registry.SYNC_MIN_EVENTS)
                      & (vs["frac"] >= registry.SYNC_DOM_FRAC) & int_sec)
        sync_set = set(vs.index[vs["sync"]])
        dom_frac[rows] = vs["frac"].reindex(stat["mmsi"]).values

        site_hold = s["site_id"].isin(registry.HOLD_SITES).values
        is_sync = stat["mmsi"].isin(sync_set).values
        code[rows[site_hold]] = "SLOT_NUM_HOLD_SITE"
        code[rows[~site_hold & is_sync]] = "SLOT_NUM_OFFSET_SYNC"

    return pd.DataFrame({"slot_code": code, "pred": pred, "t2": t2v, "delta": delta,
                         "delta_sec": delta_sec, "dom_frac": dom_frac},
                        index=df.index)


# ──────────────────────────────────────────────────────────────
# R5 채널 교차 — 유실 없는 쌍만 증거 (설계서 1.2 R5)
# ──────────────────────────────────────────────────────────────

def _r5_verdicts(df: pd.DataFrame, grid_tol: float, fast_factor: float,
                 min_pairs: int, same_thr: float, skew_thr: float) -> pd.DataFrame:
    """선박 단위 채널 교차 판정.

    반환: [mmsi, code, n_pairs, n_same, same_rate, bb_frac, n_msg, dom_ch,
           dom_rate, last_time]  (code 없는 선박은 행 없음)
    """
    d = df[df["channel"].isin(AB)]
    grp = d.groupby(["segment_id", "mmsi"], sort=False)
    nxt_ch = grp["channel"].shift(-1)

    exp = d["expected_interval"].values
    act = d["actual_gap"].values
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = act / exp
        k = np.round(ratio)
        dev = np.abs(act - k * exp)
        allowed = np.where(exp <= 60.0, grid_tol * exp, lg.SLOW_INTERVAL_TOL_SEC)
        pair_ok = (~np.isnan(act)) & (ratio >= fast_factor) & (dev <= allowed) \
                  & (k == 1) & nxt_ch.isin(AB).values
    same = pair_ok & (d["channel"].values == nxt_ch.values)
    bb = same & (d["channel"].values == "B")

    agg = pd.DataFrame({"mmsi": d["mmsi"].values, "ok": pair_ok, "same": same,
                        "bb": bb, "ch": d["channel"].values,
                        "time": d["vsi_time"].values})
    g = agg.groupby("mmsi")
    out = pd.DataFrame({
        "n_pairs": g["ok"].sum(), "n_same": g["same"].sum(), "n_bb": g["bb"].sum(),
        "n_msg": g.size(), "n_a": g["ch"].apply(lambda c: (c == "A").sum()),
        "last_time": g["time"].max()})
    out["same_rate"] = out["n_same"] / out["n_pairs"].replace(0, np.nan)
    out["bb_frac"] = out["n_bb"] / out["n_same"].replace(0, np.nan)
    a_rate = out["n_a"] / out["n_msg"]
    out["dom_rate"] = np.maximum(a_rate, 1 - a_rate)
    out["dom_ch"] = np.where(a_rate >= 0.5, "A", "B")

    single = (out["n_msg"] >= 50) & (out["dom_rate"] >= skew_thr)
    alt_bad = (~single) & (out["n_pairs"] >= min_pairs) & (out["same_rate"] >= same_thr)
    rx_bias = alt_bad & (out["bb_frac"] >= 0.8)   # 수신기 A 채널 열세 편향 보류
    out["code"] = np.select(
        [single, alt_bad & ~rx_bias, rx_bias],
        ["CH_SINGLE_CHANNEL", "CH_NO_ALTERNATION", "CH_HOLD_RX_BIAS"], default="")
    return out[out["code"] != ""].reset_index()


# ──────────────────────────────────────────────────────────────
# 이벤트 목록 + 선박 요약
# ──────────────────────────────────────────────────────────────

_EV_COLS = ["mmsi", "time", "code", "site_id",
            # 근거값 (규칙 계열별로 쓰는 것만 채워짐)
            "actual_gap", "expected_interval", "ratio", "k", "dev", "allowed",
            "p10", "missed", "margin", "speed", "turn_exp",
            "slot", "sub", "timeout", "pred", "delta", "delta_sec", "dom_frac",
            "next_to", "exp_to", "t2", "channel",
            "res_kind", "intruder", "victim", "drssi", "proven", "station",
            "ship_dist", "n_near", "near_rate",
            "n_pairs", "n_same", "same_rate", "bb_frac", "n_msg", "dom_ch", "dom_rate",
            "n_checks", "n_fail", "fail_rate", "fleet_med"]


@st.cache_resource(max_entries=4,
                   show_spinner="규칙 판정 중... (임계값 변경 시에만 다시 계산합니다)")
def get_results(grid_tol: float, fast_factor: float, decode_margin: float,
                r5_min_pairs: int, r5_same_thr: float, r5_skew_thr: float) -> dict:
    """판정 전체 실행. keys: df(행별 판정), events, vessels, intrusions, sites."""
    df = d1.get_classified(grid_tol, fast_factor, decode_margin)
    b = d1.get_bundle()
    noise = b["noise"]

    refined = _refine_slot_codes(df)
    margin0 = lg._signal_margin(df, noise, offset_min=0)
    margin1 = lg._signal_margin(df, noise, offset_min=1)

    exp = df["expected_interval"].values
    act = df["actual_gap"].values
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = act / exp
        kk = np.round(ratio)
        dev = np.abs(act - kk * exp)
        allowed = np.where(exp <= 60.0, grid_tol * exp, lg.SLOW_INTERVAL_TOL_SEC)

    events = []

    # ① R1-1 간격 이벤트 — 과도 보고 중 '변침 주기 격자에 맞는' 것은 보류로 분리.
    # 변침 감지(heading 30초 평균 5°)가 놓친 규정 동작일 수 있기 때문이다.
    ri = df["ri_reason"].to_numpy(dtype=object).copy()
    turn_exp = np.where(exp == 6.0, 2.0, np.where(exp == 10.0, 10.0 / 3.0, np.nan))
    with np.errstate(invalid="ignore", divide="ignore"):
        tk = np.round(act / turn_exp)
        turn_fit = ((ri == "RI_TOO_FAST") & ~np.isnan(turn_exp) & (tk >= 1)
                    & (np.abs(act - tk * turn_exp) <= grid_tol * turn_exp))
    ri[turn_fit] = "RI_TURN_POSSIBLE"

    sel = np.where(ri != "")[0]
    if len(sel):
        s = df.iloc[sel]
        events.append(pd.DataFrame({
            "mmsi": s["mmsi"].values, "time": s["vsi_time"].values,
            "code": ri[sel], "site_id": s["site_id"].values,
            "actual_gap": act[sel], "expected_interval": exp[sel],
            "ratio": ratio[sel], "k": kk[sel], "dev": dev[sel],
            "allowed": allowed[sel], "turn_exp": turn_exp[sel],
            "p10": s["achieved_ratio_floor"].values,
            "missed": s["ri_missed_count"].values, "margin": margin0[sel],
            "speed": s["speed"].values, "channel": s["channel"].values}))

    # ② R1-2 슬롯 이벤트
    sc = refined["slot_code"].to_numpy(dtype=object)
    sel = np.where(sc != "")[0]
    if len(sel):
        s = df.iloc[sel]
        events.append(pd.DataFrame({
            "mmsi": s["mmsi"].values, "time": s["vsi_time"].values,
            "code": sc[sel], "site_id": s["site_id"].values,
            "slot": s["vsi_slot"].values, "sub": s["sub_message"].values,
            "timeout": s["slot_timeout"].values,
            "pred": refined["pred"].values[sel], "delta": refined["delta"].values[sel],
            "delta_sec": refined["delta_sec"].values[sel],
            "dom_frac": refined["dom_frac"].values[sel],
            "next_to": s["chain_next_timeout"].values,
            "exp_to": s["chain_expected_timeout"].values,
            "t2": refined["t2"].values[sel], "margin": margin1[sel],
            "channel": s["channel"].values}))

    # ③ R1-3 침범 이벤트 (피해/가해/후발/동시 + FATDMA)
    intr = intrusion_verdicts()
    if len(intr):
        vic_code = np.select(
            [intr["verdict"] == "침범", intr["verdict"] == "후발예약"],
            ["INTRUSION_VICTIM", "INTRUSION_LATE_RESERVER"], default="INTRUSION_TIE")
        base = dict(site_id=intr["site_id"].values, time=intr["frame"].values,
                    channel=intr["channel"].values, slot=intr["slot"].values,
                    res_kind=intr["res_kind"].values, drssi=intr["drssi"].values,
                    proven=intr["victim_proven"].values,
                    victim=intr["victim"].values, intruder=intr["intruder"].values)
        events.append(pd.DataFrame({**base, "mmsi": intr["victim"].values,
                                    "code": vic_code}))
        # 가해 유책성 — 거리는 한 방향으로만 쓴다: 근거리(≤15km)는 '반드시 서로
        # 들린다'의 근거가 되지만, 원거리는 '안 들린다'의 근거가 되지 못한다
        # (덕팅·안테나 높이에 따라 40km 밖에서도 수신된다 — 우리 수신기가 그 증거).
        #   근거리+충돌확정 → 위반 / 근거리+미확정 → 의심 보류(상습 통계로)
        #   그 외(중간·원거리·거리미상) → 판정 불가 보류
        off = intr[intr["verdict"] == "침범"]
        if len(off):
            sd = off["ship_dist"].values
            near = sd <= registry.INTR_NEAR_KM
            off_code = np.select(
                [near & off["victim_proven"].values, near],
                ["INTRUSION_OFFENSE", "INTRUSION_SUSPECT"],
                default="INTRUSION_REUSE_LIKELY")
            events.append(pd.DataFrame({
                "mmsi": off["intruder"].values, "time": off["frame"].values,
                "code": off_code, "site_id": off["site_id"].values,
                "channel": off["channel"].values, "slot": off["slot"].values,
                "res_kind": off["res_kind"].values, "drssi": off["drssi"].values,
                "proven": off["victim_proven"].values, "ship_dist": sd,
                "victim": off["victim"].values, "intruder": off["intruder"].values}))

            # 상습 침범(선박 통계): 근거리 침범이 자기 송신 대비 유별나게 잦은 장치.
            # 예약 공지 한두 발을 놓친 정상 마찰과 슬롯맵 관리 불량을 비율로 가른다.
            n_near = pd.Series(near, index=off.index).groupby(
                off["intruder"]).sum()
            n_msg_all = df.groupby("mmsi").size()
            hab = pd.DataFrame({"n_near": n_near})
            hab["n_msg"] = n_msg_all.reindex(hab.index)
            hab["near_rate"] = hab["n_near"] / hab["n_msg"]
            hab = hab.dropna()
            fleet_med_i = float(hab["near_rate"].median()) if len(hab) else 0.0
            habbad = hab[(hab["n_near"] >= registry.INTR_HAB_MIN)
                         & (hab["near_rate"] >= registry.INTR_HAB_RATE)]
            if len(habbad):
                last_t = df.groupby("mmsi")["vsi_time"].max()
                site_of = df.groupby("mmsi")["site_id"].agg(
                    lambda s: s.value_counts().index[0])
                events.append(pd.DataFrame({
                    "mmsi": habbad.index.values,
                    "time": last_t.reindex(habbad.index).values,
                    "code": "INTRUSION_HABITUAL",
                    "site_id": site_of.reindex(habbad.index).values,
                    "n_near": habbad["n_near"].values,
                    "near_rate": habbad["near_rate"].values,
                    "fleet_med": fleet_med_i}))

    fat = fatdma_intrusions()
    if len(fat):
        events.append(pd.DataFrame({
            "mmsi": fat["mmsi"].values, "time": fat["frame"].values,
            "code": "FATDMA_INTRUSION", "site_id": fat["site_id"].values,
            "channel": fat["channel"].values, "slot": fat["slot"].values,
            "station": fat["station"].values}))

    # ④ R5 채널 교차 (선박 단위 1행)
    r5 = _r5_verdicts(df, grid_tol, fast_factor,
                      r5_min_pairs, r5_same_thr, r5_skew_thr)
    if len(r5):
        site_of = df.groupby("mmsi")["site_id"].agg(
            lambda s: s.value_counts().index[0])
        events.append(pd.DataFrame({
            "mmsi": r5["mmsi"].values, "time": r5["last_time"].values,
            "code": r5["code"].values,
            "site_id": site_of.reindex(r5["mmsi"]).values,
            "n_pairs": r5["n_pairs"].values, "n_same": r5["n_same"].values,
            "same_rate": r5["same_rate"].values, "bb_frac": r5["bb_frac"].values,
            "n_msg": r5["n_msg"].values, "dom_ch": r5["dom_ch"].values,
            "dom_rate": r5["dom_rate"].values}))

    # ⑤ 슬롯 체인 선박 통계 — 개별 미확인 누락(보류)의 비율이 선단 대비 유별나게
    # 높은 선박만 위반(SLOT_CHAIN_BAD)으로. 수신 유실은 모든 배에 비슷하게 생기므로
    # 비율이 튀는 배가 곧 장치 문제다.
    chain_rows = (df["chain_kind"].isin(["repeat", "switch"])
                  & df["chain_heard_next"].astype(bool))
    checks = chain_rows.groupby(df["mmsi"]).sum()
    fails = (pd.Series(np.isin(refined["slot_code"].values,
                               ["SLOT_REPEAT_UNVERIFIED", "SLOT_SWITCH_UNVERIFIED"]),
                       index=df.index).groupby(df["mmsi"]).sum())
    D = registry.DEFAULTS
    stat = pd.DataFrame({"n_checks": checks, "n_fail": fails.reindex(checks.index)
                        .fillna(0)})
    stat = stat[stat["n_checks"] >= D["chain_min_checks"]]
    stat["fail_rate"] = stat["n_fail"] / stat["n_checks"]
    fleet_med = float(stat["fail_rate"].median()) if len(stat) else 0.0
    bad = stat[stat["fail_rate"] >= D["chain_fail_thr"]]
    if len(bad):
        last_t = df.groupby("mmsi")["vsi_time"].max()
        site_of = df.groupby("mmsi")["site_id"].agg(lambda s: s.value_counts().index[0])
        events.append(pd.DataFrame({
            "mmsi": bad.index.values, "time": last_t.reindex(bad.index).values,
            "code": "SLOT_CHAIN_BAD", "site_id": site_of.reindex(bad.index).values,
            "n_checks": bad["n_checks"].values, "n_fail": bad["n_fail"].values,
            "fail_rate": bad["fail_rate"].values, "fleet_med": fleet_med}))

    ev = (pd.concat(events, ignore_index=True).reindex(columns=_EV_COLS)
          if events else pd.DataFrame(columns=_EV_COLS))
    ev["time"] = pd.to_datetime(ev["time"])
    kinds = {c: r.kind for c, r in registry.RULES.items()}
    groups = {c: r.group for c, r in registry.RULES.items()}
    names = {c: r.name for c, r in registry.RULES.items()}
    ev["kind"] = ev["code"].map(kinds)
    ev["group"] = ev["code"].map(groups)
    ev["name"] = ev["code"].map(names)
    ev = ev.sort_values("time").reset_index(drop=True)

    # 타임라인 차트용 — refine 반영된 행 단위 위반 여부 (공유 df 는 수정 금지라 별도)
    viol_codes = {c for c, r in registry.RULES.items() if r.kind == "violation"}
    viol_mask = pd.Series(
        np.isin(ri, list(viol_codes))
        | np.isin(refined["slot_code"].values, list(viol_codes)), index=df.index)

    vessels = _vessel_summary(df, ev)
    return dict(df=df, events=ev, vessels=vessels, intrusions=intr,
                sites=b["sites"], segments=b["segments"], viol_mask=viol_mask)


def _vessel_summary(df: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    """선박 목록 표의 원천.

    위반율 = 위반이 하나라도 붙은 **메시지 시각**의 수 ÷ 수신 건수(0~100%).
    이벤트 건수로 나누면 한 메시지에 여러 코드가 겹칠 때(간격+슬롯) 100%를
    넘어 버리므로, 분자를 (mmsi, time) 유일값으로 센다.
    """
    g = df.groupby("mmsi")
    out = pd.DataFrame({
        "수신건수": g.size(),
        "첫수신": g["vsi_time"].min(), "마지막수신": g["vsi_time"].max(),
        "site_id": g["site_id"].agg(lambda s: s.value_counts().index[0]),
    })
    if len(ev):
        viol = ev[ev["kind"] == "violation"]
        hold = ev[ev["kind"] == "hold"]
        out["위반건수"] = (viol.groupby("mmsi").size()
                          .reindex(out.index).fillna(0).astype(int))
        out["보류건수"] = (hold.groupby("mmsi").size()
                          .reindex(out.index).fillna(0).astype(int))
        out["침범피해"] = (ev[ev["code"] == "INTRUSION_VICTIM"].groupby("mmsi").size()
                          .reindex(out.index).fillna(0).astype(int))
        badge = viol.groupby("mmsi")["group"].agg(lambda s: "·".join(sorted(set(s))))
        out["위반규칙"] = badge.reindex(out.index).fillna("")
        hbadge = hold.groupby("mmsi")["name"].agg(
            lambda s: "·".join(pd.Series(s).value_counts().index[:2]))
        out["보류사유(상위)"] = hbadge.reindex(out.index).fillna("")
        viol_msgs = (viol.drop_duplicates(["mmsi", "time"]).groupby("mmsi").size()
                     .reindex(out.index).fillna(0))
    else:
        out["위반건수"] = 0; out["보류건수"] = 0; out["침범피해"] = 0
        out["위반규칙"] = ""; out["보류사유(상위)"] = ""
        viol_msgs = pd.Series(0, index=out.index)
    out["위반율(%)"] = ((viol_msgs / out["수신건수"]).clip(upper=1) * 100).round(1)

    # 선박 판정 4단계 — 이벤트 1건으로 '위반 선박'이 되지 않게 한다.
    # 단, 선박 단위 통계 코드는 그 자체가 이미 비율 검증을 통과한 판정이므로
    # (체인 불량·상습 침범·채널 계열) 이벤트 1건이어도 즉시 위반이다.
    D = registry.DEFAULTS
    rate = viol_msgs / out["수신건수"]
    STAT_CODES = ("SLOT_CHAIN_BAD", "INTRUSION_HABITUAL",
                  "CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL")
    stat_bad = (ev[ev["code"].isin(STAT_CODES)].groupby("mmsi").size()
                .reindex(out.index).fillna(0) > 0) if len(ev) else \
               pd.Series(False, index=out.index)
    out["판정"] = np.select(
        [out["수신건수"] < D["v_min_msgs"],
         stat_bad.values
         | ((rate >= D["v_viol_rate"]) & (out["위반건수"] >= D["v_min_events"])),
         (rate >= D["v_obs_rate"]) | (out["위반건수"] >= 5)],
        ["표본부족", "위반", "관찰"], default="정상")
    order = pd.Categorical(out["판정"], ["위반", "관찰", "정상", "표본부족"])
    return (out.assign(_o=order.codes).reset_index()
               .sort_values(["_o", "위반율(%)", "위반건수"],
                            ascending=[True, False, False])
               .drop(columns="_o").reset_index(drop=True))


def add_explanations(sub: pd.DataFrame) -> pd.Series:
    """이벤트 부분집합(선박 상세 등)에만 설명문을 지연 생성한다."""
    recs = sub.to_dict("records")
    for r in recs:                       # MMSI 류가 float 로 넘어와 '.0' 붙는 것 방지
        for k in ("victim", "intruder", "station"):
            v = r.get(k)
            if v is not None and v == v:
                r[k] = int(v)
    return pd.Series([registry.explain(r["code"], r) for r in recs],
                     index=sub.index, name="설명")
