#!/usr/bin/env python3
"""지도용 표 — ml_table + 예측(G·R) + 위치(DB 메시지 표 조인) + 룰 판정 + 세기·잔차 (2026-10-08 지시서 §1 (c)).

    ./venv/Scripts/python.exe scripts/datagen/build_risk_map.py --dataset ds_008
    ./venv/Scripts/python.exe scripts/datagen/build_risk_map.py --dataset real

무엇을 하나
  행 = ml_table 의 행(수신소 1 VDM 1건) 그대로. 거기에
    위치   lat·lon — DB 메시지 표에서 <b>표를 만든 것과 같은 조회</b>(engines/threat/data._build_sql)로
           같은 키(site_id·mmsi·msg_type·vsi_time·vsi_slot·channel)에 붙인다. 위치가 없는 메시지(Msg 5·20·
           질의 등)는 lat·lon 이 비고 `has_pos=False` — 지도에서는 빠지고 표에는 남는다.
    세기   rssi·snr·rssi_resid·dist_site_km — ml_table 의 feature 그대로(dist 는 log1p 를 되돌린 km).
    판정   y_rule__* (룰), y_truth__* (ds_008 만), xgb_{G,R}__*·xgb_p_{G,R}__*, knn_{G,R}__*·knn_p_{G,R}__*,
           knn_unknown_{G,R} — predict_ml.py 산출물(pred_<x>_<v>.parquet).
  격자 칸 id 는 넣지 않는다 — 격자 크기가 화면에서 바뀌므로 서버(/api/risk_map)가 요청 때 계산한다.

산출  output/datagen/risk_map_<x>.parquet + .meta.json (구간·행·선박·위치 조인율·예측 버전·커밋)
"""
from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from aisint import dbenv  # noqa: E402
from aisint.engines.threat import rules as R  # noqa: E402

OUT = ROOT / "output" / "datagen"
DATASETS = {"ds_008": {"key": "ds008", "db": dbenv.DATAGEN}, "real": {"key": "real", "db": dbenv.REAL}}
KEY = ["site_id", "mmsi", "msg_type", "vsi_time", "vsi_slot", "channel"]
POS_MSG = (1, 2, 3, 4, 11, 18, 19)          # 좌표가 있는 메시지 종류(엔진 조회 기준 1·2·3·4·11)
CODES = list(R.CODES)
VERSIONS = ("G", "R")


def load_positions(kind: str, since: str | None, until: str | None, site: int) -> pd.DataFrame:
    """DB 메시지 표 → (키 + lat·lon·vsi_rssi·vsi_snr). 표와 같은 SQL(threat/data._build_sql)을 감싼다."""
    from sqlalchemy import create_engine, text
    from aisint.engines.threat import data as threat_data

    eng = create_engine(dbenv.sqlalchemy_url(kind))
    win, p = "WHERE q.site_id = :site", {"site": site}
    if since and until:
        win += " AND q.vsi_time >= :s AND q.vsi_time < :u"
        p.update(s=pd.Timestamp(since).to_pydatetime(), u=pd.Timestamp(until).to_pydatetime())
    with eng.connect() as conn:
        sql = threat_data._build_sql(conn)
        sql = sql.replace("ORDER BY t.mmsi, vsi_time", "")
        df = pd.read_sql(text(f"SELECT q.site_id, q.mmsi, q.msg_type, q.vsi_time, q.vsi_slot, q.channel, "
                              f"q.sentence_type, q.lat, q.lon, q.vsi_rssi, q.vsi_snr FROM ({sql}) q {win}"),
                         conn, params=p)
    eng.dispose()
    df = df[df.sentence_type.fillna("VDM") == "VDM"].drop(columns=["sentence_type"])
    return df


