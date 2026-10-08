"""위험 해역 지도 · ML 결과 표 · 위협 종별 집계 — 판정 콘솔의 데이터 층 (2026-10-08 지시서 §1 (d)~(f)).

입력은 전부 파일이다 — `output/datagen/risk_map_<x>.parquet`(+ .meta.json, `scripts/datagen/build_risk_map.py`)
와 확인 표시 원장 `output/datagen/risk_review.jsonl`. DB 는 보지 않는다.

원칙
  · 집계는 <b>선박 단위</b>다. 칸(격자)×시간대마다 "그 칸에 있었던 서로 다른 배 수"가 분모이고, 배 하나의
    값은 그 배 행들의 중앙값(세기)·최댓값(위반)이다. 말 많은 배 한 척이 칸 색을 정하지 않는다.
  · 배 3척 미만 칸은 "표본 부족"(값은 돌려주되 `thin=True`).
  · 격자 칸은 요청 때 계산한다(격자 크기가 화면에서 바뀐다). 원점은 `config/sea_mask.json` 의 (lat0, lon0)
    이라 데이터 벌이 달라도 같은 칸이 같은 자리다. 칸은 위경도 "정사각"(km 기준: 위도 1° ≈ 111.32 km,
    경도는 cos(lat0) 보정).
  · kNN Unknown 행은 위반 아님(운영 규칙과 같다). Unknown 비율은 따로 센다.
  · 호스트·절대경로를 박지 않는다 — 타일 주소는 `.env.local` 의 AISINT_TILE_URL, SNR 문턱은
    AISINT_SNR_THRESHOLD_DB·AISINT_SNR_THRESHOLD_SRC(출처) 세트.

임의로 정한 값(지시서 §2 — CHANGES 에도 적는다): 영향등급 가중치 H=3·M=2·L=1, 최소 배 수 3, 격자 0.5/1/2 km
(기본 1), 시간대 = 1시간(KST, vsi_time floor), 환경 지수 문턱 X = rules.THRESHOLDS["rssi_resid_db"](4 dB),
표(§e) 행은 룰·XGB·kNN·정답 중 하나라도 양성인 (배, 코드, 시간대)만.
"""
from __future__ import annotations

import csv
import datetime
import io
import json
import math
import os
import threading
import time
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import HTTPException

from aisint import paths
from aisint.core import config
from aisint.engines.threat import rules as R
from aisint.envfile import load_env
from aisint.risk import threats as TH

OUT = config.OUTPUT / "datagen"
REVIEW_JSONL = OUT / "risk_review.jsonl"
DATASETS = {"ds_008": {"key": "ds008", "label": "생성 데이터 ds_008"},
            "real": {"key": "real", "label": "부산 실해역"}}
CODES = list(R.CODES)
VERSIONS = ("G", "R")
JUDGES = {"rule": "룰(위협 엔진)", "xgb": "XGBoost", "knn": "kNN", "truth": "정답지(ds_008)"}
GRIDS = (0.5, 1.0, 2.0)
DEFAULT_GRID = 1.0
MIN_SHIPS = 3
IMPACT_W = {"H": 3, "M": 2, "L": 1}                    # 임시 가중치
RESID_X_DB = float(R.THRESHOLDS["rssi_resid_db"])      # 환경 지수: 잔차 ≤ −X dB 인 배 비율 (SPOOF_POSITION_RSSI 와 같은 값)
DEFAULT_TILE = "http://localhost:8080/styles/dark-matter/{z}/{x}/{y}.png"
LAYERS_L = {
    "snr_med":   {"label": "SNR 중앙값", "unit": "dB", "desc": "배별 SNR 중앙값 → 칸 중앙값. 시간대·혼잡에 따라 나빠지는 해역", "higher_is_worse": False},
    "snr_low":   {"label": "SNR 문턱 미만 비율", "unit": "%", "desc": "배별 SNR 중앙값이 문턱(AISINT_SNR_THRESHOLD_DB) 미만인 배 비율", "higher_is_worse": True},
    "resid_med": {"label": "RSSI 잔차 중앙값", "unit": "dB", "desc": "관측 − 거리 기대값(dB). 배별 중앙값 → 칸 중앙값. 거리 효과를 뺀 환경 영향", "higher_is_worse": False},
    "env_idx":   {"label": "환경 지수", "unit": "%", "desc": f"그 칸·시간대 배들 중 잔차 중앙값 ≤ −{RESID_X_DB:g} dB 인 배 비율. 여러 배가 함께 낮으면 환경, 한 배만 낮으면 그 배", "higher_is_worse": True},
}
LAYERS_R = {
    "viol_rate": {"label": "위반 선박 비율", "unit": "%", "desc": "위반 1건 이상인 배 ÷ 칸의 배 (필터: 위협/코드)"},
    "impact":    {"label": "영향등급 가중 점수", "unit": "", "desc": "배별 최고 등급 H=3·M=2·L=1 의 합 ÷ 배 수 (임시 가중치)"},
    "unknown":   {"label": "kNN Unknown 비율", "unit": "%", "desc": "행 중 Unknown 인 비율의 배별 평균 → 칸 평균 (kNN 판정기일 때)"},
    "fp":        {"label": "오탐 지도 (ds_008)", "unit": "%", "desc": "판정기 위반·정답 정상인 배 비율"},
    "fn":        {"label": "미탐 지도 (ds_008)", "unit": "%", "desc": "정답 위반·판정기 정상인 배 비율"},
}

