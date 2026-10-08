#!/usr/bin/env python3
"""위협 엔진 문턱(THRESHOLDS) 근거 감사 — "값마다 출처" + 정상/주입 배 분포의 갈림값 (2026-10-08 §3).

    ./venv/Scripts/python.exe scripts/datagen/audit_thresholds.py                 # 표·그림 → output/datagen/threshold_audit/
    ./venv/Scripts/python.exe scripts/datagen/audit_thresholds.py --no-sweep      # RI_DIST_BAD 문턱 조합 F1 비교는 건너뛴다

무엇을 하나
  1. THRESHOLDS 전 항목 표 — 값 · 출처 종류(규격 조항 / 데이터 측정 / 근거 없음) · 측정이면 어떤 데이터로 어떻게.
  2. 문턱마다 짝이 되는 feature 의 <b>배 단위</b> 분포 — ds_007·ds_008 정상 배(정답지 라벨 없음) vs 그 코드가 주입된 배,
     그리고 실해역 site 1 전 배(정답 없음·룰 양성 표시)를 겹쳐 그리고 두 분포가 갈라지는 값(정상 p99 ↔ 주입 p1)을 적는다.
     지금 값이 그 사이에 있으면 "유지", 아니면 "검토".
  3. RI_DIST_BAD 의 세 값(과속 배율 0.5 · 이동창 60 · 비율 0.5)은 위협 엔진 룰을 실제로 바꿔 돌려 F1 을 잰다 — ds_007·ds_008
     수신소 1 VDM 위치 보고 행, 정답 RI_TOO_FAST. 창 20/60/120 은 판정 지연(창의 절반 × 공칭 10 s)도 같이 적는다.
     Table 1 전체(항해 상태·변침) 반영 전/후도 같은 표에.

산출  output/datagen/threshold_audit/threshold_audit.json · <문턱>.png · 표는 stdout 에 마크다운으로(CHANGES 에 붙인다).
"""
from __future__ import annotations

import argparse
import datetime
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import ml_features as MF  # noqa: E402
from aisint.engines.threat import rules as R  # noqa: E402

OUT = ROOT / "output" / "datagen"
AUD = OUT / "threshold_audit"

