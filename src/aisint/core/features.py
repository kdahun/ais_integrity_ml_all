"""전처리(설계서 §4) + feature 생성(§5) — df.parquet 만으로 계산한다.

원칙:
  - 규칙엔진 내부 판정값(ri_reason, is_violation, actual_gap, chain_*,
    slot_num_bad, expected_interval 등)은 라벨과 사실상 동치라 feature 로 쓰지
    않는다. 원 관측값과 그 파생만 쓴다. expected_interval 은 §4.6 대로 직접 계산.
  - lag·rolling 은 (mmsi, site_id, segment_id) 안에서만 (§0.3 ③).
    segment_id 는 규칙엔진이 수신 스트림 단절 기준으로 이미 계산한 값을 쓴다.
  - 금지 목록(§5.8): bearing 날것, 미래 정보, mmsi 자체 — 전부 미포함.

df 에 없어서 이번 단계에서 보류한 feature (Phase 3 에서 DB 조인으로 추가):
  sync_state/max_recv_sync_state(§5.4 semaphore), radio, turn, maneuver,
  is_reserved/dist_to_reserver_km(§5.5 — Msg20/Msg4 필요), §5.7 문맥 feature 일부.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

KEY = ["mmsi", "site_id", "segment_id"]      # lag·rolling 경계 (§4.5)
SLOTS_PER_FRAME = 2250                       # 1 프레임(60초) 슬롯 수

FEATURE_COLS = [
    # 공통 (§5.2)
    "speed", "status", "course", "heading", "hour", "dist_km",
    "sog_valid", "pos_valid", "hdg_valid",
    # R1-1 보고간격 (§5.3)
    "dt_prev", "expected_interval", "dt_ratio", "k_multiple",
    "grid_dev", "grid_dev_norm", "hdg_delta_30s", "dt_p10_60s",
    # R1-2 슬롯 체인 (§5.4) — 두 메커니즘 (IMPROVEMENT_PLAN v2 §1)
    #   1a. 같은 슬롯 유지: timeout 이 1프레임마다 1씩 감소하는가
    #   1b. 슬롯 전환 약속: timeout=0 에서 예고한 슬롯으로 실제 옮겼는가
    "slot_timeout", "sub_message", "timeout_in_range", "slot_delta",
    "chain_gap_frames", "timeout_chain_err", "timeout_reinit_chain",
    "had_promise_prev_frame", "promise_err",
    "slot_num_delta", "snd_med_15m", "snd_dom_rate_15m",
    # R1-3 침범 (§5.5) — 점유 + 타 선박 약속 슬롯 (2a). FATDMA 예약(Msg20)은 보류
    "slot_occupancy_n", "first_come_rank",
    "slot_promised_by_other", "owner_dist_km",
    "slot_owned_by_other", "owned_dist_km", "is_reserved",
    # R5 채널 교차 (§5.6)
    "ch_a", "ch_switched", "ch_alt_rate_15m", "ch_skew_15m",
    # 환경 문맥 (§5.7) — "유실 vs 위반" 구분 재료. 라벨 제작에 쓰인 환경
    # 정보(decode_margin)를 모델도 근사로 볼 수 있게 한다 (변경기록 0020)
    "concurrent_loss_rate", "vessel_loss_rate_hist", "site_sector_loss_rate",
]

# 환경 문맥 3종 — 채택은 코드별 검증(그룹 CV→교차 장소) 통과 시에만
CONTEXT_FEATURES = ("concurrent_loss_rate", "vessel_loss_rate_hist",
                    "site_sector_loss_rate")

# 수신국 좌표 (설계서 §2) — 방위 섹터 계산용
SITE_COORDS = {1: (35.111937, 129.040026), 2: (35.0805, 129.0886),
               7: (34.730406, 127.738480), 8: (34.757351, 127.663402)}

META_COLS = ["mmsi", "site_id", "segment_id", "vsi_time", "frame",
             "channel", "vsi_slot", "msg_type"]

# 코드별 제외 feature.
# ① 암기 3종 제거 (변경기록 0019): 과적합형 2코드가 heading·dist_km·
#   sub_message 로 선박을 암기하는 의존을 끊는다. 근거: MMSI 그룹 5겹
#   CV(INTERVAL 5/5승, UNDER 4/5승) + 교차 장소 양방향(UNDER +0.078/+0.066).
#   INTRUSION_OFFENSE 는 같은 제거가 −0.061 역효과라 제외하지 않는다.
# ② 환경 문맥 3종 (변경기록 0020): 검증 통과 전까지 전 코드 제외가 기본 —
#   통과한 코드만 아래에서 제외 목록에서 빠진다.
_MEMO = ("heading", "dist_km", "sub_message")
FEATURE_EXCLUDE = {
    "RI_TOO_FAST": CONTEXT_FEATURES,
    "RI_INTERVAL_BAD": _MEMO + CONTEXT_FEATURES,
    "RI_UNDER_REPORT": _MEMO + CONTEXT_FEATURES,
    "SLOT_NUM_MISMATCH": CONTEXT_FEATURES,
    "SLOT_NUM_OFFSET_SYNC": CONTEXT_FEATURES,
    "TIMEOUT_NOT_DECREMENTED": CONTEXT_FEATURES,
    "TIMEOUT_REINIT_OUT_OF_RANGE": CONTEXT_FEATURES,
    "INTRUSION_OFFENSE": CONTEXT_FEATURES,
    "FATDMA_INTRUSION": CONTEXT_FEATURES,
}


def feature_cols_for(code: str, base: list[str] | None = None) -> list[str]:
    """코드별 학습·추론 feature 목록 — base 에서 코드별 제외를 적용."""
    drop = set(FEATURE_EXCLUDE.get(code, ()))
    return [f for f in (base if base is not None else FEATURE_COLS)
            if f not in drop]


def _flag_markers(X: pd.DataFrame) -> None:
    """값 마커 필터 (§4.3) — 반드시 먼저. speed 는 지우지 않는다(Table 1 분기용)."""
    no_pos = (X["lat"].round(4) == 91.0) & (X["lon"].round(4) == 181.0)
    X["pos_valid"] = (~no_pos).astype("int8")
    X["sog_valid"] = (X["speed"].round(1) != 102.3).astype("int8")
    X.loc[no_pos, ["lat", "lon"]] = np.nan
    # AIS 규격 '정보 없음' 마커 — 30초 평균·변침 판정이 오염되지 않게 NaN 으로
    X["hdg_valid"] = (X["heading"] != 511).astype("int8")
    X.loc[X["heading"] == 511, "heading"] = np.nan
    X.loc[X["course"].round(1) == 360.0, "course"] = np.nan


def _expected_interval(X: pd.DataFrame) -> pd.Series:
    """M.1371-6 Table 1 공칭 보고주기 (§4.6). status 를 먼저, speed 를 나중에."""
    anchored = X["status"].isin([1, 5])
    sog_ok = X["sog_valid"].astype(bool)
    sog = X["speed"]
    turning = X["changing_course"].fillna(False).astype(bool)

    conds = [
        anchored & (~sog_ok | (sog <= 3)),
        anchored,
        ~sog_ok,
        (sog < 14) & turning,
        sog < 14,
        (sog < 23) & turning,
        sog < 23,
    ]
    choices = [180.0, 10.0, 10.0, 10.0 / 3, 10.0, 2.0, 6.0]
    return pd.Series(np.select(conds, choices, default=2.0), index=X.index)


def _rolling_by_group(X: pd.DataFrame, col: str, window: str, agg: str, **kw) -> pd.Series:
    """세그먼트 그룹 안에서 시간 창 rolling. X 는 KEY+vsi_time 정렬 상태여야 한다.

    groupby.rolling 결과는 그룹 순서 + 그룹 내 원 순서로 나오는데, X 가 이미
    그 순서로 정렬돼 있으므로 위치 기반으로 되돌린다 (pandas 3 에서 on= 결과
    인덱스가 시간축으로 바뀌어 라벨 정렬이 불가능하기 때문).
    """
    r = X.groupby(KEY, sort=False).rolling(window, on="vsi_time", min_periods=1)[col]
    out = getattr(r, agg)(**kw)
    return pd.Series(out.to_numpy(), index=X.index)


def _context_features(X: pd.DataFrame) -> None:
    """환경 문맥 (§5.7, 변경기록 0020) — '유실 vs 위반' 구분 재료 3종.

    유실 지표 = k_multiple ≥ 2 (한 주기 이상 미수신). 전부 과거·현재만 본다:
      concurrent_loss_rate  같은 수신국의 직전 120초(자기 행 제외) 유실률 —
                            "다들 끊겼으면 환경 탓, 이 배만 끊겼으면 이 배 탓"
      vessel_loss_rate_hist 이 (선박,수신국)의 지금까지 누적 유실률 (자기 행
                            제외 — expanding.shift)
      site_sector_loss_rate 수신국×방위 30° 섹터의 평균 유실률 — 전파 음영
                            지도. bearing 날것 금지(§5.8) 대신 이식 가능한
                            '값'으로 치환. 전 기간 집계 = 운영시 현장
                            캘리브레이션(음영 지도 사전 측정)에 해당
    """
    lost = (X["k_multiple"] >= 2).astype("float32") \
        .where(X["k_multiple"].notna())
    X["_lost"] = lost

    # 수신국 단위 직전 120초 (closed=left 로 자기 행 제외)
    d = X[["site_id", "vsi_time", "_lost"]].sort_values(["site_id", "vsi_time"])
    r = (d.set_index("vsi_time").groupby("site_id")["_lost"]
         .rolling("120s", closed="left", min_periods=1).mean())
    X["concurrent_loss_rate"] = pd.Series(r.to_numpy(), index=d.index) \
        .reindex(X.index).astype("float32")

    # (선박, 수신국) 누적 — 자기 행 제외
    X["vessel_loss_rate_hist"] = (
        X.groupby(["mmsi", "site_id"], sort=False)["_lost"]
        .transform(lambda s: s.expanding().mean().shift())).astype("float32")

    # 수신국×방위 섹터 음영 지도
    slat = X["site_id"].map({k: v[0] for k, v in SITE_COORDS.items()})
    slon = X["site_id"].map({k: v[1] for k, v in SITE_COORDS.items()})
    dlon = np.radians(X["lon"] - slon)
    y = np.sin(dlon) * np.cos(np.radians(X["lat"]))
    x = np.cos(np.radians(slat)) * np.sin(np.radians(X["lat"])) \
        - np.sin(np.radians(slat)) * np.cos(np.radians(X["lat"])) * np.cos(dlon)
    bearing = (np.degrees(np.arctan2(y, x)) + 360) % 360
    sector = pd.Series(np.floor(bearing / 30), index=X.index) \
        .where(X["lat"].round(4) != 91.0)                    # 위치 무효 제외
    rate = X.assign(_sec=sector).groupby(["site_id", "_sec"])["_lost"] \
        .transform("mean")
    X["site_sector_loss_rate"] = rate.astype("float32")
    X.drop(columns=["_lost"], inplace=True)


def _signed_slot_diff(d: pd.Series) -> pd.Series:
    """슬롯 번호 차이를 순환(2250) 기준 부호 있는 값으로 (−1125..+1124)."""
    return (d + SLOTS_PER_FRAME // 2) % SLOTS_PER_FRAME - SLOTS_PER_FRAME // 2


def _haversine_km(lat1, lon1, lat2, lon2):
    r1, r2 = np.radians(lat1), np.radians(lat2)
    dlat, dlon = r2 - r1, np.radians(lon2) - np.radians(lon1)
    a = np.sin(dlat / 2) ** 2 + np.cos(r1) * np.cos(r2) * np.sin(dlon / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(a))


def _chain_features(X: pd.DataFrame) -> None:
    """1a. 같은 슬롯 유지 검사 — SOTDMA timeout 은 '같은 슬롯'에서 프레임(1분)마다
    1씩 줄어야 한다. 직전 메시지가 아니라 같은 슬롯의 직전 사용과 비교한다.

    중간 프레임 수신 유실에도 강건하다: k 프레임 뒤라면 timeout 은 k 줄어야
    하므로 err = (이전값 − 현재값) − k 는 유실과 무관하게 0 이 정상이다.
    """
    ckey = ["mmsi", "site_id", "segment_id", "channel", "vsi_slot"]
    Xs = X.sort_values(ckey + ["frame"])
    gc = Xs.groupby(ckey, sort=False)
    frame_prev = gc["frame"].shift()
    to_prev = gc["slot_timeout"].shift()

    gap = (Xs["frame"] - frame_prev).dt.total_seconds() / 60.0
    # 이전 timeout 이 커버하는 기간(gap ≤ to_prev)을 지난 재사용은 무관한 새
    # 체인이다 — 만료된 옛 예약과 비교하면 가짜 err 가 생긴다 (Codex 리뷰 P1)
    live = gap <= to_prev                      # NaN 비교는 False → 자동 제외
    reinit = (Xs["slot_timeout"] > to_prev).astype("float32").where(live)
    err = ((to_prev - Xs["slot_timeout"]) - gap).where(live & (reinit == 0))

    X.loc[Xs.index, "chain_gap_frames"] = gap
    X.loc[Xs.index, "timeout_reinit_chain"] = reinit
    X.loc[Xs.index, "timeout_chain_err"] = err


def _promise_features(X: pd.DataFrame) -> None:
    """1b·2a. 슬롯 전환 약속 matcher — timeout=0 메시지는 sub_message 로 "다음
    프레임엔 (현재슬롯+오프셋)%2250 을 쓰겠다"고 예고한다. 예고를 상태로 보존해
    다음 프레임의 실제 송신과 대조한다. 미래 정보 누수를 피하기 위해 약속의
    이행 여부는 예고한 행이 아니라 **이행 시점의 행**이 과거를 돌아보는 형태다.

    자기 약속(1b): had_promise_prev_frame, promise_err (SLOT_NUM_* 겨냥)
    남의 약속(2a): slot_promised_by_other, owner_dist_km (INTRUSION_OFFENSE 겨냥)
    """
    ann = X.loc[(X["slot_timeout"] == 0) & (X["sub_message"] > 0),
                ["mmsi", "site_id", "segment_id", "channel", "frame", "vsi_slot",
                 "sub_message", "lat", "lon"]].copy()
    ann = ann.reset_index(names="p_id")            # 약속 1건의 식별자
    ann["p_frame"] = ann["frame"] + pd.Timedelta(minutes=1)
    ann["p_slot"] = (ann["vsi_slot"] + ann["sub_message"]) % SLOTS_PER_FRAME

    rows = X[["mmsi", "site_id", "segment_id", "channel", "frame", "vsi_slot",
              "lat", "lon"]].reset_index(names="_i")

    # ── 자기 약속: 이 선박이 직전 프레임에 예고한 슬롯 대비 실제 송신 위치.
    #    약속 1건 ↔ 송신 1건의 1:1 배정 (Codex 리뷰 P1) — |err| 오름차순으로
    #    약속마다 가장 가까운 송신 하나, 송신마다 약속 하나만 남긴다.
    own = rows.merge(
        ann[["p_id", "mmsi", "site_id", "segment_id", "channel", "p_frame", "p_slot"]],
        left_on=["mmsi", "site_id", "segment_id", "channel", "frame"],
        right_on=["mmsi", "site_id", "segment_id", "channel", "p_frame"])
    own["err"] = _signed_slot_diff(own["vsi_slot"] - own["p_slot"])
    best = (own.assign(abs_err=own["err"].abs())
            .sort_values("abs_err")
            .drop_duplicates("p_id")
            .drop_duplicates("_i")
            .set_index("_i"))

    X["had_promise_prev_frame"] = 0
    X.loc[best.index, "had_promise_prev_frame"] = 1
    X["promise_err"] = np.nan
    X.loc[best.index, "promise_err"] = best["err"].astype(float)

    # ── 남의 약속: 이 (프레임·채널·슬롯)을 다른 선박이 예고해 뒀는가
    oth = rows.merge(
        ann.rename(columns={"mmsi": "owner", "lat": "o_lat", "lon": "o_lon"})
        [["owner", "site_id", "segment_id", "channel", "p_frame", "p_slot",
          "o_lat", "o_lon"]],
        left_on=["site_id", "segment_id", "channel", "frame", "vsi_slot"],
        right_on=["site_id", "segment_id", "channel", "p_frame", "p_slot"])
    oth = oth[oth["owner"] != oth["mmsi"]].copy()
    oth["dist"] = _haversine_km(oth["lat"], oth["lon"], oth["o_lat"], oth["o_lon"])
    near = oth.groupby("_i")["dist"].min()

    X["slot_promised_by_other"] = 0
    X.loc[oth["_i"].unique(), "slot_promised_by_other"] = 1
    X["owner_dist_km"] = np.nan
    X.loc[near.index, "owner_dist_km"] = near.to_numpy()


def _ownership_features(X: pd.DataFrame) -> None:
    """점유 창 — 다른 배가 timeout 잔여 기간으로 점유 중인 슬롯에 송신했는가.

    timeout=T 로 슬롯을 쓴 배는 그 슬롯을 T 프레임 더 점유한다(예약). 침범
    실측에서 '남의 약속 슬롯'은 침범 양성의 0.4%뿐이었고 본질은 이 점유 침범
    이다 (규칙엔진 _occupancy 개념 대응). 예약은 VDL 의 물리적 상태이므로
    약속 matcher 와 달리 세그먼트 경계를 적용하지 않는다 — 수신 단절은 우리
    사정이지 예약이 무효가 되는 게 아니다.
    """
    src = X.loc[X["slot_timeout"] >= 1,
                ["mmsi", "site_id", "channel", "vsi_slot", "frame",
                 "lat", "lon", "slot_timeout"]]
    k = src["slot_timeout"].astype(int).to_numpy()
    rep = src.loc[src.index.repeat(k)].copy()
    offs = np.arange(k.sum()) - np.repeat(np.cumsum(k) - k, k) + 1   # 1..T 씩
    rep["frame"] = rep["frame"] + pd.to_timedelta(offs, unit="m")
    rep = rep.rename(columns={"mmsi": "owner", "lat": "o_lat", "lon": "o_lon"})

    rows = X[["mmsi", "site_id", "channel", "frame", "vsi_slot",
              "lat", "lon"]].reset_index(names="_i")
    m = rows.merge(rep[["owner", "site_id", "channel", "vsi_slot",
                        "frame", "o_lat", "o_lon"]],
                   on=["site_id", "channel", "vsi_slot", "frame"])
    m = m[m["owner"] != m["mmsi"]].copy()
    m["dist"] = _haversine_km(m["lat"], m["lon"], m["o_lat"], m["o_lon"])
    near = m.groupby("_i")["dist"].min()

    X["slot_owned_by_other"] = 0
    X.loc[m["_i"].unique(), "slot_owned_by_other"] = 1
    X["owned_dist_km"] = np.nan
    X.loc[near.index, "owned_dist_km"] = near.to_numpy()


def _reservation_features(X: pd.DataFrame,
                          reservations: pd.DataFrame | None) -> None:
    """FATDMA — 이 (site·채널·슬롯·프레임)이 기지국 예약 구간인가.

    reservations 는 build_reservations.py 산출 (규칙엔진 전개 로직 미러링).
    Msg20 을 한 건도 못 들은 site(여수)는 예약 여부를 알 수 없으므로 0 이
    아니라 NaN — 미관측을 비예약으로 단정하지 않는다 (Codex 리뷰 반영).
    """
    X["is_reserved"] = np.nan
    if reservations is None or reservations.empty:
        return
    known = X["site_id"].isin(reservations["site_id"].unique())
    key = ["site_id", "channel", "vsi_slot", "frame"]
    reserved = pd.MultiIndex.from_frame(reservations[key])
    hit = pd.MultiIndex.from_frame(X[key]).isin(reserved)
    X.loc[known, "is_reserved"] = 0.0
    X.loc[hit, "is_reserved"] = 1.0


def build_features(df: pd.DataFrame,
                   reservations: pd.DataFrame | None = None) -> pd.DataFrame:
    """df.parquet → 학습 테이블(메타 + feature). 라벨은 labels.attach_labels 가 붙인다."""
    X = df[META_COLS + ["lat", "lon", "speed", "status", "course", "heading",
                        "slot_timeout", "sub_message", "dist_km",
                        "changing_course"]].copy()
    _flag_markers(X)

    X = X.sort_values(KEY + ["vsi_time"]).reset_index(drop=True)
    g = X.groupby(KEY, sort=False)

    # ── R1-1 보고간격 (§4.5~4.7, §5.3)
    X["dt_prev"] = g["vsi_time"].diff().dt.total_seconds()
    X["expected_interval"] = _expected_interval(X)
    X["dt_ratio"] = X["dt_prev"] / X["expected_interval"]
    X["k_multiple"] = X["dt_ratio"].round()
    X["grid_dev"] = (X["dt_prev"] - X["k_multiple"] * X["expected_interval"]).abs()
    X["grid_dev_norm"] = X["grid_dev"] / (0.2 * X["expected_interval"])   # >1 이면 격자 밖
    X["hour"] = X["vsi_time"].dt.hour

    hdg_mean = _rolling_by_group(X, "heading", "30s", "mean")
    delta = (X["heading"] - hdg_mean).abs() % 360
    X["hdg_delta_30s"] = np.minimum(delta, 360 - delta)
    X["dt_p10_60s"] = _rolling_by_group(X, "dt_prev", "60s", "quantile", q=0.1)

    _context_features(X)    # 환경 문맥 §5.7 — k_multiple 계산 이후에 호출

    # ── R1-2 슬롯 체인 (§5.4, IMPROVEMENT_PLAN v2 §1)
    slot_prev = g["vsi_slot"].shift()
    X["timeout_in_range"] = X["slot_timeout"].between(3, 7).astype("float32")
    X.loc[X["slot_timeout"].isna(), "timeout_in_range"] = np.nan
    X["slot_delta"] = (X["vsi_slot"] - slot_prev) % SLOTS_PER_FRAME
    _chain_features(X)      # 1a — 같은 슬롯의 이전 프레임과 비교
    _promise_features(X)    # 1b·2a — 약속 슬롯 matcher
    _ownership_features(X)  # 점유 창 — timeout 잔여 예약 침범
    _reservation_features(X, reservations)   # FATDMA — 기지국 예약 슬롯

    # ── 슬롯 번호 주장 대 실제 (SLOT_NUM_* 의 본질 신호, 변경기록 0005)
    # sub_message 는 timeout 이 2/4/6 일 때 "자기가 쓰고 있다고 주장하는 슬롯
    # 번호"다 (SOTDMA). 주장과 실제 수신 슬롯의 차이가 0 이어야 정상이고,
    # 일관된 비영 오프셋(예: 75)이면 슬롯 번호 동기가 어긋난 선박이다.
    claim = X["sub_message"].where(X["slot_timeout"].isin([2, 4, 6]))
    X["slot_num_delta"] = _signed_slot_diff(X["vsi_slot"] - claim)
    X["snd_med_15m"] = _rolling_by_group(X, "slot_num_delta", "900s", "median")
    consistent = ((X["slot_num_delta"] - X["snd_med_15m"]).abs() <= 2) \
        .astype("float32").where(X["slot_num_delta"].notna())
    X["_snd_ok"] = consistent
    X["snd_dom_rate_15m"] = _rolling_by_group(X, "_snd_ok", "900s", "mean")
    X = X.drop(columns=["_snd_ok"])

    # ── R1-3 슬롯 점유 (§5.5)
    occ = X.groupby(["site_id", "frame", "channel", "vsi_slot"], sort=False)
    X["slot_occupancy_n"] = occ["mmsi"].transform("nunique")
    X["first_come_rank"] = occ["vsi_time"].rank(method="first")

    # ── R5 채널 교차 (§5.6) — 유실 없는 쌍(k_multiple<=1)만 교대 증거로 쓴다
    X["ch_a"] = (X["channel"] == "A").astype("int8")
    ch_prev = g["channel"].shift()
    switched = (X["channel"] != ch_prev).astype("float32")
    switched[ch_prev.isna()] = np.nan
    X["ch_switched"] = switched
    pair_ok = X["k_multiple"] <= 1
    X["_alt_evidence"] = switched.where(pair_ok)
    X["ch_alt_rate_15m"] = _rolling_by_group(X, "_alt_evidence", "900s", "mean")
    a_rate = _rolling_by_group(X, "ch_a", "900s", "mean")
    X["ch_skew_15m"] = np.maximum(a_rate, 1 - a_rate)
    X = X.drop(columns=["_alt_evidence"])

    return X