_lock = threading.Lock()
_cache: dict = {}          # 표·파생 캐시 — 키에 파일 mtime 이 들어간다
_agg_cache: dict = {}      # 집계 응답 캐시 (mtime + 파라미터)
_tiles: dict = {"at": 0.0, "ok": None, "url": None}


# ── 설정값 (.env.local) ────────────────────────────────────────────────
def settings() -> dict:
    load_env()
    url = os.environ.get("AISINT_TILE_URL", "").strip() or DEFAULT_TILE
    url_light = os.environ.get("AISINT_TILE_URL_LIGHT", "").strip() or None   # 라이트 테마용(예: positron). 없으면 url
    thr_raw = os.environ.get("AISINT_SNR_THRESHOLD_DB", "").strip()
    src = os.environ.get("AISINT_SNR_THRESHOLD_SRC", "").strip()
    thr = None
    if thr_raw:
        try:
            thr = float(thr_raw)
        except ValueError:
            thr = None
    note = ("문턱 미정 — 표준에 SNR 값 없음(ITU-R M.1371-5 Table 7 은 감도 −107 dBm·D/U 10 dB 로 적음). "
            ".env.local AISINT_SNR_THRESHOLD_DB 에 출처 있는 값을 넣으면 반영" if thr is None else
            (f"문턱 {thr:g} dB (출처: {src})" if src else f"문턱 {thr:g} dB — ⚠ 출처 미기재(AISINT_SNR_THRESHOLD_SRC)"))
    return {"tile_url": url, "tile_url_light": url_light, "snr_threshold_db": thr, "snr_threshold_src": src or None, "snr_note": note,
            "resid_x_db": RESID_X_DB, "impact_weights": IMPACT_W, "min_ships": MIN_SHIPS,
            "grids_km": list(GRIDS), "default_grid_km": DEFAULT_GRID}


def tiles_ok(url: str) -> bool:
    """타일 서버가 살아 있나 — HEAD 한 번(60초 캐시). 부산 z=10 타일 하나."""
    now = time.time()
    if _tiles["url"] == url and now - _tiles["at"] < 60 and _tiles["ok"] is not None:
        return _tiles["ok"]
    ok = False
    try:
        import urllib.request
        z = 10
        lat, lon = 35.1, 129.05
        x = int((lon + 180) / 360 * 2 ** z)
        y = int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * 2 ** z)
        req = urllib.request.Request(url.format(z=z, x=x, y=y), method="HEAD")
        with urllib.request.urlopen(req, timeout=1.5) as r:
            ok = 200 <= r.status < 400
    except Exception:          # noqa: BLE001 — 꺼져 있으면 그냥 False
        ok = False
    _tiles.update(at=now, ok=ok, url=url)
    return ok


# ── 격자 ───────────────────────────────────────────────────────────────
def _mask() -> dict:
    p = paths.sea_mask()
    key = ("mask", str(p), p.stat().st_mtime if p.exists() else None)
    if key not in _cache:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"cell_deg": 0.005, "lat0": 33.35855, "lon0": 127.40741, "cells": []}
        _cache[key] = d
    return _cache[key]


def grid_spec(grid_km: float) -> dict:
    m = _mask()
    dlat = grid_km / 111.32
    dlon = grid_km / (111.32 * math.cos(math.radians(m["lat0"])))
    return {"km": grid_km, "lat0": m["lat0"], "lon0": m["lon0"], "dlat": dlat, "dlon": dlon}


def cell_index(lat: np.ndarray, lon: np.ndarray, g: dict) -> tuple[np.ndarray, np.ndarray]:
    ix = np.floor((lon - g["lon0"]) / g["dlon"]).astype("int32")
    iy = np.floor((lat - g["lat0"]) / g["dlat"]).astype("int32")
    return ix, iy


# ── 표 읽기 ────────────────────────────────────────────────────────────
def dataset_files(dataset: str) -> tuple[Path, Path]:
    if dataset not in DATASETS:
        raise HTTPException(422, f"dataset 은 {list(DATASETS)} 중 하나 — 받은 값 '{dataset}'")
    k = DATASETS[dataset]["key"]
    return OUT / f"risk_map_{k}.parquet", OUT / f"risk_map_{k}.meta.json"


def _mtime(p: Path) -> float | None:
    return p.stat().st_mtime if p.exists() else None


def load(dataset: str) -> tuple[pd.DataFrame, dict]:
    """지도용 표 + meta. 파일 mtime 이 바뀌면 다시 읽는다."""
    pq, mj = dataset_files(dataset)
    if not pq.exists():
        raise HTTPException(404, {"message": f"{dataset} 지도용 표가 없습니다 — 아래 명령을 차례로 실행하세요",
                                  "commands": run_commands(dataset)})
    key = ("df", dataset, _mtime(pq), _mtime(mj))
    with _lock:
        if key in _cache:
            return _cache[key]
        for k in [k for k in _cache if k[:2] == ("df", dataset)]:
            del _cache[k]
        for k in [k for k in _cache if k[0] in ("ship", "tbl") and k[1] == dataset]:
            del _cache[k]
        _agg_cache.clear()
        df = pd.read_parquet(pq)
        df["vsi_time"] = pd.to_datetime(df["vsi_time"])
        hour = df["vsi_time"].dt.floor("h")
        df["hour"] = hour
        df["hod"] = hour.dt.hour.astype("int8")
        df["date"] = hour.dt.strftime("%Y-%m-%d")
        meta = json.loads(mj.read_text(encoding="utf-8")) if mj.exists() else {}
        meta["file_mtime"] = datetime.datetime.fromtimestamp(pq.stat().st_mtime).isoformat(timespec="seconds")
        _cache[key] = (df, meta)
        return df, meta


