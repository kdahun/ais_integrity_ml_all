"""신호 세기 분해 — 송신 측 유효 세기 · 해역 세기 · 수신소 시간대(혼잡·간섭) (2026-11-20, C1)

왜 만드나
    coast_ui 신호 카드의 "원인별 %"(송신기 약함·해역 환경·혼잡 간섭·미상)는 표준·논문 근거가 없는 덧셈 분해였다.
    이 스크립트는 그것을 <b>근거 있는 식</b>으로 다시 계산한다. 입력은 전부 데이터에 있는 값만 쓴다
    (RSSI·SNR·시각·슬롯·채널·위치·속력·항해 상태). 안테나 높이·송신 출력·안테나 이득·케이블 손실·
    수신기 잡음지수·날씨는 쓰지 않는다(데이터에 없음). 대상은 Class A 선박(Msg 1·2·3, 선박 MMSI)만.

    판정(규칙·ML) 결과와 risk_map parquet 은 읽기만 한다 — 이 결과는 화면 설명용이고 판정에 들어가지 않는다.

식 (번호는 설계 문서 docs/datagen/2026-11-20-signal-decomp-DESIGN.md 와 같다)
    (5)  기대 세기  E(d) = P0 − 10·n·log10(d)          — 수신 한계로 잘린 거리는 맞춤에서 뺀다 (6)
    (6)  잘림 비율  q(d) = Φ((S − m(d)) / σ(d)),  S = 관측 RSSI 하위 0.5 % (이 수신기의 실측 한계)
    (7)  잔차       r = RSSI − E(d)
    (8)  r = a_배 + b_격자 + c_10분 + ε                  — Tukey median polish (배별로 먼저 묶은 중앙값)
    (10) SE(a) = 1.253 · σ_ε / √(블록 수),  블록 = (격자, 10분)
    (11) 시간별 a_s,h · 약한 시간 비율
    (12) 격자값 b_g (배 3척 이상),  판정 문턱 σ_L = (0.024·f/1000 + 0.52)·w^0.28 (ITU-R P.1546-6 Annex 5 §12)
    (14) 채널 부하  L = Σ슬롯 / 2250
    (15) 잡음층 N = RSSI − SNR,  ΔN = N_t − N0(같은 채널·구간의 직전 60분 중앙값),  I_t = 10·log10(10^(N_t/10) − 10^(N0/10))
    (16) 동시 수신 손실 — 기대 보고 횟수(M.1371 Table 1, 항해 상태·속력) 대비, 이항 검정
    (17) 배 ↔ 혼잡·간섭 시간대 겹침 — 이항 검정
    수신소 사건: c_10분 이 3 dB 이상 계단처럼 바뀐 곳을 구간 경계로 둔다 (잡음 기준 N0 를 구간마다 따로 잡는다).

산출  output/datagen/signal_<src>_ships.parquet · _cells.parquet · _minutes.parquet · signal_<src>.meta.json

    ./venv/Scripts/python.exe scripts/datagen/build_signal_decomp.py real
    ./venv/Scripts/python.exe scripts/datagen/build_signal_decomp.py ds033 --no-db     # 항해 상태를 DB 에서 읽지 않음
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen"

# ── 상수 (값 · 근거) — 설계값은 verify_signal_decomp.py 의 민감도 시험으로 본다
F_MHZ = 162.0                 # AIS 채널 주파수 (ITU-R M.1371)
CELL_KM = 0.5                 # 격자 크기 (설계값 — coast_ui 환경 지도와 같은 0.5 km)
TBIN = "10min"                # 시간 몫 c_t 의 구간 (설계값)
SENS_Q = 0.005                # 수신 한계 S = 관측 RSSI 하위 0.5 % (설계값 — 표준 −107 dBm 대신 실측)
TRUNC_MAX = 0.05              # 잘림 비율 q(d) < 5 % 인 거리 구간만 E(d) 맞춤에 쓴다 (설계값)
N_DBINS = 25                  # 거리 구간 수 (로그 간격, 기존 rssi.py 와 같다)
BIN_MIN_N = 30                # 거리 구간 최소 표본
LOW_POWER_DB = 10 * math.log10(12.5 / 1.0)   # 12.5 W → 1 W = −11.0 dB (ITU-R M.1371 Class A 출력 두 수준)
TX_BOUND_DB = -LOW_POWER_DB / 2              # −5.5 dB: 두 수준의 가운데 — 가까운 쪽으로 분류
SE_K = 2.0                    # |a| ≥ 2·SE 일 때만 판정 (설계값)
SHIP_MIN_CELLS = 5            # 배 판정에 필요한 서로 다른 격자 수 (설계값 — 수신소 1곳에서 배/위치 몫 식별)
#   2026-11-20 완화: 5칸 미만이라도 "다른 배와 같이 지난 칸"(배 CELL_MIN_SHIPS 척 이상 = 자기 + 다른 배 2척) 이 1칸 이상이면 식별.
#   그 칸의 위치 몫 b 는 다른 배들이 정하므로 a 와 섞이지 않는다(median polish 의 연결 조건). ds_033 TX_WEAK F1 0.32 → 0.61.
TX_DROP_INTERMITTENT = True   # 약함 중 시간별 지속성이 "간헐적 약함"·"정상"인 배는 약함에서 뺀다(→ "약함(간헐)") — 설계값, 같은 검증
CELL_MIN_SHIPS = 3            # 격자 판정에 필요한 서로 다른 배 수 (설계값)
TBIN_MIN_SHIPS = 5            # 시간 몫 c_t 를 낼 최소 배 수 (설계값)
HOUR_MIN_ROWS = 10            # 시간별 a_s,h 를 낼 최소 행
PERSIST_HI, PERSIST_LO = 0.8, 0.2           # 늘 약함 ≥ 80 % · 간헐 20~80 % (설계값)
PERSIST_MIN_HOURS = 3
STEP_DB = 3.0                 # 수신소 사건(계단) 문턱: 연속 10분 c_t 차이 (설계값 — ΔN 3 dB 와 같은 크기)
SLOTS_PER_FRAME = 2250        # 1분 프레임 슬롯 수 (ITU-R M.1371)
LOAD_CONGEST = 0.5            # 부하 50 % 초과 → 혼잡 (IALA Recommendation A-124)
NOISE_RISE_DB = 3.0           # ΔN ≥ 3 dB: 간섭 세기가 기준 잡음과 같아지는 점 (식 (4) 에서 I = N0)
NOISE_BASE_WIN = "60min"      # 기준 잡음 N0 = 직전 60분 N_t 중앙값 (설계값 — 갑작스러운 상승만 잡는다)
LOSS_RATIO = 0.5              # 손실 배: 받은 횟수 / 기대 횟수 < 0.5 (설계값)
LOSS_ELIG_RATE = 0.8          # 대상 배: 전체 수신율 ≥ 80 % (설계값)
LOSS_ELIG_KM = 20.0           # 대상 배: 수신소 20 km 이내 (설계값)
LOSS_MIN_EXPECT = 2.0         # 1분 기대 보고 ≥ 2 건인 배만 (정박 3분 주기 배는 1분 판정 불가)
LOSS_MIN_SHIPS = 5
P_ALPHA = 0.01                # 이항 검정 유의수준 (설계값)
SLOT_COST = {5: 2, 19: 2}     # 메시지별 슬롯 수 — 5·19 는 2슬롯, 나머지 1 (6·8·20 의 가변 길이는 1로 셈 → 하한)


def sigma_L(cell_m: float, f_mhz: float = F_MHZ) -> float:
    """ITU-R P.1546-6 Annex 5 §12 위치 변동 표준편차 σ_L = (0.024·f/1000 + 0.52)·w^0.28 [dB]."""
    return (0.024 * f_mhz / 1000 + 0.52) * cell_m ** 0.28


def is_class_a(df: pd.DataFrame) -> pd.Series:
    """Class A 선박 위치 보고: Msg 1·2·3 · 선박 MMSI(2억~8억 미만 — MID 로 시작하는 9자리)."""
    return df.msg_type.isin((1, 2, 3)) & (df.mmsi >= 200_000_000) & (df.mmsi < 800_000_000)


# ── (5)(6) 기대 세기 ────────────────────────────────────────────────
def fit_expected(d_km: np.ndarray, rssi: np.ndarray) -> dict:
    S = float(np.quantile(rssi, SENS_Q))
    x = np.log10(np.clip(d_km, 0.05, None))
    edges = np.linspace(np.quantile(x, 0.001), np.quantile(x, 0.999), N_DBINS + 1)
    idx = np.clip(np.digitize(x, edges) - 1, 0, N_DBINS - 1)
    bins = []
    for i in range(N_DBINS):
        v = rssi[idx == i]
        if len(v) < BIN_MIN_N:
            continue
        med = float(np.median(v))
        sd = float(1.4826 * np.median(np.abs(v - med))) or 1.0
        q = float(stats.norm.cdf((S - med) / sd))
        bins.append({"x": float((edges[i] + edges[i + 1]) / 2), "d_km": float(10 ** ((edges[i] + edges[i + 1]) / 2)),
                     "n": int(len(v)), "med": med, "sd": sd, "trunc": q, "used": q < TRUNC_MAX})
    B = pd.DataFrame(bins)
    U = B[B.used]
    if len(U) < 3:
        raise SystemExit("잘리지 않은 거리 구간이 3개 미만 — E(d) 를 맞출 수 없음")
    # 구간 중앙값에 대한 가중 최소제곱 (가중치 = 표본 수). 식: med = P0 − 10·n·x
    w = U.n.to_numpy(float)
    A = np.c_[np.ones(len(U)), -10 * U.x.to_numpy()]
    coef = np.linalg.lstsq(A * np.sqrt(w)[:, None], U.med.to_numpy() * np.sqrt(w), rcond=None)[0]
    P0, n = float(coef[0]), float(coef[1])
    return {"P0": P0, "n": n, "S_dbm": S, "bins": B.to_dict("records"),
            "d_range_used_km": [float(U.d_km.min()), float(U.d_km.max())]}


def expected(d_km: np.ndarray, fit: dict) -> np.ndarray:
    return fit["P0"] - 10 * fit["n"] * np.log10(np.clip(d_km, 0.05, None))


# ── (8) median polish ─────────────────────────────────────────────
def _two_stage_median(v: pd.Series, grp: pd.Series, ship: pd.Series, min_ships: int) -> pd.Series:
    """그룹(격자·시간)별 값 = 배별로 먼저 묶은 중앙값들의 중앙값. 배 수 < min_ships 인 그룹은 0 (식별 안 됨)."""
    per = v.groupby([grp, ship]).median()
    g = per.groupby(level=0)
    out = g.median().where(g.size() >= min_ships, 0.0)
    return out


def median_polish(df: pd.DataFrame, max_iter: int = 100, tol: float = 0.05) -> tuple[pd.Series, pd.Series, pd.Series, dict]:
    r, ship, cell, tb = df.r, df.mmsi, df.cell, df.tbin
    a = pd.Series(0.0, index=ship.unique())
    b = pd.Series(0.0, index=cell.unique())
    c = pd.Series(0.0, index=tb.unique())
    it = 0
    for it in range(1, max_iter + 1):
        bv, cv = cell.map(b).to_numpy(), tb.map(c).to_numpy()
        a_new = (r - bv - cv).groupby(ship).median()
        av = ship.map(a_new).to_numpy()
        b_new = _two_stage_median(r - av - cv, cell, ship, CELL_MIN_SHIPS)
        bv = cell.map(b_new).to_numpy()
        c_new = _two_stage_median(r - av - bv, tb, ship, TBIN_MIN_SHIPS)
        # 중심 맞추기: b·c 의 (식별된 칸) 중앙값을 0 으로, 그만큼 a 로 옮긴다
        bm = float(b_new[b_new != 0].median()) if (b_new != 0).any() else 0.0
        cm = float(c_new[c_new != 0].median()) if (c_new != 0).any() else 0.0
        b_new = b_new.where(b_new == 0, b_new - bm)
        c_new = c_new.where(c_new == 0, c_new - cm)
        a_new = a_new + bm + cm
        ch = max(float((a_new - a.reindex(a_new.index).fillna(0)).abs().max()),
                 float((b_new - b.reindex(b_new.index).fillna(0)).abs().max()),
                 float((c_new - c.reindex(c_new.index).fillna(0)).abs().max()))
        a, b, c = a_new, b_new, c_new
        if ch < tol:
            break
    return a, b, c, {"iterations": it, "last_change_db": round(ch, 4)}


def detect_steps(c: pd.Series) -> list[dict]:
    """수신소 사건: 10분 시간 몫 c_t 가 STEP_DB 이상 바뀌고 다음 3구간 동안 되돌아오지 않는 곳."""
    s = c.sort_index()
    v = s.to_numpy()
    steps = []
    for i in range(1, len(v) - 3):
        jump = v[i] - v[i - 1]
        if abs(jump) >= STEP_DB and abs(np.median(v[i:i + 4]) - v[i - 1]) >= STEP_DB:
            steps.append({"time": str(s.index[i]), "jump_db": round(float(jump), 2)})
    # 붙어 있는 구간은 첫 것만
    out, last = [], None
    for st in steps:
        t = pd.Timestamp(st["time"])
        if last is None or t - last > pd.Timedelta("30min"):
            out.append(st)
        last = t
    return out


# ── (16) M.1371 Table 1 기대 보고 간격 (Class A) ─────────────────────
def nominal_interval_s(status: np.ndarray, sog: np.ndarray) -> np.ndarray:
    """ITU-R M.1371 Table 1 Class A. 정박(1)·계류(5) 이고 3 kn 이하 → 180 s, 0–14 kn 10 s, 14–23 kn 6 s, > 23 kn 2 s.
    침로 변경 중의 짧은 주기는 쓰지 않는다(기대를 낮게 잡는 쪽 → 손실을 덜 잡는다)."""
    sog = np.nan_to_num(sog, nan=0.0)
    out = np.where(sog > 23, 2.0, np.where(sog > 14, 6.0, 10.0))
    moored = np.isin(status, (1, 5)) & (sog <= 3)
    return np.where(moored, 180.0, out)


def load_status(mmsi: np.ndarray, t0, t1) -> pd.DataFrame | None:
    """DB(실해역) ais_msg_1·3 의 항해 상태 — 배·분 단위 최빈값. 읽기만 한다."""
    try:
        from aisint.envfile import load_env
        load_env()
        from aisint import dbenv
        con = dbenv.connect(dbenv.REAL)
    except Exception as e:  # noqa: BLE001
        print(f"  ⚠ 항해 상태를 DB 에서 못 읽음({type(e).__name__}) — 정박 판정 없이 속력만 씀")
        return None
    q = ("SELECT mmsi, date_trunc('minute', recv_time) AS m, mode() WITHIN GROUP (ORDER BY status) AS status "
         "FROM {t} WHERE recv_time BETWEEN %s AND %s GROUP BY 1, 2")
    parts = []
    with con:
        cur = con.cursor()
        for t in ("ais_msg_1", "ais_msg_3"):
            cur.execute(q.format(t=t), (t0, t1))
            parts.append(pd.DataFrame(cur.fetchall(), columns=["mmsi", "minute", "status"]))
    S = pd.concat(parts).groupby(["mmsi", "minute"]).status.agg(lambda s: s.mode().iat[0]).reset_index()
    S = S[S.mmsi.isin(mmsi)]
    S["minute"] = pd.to_datetime(S.minute)
    return S


# ── 본체 ──────────────────────────────────────────────────────────
def build(src: str, use_db: bool) -> dict:
    t_start = time.time()
    path = OUT / f"risk_map_{src}.parquet"
    cols = ["mmsi", "vsi_time", "frame", "msg_type", "vsi_slot", "channel", "rssi", "snr", "dist_site_km",
            "lat", "lon", "speed", "has_pos", "code_primary"]
    D = pd.read_parquet(path, columns=cols)
    D["vsi_time"] = pd.to_datetime(D.vsi_time)
    D["minute"] = D.vsi_time.dt.floor("min")
    print(f"[{src}] {len(D):,} 행 · {D.mmsi.nunique():,} 국")

    A = D[is_class_a(D) & D.has_pos.astype(bool) & D.rssi.notna() & D.dist_site_km.notna()].copy()
    print(f"  Class A 위치 보고 {len(A):,} 행 · {A.mmsi.nunique():,} 척")

    # (5)(6) 기대 세기 → (7) 잔차
    fit = fit_expected(A.dist_site_km.to_numpy(float), A.rssi.to_numpy(float))
    A["r"] = A.rssi - expected(A.dist_site_km.to_numpy(float), fit)
    print(f"  E(d) = {fit['P0']:.1f} − 10·{fit['n']:.2f}·log10(d)  (S = {fit['S_dbm']:.0f} dBm, "
          f"맞춤 거리 {fit['d_range_used_km'][0]:.1f}~{fit['d_range_used_km'][1]:.1f} km)")

    # 격자(수신소 기준 평면 근사) · 10분 구간
    lat0, lon0 = float(A.lat.median()), float(A.lon.median())
    gx = np.floor((A.lon - lon0) * 111.32 * math.cos(math.radians(lat0)) / CELL_KM).astype(int)
    gy = np.floor((A.lat - lat0) * 110.57 / CELL_KM).astype(int)
    A["cell"] = gx.astype(str) + "_" + gy.astype(str)
    A["tbin"] = A.vsi_time.dt.floor(TBIN)

    # (8) 분해
    a, b, c, conv = median_polish(A)
    A["eps"] = A.r - A.mmsi.map(a) - A.cell.map(b) - A.tbin.map(c)
    steps = detect_steps(c[c != 0])
    print(f"  median polish {conv['iterations']}회 수렴 · 수신소 사건 {len(steps)}건 {steps}")

    # ── 선박표 (9)~(11)
    g = A.groupby("mmsi")
    ships = pd.DataFrame({
        "n_rows": g.size(), "n_cells": g.cell.nunique(),
        "n_blocks": A.groupby("mmsi")[["cell", "tbin"]].apply(lambda x: len(x.drop_duplicates())),
        "sigma_eps": g.eps.apply(lambda e: 1.4826 * float(np.median(np.abs(e - np.median(e))))),
        "dist_km_med": g.dist_site_km.median(), "speed_med": g.speed.median(),
    })
    a_ref = float(a.reindex(ships.index[ships.n_cells >= SHIP_MIN_CELLS]).median())  # 전형 Class A 배 = 0 dB
    ships["a_db"] = a.reindex(ships.index) - a_ref
    ships["se_db"] = 1.253 * ships.sigma_eps / np.sqrt(ships.n_blocks.clip(lower=1))
    # (11) 시간별 지속성
    A["hour"] = A.vsi_time.dt.floor("h")
    A["ab"] = A.r - A.cell.map(b) - A.tbin.map(c) - a_ref
    H = A.groupby(["mmsi", "hour"]).ab.agg(["median", "size"])
    H_all = H.copy()      # 화면용(배 상세 시간별 띠) — 행 수가 적은 시간도 n 과 함께 남긴다
    H = H[H["size"] >= HOUR_MIN_ROWS]
    hr = H.groupby(level=0)["median"].agg(n_hours="size", weak_hours=lambda s: int((s < TX_BOUND_DB).sum()))
    ships = ships.join(hr)
    ships["weak_hour_frac"] = ships.weak_hours / ships.n_hours
    ships["persist"] = np.select(
        [ships.n_hours.fillna(0) < PERSIST_MIN_HOURS, ships.weak_hour_frac >= PERSIST_HI,
         ships.weak_hour_frac >= PERSIST_LO],
        ["판정 불가", "늘 약함", "간헐적 약함"], default="정상")

    # ── 격자표 (12)
    cg = A.assign(v=A.r - A.mmsi.map(a) - A.tbin.map(c)).groupby(["cell", "mmsi"]).v.median()
    cells = cg.groupby(level=0).agg(b_db="median", n_ships="size",
                                    sd=lambda s: 1.4826 * float(np.median(np.abs(s - np.median(s)))))
    cells["se_db"] = 1.253 * cells.sd / np.sqrt(cells.n_ships)
    cells["b_db"] = cells.b_db - float(cells.loc[cells.n_ships >= CELL_MIN_SHIPS, "b_db"].median())
    cells["identified"] = cells.n_ships >= CELL_MIN_SHIPS
    sL = sigma_L(CELL_KM * 1000)
    csig = cells.b_db.abs() >= SE_K * cells.se_db
    cells["level"] = np.select([~cells.identified, csig & (cells.b_db >= sL), csig & (cells.b_db <= -sL)],
                               ["판정 불가", "세게 들림", "약하게 들림"], default="보통")
    cc = A.groupby("cell")[["lat", "lon"]].median()
    cells = cells.join(cc)
    # 선박별 "지나간 해역" — 그 배가 지난 식별된 격자의 b 중앙값과 세게/약하게 들리는 격자 수(화면 카드용)
    # 화면용(배 상세 칸별 막대·항적 색) — 배 × 지나간 칸, 행 수 · 그 칸의 해역 몫
    ship_cells = (A.groupby(["mmsi", "cell"]).agg(n_rows=("r", "size"), t_first=("vsi_time", "min"))
                  .reset_index().join(cells[["b_db", "identified", "level", "n_ships", "lat", "lon"]], on="cell"))
    vis = A[["mmsi", "cell"]].drop_duplicates().join(cells[["b_db", "identified", "level"]], on="cell")
    vis = vis[vis.identified]
    gv = vis.groupby("mmsi")
    ships = ships.join(pd.DataFrame({"env_b_db": gv["b_db"].median(), "env_cells_known": gv.size(),
                                     "env_cells_strong": gv["level"].apply(lambda s: int((s == "세게 들림").sum())),
                                     "env_cells_weak": gv["level"].apply(lambda s: int((s == "약하게 들림").sum()))}))
    # (10) 송신 측 판정 — 식별: 서로 다른 격자 5칸 이상 또는 다른 배와 같이 지난(식별된) 격자 1칸 이상
    by_cells = ships.n_cells >= SHIP_MIN_CELLS
    by_shared = ships.env_cells_known.fillna(0) >= 1
    ships["identified"] = by_cells | by_shared
    ships["id_basis"] = np.select([by_cells, by_shared], ["격자 5칸 이상", "다른 배와 같은 칸"], default="")
    sig = ships.a_db.abs() >= SE_K * ships.se_db
    weak = sig & (ships.a_db <= TX_BOUND_DB)
    steady = ships.persist.isin(["늘 약함", "판정 불가"]) if TX_DROP_INTERMITTENT else pd.Series(True, index=ships.index)
    ships["tx_level"] = np.select(
        [~ships.identified, weak & steady, weak, sig & (ships.a_db >= -TX_BOUND_DB)],
        ["구분 불가", "약함", "약함(간헐)", "셈"], default="정상")

    # 배 카드 막대(2026-11-21) — 이 배 행의 잔차를 몫으로: (r − a_ref) = a + b + c + 나머지 (Tukey 덧셈 분해, 행 중앙값)
    #   r_rel = 전형 Class A 대비 이 배가 거리 예측보다 세게/약하게 들린 정도, b = 지난 칸의 해역 몫(격자표 b_db), c = 10분 수신소 공통 몫
    A["b_cell"] = A.cell.map(cells.b_db).fillna(0.0)
    A["c_t"] = A.tbin.map(c).fillna(0.0)
    gs = A.groupby("mmsi")
    ships["r_rel_db"] = gs.r.median() - a_ref
    ships["b_med_db"] = gs.b_cell.median()
    ships["c_med_db"] = gs.c_t.median()
    ships["rest_db"] = ships.r_rel_db - ships.a_db - ships.b_med_db - ships.c_med_db

    # ── 분 × 채널표 (14)(15)
    D["slots"] = D.msg_type.map(SLOT_COST).fillna(1).astype(int)
    D["nf"] = D.rssi - D.snr
    # 구간(수신소 사건 사이) 번호
    cuts = [pd.Timestamp(s["time"]) for s in steps]
    D["segment"] = np.searchsorted(np.array(cuts, dtype="datetime64[ns]"), D.minute.to_numpy(), side="right")
    M = D.groupby(["minute", "channel"]).agg(slots=("slots", "sum"), n_msgs=("slots", "size"),
                                              nf_dbm=("nf", "median"), segment=("segment", "first")).reset_index()
    M["load"] = M.slots / SLOTS_PER_FRAME
    # 기준 잡음 N0 = 같은 채널·같은 구간의 <b>직전 60분</b> N_t 중앙값 (지금 분 제외 — 실시간 계산 가능).
    # 구간 전체 하위 10 % 를 쓰면 실해역의 느린 잡음층 변화(06:00 −3 dB 등)를 "상승"으로 잘못 잡는다.
    M = M.sort_values(["channel", "minute"])
    base = []
    for (_, _), gg in M.groupby(["channel", "segment"], sort=False):
        s = gg.set_index("minute").nf_dbm
        b0 = s.rolling(NOISE_BASE_WIN, min_periods=10).median().shift(1)
        base.append(pd.Series(b0.to_numpy(), index=gg.index))
    M["nf0_dbm"] = pd.concat(base)
    M["dN_db"] = M.nf_dbm - M.nf0_dbm
    lin = 10 ** (M.nf_dbm / 10) - 10 ** (M.nf0_dbm / 10)
    M["interf_dbm"] = np.where(lin > 0, 10 * np.log10(lin.clip(lower=1e-30)), np.nan)

    # ── (16) 동시 수신 손실 (분 단위, 두 채널 합)
    status = load_status(A.mmsi.unique(), D.vsi_time.min(), D.vsi_time.max()) if use_db else None
    SM = A.groupby(["mmsi", "minute"]).agg(recv=("r", "size"), sog=("speed", "median")).reset_index()
    if status is not None:
        SM = SM.merge(status, on=["mmsi", "minute"], how="left")
        SM["status"] = SM.groupby("mmsi").status.transform(lambda s: s.ffill().bfill())
    else:
        SM["status"] = np.nan
    SM["expect"] = 60.0 / nominal_interval_s(SM.status.to_numpy(), SM.sog.to_numpy(float))
    # 배 세션 처음·끝 분은 뺀다(들어오고 나가는 중) — 10분 넘게 끊기면 새 세션
    SM = SM.sort_values(["mmsi", "minute"])
    gap = SM.groupby("mmsi").minute.diff() > pd.Timedelta("10min")
    SM["sess"] = gap.groupby(SM.mmsi).cumsum()
    first = SM.groupby(["mmsi", "sess"]).minute.transform("min") == SM.minute
    last = SM.groupby(["mmsi", "sess"]).minute.transform("max") == SM.minute
    # 받은 것이 0건인 분은 표에 없다 → 세션 안의 모든 분을 채운다
    full = []
    for (mm, ss), gg in SM[~first & ~last].groupby(["mmsi", "sess"]):
        if gg.empty:
            continue
        rng = pd.date_range(gg.minute.min(), gg.minute.max(), freq="min")
        f = gg.set_index("minute").reindex(rng)
        f["mmsi"], f["recv"] = mm, f.recv.fillna(0)
        f[["expect", "sog", "status"]] = f[["expect", "sog", "status"]].ffill()
        full.append(f.rename_axis("minute").reset_index())
    SM = pd.concat(full, ignore_index=True) if full else SM.iloc[0:0]
    dist = A.groupby("mmsi").dist_site_km.median()
    rate = SM.groupby("mmsi").recv.sum() / SM.groupby("mmsi").expect.sum()
    elig_ship = (dist <= LOSS_ELIG_KM) & (rate >= LOSS_ELIG_RATE)
    SM = SM[SM.mmsi.map(elig_ship).fillna(False).astype(bool) & (SM.expect >= LOSS_MIN_EXPECT)]
    SM["lost"] = (SM.recv / SM.expect) < LOSS_RATIO
    p0 = float(SM.lost.mean()) if len(SM) else float("nan")
    L = SM.groupby("minute").agg(n_elig=("lost", "size"), n_lost=("lost", "sum")).reset_index()
    L["loss_p"] = stats.binom.sf(L.n_lost - 1, L.n_elig, p0)
    L["multi_loss"] = (L.loss_p < P_ALPHA) & (L.n_elig >= LOSS_MIN_SHIPS)

    # 분 판정 (두 채널 중 나쁜 쪽)
    W = M.groupby("minute").agg(load_max=("load", "max"), dN_max=("dN_db", "max")).reset_index().merge(L, on="minute", how="left")
    W["multi_loss"] = W.multi_loss.fillna(False).astype(bool)
    cong = (W.load_max > LOAD_CONGEST) & W.multi_loss
    intf = (W.load_max <= LOAD_CONGEST) & (W.dN_max >= NOISE_RISE_DB) & W.multi_loss
    W["state"] = np.select([cong, intf, (W.dN_max >= NOISE_RISE_DB), W.multi_loss],
                           ["혼잡", "간섭 의심", "잡음만 상승", "원인 미상 손실"], default="정상")
    M = M.merge(W[["minute", "state", "n_elig", "n_lost", "loss_p", "multi_loss"]], on="minute", how="left")

    # ── (17) 배 ↔ 혼잡·간섭 시간대
    bad_min = set(W.minute[W.state.isin(["혼잡", "간섭 의심"])])
    q_all = len(bad_min) / max(len(W), 1)
    ab = D[is_class_a(D) & D.code_primary.notna() & (D.code_primary != "")]
    ov = ab.assign(hit=ab.minute.isin(bad_min)).groupby("mmsi").hit.agg(abn_rows="size", abn_in_bad="sum")
    ships = ships.join(ov)
    ships[["abn_rows", "abn_in_bad"]] = ships[["abn_rows", "abn_in_bad"]].fillna(0).astype(int)
    ships["overlap_p"] = np.where(ships.abn_rows > 0,
                                  stats.binom.sf(ships.abn_in_bad - 1, ships.abn_rows, q_all) if q_all > 0 else 1.0, np.nan)
    ships["overlap_bad_time"] = (ships.abn_in_bad > 0) & (ships.overlap_p < P_ALPHA)

    # ── 저장
    OUT.mkdir(parents=True, exist_ok=True)
    ships.reset_index().rename(columns={"index": "mmsi"}).to_parquet(OUT / f"signal_{src}_ships.parquet", index=False)
    cells.reset_index().to_parquet(OUT / f"signal_{src}_cells.parquet", index=False)
    # 배 상세 시각화용 (2026-11-21): 시간별 송신 측 값 a_h(행 수 n, n < HOUR_MIN_ROWS 는 화면에서 흐리게) · 지나간 칸
    sh_h = H_all.reset_index().rename(columns={"median": "a_h_db", "size": "n"})
    sh_h["level"] = np.select([sh_h.n < HOUR_MIN_ROWS, sh_h.a_h_db <= TX_BOUND_DB, sh_h.a_h_db >= -TX_BOUND_DB],
                              ["표본 적음", "약함", "셈"], default="정상")
    sh_h.to_parquet(OUT / f"signal_{src}_ship_hours.parquet", index=False)
    ship_cells.to_parquet(OUT / f"signal_{src}_ship_cells.parquet", index=False)
    M.to_parquet(OUT / f"signal_{src}_minutes.parquet", index=False)
    tvals = c.sort_index()
    meta = {
        "src": src, "built": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - t_start, 1),
        "rows": int(len(D)), "class_a_rows": int(len(A)), "class_a_ships": int(A.mmsi.nunique()),
        "expected_fit": {k: v for k, v in fit.items() if k != "bins"}, "expected_bins": fit["bins"],
        "polish": conv, "a_ref_db": a_ref, "station_steps": steps,
        "grid": {"lat0": lat0, "lon0": lon0, "cell_km": CELL_KM, "formula": "gx=floor((lon−lon0)·111.32·cos(lat0)/cell_km), gy=floor((lat−lat0)·110.57/cell_km), cell='gx_gy'"},
        "time_effect_10min": {str(k): round(float(v), 2) for k, v in tvals.items()},
        "sigma_L_db": round(sL, 2), "loss_p0": p0, "bad_time_share": q_all, "status_from_db": status is not None,
        "counts": {"tx_level": ships.tx_level.value_counts().to_dict(), "persist": ships.persist.value_counts().to_dict(),
                   "cell_level": cells.level.value_counts().to_dict(), "minute_state": W.state.value_counts().to_dict()},
        "constants": {k: v for k, v in globals().items() if k.isupper() and isinstance(v, (int, float, str))},
    }
    (OUT / f"signal_{src}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"  선박 {meta['counts']['tx_level']} · 지속성 {meta['counts']['persist']}")
    print(f"  격자 {meta['counts']['cell_level']} (σ_L {sL:.2f} dB)")
    print(f"  분 상태 {meta['counts']['minute_state']} · 손실 기준 p0 {p0:.3f} · 항해 상태 DB {meta['status_from_db']}")
    print(f"  저장 signal_{src}_*.parquet · {meta['seconds']} s")
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("src", nargs="?", default="real", help="risk_map_<src>.parquet 의 <src> (real·ds033 …)")
    ap.add_argument("--no-db", action="store_true", help="항해 상태를 DB 에서 읽지 않는다(속력만으로 기대 보고)")
    a = ap.parse_args()
    build(a.src, use_db=(not a.no_db) and a.src == "real")


if __name__ == "__main__":
    main()