def norm_key(d: pd.DataFrame) -> pd.DataFrame:
    d = d.copy()
    d["site_id"] = d["site_id"].astype("int64")
    d["mmsi"] = d["mmsi"].astype("int64")
    d["msg_type"] = d["msg_type"].astype("int64")
    d["vsi_time"] = pd.to_datetime(d["vsi_time"]).astype("datetime64[us]")
    d["vsi_slot"] = d["vsi_slot"].astype("Int64")
    d["channel"] = d["channel"].astype(str)
    return d


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", choices=sorted(DATASETS), required=True)
    ap.add_argument("--site", type=int, help="수신소 (기본: ml_table meta 의 site)")
    ap.add_argument("--skip-db", action="store_true", help="DB 조인 없이(위치 전부 결측) — 화면 스모크용")
    a = ap.parse_args()
    t0 = time.time()
    ds = DATASETS[a.dataset]
    key = ds["key"]
    table = OUT / f"ml_table_{key}.parquet"
    meta_t = json.loads(table.with_suffix(".meta.json").read_text(encoding="utf-8"))
    site = a.site or int(meta_t.get("site", 1))
    T = pd.read_parquet(table)
    print(f"표 {table.name} {T.shape} · 수신소 {site} · 구간 {meta_t.get('since')} ~ {meta_t.get('until')}")

    # ── 기본 열
    # 열을 dict 에 모아 한 번에 만든다(열을 하나씩 붙이면 pandas 가 조각난 프레임 경고를 낸다)
    M: dict = {"row": np.arange(len(T), dtype="int64")}
    for c in ("mmsi", "vsi_time", "frame", "site_id", "msg_type", "vsi_slot", "channel"):
        M[c] = T[c].to_numpy()
    M["rssi"] = T["rssi"].astype("float32").to_numpy()
    M["snr"] = T["snr"].astype("float32").to_numpy()
    M["rssi_resid"] = T["rssi_resid"].astype("float32").to_numpy()
    M["dist_site_km"] = np.expm1(T["dist_site_km"].astype("float64")).astype("float32").to_numpy()
    M["truth_msg"] = T["truth_msg"].fillna("").astype(str).to_numpy() if "truth_msg" in T else np.full(len(T), "")
    for c in CODES:
        M[f"y_rule__{c}"] = T[f"y_rule__{c}"].astype("int8").to_numpy()
    has_truth = all(f"y_truth__{c}" in T.columns for c in CODES)
    if has_truth:
        for c in CODES:
            M[f"y_truth__{c}"] = T[f"y_truth__{c}"].astype("int8").to_numpy()

    # ── 예측 두 버전
    preds_meta = {}
    for v in VERSIONS:
        pf = OUT / f"pred_{key}_{v}.parquet"
        if not pf.exists():
            print(f"  ⚠ 예측 없음: {pf.name} — predict_ml.py --table {table.name} --version {v}")
            preds_meta[v] = None
            continue
        P = pd.read_parquet(pf)
        assert len(P) == len(T) and (P["row"].to_numpy() == M["row"]).all(), f"{pf.name} 행이 표와 다르다"
        for c in CODES:
            M[f"xgb_{v}__{c}"] = P[f"xgb__{c}"].astype("int8").to_numpy()
            M[f"xgb_p_{v}__{c}"] = P[f"xgb_p__{c}"].astype("float32").to_numpy()
            M[f"knn_{v}__{c}"] = P[f"knn__{c}"].astype("int8").to_numpy()
            M[f"knn_p_{v}__{c}"] = P[f"knn_p__{c}"].astype("float32").to_numpy()
        M[f"knn_unknown_{v}"] = P["knn_unknown"].astype(bool).to_numpy()
        pm = json.loads(pf.with_suffix(".meta.json").read_text(encoding="utf-8"))
        preds_meta[v] = {"file": pf.name, "created": pm.get("created"), "commit": pm.get("commit"),
                         "knn_unknown_rate": pm.get("knn", {}).get("unknown_rate"),
                         "untrained": pm.get("untrained"), "verify": pm.get("verify")}

    M = pd.DataFrame(M)

    # ── 위치 조인
    M["lat"] = np.float32(np.nan)
    M["lon"] = np.float32(np.nan)
    join = {"skipped": True}
    if not a.skip_db:
        since = meta_t.get("since") if meta_t.get("window") != "db_all" else None
        until = meta_t.get("until") if meta_t.get("window") != "db_all" else None
        t1 = time.time()
        D = load_positions(ds["db"], since, until, site)
        print(f"  DB {ds['db']} 조회 {len(D):,}행 ({time.time() - t1:.0f}초)")
        D = norm_key(D)
        dup = int(D.duplicated(subset=KEY).sum())
        D = D.drop_duplicates(subset=KEY, keep="first")
        L = norm_key(M[KEY])
        L["_i"] = np.arange(len(L))
        J = L.merge(D, on=KEY, how="left", validate="many_to_one")
        assert len(J) == len(M)
        J = J.sort_values("_i")
        ok = J["lat"].between(-90, 90) & J["lon"].between(-180, 180) & J["lat"].notna()
        # (0,0)·91/181 은 "위치 없음" — 지도에서 뺀다
        ok &= ~((J["lat"].abs() < 1e-9) & (J["lon"].abs() < 1e-9))
        M["lat"] = J["lat"].where(ok).astype("float32").to_numpy()
        M["lon"] = J["lon"].where(ok).astype("float32").to_numpy()
        matched = J["vsi_rssi"].notna().to_numpy()
        # 조인 검산 — 같은 행이면 RSSI 가 같아야 한다
        rs = (np.abs(J["vsi_rssi"].to_numpy(float) - M["rssi"].to_numpy(float)) < 1e-6) | ~matched
        pos_rows = M["msg_type"].isin(POS_MSG).to_numpy()
        join = {"skipped": False, "db_rows": int(len(D)), "db_dup_keys": dup,
                "matched_rows": int(matched.sum()), "matched_rate": float(matched.mean()),
                "rssi_check_mismatch": int((~rs).sum()),
                "pos_rows": int(pos_rows.sum()), "pos_rows_with_latlon": int((ok.to_numpy() & pos_rows).sum()),
                "latlon_rate_all": float(ok.mean()),
                "latlon_rate_pos": float(ok.to_numpy()[pos_rows].mean()) if pos_rows.any() else None,
                "rows_by_msg_type": {str(k): int(n) for k, n in M.groupby("msg_type").size().items()},
                "latlon_by_msg_type": {str(k): float(x) for k, x in ok.groupby(M["msg_type"].to_numpy()).mean().items()},
                "seconds": round(time.time() - t1, 1)}
        print(f"  키 조인 {join['matched_rate'] * 100:.2f}% (RSSI 검산 불일치 {join['rssi_check_mismatch']}) · "
              f"lat·lon 붙은 행 {join['latlon_rate_all'] * 100:.2f}% (전체) · "
              f"{(join['latlon_rate_pos'] or 0) * 100:.2f}% (위치 메시지 {join['pos_rows']:,}행)")
    M["has_pos"] = M["lat"].notna()

    out = OUT / f"risk_map_{key}.parquet"
    M.to_parquet(out, index=False)
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                                capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    hours = pd.to_datetime(M["vsi_time"]).dt.floor("h")
    meta = {"dataset": a.dataset, "key": key, "table": table.name, "site": site,
            "since": meta_t.get("since"), "until": meta_t.get("until"), "window": meta_t.get("window", "args"),
            "real": bool(meta_t.get("real", False)), "has_truth": has_truth,
            "rows": int(len(M)), "n_mmsi": int(M["mmsi"].nunique()),
            "t_min": str(M["vsi_time"].min()), "t_max": str(M["vsi_time"].max()),
            "hours": sorted(str(h) for h in hours.unique()),
            "days": sorted(str(d) for d in hours.dt.date.unique()),
            "rows_with_pos": int(M["has_pos"].sum()), "mmsi_with_pos": int(M.loc[M["has_pos"], "mmsi"].nunique()),
            "join": join, "preds": preds_meta, "codes": CODES,
            "rule_positives": {c: int(M[f"y_rule__{c}"].sum()) for c in CODES},
            "rule_mmsi": {c: int(M.loc[M[f"y_rule__{c}"] > 0, "mmsi"].nunique()) for c in CODES},
            "rssi_resid_threshold_db": R.THRESHOLDS["rssi_resid_db"],
            "table_meta_created": meta_t.get("created"), "table_mtime": datetime.datetime.fromtimestamp(table.stat().st_mtime).isoformat(timespec="seconds"),
            "commit": commit, "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "seconds": round(time.time() - t0, 1)}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장 {out} {M.shape} · 위치 있는 행 {meta['rows_with_pos']:,} · {meta['seconds']}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