def run_commands(dataset: str) -> list[str]:
    k = DATASETS[dataset]["key"]
    cmds = ["# 설정은 저장소 뿌리 .env.local 에서 읽는다 — 없으면: Copy-Item .env.example .env.local"]
    if dataset == "real":
        cmds.append("./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --real --name real --site 1")
    else:
        cmds.append("# ml_table_ds008.parquet 는 모델 성능 탭 때 만든 것을 그대로 쓴다")
    cmds += [f"./venv/Scripts/python.exe scripts/datagen/predict_ml.py --table output/datagen/ml_table_{k}.parquet --version G",
             f"./venv/Scripts/python.exe scripts/datagen/predict_ml.py --table output/datagen/ml_table_{k}.parquet --version R",
             f"./venv/Scripts/python.exe scripts/datagen/build_risk_map.py --dataset {dataset}"]
    return cmds


# ── 위협 매핑 ───────────────────────────────────────────────────────────
def code_info() -> list[dict]:
    out = []
    for c in CODES:
        t = TH.threat_of(c)
        out.append({"code": c, "threat": t.rank if t else None, "threat_key": t.key if t else None,
                    "threat_title": t.title if t else None, "impact": t.impact if t else None,
                    "provisional": c in TH.PROVISIONAL_CODES})
    return out


def threat_list() -> list[dict]:
    return [{"rank": t.rank, "key": t.key, "title": t.title, "impact": t.impact,
             "codes": [c for c in CODES if c in t.codes]} for t in TH.THREATS]


def resolve_filter(filt: str | None) -> list[str]:
    """all | T1..T5 | <CODE>[,<CODE>…] → 코드 목록."""
    if not filt or filt == "all":
        return list(CODES)
    if filt.upper().startswith("T") and filt[1:].isdigit():
        rank = int(filt[1:])
        codes = [c for c in CODES if (TH.threat_of(c) or TH.Threat("", 0, "", "", "", "", "")).rank == rank]
        if not codes:
            raise HTTPException(422, f"위협 {rank} 에 배정된 코드가 없습니다")
        return codes
    codes = [c for c in filt.split(",") if c]
    bad = [c for c in codes if c not in CODES]
    if bad:
        raise HTTPException(422, f"없는 코드 {bad}")
    return codes


def flag_cols(judge: str, version: str) -> dict[str, str]:
    """판정기 → 코드별 0/1 열 이름."""
    if judge == "rule":
        return {c: f"y_rule__{c}" for c in CODES}
    if judge == "truth":
        return {c: f"y_truth__{c}" for c in CODES}
    if judge in ("xgb", "knn"):
        return {c: f"{judge}_{version}__{c}" for c in CODES}
    raise HTTPException(422, f"judge 는 {list(JUDGES)} 중 하나 — 받은 값 '{judge}'")


def _check(df: pd.DataFrame, judge: str, version: str, meta: dict) -> dict[str, str]:
    if version not in VERSIONS:
        raise HTTPException(422, "version 은 G 또는 R")
    cols = flag_cols(judge, version)
    missing = [v for v in cols.values() if v not in df.columns]
    if missing:
        if judge == "truth":
            raise HTTPException(422, "정답지(truth)는 ds_008 에만 있습니다")
        raise HTTPException(422, f"예측 열이 없습니다({missing[0]} …) — predict_ml.py --version {version} 을 먼저")
    return cols


# ── 선박 단위 집계 ──────────────────────────────────────────────────────
def _row_level(df: pd.DataFrame, cols: dict[str, str], codes: list[str], judge: str, version: str,
               meta: dict) -> dict[str, np.ndarray]:
    """행 단위 파생 — 위반 여부, 영향 가중치, 정답 위반 여부, Unknown."""
    F = df[[cols[c] for c in codes]].to_numpy(np.int8)
    any_v = F.max(axis=1) > 0 if len(codes) else np.zeros(len(df), bool)
    w = np.array([IMPACT_W.get((TH.threat_of(c) or TH.Threat("", 0, "", "L", "", "", "")).impact, 1) for c in codes], np.int8)
    imp = (F * w).max(axis=1) if len(codes) else np.zeros(len(df), np.int8)
    out = {"viol": any_v, "imp": imp}
    if meta.get("has_truth"):
        T = df[[f"y_truth__{c}" for c in codes]].to_numpy(np.int8)
        out["truth"] = T.max(axis=1) > 0
    if judge == "knn":
        out["unk"] = df[f"knn_unknown_{version}"].to_numpy(bool)
    return out


def _subset(df: pd.DataFrame, meta: dict, site: int | None, date: str | None, hod: int | None,
            need_pos: bool = True) -> np.ndarray:
    m = np.ones(len(df), bool)
    if need_pos:
        m &= df["has_pos"].to_numpy(bool)
    if site is not None:
        m &= df["site_id"].to_numpy() == site
    if date and date != "all":
        m &= (df["date"].to_numpy() == date)
    if hod is not None:
        m &= df["hod"].to_numpy() == hod
    return m