# ── 1. 출처 표 — rules.py 의 주석·문서(DESIGN §5-4, RESULTS §13, 2026-09-30 CHANGES)에서 모은 것 ─────────
# kind: 규격 | 측정 | 근거없음 | 참고값 | 미사용   feature: 분포를 볼 feature(배 단위 통계)와 그 코드
SOURCES: dict[str, dict] = {
    "sync_unit": {"kind": "규격", "src": "ITU-R M.1371-6 §3.3.7.2.2 — 1 프레임 60 s = 2250 슬롯 → 1 s = 37.5 슬롯"},
    "sync_unit_tol": {"kind": "근거없음", "src": "주석은 '규격' 이라 하나 규격에 허용오차는 없다. 4 슬롯 ≈ 0.107 s. 아래 sync_mult_dev 분포로 본다",
                      "feature": ("sync_mult_dev", "SLOT_SYNC_OFFSET_DIST", "row", "le")},
    "slot_flood_per_frame": {"kind": "측정", "src": "규격 Rr 30(§4.2.1 Table 1 최단 2 s) → 실측 오탐을 줄여 50 (DESIGN §5-4)",
                             "feature": ("slots_in_frame", "SLOT_FLOOD", "max", "gt")},
    "timeout_window": {"kind": "근거없음", "src": "이동창 40건 — 문서에 근거 없음(TIMEOUT_DIST_BAD 신설 때 임의)"},
    "timeout_high_ratio": {"kind": "측정", "src": "RESULTS §13 라벨 수리 때 정한 값. 아래 timeout_hi_40 분포",
                           "feature": ("timeout_hi_40", "TIMEOUT_DIST_BAD", "min", "lt")},
    "interrogation_per_frame": {"kind": "측정", "src": "정상은 망 전체 프레임당 1회 남짓(rules.py 주석) — 아래 query_in_frame 분포",
                                "feature": ("query_in_frame", "INTERROGATION_FLOOD", "max", "gt")},
    "ghost_new_mmsi_per_frame": {"kind": "측정", "src": "실측 프레임당 새 MMSI 중앙 1·상위 25% 도 1(rules.py 주석) — 아래 birth_crowd 분포",
                                 "feature": ("birth_crowd", "GHOST_FLEET", "max", "gt")},
    "ghost_max_residency_min": {"kind": "측정", "src": "가짜 선박은 몇 분 떠 있다 사라진다 — 아래 residency_min 분포",
                                "feature": ("residency_min", "GHOST_FLEET", "max", "le")},
    "static_window": {"kind": "미사용", "src": "고정 송신기(옛 SPOOF_STATIC_TX) 창 — 현재 룰이 쓰지 않는다"},
    "static_rssi_std": {"kind": "미사용", "src": "위와 같음"},
    "teleport_knots": {"kind": "측정", "src": "배가 낼 수 없는 속도. 2026-09-30 CHANGES: 30 km/5분(360 km/h)은 놓쳐 60 kn. 아래 implied_kn 분포",
                       "feature": ("implied_kn", "SPOOF_TELEPORT", "max", "gt")},
    "kinematic_ratio": {"kind": "제외용", "src": "옛 spoof_position — 라벨이 아니라 ON_LAND 제외 집합에만 쓴다(2026-08-26)"},
    "spoof_jump_min": {"kind": "제외용", "src": "위와 같음"},
    "spoof_kin_ratio": {"kind": "제외용", "src": "위와 같음"},
    "sync_min_msgs": {"kind": "근거없음", "src": "동기 판정 최소 관측 20 — 문서에 근거 없음"},
    "sync_same_ratio": {"kind": "측정", "src": "RESULTS §13(정밀 99%). 아래 sync_mult_rate 분포",
                        "feature": ("sync_mult_rate", "SLOT_SYNC_OFFSET_DIST", "max", "ge")},
    "reselect_dev_rel": {"kind": "규격+측정", "src": "§A2-3.3.1.2 SI = ±0.1·NI → 0.22 는 그 2배(여유). RESULTS §13",
                         "feature": ("resel_dev_ni", "SLOT_RESELECT_OUT_OF_SI", "p90", "gt")},
    "reselect_dev_min": {"kind": "근거없음", "src": "절대 하한 30 슬롯 — 문서에 근거 없음"},
    "reselect_window": {"kind": "근거없음", "src": "t0 이동창 16건 — 문서에 근거 없음"},
    "reselect_rate": {"kind": "측정", "src": "RESULTS §13(정밀 87%). 아래 resel_hidev_rate 분포",
                      "feature": ("resel_hidev_rate", "SLOT_RESELECT_OUT_OF_SI", "max", "ge")},
    "land_ratio": {"kind": "측정", "src": "fix_v5 진짜 육지 배 최소 52%, 조작 좌표 배는 그보다 낮다(rules.py 주석). 아래 on_land_rate 분포",
                   "feature": ("on_land_rate", "ON_LAND", "max", "gt")},
    "ri_fast_factor": {"kind": "근거없음→측정(이 감사)", "src": "THRESHOLDS 주석 '데이터에서 잰 값' 이나 문서 어디에도 측정이 없다. §3 sweep",
                       "feature": ("ri_fast_rate_60", "RI_DIST_BAD", "max", "gt")},
    "ri_window": {"kind": "근거없음→측정(이 감사)", "src": "60건 = 공칭 10 s × 60 = 10분 창. §3 sweep(20/60/120)"},
    "ri_rate": {"kind": "근거없음→측정(이 감사)", "src": "창 안 과속 비율 0.5. §3 sweep"},
    "vdo_tol_s": {"kind": "측정", "src": "ds_006 진짜 송신 VDM↔VDO 최대 4 ms, 사칭 최소 24 ms(rules.py 주석). 아래 vdo_gap_ms 분포",
                  "feature": ("vdo_gap_ms", "SPOOF_BASE_STATION", "row", "gt")},
    "station_pos_km": {"kind": "근거없음", "src": "Msg 4 좌표 ↔ 화이트리스트 2 km — 문서에 근거 없음. 아래 station_pos_km 분포",
                       "feature": ("station_pos_km", "SPOOF_BASE_STATION", "row", "ge")},
    "m20_rare_share": {"kind": "측정", "src": "실해역 4310704 하루 18가지 배치 각 5% 안팎 → 1% 미만만 드문 배치(rules.py 주석)",
                       "feature": ("m20_layout_share", "SPOOF_BASE_STATION", "row", "lt")},
    "rssi_resid_db": {"kind": "측정", "src": "2026-09-30 CHANGES (위치 사칭 F1 창 비교). 아래 |rssi_resid_mean_24h| 분포",
                      "feature": ("rssi_resid_mean_24h", "SPOOF_POSITION_RSSI", "absmax", "ge")},
    "rssi_resid_se": {"kind": "통계", "src": "표준오차 2.5배 ≈ 양측 1.2% 유의 수준(행 σ≈10 dB, rssi.NOISE_STD_DB)"},
    "station_rssi_enabled": {"kind": "측정", "src": "실해역 3일치 문턱 4/6/8/10 dB 오탐 1,065/631/109/94행, ds_006 정답 0 → 끔(rules.py 주석)"},
    "station_rssi_min_n": {"kind": "근거없음", "src": "기지국 창 최소 25행 — pos_rssi_min_n 과 같은 값"},
    "station_rssi_window": {"kind": "근거없음", "src": "60분 — 꺼진 근거라 미측정"},
    "reservation_min_frames": {"kind": "근거없음", "src": "Msg 4 없는 Msg 20 ≥3 프레임 — 문서에 근거 없음. 아래 mmsi_m20_frames 분포",
                               "feature": ("mmsi_m20_frames", "UNAUTH_RESERVATION", "max", "ge")},
    "clone_km": {"kind": "근거없음", "src": "같은 프레임 두 극 20 km — 문서에 근거 없음. 아래 frame_pos_spread_km 분포",
                 "feature": ("frame_pos_spread_km", "SPOOF_CLONE", "max", "ge")},
    "clone_min_frames": {"kind": "측정", "src": "순간이동 출발·복귀는 떨어진 프레임 둘뿐(ds_007 실측, rules.py 주석). 아래 mmsi_split_run 분포",
                         "feature": ("mmsi_split_run", "SPOOF_CLONE", "max", "ge")},
    "teleport_km": {"kind": "생성기", "src": "생성기 C2 순간이동 거리 30~150 km(AnomalyInjector tpDistKm) 의 하한. 아래 step_km 분포",
                    "feature": ("step_km", "SPOOF_TELEPORT", "max", "ge")},
    "teleport_window_s": {"kind": "참고값", "src": "판정에 안 쓴다(rules.py 주석)"},
    "pos_rssi_window": {"kind": "측정", "src": "ds_007 F1: 60분 75.9 · 2h 78.2 · 4h 83.0 · 24h 85.7 (rules.py 주석)"},
    "pos_rssi_min_n": {"kind": "근거없음", "src": "창 안 최소 25행 — 문서에 근거 없음"},
    "static_callsign_min": {"kind": "결정적", "src": "국적 모순 호출부호 1건이면 모순(정의)"},
    "static_change_window": {"kind": "근거없음", "src": "24시간 칸 — 문서에 근거 없음"},
    "static_distinct_min": {"kind": "측정", "src": "실해역 3일치 한 필드 최대 3가지 → 4(rules.py 주석). 아래 static_*_n 분포",
                            "feature": ("static_dest_n", "SPOOF_STATIC_DATA", "max", "ge")},
    "ch_fail_frames": {"kind": "측정", "src": "ds_006 F1 최대, 4 는 실해역 240척(rules.py 주석). 아래 single_ch_run 분포",
                       "feature": ("single_ch_run", "CH_ALTERNATION_FAIL", "max", "ge")},
    "ch_fail_min_reports": {"kind": "근거없음", "src": "프레임당 최소 보고 1 — 사실상 꺼진 값"},
    "asm_rssi_window": {"kind": "측정", "src": "ds_007 F1 1h 55.8 · 24h 73.0(rules.py 주석)"},
    "asm_rssi_db": {"kind": "측정", "src": "ds_007 F1 4 dB 73.0 · 6 dB 89.0 · 8 dB 85.4; 생성기 보장 ≥8 dB 안쪽(rules.py 주석)"},
    "asm_rssi_se": {"kind": "통계", "src": "rssi_resid_se 와 같다"},
    "asm_rssi_min_n": {"kind": "근거없음", "src": "25행 — pos_rssi_min_n 과 같은 값"},
    "asm_pos_tol": {"kind": "측정", "src": "10분이면 이동 거리 오차(rules.py 주석) → 2분"},
    "ri_table1_status": {"kind": "규격", "src": "M.1371-6 Table 1 정박·계류 ≤3 kn 3분 (2026-10-08 §4-1)"},
    "ri_table1_turning": {"kind": "규격", "src": "M.1371-6 Table 1 변침 3⅓·2 s (2026-10-08 §4-1)"},
}


