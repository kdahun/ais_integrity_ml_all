#!/usr/bin/env python3
"""지도용 표 — ml_table + 예측(G·R) + 위치(DB 메시지 표 조인) + 룰 판정 + 세기·잔차 (2026-10-08 지시서 §1 (c)).

    ./venv/Scripts/python.exe scripts/datagen/build_risk_map.py --dataset ds_008
    ./venv/Scripts/python.exe scripts/datagen/build_risk_map.py --dataset real

무엇을 하나
  행 = ml_table 의 행(수신소 1 VDM 1건) 그대로. 거기에
    위치   lat·lon — DB 메시지 표에서 <b>표를 만든 것과 같은 조회</b>(engines/threat/data._build_sql)로
           같은 키(site_id·mmsi·msg_type·vsi_time·vsi_slot·channel)에 붙인다. 위치가 없는 메시지(Msg 5·20·
           질의 등)는 lat·lon 이 비고 `has_pos=False` — 지도에서는 빠지고 표에는 남는다.
    방향   speed·heading·course — 같은 DB 조회에서 함께(2026-10-27, coast_ui 아이콘 회전). 없음 값(511·360·102.3)은 그대로 둔다.
    세기   rssi·snr·rssi_resid·dist_site_km — ml_table 의 feature 그대로(dist 는 log1p 를 되돌린 km).
    SNR 잔차 snr_resid (2026-10-08 후속 §4(a)) — RSSI 와 같은 방식으로 "거리 대비 SNR 기대값"을 뺀 값.
           `engines/threat/rssi.py` 의 fit_distance_model·residual 을 <b>그대로 호출</b>(인자만 SNR). 적합 행은
           RSSI 쪽(ml_features)과 같은 선택 — 선박 형식 MMSI 의 위치 보고(Msg 1·2·3)·좌표 있음·SNR 있음, 판정값으로
           거르지 않는다. 수신소별 적합(수신소 좌표는 DB rx_sites). 검증값(정상 배 잔차 중앙값·거리 구간별 중앙값)은 meta 의 snr_fit.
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
from aisint.engines.threat import rssi as RS  # noqa: E402  — 호출만, 수정 금지(룰과 공용)
from aisint.engines.threat import rules as R  # noqa: E402

OUT = ROOT / "output" / "datagen"
DATASETS = {"ds_015": {"key": "ds015", "db": dbenv.DATAGEN},          # 2026-10-09 A2 평가 벌 (학습 ds_012~014 · 15코드) — 항목은 남김
            "ds_024": {"key": "ds024", "db": dbenv.DATAGEN},          # 2026-10-28 A4 평가 벌 (학습 ds_016~023 · 15코드 · 룰 §5-3 ②③)
            "ds_033": {"key": "ds033", "db": dbenv.DATAGEN},          # 2026-10-30 A6 평가 벌 (학습 ds_025~032 · SBS 룰 전담 · 생성기 정답 3건 수정)
            "real": {"key": "real", "db": dbenv.REAL}}
KEY = ["site_id", "mmsi", "msg_type", "vsi_time", "vsi_slot", "channel"]
POS_MSG = (1, 2, 3, 4, 11, 18, 19)          # 좌표가 있는 메시지 종류(엔진 조회 기준 1·2·3·4·11)
from aisint.risk import threats as TH  # noqa: E402
from ml_features import RULE_ONLY  # noqa: E402  — 룰 전담 코드(2026-10-30): ML 칸에 룰 값을 싣는다
CODES = TH.ml_codes()            # 위협 엔진 15코드 (2026-10-09) — 표에 없는 코드는 아래서 뺀다
ATTR_COLS = list(R.ATTR_COLS)   # 속성(kind) 열 — rule_<속성>·truth_<속성>·code_primary 를 지도용 표에 같이 싣는다(화면 kind 필터·배지)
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
                              f"q.sentence_type, q.lat, q.lon, q.vsi_rssi, q.vsi_snr, q.speed, q.heading, q.course FROM ({sql}) q {win}"),
                         conn, params=p)
    eng.dispose()
    df = df[df.sentence_type.fillna("VDM") == "VDM"].drop(columns=["sentence_type"])
    return df


def load_site_xy(kind: str, site: int) -> tuple[float, float] | None:
    """수신소 좌표 — DB rx_sites(id·lat·lon). 없으면 None(SNR 잔차를 만들지 않는다)."""
    from sqlalchemy import create_engine, text
    eng = create_engine(dbenv.sqlalchemy_url(kind))
    try:
        with eng.connect() as conn:
            if conn.execute(text("SELECT to_regclass('rx_sites')")).scalar() is None:
                return None
            row = conn.execute(text("SELECT lat, lon FROM rx_sites WHERE id = :s"), {"s": site}).fetchone()
    finally:
        eng.dispose()
    return (float(row[0]), float(row[1])) if row else None


def snr_residual(M: pd.DataFrame, site_xy: tuple[float, float]) -> tuple[np.ndarray, dict]:
    """SNR 잔차 = 관측 SNR − 거리 기대 SNR. RSSI 거리 모델 함수를 SNR 에 그대로 적용한다.

    적합 행: Msg 1·2·3 · 선박 형식 MMSI(≥ SHIP_MMSI_MIN) · 좌표 있음 · SNR 있음 (ml_features 의 P 와 같다).
    돌려주는 meta 에는 모델 요약과 검증값 — 전체/정상 배(룰 양성 0인 배) 잔차 중앙값, 거리 구간별 중앙값 표."""
    lat, lon, snr = M["lat"].to_numpy(float), M["lon"].to_numpy(float), M["snr"].to_numpy(float)
    has = M["has_pos"].to_numpy(bool) & np.isfinite(snr)
    fit = has & M["msg_type"].isin((1, 2, 3)).to_numpy() & (M["mmsi"].to_numpy() >= R.SHIP_MMSI_MIN)
    model = RS.fit_distance_model(lat[fit], lon[fit], snr[fit], site_xy[0], site_xy[1])
    out = np.full(len(M), np.nan, dtype="float32")
    info = {"site_xy": list(site_xy), "fit_rows": int(fit.sum()), "model": None}
    if model is None:
        return out, info
    out[has] = RS.residual(lat[has], lon[has], snr[has], site_xy[0], site_xy[1], model).astype("float32")
    info["model"] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in model.items()}
    # 검증 — 위치 보고(적합 행)의 잔차 중앙값, 정상 배(19코드 룰 양성 0)의 잔차 중앙값, 거리 구간별
    r = out.astype(float)
    rule_any = M[[f"y_rule__{c}" for c in CODES]].to_numpy(np.int8).max(axis=1) > 0
    bad_mmsi = set(M.loc[rule_any, "mmsi"].unique().tolist())
    normal = fit & ~M["mmsi"].isin(bad_mmsi).to_numpy()
    d = M["dist_site_km"].to_numpy(float)
    edges = [0, 2, 5, 10, 20, 30, 50, 100, 1e9]
    by_dist = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = fit & (d >= a) & (d < b) & np.isfinite(r)
        mn = normal & (d >= a) & (d < b) & np.isfinite(r)
        by_dist.append({"km": f"{a:g}~{b:g}" if b < 1e9 else f"{a:g}+", "rows": int(m.sum()),
                        "resid_med": round(float(np.median(r[m])), 2) if m.any() else None,
                        "normal_rows": int(mn.sum()), "normal_resid_med": round(float(np.median(r[mn])), 2) if mn.any() else None,
                        "snr_med": round(float(np.median(snr[m])), 1) if m.any() else None})
    info.update(resid_med_all=round(float(np.nanmedian(r[fit])), 3),
                resid_med_normal=round(float(np.nanmedian(r[normal])), 3) if normal.any() else None,
                normal_rows=int(normal.sum()), normal_ships=int(M.loc[normal, "mmsi"].nunique()),
                resid_std=round(float(np.nanstd(r[fit])), 2), by_dist=by_dist)
    return out, info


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
    global CODES
    missing = [c for c in CODES if f"y_rule__{c}" not in T.columns]
    if missing:
        print(f"  ⚠ 표에 룰 판정 열이 없는 코드 {missing} — 이 표에서는 뺀다(28코드 표로 다시 만들면 들어온다)")
        CODES = [c for c in CODES if c not in missing]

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
    # 속성(kind) 열 — 룰(rule_<속성>) · 정답(truth_<속성>) · code_primary (2026-10-09 A2 (d)-11)
    for a_ in ATTR_COLS:
        if f"rule_{a_}" in T.columns:
            M[f"rule_{a_}"] = T[f"rule_{a_}"].astype("string").to_numpy()
        if has_truth and f"truth_{a_}" in T.columns:
            M[f"truth_{a_}"] = T[f"truth_{a_}"].astype("string").to_numpy()
    if "code_primary" in T.columns:
        M["code_primary"] = T["code_primary"].astype("string").to_numpy()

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
            if c in RULE_ONLY:
                # 룰 전담(사용자 결정 2026-10-30 ①-A) — ML 은 판정하지 않으므로 위험 지도·위험군 판정에는 룰 값을 쓴다.
                # 화면은 meta.rule_only 를 보고 이 코드의 ML 칸을 "룰 전담"으로 표시한다.
                rv = M[f"y_rule__{c}"]
                M[f"xgb_{v}__{c}"] = rv.astype("int8")
                M[f"xgb_p_{v}__{c}"] = rv.astype("float32")
                M[f"knn_{v}__{c}"] = rv.astype("int8")
                M[f"knn_p_{v}__{c}"] = rv.astype("float32")
                continue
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
        # 선수·침로·속력 (2026-10-27 coast_ui 선박 아이콘 회전용) — DB 값 그대로(AIS 관례: HDG 511·COG 360·SOG 102.3 = 없음).
        # 화면 쪽이 "없음" 값을 거른다. 위치 없는 행은 NaN.
        for c in ("speed", "heading", "course"):
            M[c] = J[c].where(ok).astype("float32").to_numpy() if c in J.columns else np.float32(np.nan)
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

    # ── SNR 잔차 (§4(a)) — 거리 모델 함수를 SNR 에 그대로 적용, 수신소별 적합
    M["snr_resid"] = np.float32(np.nan)
    snr_fit: dict = {"skipped": True}
    if not a.skip_db:
        site_xy = load_site_xy(ds["db"], site)
        if site_xy is None:
            print("  ⚠ rx_sites 에 수신소 좌표가 없어 SNR 잔차를 만들지 않는다")
        else:
            t2 = time.time()
            resid, snr_fit = snr_residual(M, site_xy)
            M["snr_resid"] = resid
            snr_fit["seconds"] = round(time.time() - t2, 1)
            if snr_fit.get("model"):
                print(f"  SNR 잔차: 적합 {snr_fit['fit_rows']:,}행 · 잔차 중앙값 전체 {snr_fit['resid_med_all']:+.2f} dB · "
                      f"정상 배({snr_fit['normal_ships']}척) {snr_fit['resid_med_normal']:+.2f} dB · σ {snr_fit['resid_std']} dB "
                      f"({snr_fit['seconds']}초)")
                for b in snr_fit["by_dist"]:
                    print(f"      {b['km']:>8} km  행 {b['rows']:>8,}  잔차 중앙 {b['resid_med']!s:>6}  정상 배 {b['normal_resid_med']!s:>6}  SNR 중앙 {b['snr_med']}")
            else:
                print(f"  ⚠ SNR 거리 모델 적합 실패(행 {snr_fit['fit_rows']:,} < {RS.MIN_FIT_ROWS})")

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
            "rule_only": {c: n for c, n in RULE_ONLY.items() if c in CODES},
            "rule_positives": {c: int(M[f"y_rule__{c}"].sum()) for c in CODES},
            "rule_mmsi": {c: int(M.loc[M[f"y_rule__{c}"] > 0, "mmsi"].nunique()) for c in CODES},
            "rssi_resid_threshold_db": R.THRESHOLDS["rssi_resid_db"],
            "n_codes": len(CODES), "attr_cols": ATTR_COLS,
            # 실해역 배지(A2 (d)-11·12-1): SPOOF_POSITION_RSSI (A) 절대 잔차 경로 적용 여부 · SPOOF_BASE_STATION 대조 불가(VDO 없음) 행·국
            "pos_rssi_abs_path": bool(meta_t.get("pos_rssi_abs_path", True)),
            "sbs_vdo_na": ({"rows": int((M["rule_sbs_basis"] == "VDO_NA").sum()),
                            "stations": int(M.loc[M["rule_sbs_basis"] == "VDO_NA", "mmsi"].nunique())}
                           if "rule_sbs_basis" in M.columns else None),
            "snr_fit": snr_fit,
            "table_meta_created": meta_t.get("created"), "table_mtime": datetime.datetime.fromtimestamp(table.stat().st_mtime).isoformat(timespec="seconds"),
            "commit": commit, "created": datetime.datetime.now().isoformat(timespec="seconds"),
            "seconds": round(time.time() - t0, 1)}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장 {out} {M.shape} · 위치 있는 행 {meta['rows_with_pos']:,} · {meta['seconds']}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