def ship_cells(df: pd.DataFrame, meta: dict, g: dict, mask: np.ndarray, rl: dict,
               by_hour: bool = False, snr_thr: float | None = None) -> pd.DataFrame:
    """(칸[, 시간대], mmsi) 단위 표 — n, snr_med, resid_med, viol, imp, truth, unk."""
    sub = df.loc[mask, ["mmsi", "lat", "lon", "snr", "rssi_resid", "hour"]].copy()
    ix, iy = cell_index(sub["lat"].to_numpy(float), sub["lon"].to_numpy(float), g)
    sub["ix"], sub["iy"] = ix, iy
    for k, v in rl.items():
        sub[k] = v[mask]
    keys = ["ix", "iy"] + (["hour"] if by_hour else []) + ["mmsi"]
    agg = {"n": ("snr", "size"), "snr_med": ("snr", "median"), "resid_med": ("rssi_resid", "median"),
           "viol": ("viol", "max"), "imp": ("imp", "max")}
    if "truth" in rl:
        agg["truth"] = ("truth", "max")
    if "unk" in rl:
        agg["unk"] = ("unk", "mean")
    return sub.groupby(keys, sort=False).agg(**agg).reset_index()


def cell_level(S: pd.DataFrame, keys: list[str], snr_thr: float | None) -> pd.DataFrame:
    """배 단위 표 → 칸 단위 값."""
    S = S.copy()
    S["snr_low"] = (S["snr_med"] < snr_thr) if snr_thr is not None else np.nan
    S["env"] = S["resid_med"] <= -RESID_X_DB
    S["env"] = S["env"].where(S["resid_med"].notna())
    agg = {"n_ships": ("mmsi", "size"), "n_rows": ("n", "sum"),
           "snr_med": ("snr_med", "median"), "snr_low": ("snr_low", "mean"),
           "resid_med": ("resid_med", "median"), "env_idx": ("env", "mean"),
           "viol_rate": ("viol", "mean"), "impact": ("imp", "mean")}
    if "unk" in S.columns:
        agg["unknown"] = ("unk", "mean")
    if "truth" in S.columns:
        S["fp"] = S["viol"].astype(bool) & ~S["truth"].astype(bool)
        S["fn"] = S["truth"].astype(bool) & ~S["viol"].astype(bool)
        agg["fp"] = ("fp", "mean")
        agg["fn"] = ("fn", "mean")
        agg["truth_rate"] = ("truth", "mean")
    C = S.groupby(keys, sort=False).agg(**agg).reset_index()
    C["thin"] = C["n_ships"] < MIN_SHIPS
    return C


def _clean(v):
    if v is None:
        return None
    if isinstance(v, (np.floating, float)):
        return None if not np.isfinite(v) else round(float(v), 4)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v


def _params_key(*a) -> tuple:
    return tuple(a)


def risk_map(dataset: str, site: int | None, date: str | None, grid: float, hour: str | None,
             judge: str, version: str, filt: str | None) -> dict:
    """칸 집계 — 왼쪽(수신 상태 4층)·오른쪽(위반 5층) 값을 한 번에 돌려준다."""
    df, meta = load(dataset)
    if grid not in GRIDS:
        raise HTTPException(422, f"grid(km) 는 {list(GRIDS)} 중 하나")
    hod = None if (hour is None or hour == "all") else int(hour)
    st = settings()
    key = _params_key("map", dataset, meta.get("file_mtime"), site, date, grid, hod, judge, version, filt,
                      st["snr_threshold_db"])
    if key in _agg_cache:
        return _agg_cache[key]
    t0 = time.time()
    cols = _check(df, judge, version, meta)
    codes = resolve_filter(filt)
    g = grid_spec(grid)
    mask = _subset(df, meta, site, date, hod)
    rl = _row_level(df, cols, codes, judge, version, meta)
    S = ship_cells(df, meta, g, mask, rl)
    C = cell_level(S, ["ix", "iy"], st["snr_threshold_db"])
    fields = [c for c in C.columns if c not in ("ix", "iy")]
    cells = [{"ix": int(r.ix), "iy": int(r.iy), **{f: _clean(getattr(r, f)) for f in fields}}
             for r in C.itertuples(index=False)]
    n_ships_total = int(df.loc[mask, "mmsi"].nunique())
    res = {"dataset": dataset, "label": DATASETS[dataset]["label"], "site": site, "date": date or "all",
           "hour": "all" if hod is None else hod, "grid": g, "judge": judge, "version": version,
           "filter": filt or "all", "codes": codes, "cells": cells,
           "n_cells": len(cells), "n_rows": int(mask.sum()), "n_ships": n_ships_total,
           "n_ships_thin_cells": int(C.loc[C["thin"], "n_ships"].sum()),
           "bounds": _bounds(C, g), "seconds": round(time.time() - t0, 3),
           "meta": band_meta(meta), "settings": st, "min_ships": MIN_SHIPS}
    _agg_cache[key] = res
    return res


def _bounds(C: pd.DataFrame, g: dict) -> dict | None:
    if C.empty:
        return None
    return {"lat_min": float(g["lat0"] + C["iy"].min() * g["dlat"]), "lat_max": float(g["lat0"] + (C["iy"].max() + 1) * g["dlat"]),
            "lon_min": float(g["lon0"] + C["ix"].min() * g["dlon"]), "lon_max": float(g["lon0"] + (C["ix"].max() + 1) * g["dlon"])}


def band_meta(meta: dict) -> dict:
    j = meta.get("join") or {}
    return {"dataset": meta.get("dataset"), "table": meta.get("table"), "since": meta.get("since"), "until": meta.get("until"),
            "t_min": meta.get("t_min"), "t_max": meta.get("t_max"), "rows": meta.get("rows"), "n_mmsi": meta.get("n_mmsi"),
            "rows_with_pos": meta.get("rows_with_pos"), "mmsi_with_pos": meta.get("mmsi_with_pos"),
            "latlon_rate_all": j.get("latlon_rate_all"), "latlon_rate_pos": j.get("latlon_rate_pos"),
            "created": meta.get("created"), "commit": meta.get("commit"), "file_mtime": meta.get("file_mtime"),
            "has_truth": meta.get("has_truth"), "real": meta.get("real"), "site": meta.get("site"),
            "days": meta.get("days"), "hours": meta.get("hours"),
            "preds": {v: (p and {"created": p.get("created"), "commit": p.get("commit"),
                                 "knn_unknown_rate": p.get("knn_unknown_rate")})
                      for v, p in (meta.get("preds") or {}).items()}}