def per_ship(T: pd.DataFrame, feat: str, how: str) -> pd.Series:
    x = T[feat].astype(float)
    if feat in MF.LOG1P:
        x = np.expm1(x)
    if how == "row":
        return x.dropna()
    g = x.groupby(T.mmsi)
    if how == "max":
        return g.max().dropna()
    if how == "min":
        return g.min().dropna()
    if how == "p90":
        return g.quantile(0.9).dropna()
    if how == "absmax":
        return g.apply(lambda s: s.abs().max()).dropna()
    raise ValueError(how)


def q(s: pd.Series) -> dict:
    if len(s) == 0:
        return {"n": 0}
    qs = s.quantile([0.01, 0.1, 0.5, 0.9, 0.99])
    return {"n": int(len(s)), "min": float(s.min()), "p1": float(qs[0.01]), "p10": float(qs[0.1]),
            "p50": float(qs[0.5]), "p90": float(qs[0.9]), "p99": float(qs[0.99]), "max": float(s.max())}


def gap_verdict(normal: pd.Series, bad: pd.Series, value: float, direction: str) -> dict:
    """정상 분포 끝(p99 또는 p1)과 주입 분포 끝(p1 또는 p99) 사이에 지금 값이 있나.
    direction gt/ge: 값보다 크면 위반 → 정상 p99 < value ≤ 주입 p1 이 이상적. lt/le: 반대."""
    if len(normal) == 0 or len(bad) == 0:
        return {"verdict": "측정 불가", "lo": None, "hi": None}
    if direction in ("gt", "ge"):
        lo, hi = float(normal.quantile(0.99)), float(bad.quantile(0.01))
        inside = lo <= value <= hi if lo <= hi else None
    else:
        lo, hi = float(bad.quantile(0.99)), float(normal.quantile(0.01))
        inside = lo <= value <= hi if lo <= hi else None
    if inside is None:
        v = "두 분포가 겹친다(갈림값 없음) — 룰 F1 로 판단"
    elif inside:
        v = "유지 — 갈림 구간 안"
    else:
        v = "검토 — 갈림 구간 밖"
    return {"verdict": v, "gap_lo": lo, "gap_hi": hi, "value": value, "overlap": lo > hi}


