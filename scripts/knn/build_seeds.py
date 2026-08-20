"""Phase 0 — 생성기(integrity_msg_generator)용 시드 산출기.

df.parquet(실측) → 시드 항적 JSONL + RSSI 캘리브레이션 + 바다 풀/마스크.
설계: ../integrity_msg_generator/docs/DATA_GEN_DESIGN.md  (§4-1·§5·§6-1·§7-9)

산출물 (output/seeds/):
  busan_tracks.jsonl   : site 1/2 전 선박 항적 (정상 재생 시드)
  busan_moving.jsonl   : 위 중 이동(1~60kn) 구간 비중 큰 선박 (스푸핑 base_seed)
  yeosu_tracks.jsonl   : site 7/8 (Phase 3 해안국·다양성용)
  rssi_fit.json        : site별 거리↔RSSI/SNR 회귀 상수 (log-distance)
  sea_pool.parquet     : 실측 유효좌표 전체 (조작 위치를 바다에서 뽑기 위한 풀)
  sea_mask.json        : 관측좌표 격자 마스크 (새 좌표 바다 판별 O(1))
"""
from __future__ import annotations
import json
from pathlib import Path

import numpy as np
import pandas as pd

ML = Path(__file__).resolve().parents[2] / "output" / "shared" / "df.parquet"
OUT = Path(__file__).resolve().parents[2] / "output" / "knn" / "seeds"

# 시드 waypoint 압축 스키마 — 키 반복 제거 위해 열-배열 방식.
# slot/to/sub/ch 는 실측 comm state (생성기가 복사만 → SOTDMA 시뮬 불필요).
#   ch: 0=A, 1=B  |  slot/to/sub 결측은 -1 (comm state 없음)
WP_COLS = ["t", "lat", "lon", "sog", "cog", "hdg", "st", "site", "rssi", "snr",
           "slot", "to", "sub", "ch"]
CELL_DEG = 0.005          # ≈ 500 m 격자 (바다 마스크)
MOVE_LO, MOVE_HI = 1.0, 60.0


def split_of(mmsi: int) -> str:
    """MMSI 단위 분할 (불변규칙). 같은 배는 항상 같은 split."""
    h = int(mmsi) % 100
    return "train" if h < 70 else ("valid" if h < 85 else "test")


def load_valid() -> pd.DataFrame:
    cols = ["mmsi", "vsi_time", "lat", "lon", "speed", "course", "heading",
            "status", "site_id", "channel", "vsi_rssi", "vsi_snr", "dist_km",
            "vsi_slot", "slot_timeout", "sub_message"]
    df = pd.read_parquet(ML, columns=cols)
    df = df[df["lat"].between(-90, 90) & df["lon"].between(-180, 180)]
    df = df[(df["lat"] != 91) & (df["lon"] != 181)]   # 위치없음 마커 제외
    return df


def write_tracks(df: pd.DataFrame, path: Path, moving_only: bool = False) -> dict:
    """선박별 항적 JSONL 작성. moving_only=True 면 이동 비중 큰 선박만."""
    n_ves = n_wp = 0
    with path.open("w") as f:
        for mmsi, g in df.groupby("mmsi", sort=False):
            g = g.sort_values("vsi_time")
            # 같은 송신(동일 시각) 다중국 수신 → 위치 궤적은 시각 기준 dedup
            g = g.drop_duplicates(subset="vsi_time", keep="first")
            if len(g) < 2:
                continue
            if moving_only:
                mov = g["speed"].between(MOVE_LO, MOVE_HI).mean()
                if mov < 0.3:          # 이동 구간 30% 미만이면 스푸핑 base 부적합
                    continue
            epoch = g["vsi_time"].astype("int64") / 1e9
            ch = g["channel"].map({"A": 0, "B": 1}).fillna(-1)
            wp = np.column_stack([
                epoch.round(2),
                g["lat"].round(6), g["lon"].round(6),
                g["speed"].round(1), g["course"].round(1), g["heading"].round(0),
                g["status"].fillna(15).round(0),
                g["site_id"].round(0),
                g["vsi_rssi"].round(1), g["vsi_snr"].round(1),
                g["vsi_slot"].fillna(-1).round(0),
                g["slot_timeout"].fillna(-1).round(0),
                g["sub_message"].fillna(-1).round(0),
                ch.round(0),
            ]).tolist()
            rec = {
                "mmsi": int(mmsi),
                "vessel_class": "A",
                "nav_status_mode": int(g["status"].mode().iloc[0])
                    if g["status"].notna().any() else 15,
                "split": split_of(mmsi),
                "rx_sites": sorted(int(s) for s in g["site_id"].dropna().unique()),
                "t0": g["vsi_time"].iloc[0].isoformat() + "Z",
                "wp_cols": WP_COLS,
                "wp": wp,
            }
            f.write(json.dumps(rec, separators=(",", ":")) + "\n")
            n_ves += 1
            n_wp += len(wp)
    return {"file": path.name, "vessels": n_ves, "waypoints": n_wp}