def risk_scatter(dataset: str, site: int | None, date: str | None, grid: float, judge: str, version: str,
                 filt: str | None, layer_l: str, layer_r: str) -> dict:
    """칸×시간대 산점도 점 — x = 수신 상태 층 값, y = 위반 층 값."""
    df, meta = load(dataset)
    if layer_l not in LAYERS_L or layer_r not in LAYERS_R:
        raise HTTPException(422, f"layer_l 은 {list(LAYERS_L)}, layer_r 은 {list(LAYERS_R)}")
    st = settings()
    key = _params_key("sc", dataset, meta.get("file_mtime"), site, date, grid, judge, version, filt, layer_l, layer_r,
                      st["snr_threshold_db"])
    if key in _agg_cache:
        return _agg_cache[key]
    t0 = time.time()
    cols = _check(df, judge, version, meta)
    codes = resolve_filter(filt)
    g = grid_spec(grid)
    mask = _subset(df, meta, site, date, None)
    rl = _row_level(df, cols, codes, judge, version, meta)
    S = ship_cells(df, meta, g, mask, rl, by_hour=True)
    C = cell_level(S, ["ix", "iy", "hour"], st["snr_threshold_db"])
    if layer_r not in C.columns:
        raise HTTPException(422, f"'{layer_r}' 층은 이 데이터·판정기에서 낼 수 없습니다")
    pts = []
    for r in C.itertuples(index=False):
        x, y = _clean(getattr(r, layer_l)), _clean(getattr(r, layer_r))
        if x is None or y is None:
            continue
        pts.append({"ix": int(r.ix), "iy": int(r.iy), "hour": str(r.hour)[:13], "x": x, "y": y,
                    "n_ships": int(r.n_ships), "thin": bool(r.thin)})
    res = {"dataset": dataset, "grid": g, "judge": judge, "version": version, "filter": filt or "all",
           "layer_l": layer_l, "layer_r": layer_r, "points": pts, "n_points": len(pts),
           "seconds": round(time.time() - t0, 3), "min_ships": MIN_SHIPS}
    _agg_cache[key] = res
    return res


def risk_cell(dataset: str, site: int | None, date: str | None, grid: float, ix: int, iy: int,
              judge: str, version: str, filt: str | None) -> dict:
    """칸 클릭 상세 — 시간별 SNR 중앙값·배 수, 잔차 분포, 코드별 위반 배 수, 배 목록."""
    df, meta = load(dataset)
    cols = _check(df, judge, version, meta)
    codes = resolve_filter(filt)
    g = grid_spec(grid)
    mask = _subset(df, meta, site, date, None)
    lat, lon = df["lat"].to_numpy(float), df["lon"].to_numpy(float)
    cx, cy = cell_index(np.nan_to_num(lat), np.nan_to_num(lon), g)
    mask &= (cx == ix) & (cy == iy)
    if not mask.any():
        raise HTTPException(404, "그 칸에 행이 없습니다")
    sub = df.loc[mask]
    rl = _row_level(df, cols, codes, judge, version, meta)
    # 시간별: 배별 SNR 중앙값 → 시간 중앙값, 배 수
    sh = sub.assign(viol=rl["viol"][mask]).groupby(["hour", "mmsi"]).agg(snr=("snr", "median"), viol=("viol", "max")).reset_index()
    hourly = sh.groupby("hour").agg(snr_med=("snr", "median"), n_ships=("mmsi", "size"), n_viol=("viol", "sum")).reset_index()
    rows_h = sub.groupby("hour").size()
    hourly["n_rows"] = hourly["hour"].map(rows_h).astype(int)
    # 잔차 분포(배별 중앙값 히스토그램)
    rs = sub.groupby("mmsi")["rssi_resid"].median().dropna()
    edges = np.arange(-30, 31, 2.0)
    hist, _ = np.histogram(np.clip(rs.to_numpy(), -30, 30), bins=edges)
    # 코드별 위반 배 수
    per_code = {}
    for c in codes:
        f = sub[cols[c]].to_numpy(np.int8) > 0
        per_code[c] = {"ships": int(sub.loc[f, "mmsi"].nunique()), "rows": int(f.sum())}
    # 배 목록
    F = sub[[cols[c] for c in codes]].to_numpy(np.int8)
    ships = []
    for m, idx in sub.groupby("mmsi").indices.items():
        fm = F[idx].max(axis=0)
        cl = [codes[i] for i in np.flatnonzero(fm)]
        ships.append({"mmsi": int(m), "rows": int(len(idx)), "codes": cl,
                      "snr_med": _clean(np.nanmedian(sub["snr"].to_numpy(float)[idx])) if np.isfinite(sub["snr"].to_numpy(float)[idx]).any() else None,
                      "resid_med": _clean(np.nanmedian(sub["rssi_resid"].to_numpy(float)[idx])) if np.isfinite(sub["rssi_resid"].to_numpy(float)[idx]).any() else None,
                      "unknown": _clean(float(sub[f"knn_unknown_{version}"].to_numpy(bool)[idx].mean())) if f"knn_unknown_{version}" in sub else None})
    ships.sort(key=lambda s: (-len(s["codes"]), -s["rows"]))
    return {"ix": ix, "iy": iy, "grid": g, "judge": judge, "version": version, "codes": codes,
            "lat": float(g["lat0"] + (iy + 0.5) * g["dlat"]), "lon": float(g["lon0"] + (ix + 0.5) * g["dlon"]),
            "n_rows": int(mask.sum()), "n_ships": len(ships),
            "hourly": [{"hour": str(r.hour)[:13], "snr_med": _clean(r.snr_med), "n_ships": int(r.n_ships),
                        "n_viol": int(r.n_viol), "n_rows": int(r.n_rows)} for r in hourly.itertuples(index=False)],
            "resid_hist": {"edges": edges.tolist(), "counts": hist.tolist(), "n": int(len(rs))},
            "per_code": per_code, "ships": ships}