def plot(key: str, feat: str, series: dict, value: float, direction: str, unit: str = "") -> Path | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    allv = pd.concat([s for s in series.values() if len(s)])
    if allv.empty:
        return None
    lo, hi = float(allv.quantile(0.001)), float(allv.quantile(0.999))
    if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo:
        lo, hi = float(allv.min()), float(allv.max() + 1e-9)
    edges = np.linspace(lo, hi, 60)
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    colors = {"ds 정상 배": "#5b8def", "ds 주입 배": "#e5533d", "실해역 전 배": "#8a8a8a", "실해역 룰 양성 배": "#f2a93b"}
    for name, s in series.items():
        if len(s):
            ax.hist(s.clip(lo, hi), bins=edges, alpha=0.45, density=True, label=f"{name} (n={len(s)})",
                    color=colors.get(name))
    ax.axvline(value, color="black", ls="--", lw=1.2, label=f"지금 값 {value:g}")
    ax.set_title(f"{key} = {value:g}  ← {feat} ({'크면' if direction in ('gt', 'ge') else '작으면'} 위반)")
    ax.set_xlabel(f"{feat} {unit}")
    ax.set_ylabel("밀도")
    ax.legend(fontsize=8)
    fig.tight_layout()
    p = AUD / f"{key}.png"
    fig.savefig(p, dpi=110)
    plt.close(fig)
    return p