def fit_rssi(df: pd.DataFrame) -> dict:
    """site별 log-distance 회귀: y = a·log10(d_m) + b, sigma=잔차 std."""
    out = {"model": "rssi = rssi_1km - 10*n*log10(d_km) ; noise ~ N(0, sigma)",
           "per_site": {}}
    for site, g in df.groupby("site_id"):
        g = g.dropna(subset=["dist_km"])
        g = g[g["dist_km"] > 0.05]
        rec = {}
        # RSSI
        r = g[g["vsi_rssi"] > -115]
        if len(r) > 100:
            x = np.log10(r["dist_km"] * 1000.0)
            a, b = np.polyfit(x, r["vsi_rssi"], 1)
            sig = float((r["vsi_rssi"] - (a * x + b)).std())
            rec.update(
                path_loss_exp=round(-a / 10.0, 3),
                rssi_1km=round(float(a * np.log10(1000.0) + b), 2),
                rssi_intercept_1m=round(float(b), 2),
                sigma=round(sig, 2),
                rssi_median=round(float(r["vsi_rssi"].median()), 1),
                rssi_iqr=[round(float(r["vsi_rssi"].quantile(.25)), 1),
                          round(float(r["vsi_rssi"].quantile(.75)), 1)],
            )
        # SNR (거리 회귀 + 분포)
        s = g.dropna(subset=["vsi_snr"])
        if len(s) > 100:
            xs = np.log10(s["dist_km"] * 1000.0)
            a2, b2 = np.polyfit(xs, s["vsi_snr"], 1)
            sig2 = float((s["vsi_snr"] - (a2 * xs + b2)).std())
            rec.update(
                snr_slope_per_decade=round(float(a2), 2),
                snr_1km=round(float(a2 * np.log10(1000.0) + b2), 2),
                snr_sigma=round(sig2, 2),
                snr_median=round(float(s["vsi_snr"].median()), 1),
                snr_iqr=[round(float(s["vsi_snr"].quantile(.25)), 1),
                         round(float(s["vsi_snr"].quantile(.75)), 1)],
            )
        rec["n"] = int(len(g))
        out["per_site"][str(int(site))] = rec
    return out


def build_sea(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    pool = df[["lat", "lon", "vsi_time", "site_id"]].copy()
    lat0, lon0 = float(df["lat"].min()), float(df["lon"].min())
    r = ((df["lat"] - lat0) / CELL_DEG).astype(int)
    c = ((df["lon"] - lon0) / CELL_DEG).astype(int)
    cells = sorted(set(f"{a},{b}" for a, b in zip(r, c)))
    mask = {"cell_deg": CELL_DEG, "lat0": round(lat0, 6), "lon0": round(lon0, 6),
            "n_cells": len(cells), "cells": cells}
    return pool, mask


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    print(f"[load] {ML}")
    df = load_valid()
    print(f"[load] 유효위치 msg={len(df):,}  선박={df['mmsi'].nunique():,}")

    bs = df[df["site_id"].isin([1, 2])]
    ys = df[df["site_id"].isin([7, 8])]

    summary = {"tracks": []}
    print("[tracks] busan_tracks …")
    summary["tracks"].append(write_tracks(bs, OUT / "busan_tracks.jsonl"))
    print("[tracks] busan_moving …")
    summary["tracks"].append(write_tracks(bs, OUT / "busan_moving.jsonl", moving_only=True))
    print("[tracks] yeosu_tracks …")
    summary["tracks"].append(write_tracks(ys, OUT / "yeosu_tracks.jsonl"))

    print("[rssi] 캘리브레이션 …")
    fit = fit_rssi(df)
    (OUT / "rssi_fit.json").write_text(json.dumps(fit, indent=2, ensure_ascii=False))

    print("[sea] 바다 풀·마스크 …")
    pool, mask = build_sea(df)
    pool.to_parquet(OUT / "sea_pool.parquet")
    (OUT / "sea_mask.json").write_text(json.dumps(mask, ensure_ascii=False))
    summary["sea_pool_points"] = int(len(pool))
    summary["sea_mask_cells"] = mask["n_cells"]

    (OUT / "SUMMARY.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print("\n=== 산출 요약 ===")
    for t in summary["tracks"]:
        print(f"  {t['file']:20s} 선박 {t['vessels']:>4}  waypoint {t['waypoints']:>9,}")
    print(f"  sea_pool.parquet     점 {summary['sea_pool_points']:>9,}")
    print(f"  sea_mask.json        셀 {summary['sea_mask_cells']:>9,}")
    print(f"  rssi_fit.json        site {list(fit['per_site'].keys())}")
    print(f"\n[out] {OUT}")


if __name__ == "__main__":
    main()