# ── ML 결과 표 (§e) ─────────────────────────────────────────────────────
def _table_frame(dataset: str) -> pd.DataFrame:
    """(mmsi, 시간대, 코드) 긴 표 — 룰·XGB·kNN·정답 중 하나라도 양성인 조합만. 데이터 벌마다 캐시."""
    df, meta = load(dataset)
    key = ("tbl", dataset, meta.get("file_mtime"))
    if key in _cache:
        return _cache[key]
    with _lock:
        if key in _cache:
            return _cache[key]
        t0 = time.time()
        has_truth = bool(meta.get("has_truth"))
        vers = [v for v in VERSIONS if f"xgb_{v}__{CODES[0]}" in df.columns]
        grp = df.groupby(["mmsi", "hour"], sort=False)
        base = grp.agg(n_rows=("row", "size"), snr_med=("snr", "median"), resid_med=("rssi_resid", "median"),
                       lat=("lat", "mean"), lon=("lon", "mean"), site_id=("site_id", "first")).reset_index()
        for v in vers:
            base[f"unk_{v}"] = grp[f"knn_unknown_{v}"].mean().to_numpy()
        parts = []
        for c in CODES:
            agg = {"rule_n": (f"y_rule__{c}", "sum")}
            if has_truth:
                agg["truth_n"] = (f"y_truth__{c}", "sum")
            for v in vers:
                agg[f"xgb_{v}_n"] = (f"xgb_{v}__{c}", "sum")
                agg[f"xgb_{v}_p"] = (f"xgb_p_{v}__{c}", "max")
                agg[f"knn_{v}_n"] = (f"knn_{v}__{c}", "sum")
                agg[f"knn_{v}_p"] = (f"knn_p_{v}__{c}", "max")
            a = grp.agg(**agg)
            pos = a[[k for k in a.columns if k.endswith("_n")]].sum(axis=1) > 0
            a = a[pos].reset_index()
            a.insert(2, "code", c)
            parts.append(a)
        T = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
        if len(T):
            T = T.merge(base, on=["mmsi", "hour"], how="left")
            T["hour_s"] = T["hour"].dt.strftime("%Y-%m-%d %H")
            T["hod"] = T["hour"].dt.hour.astype("int8")
            T["date"] = T["hour"].dt.strftime("%Y-%m-%d")
            t = {c: TH.threat_of(c) for c in CODES}
            T["threat"] = T["code"].map(lambda c: t[c].rank if t[c] else None)
            T["impact"] = T["code"].map(lambda c: t[c].impact if t[c] else None)
            T["provisional"] = T["code"].isin(TH.PROVISIONAL_CODES)
        T.attrs["seconds"] = round(time.time() - t0, 2)
        T.attrs["versions"] = vers
        T.attrs["has_truth"] = has_truth
        _cache[key] = T
        return T


def review_latest(dataset: str) -> dict[tuple, dict]:
    """확인 표시 원장 — 같은 키의 마지막 줄이 현재 값."""
    out: dict[tuple, dict] = {}
    if not REVIEW_JSONL.exists():
        return out
    for line in REVIEW_JSONL.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("dataset") != dataset:
            continue
        out[(int(r["mmsi"]), str(r["code"]), str(r["hour"]))] = r
    return out