def load_tables(names: list[str]) -> tuple[pd.DataFrame, pd.DataFrame | None]:
    parts = []
    for n in names:
        f = OUT / f"ml_table_{n}.parquet"
        if f.exists():
            t = pd.read_parquet(f)
            t["run"] = n
            parts.append(t)
    if not parts:
        raise SystemExit("ds 표가 없다 — build_ml_table.py --name ds007/ds008 먼저")
    ds = pd.concat(parts, ignore_index=True)
    f = OUT / "ml_table_real.parquet"
    real = pd.read_parquet(f) if f.exists() else None
    return ds, real


def ri_sweep(runs: list[tuple[str, str, str, str]], out: dict) -> None:
    """RI_DIST_BAD 문턱 조합 — 위협 엔진 룰 자체를 돌려 F1. 판정 표(status 포함)는 build_ml_table.load_window 로."""
    import build_ml_table as B
    rows = []
    for name, truth, since, until in runs:
        cache = AUD / f"_threat_df_{name}.parquet"
        if cache.exists():
            df = pd.read_parquet(cache)
            df["vsi_time"] = pd.to_datetime(df.vsi_time); df["frame"] = pd.to_datetime(df.frame)
        else:
            df, _ = B.load_window(since, until)
            df.to_parquet(cache, index=False)
        site1 = (df.site_id == 1) & (df.sentence_type.fillna("VDM") == "VDM") & df.msg_type.isin((1, 2, 3))
        V = df[site1]
        y = B.truth_labels(V, truth)["y_truth__RI_TOO_FAST"].to_numpy().astype(bool)
        t = dict(R.THRESHOLDS)
        ghost = R.ghost_fleet(df, t)
        flood_rows = R._flood_frame(df, t)
        ghost_mmsi = set(df.mmsi[ghost])
        n_ships = V.loc[y, "mmsi"].nunique()
        combos = [(f, w, r, st, tn) for st, tn in ((False, False), (True, True))
                  for f in (0.5,) for w in (60,) for r in (0.5,)]
        combos += [(f, w, r, True, True) for f in (0.4, 0.5, 0.6, 0.7) for w in (20, 60, 120) for r in (0.3, 0.5, 0.7)]
        seen = set()
        for f, w, r, st, tn in combos:
            if (f, w, r, st, tn) in seen:
                continue
            seen.add((f, w, r, st, tn))
            thr = {**t, "ri_fast_factor": f, "ri_window": w, "ri_rate": r, "ri_table1_status": st, "ri_table1_turning": tn}
            t0 = time.time()
            pred = R.ri_dist_bad(df, thr, exclude_mmsi=ghost_mmsi, drop=flood_rows).loc[V.index].to_numpy()
            tp = int((pred & y).sum()); fp = int((pred & ~y).sum()); fn = int((~pred & y).sum())
            f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None
            rows.append({"run": name, "factor": f, "window": w, "rate": r, "table1_status": st, "table1_turning": tn,
                         "n_true": int(y.sum()), "n_true_ships": int(n_ships), "n_pred": int(pred.sum()),
                         "tp": tp, "fp": fp, "fn": fn, "precision": tp / (tp + fp) if tp + fp else None,
                         "recall": tp / (tp + fn) if tp + fn else None, "f1": f1,
                         "fp_ships": int(V.loc[pred & ~y, "mmsi"].nunique()),
                         "delay_s_nominal10": w / 2 * 10, "seconds": round(time.time() - t0, 1)})
            print(f"  {name} factor {f:.1f} window {w:>3} rate {r:.1f} status {int(st)} turning {int(tn)}  "
                  f"F1 {(f1 or 0) * 100:5.1f}  P {(rows[-1]['precision'] or 0) * 100:5.1f} R {(rows[-1]['recall'] or 0) * 100:5.1f}  "
                  f"오탐 배 {rows[-1]['fp_ships']}")
    out["ri_sweep"] = rows


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tables", default="ds007,ds008")
    ap.add_argument("--no-sweep", action="store_true")
    ap.add_argument("--no-plots", action="store_true")
    a = ap.parse_args()
    AUD.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    ds, real = load_tables(a.tables.split(","))
    lab = ds.truth_msg.fillna("")
    bad_any = set(ds.loc[lab != "", "mmsi"])
    ds_normal = ds[~ds.mmsi.isin(bad_any)]
    print(f"ds 표 {len(ds):,}행 · 배 {ds.mmsi.nunique()} (정상 배 {ds_normal.mmsi.nunique()}) · 실해역 "
          f"{len(real):,}행 · 배 {real.mmsi.nunique()}" if real is not None else f"ds 표 {len(ds):,}행 · 실해역 표 없음")

    out = {"created": datetime.datetime.now().isoformat(timespec="seconds"), "tables": a.tables,
           "thresholds": {}, "ri_sweep": None}
    md = ["| 문턱 | 값 | 출처 종류 | 근거·측정 | feature(배 통계) | ds 정상 배 p50/p99 | ds 주입 배 p1/p50 | 실해역 p50/p99 | 갈림 구간 | 판단 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for key, val in R.THRESHOLDS.items():
        src = SOURCES.get(key, {"kind": "근거없음", "src": "(출처 표에 없음)"})
        rec = {"value": val, "kind": src["kind"], "source": src["src"]}
        fcell = ncell = bcell = rcell = gcell = verdict = "–"
        if "feature" in src and isinstance(val, (int, float)) and not isinstance(val, bool):
            feat, code, how, direction = src["feature"]
            crit = MF.TRUTH_CRITERION.get(code, code)
            if feat in ds.columns:
                bad_ships = set(ds.loc[lab.str.contains(rf"(?:^|\|){crit}(?:\||$)", regex=True), "mmsi"])
                nrm = per_ship(ds_normal, feat, how)
                bd = per_ship(ds[ds.mmsi.isin(bad_ships)], feat, how)
                series = {"ds 정상 배": nrm, "ds 주입 배": bd}
                rl = pd.Series(dtype=float)
                if real is not None and feat in real.columns:
                    rl = per_ship(real, feat, how)
                    rpos = set(real.loc[real.get(f"y_rule__{code}", pd.Series(0, index=real.index)) > 0, "mmsi"]) if f"y_rule__{code}" in real.columns else set()
                    series["실해역 전 배"] = rl
                    if rpos:
                        series["실해역 룰 양성 배"] = per_ship(real[real.mmsi.isin(rpos)], feat, how)
                g = gap_verdict(nrm, bd, float(val), direction)
                rec.update(feature=feat, code=code, stat=how, direction=direction,
                           ds_normal=q(nrm), ds_bad=q(bd), real=q(rl), gap=g)
                if not a.no_plots:
                    p = plot(key, feat, series, float(val), direction)
                    rec["plot"] = str(p.relative_to(ROOT)) if p else None
                f3 = lambda v: f"{v:.3g}"
                fcell = f"`{feat}` {how}"
                ncell = f"{f3(rec['ds_normal']['p50'])} / {f3(rec['ds_normal']['p99'])}" if rec["ds_normal"].get("n") else "–"
                bcell = f"{f3(rec['ds_bad']['p1'])} / {f3(rec['ds_bad']['p50'])}" if rec["ds_bad"].get("n") else "정답 배 없음"
                rcell = f"{f3(rec['real']['p50'])} / {f3(rec['real']['p99'])}" if rec["real"].get("n") else "–"
                gcell = (f"{f3(g['gap_lo'])} ~ {f3(g['gap_hi'])}" if g.get("gap_lo") is not None else "–")
                verdict = g["verdict"]
            else:
                fcell = f"`{feat}` (표에 없음 — 28코드 표로 다시)"
        out["thresholds"][key] = rec
        md.append(f"| `{key}` | {val} | {src['kind']} | {src['src']} | {fcell} | {ncell} | {bcell} | {rcell} | {gcell} | {verdict} |")
    print("\n".join(md))

    # ── RI_DIST_BAD 전용: Table 1 공칭(항해 상태·변침) 기준 "과속 비율" 의 배 단위 분포 — 룰과 같은 식
    #    (배율 f 미만 간격 비율의 60건 중심창, 배마다 최댓값). 정상 배 ↔ RI_TOO_FAST 주입 배 ↔ 실해역 전 배.
    if "nominal_ratio_t1" in ds.columns:
        def fast_rate_max(T: pd.DataFrame, factor: float, window: int = 60) -> pd.Series:
            P = T[T.mt_pos == 1].sort_values(["mmsi", "vsi_time"], kind="stable")
            r = P.nominal_ratio_t1.astype(float)
            fast = pd.Series(np.where(r.notna(), (r < factor).astype(float), np.nan), index=P.index)
            roll = fast.groupby(P.mmsi).transform(lambda x: x.rolling(window, min_periods=window // 2, center=True).mean())
            return roll.groupby(P.mmsi).max().dropna()
        crit = MF.TRUTH_CRITERION["RI_DIST_BAD"]
        bad_ships = set(ds.loc[lab.str.contains(rf"(?:^|\|){crit}(?:\||$)", regex=True), "mmsi"])
        ri = {}
        for factor in (0.4, 0.5, 0.6, 0.7):
            nrm = fast_rate_max(ds_normal, factor)
            bd = fast_rate_max(ds[ds.mmsi.isin(bad_ships)], factor)
            rl = fast_rate_max(real, factor) if real is not None and "nominal_ratio_t1" in real.columns else pd.Series(dtype=float)
            g = gap_verdict(nrm, bd, R.THRESHOLDS["ri_rate"], "gt")
            ri[f"{factor:g}"] = {"ds_normal": q(nrm), "ds_bad": q(bd), "real": q(rl), "gap_for_rate": g,
                                 "real_ships_over_rate": {str(rt): int((rl > rt).sum()) for rt in (0.3, 0.5, 0.7)} if len(rl) else None,
                                 "normal_ships_over_rate": {str(rt): int((nrm > rt).sum()) for rt in (0.3, 0.5, 0.7)},
                                 "bad_ships_under_rate": {str(rt): int((bd <= rt).sum()) for rt in (0.3, 0.5, 0.7)}}
            if not a.no_plots:
                pth = plot(f"ri_fast_rate_t1_f{factor:g}", f"과속 비율(간격 < 공칭×{factor:g}, 60건 창 최댓값)",
                           {"ds 정상 배": nrm, "ds 주입 배": bd, "실해역 전 배": rl}, R.THRESHOLDS["ri_rate"], "gt")
                ri[f"{factor:g}"]["plot"] = str(pth.relative_to(ROOT)) if pth else None
        out["ri_fast_rate_t1"] = ri
        print("\nRI_DIST_BAD — Table 1 공칭 기준 과속 비율(60건 창 최댓값)의 배 분포")
        print("| 배율 | ds 정상 배 p50 / p90 / p99 / max | 주입 배 min / p1 / p10 / p50 | 실해역 p50 / p90 / p99 | 비율 0.3/0.5/0.7 넘는 정상 배 | 비율 이하 주입 배 | 실해역 넘는 배 |")
        print("|---|---|---|---|---|---|---|")
        for k, v in ri.items():
            n, b, r_ = v["ds_normal"], v["ds_bad"], v["real"]
            f3 = lambda x: f"{x:.2f}"
            print(f"| {k} | {f3(n['p50'])} / {f3(n['p90'])} / {f3(n['p99'])} / {f3(n['max'])} | {f3(b['min'])} / {f3(b['p1'])} / {f3(b['p10'])} / {f3(b['p50'])} | "
                  + (f"{f3(r_['p50'])} / {f3(r_['p90'])} / {f3(r_['p99'])}" if r_.get('n') else '–')
                  + f" | {v['normal_ships_over_rate']} | {v['bad_ships_under_rate']} | {v['real_ships_over_rate']} |")
    else:
        print("\n(nominal_ratio_t1 이 표에 없다 — 28코드 표로 다시 만들면 RI_DIST_BAD 배 분포가 나온다)")

    if not a.no_sweep:
        print("\nRI_DIST_BAD 문턱 sweep (룰 실행, 정답 RI_TOO_FAST, 수신소 1 VDM 위치 보고 행)")
        ri_sweep([("ds007", "ds_007", "2020-03-12 09:00", "2020-03-13 09:00"),
                  ("ds008", "ds_008", "2020-03-13 09:00", "2020-03-14 09:00")], out)
        sw = pd.DataFrame(out["ri_sweep"])
        piv = sw.groupby(["factor", "window", "rate", "table1_status", "table1_turning"]).agg(
            f1_ds007=("f1", lambda s: s.iloc[0]), f1_ds008=("f1", lambda s: s.iloc[-1]),
            fp_ships=("fp_ships", "sum"), delay=("delay_s_nominal10", "first")).reset_index()
        piv["f1_mean"] = piv[["f1_ds007", "f1_ds008"]].mean(axis=1)
        out["ri_sweep_summary"] = piv.to_dict(orient="records")
        print("\n| 과속 배율 | 창(건) | 비율 | Table1 상태 | 변침 | F1 ds_007 | F1 ds_008 | 평균 | 오탐 배(합) | 판정 지연(공칭 10 s) |")
        print("|---|---|---|---|---|---|---|---|---|---|")
        for r in piv.sort_values("f1_mean", ascending=False).itertuples(index=False):
            print(f"| {r.factor:g} | {r.window} | {r.rate:g} | {int(r.table1_status)} | {int(r.table1_turning)} | "
                  f"{(r.f1_ds007 or 0) * 100:.1f} | {(r.f1_ds008 or 0) * 100:.1f} | {r.f1_mean * 100:.1f} | {r.fp_ships} | {r.delay:g} s |")

    if a.no_sweep and (AUD / "threshold_audit.json").exists():      # 이전 sweep 결과는 보존
        try:
            old = json.loads((AUD / "threshold_audit.json").read_text(encoding="utf-8"))
            out["ri_sweep"], out["ri_sweep_summary"] = old.get("ri_sweep"), old.get("ri_sweep_summary")
        except (OSError, ValueError):
            pass
    (AUD / "threshold_audit.json").write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\n저장 {AUD / 'threshold_audit.json'} · 그림 {len(list(AUD.glob('*.png')))}장 · {time.time() - t0:.0f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