def review_append(rec: dict) -> dict:
    if rec.get("dataset") not in DATASETS:
        raise HTTPException(422, f"dataset 은 {list(DATASETS)} 중 하나")
    if rec.get("verdict") not in ("correct", "wrong", "hold", "clear"):
        raise HTTPException(422, "verdict 는 correct(맞음) · wrong(틀림) · hold(보류) · clear(지움)")
    if rec.get("code") not in CODES:
        raise HTTPException(422, "없는 코드")
    rec = {"dataset": rec["dataset"], "mmsi": int(rec["mmsi"]), "code": rec["code"], "hour": str(rec["hour"]),
           "verdict": rec["verdict"], "memo": str(rec.get("memo", ""))[:500],
           "judge": rec.get("judge"), "version": rec.get("version"),
           "at": datetime.datetime.now().isoformat(timespec="seconds")}
    REVIEW_JSONL.parent.mkdir(parents=True, exist_ok=True)
    with REVIEW_JSONL.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def risk_table(dataset: str, version: str, judge: str | None, threat: str | None, code: str | None,
               p_min: float | None, p_max: float | None, date: str | None, hour: str | None,
               grid: float, cell: str | None, mmsi: int | None, diff_only: bool, unreviewed_only: bool,
               sort: str | None, desc: bool, page: int, size: int, fmt: str = "json",
               hours: str | None = None):
    """§e 표 — 행 = 배 × 코드 × 시간대. 필터·정렬·페이지·CSV.

    cell  "ix,iy" 하나 또는 ";" 로 이은 여럿(산점도 영역 선택) · hours  "YYYY-MM-DD HH" 를 "," 로 이은 목록."""
    T = _table_frame(dataset)
    if version not in VERSIONS:
        raise HTTPException(422, "version 은 G 또는 R")
    if len(T) == 0:
        return {"rows": [], "total": 0, "page": page, "size": size}
    vers = T.attrs["versions"]
    has_truth = T.attrs["has_truth"]
    g = grid_spec(grid)
    D = T
    if version in vers:
        D = D.assign(xgb_p=D[f"xgb_{version}_p"], xgb=D[f"xgb_{version}_n"] > 0,
                     knn_p=D[f"knn_{version}_p"], knn=D[f"knn_{version}_n"] > 0, unk=D[f"unk_{version}"])
    else:
        D = D.assign(xgb_p=np.nan, xgb=False, knn_p=np.nan, knn=False, unk=np.nan)
    D = D.assign(rule=D["rule_n"] > 0, truth=(D["truth_n"] > 0) if has_truth else None)
    ok = D["lat"].notna()
    ix, iy = cell_index(np.nan_to_num(D["lat"].to_numpy(float)), np.nan_to_num(D["lon"].to_numpy(float)), g)
    D = D.assign(cell=np.where(ok, pd.Series(ix).astype(str) + "," + pd.Series(iy).astype(str), ""))
    m = np.ones(len(D), bool)
    if judge and judge != "any":
        if judge == "truth" and not has_truth:
            raise HTTPException(422, "정답지는 ds_008 에만")
        m &= D[judge].fillna(False).to_numpy(bool)
    if threat and threat != "all":
        m &= D["threat"].to_numpy() == int(threat.lstrip("T"))
    if code and code != "all":
        m &= D["code"].to_numpy() == code
    if p_min is not None:
        m &= D["xgb_p"].fillna(-1).to_numpy() >= p_min
    if p_max is not None:
        m &= D["xgb_p"].fillna(2).to_numpy() <= p_max
    if date and date != "all":
        m &= D["date"].to_numpy() == date
    if hour is not None and hour != "all":
        m &= D["hod"].to_numpy() == int(hour)
    if cell:
        m &= np.isin(D["cell"].to_numpy(), [c for c in cell.split(";") if c])
    if hours:
        m &= np.isin(D["hour_s"].to_numpy(), [h.strip() for h in hours.split(",") if h.strip()])
    if mmsi is not None:
        m &= D["mmsi"].to_numpy() == mmsi
    if diff_only:
        ml = D["xgb"].to_numpy(bool) | D["knn"].to_numpy(bool)
        m &= ml != D["rule"].to_numpy(bool)
    rv = review_latest(dataset)
    D = D[m].copy()
    D["review"] = [rv.get((int(a), b, c), {}).get("verdict") for a, b, c in zip(D["mmsi"], D["code"], D["hour_s"])]
    D["review_memo"] = [rv.get((int(a), b, c), {}).get("memo") for a, b, c in zip(D["mmsi"], D["code"], D["hour_s"])]
    D.loc[D["review"] == "clear", "review"] = None
    if unreviewed_only:
        D = D[D["review"].isna()]
    total = int(len(D))
    sort = sort if sort in D.columns else "hour_s"
    D = D.sort_values([sort, "mmsi", "code"], ascending=[not desc, True, True], kind="stable")
    cols_out = ["hour_s", "mmsi", "code", "threat", "impact", "provisional", "rule", "xgb", "xgb_p", "knn", "knn_p", "unk",
                "truth", "site_id", "cell", "snr_med", "resid_med", "n_rows", "rule_n", "review", "review_memo"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["시간대", "mmsi", "코드", "위협", "영향등급", "잠정", "룰", "XGB", "XGB확률", "kNN", "kNN투표", "Unknown비율",
                    "정답", "수신소", "칸", "SNR중앙값", "잔차중앙값", "행", "룰양성행", "우선처리점수(2단계)", "확인", "메모"])
        for r in D[cols_out].itertuples(index=False):
            r = list(r)
            w.writerow(r[:19] + [""] + r[19:])
        return buf.getvalue()
    rows = []
    for r in D[cols_out].head(size * page).tail(size).itertuples(index=False):
        d = dict(zip(cols_out, r))
        rows.append({k: _clean(v) if not isinstance(v, str) else v for k, v in d.items()})
    return {"rows": rows, "total": total, "page": page, "size": size, "version": version,
            "has_truth": has_truth, "n_reviewed": int(D["review"].notna().sum()),
            "build_seconds": T.attrs.get("seconds")}


# ── 위협 종별 집계 (§f) ─────────────────────────────────────────────────
def _metrics(pred: np.ndarray, act: np.ndarray) -> dict:
    tp = int((pred & act).sum()); fp = int((pred & ~act).sum()); fn = int((~pred & act).sum())
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None, "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}


def risk_summary(dataset: str, version: str, model: str) -> dict:
    """위협 1~5 × 영향등급 H/M/L — 탐지 건수·배 수·비율, ds_008 은 위협별 정밀도·재현율·F1,
    실해역은 룰 일치율(코드별 ML∧룰/ML∨룰, ML 만·룰 만)과 수동 확인 대비."""
    df, meta = load(dataset)
    if model not in ("rule", "xgb", "knn"):
        raise HTTPException(422, "model 은 rule · xgb · knn")
    cols = _check(df, model, version, meta)
    has_truth = bool(meta.get("has_truth"))
    n_rows, n_ships = int(len(df)), int(df["mmsi"].nunique())
    mm = df["mmsi"].to_numpy()
    by_code = []
    for c in CODES:
        t = TH.threat_of(c)
        f = df[cols[c]].to_numpy(np.int8) > 0
        rec = {"code": c, "threat": t.rank if t else None, "impact": t.impact if t else None,
               "provisional": c in TH.PROVISIONAL_CODES,
               "rows": int(f.sum()), "ships": int(len(np.unique(mm[f]))) if f.any() else 0}
        if has_truth:
            rec["truth"] = _metrics(f, df[f"y_truth__{c}"].to_numpy(np.int8) > 0)
            rec["truth"]["n_true"] = int((df[f"y_truth__{c}"].to_numpy(np.int8) > 0).sum())
        if model != "rule":
            r = df[f"y_rule__{c}"].to_numpy(np.int8) > 0
            both, either = int((f & r).sum()), int((f | r).sum())
            rec["rule_agree"] = {"both": both, "either": either, "jaccard": both / either if either else None,
                                 "ml_only": int((f & ~r).sum()), "rule_only": int((r & ~f).sum()), "rule_rows": int(r.sum())}
        by_code.append(rec)
    # 위협 × 등급
    groups: dict = {}
    for t in TH.THREATS:
        tc = [c for c in CODES if c in t.codes]
        if not tc:
            continue
        F = df[[cols[c] for c in tc]].to_numpy(np.int8)
        any_v = F.max(axis=1) > 0
        grp = {"threat": t.rank, "key": t.key, "title": t.title, "impact": t.impact, "codes": tc,
               "rows": int(any_v.sum()), "ships": int(len(np.unique(mm[any_v]))) if any_v.any() else 0,
               "ship_rate": float(len(np.unique(mm[any_v])) / n_ships) if n_ships and any_v.any() else 0.0,
               "row_rate": float(any_v.mean())}
        if has_truth:
            T = df[[f"y_truth__{c}" for c in tc]].to_numpy(np.int8).max(axis=1) > 0
            grp["truth"] = _metrics(any_v, T)
            grp["truth"]["n_true"] = int(T.sum())
            # 코드 단위 합산(행×코드 쌍) — 위협 안 코드별 혼동표의 합
            tp = fp = fn = 0
            for c in tc:
                p_ = df[cols[c]].to_numpy(np.int8) > 0
                a_ = df[f"y_truth__{c}"].to_numpy(np.int8) > 0
                tp += int((p_ & a_).sum()); fp += int((p_ & ~a_).sum()); fn += int((~p_ & a_).sum())
            grp["truth_by_code_sum"] = {"tp": tp, "fp": fp, "fn": fn,
                                        "precision": tp / (tp + fp) if tp + fp else None,
                                        "recall": tp / (tp + fn) if tp + fn else None,
                                        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}
        if model != "rule":
            Rr = df[[f"y_rule__{c}" for c in tc]].to_numpy(np.int8).max(axis=1) > 0
            both, either = int((any_v & Rr).sum()), int((any_v | Rr).sum())
            grp["rule_agree"] = {"both": both, "either": either, "jaccard": both / either if either else None,
                                 "ml_only": int((any_v & ~Rr).sum()), "rule_only": int((Rr & ~any_v).sum())}
        groups[t.rank] = grp
    # 수동 확인 대비
    rv = review_latest(dataset)
    rev = {"n": 0, "correct": 0, "wrong": 0, "hold": 0}
    for r in rv.values():
        if r.get("verdict") in ("correct", "wrong", "hold"):
            rev["n"] += 1
            rev[r["verdict"]] += 1
    rev["correct_rate"] = rev["correct"] / (rev["correct"] + rev["wrong"]) if rev["correct"] + rev["wrong"] else None
    unk = None
    if model == "knn":
        unk = float(df[f"knn_unknown_{version}"].mean())
    return {"dataset": dataset, "label": DATASETS[dataset]["label"], "version": version, "model": model,
            "n_rows": n_rows, "n_ships": n_ships, "has_truth": has_truth, "knn_unknown_rate": unk,
            "threats": [groups[k] for k in sorted(groups)], "by_code": by_code, "review": rev,
            "impact_weights": IMPACT_W, "meta": band_meta(meta)}


def risk_state() -> dict:
    """탭이 처음 열릴 때 — 데이터 벌별 준비 상태, 타일, 설정, 코드·위협 목록, 육지 격자."""
    st = settings()
    ds = {}
    for name in DATASETS:
        pq, mj = dataset_files(name)
        if pq.exists():
            _, meta = load(name)
            ds[name] = {"ready": True, "label": DATASETS[name]["label"], **band_meta(meta),
                        "sites": [int(meta.get("site", 1))]}
        else:
            ds[name] = {"ready": False, "label": DATASETS[name]["label"], "commands": run_commands(name)}
    m = _mask()
    return {"datasets": ds, "settings": st, "tiles_ok": tiles_ok(st["tile_url"]),
            "tiles_ok_light": tiles_ok(st["tile_url_light"]) if st["tile_url_light"] else None,
            "codes": code_info(), "threats": threat_list(), "judges": JUDGES,
            "layers_l": LAYERS_L, "layers_r": LAYERS_R,
            "sea_mask": {"cell_deg": m["cell_deg"], "lat0": m["lat0"], "lon0": m["lon0"], "cells": m["cells"]},
            "review_file": str(REVIEW_JSONL.relative_to(config.ROOT)).replace("\\", "/")}
