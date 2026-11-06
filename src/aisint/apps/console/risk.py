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

후속(2026-10-08 저녁, `2026-10-08-risk-map-2-spec-A.md`)
  · 분 단위 시간 창 — `risk_minutes()` 가 <b>배×분 요약표</b>(열 배열, GZip)를 한 번 내려 주고 브라우저가 창 안을
    집계한다(서버 요청 0). 배 값 = 그 배의 분 중앙값들의 중앙값(코디네이터 결정 A — 말 많은 배의 행 쏠림을 한 번 더
    누른다), 칸 값은 `cell_level` 과 같은 정의. `risk_window()` 는 같은 요약표로 서버가 같은 정의로 계산한 것 —
    브라우저 결과와 오차 0 검사용(node 검사).
  · SNR 잔차(`snr_resid`, build_risk_map.py) 층과 <b>위치 효과</b> 층(전체 기간 고정 칸 중앙값) — `pos_effect()`.
  · 원인 나누기(`risk_cause()`): 배×분 r2 = SNR 잔차 − 위치 효과, x = 그 분 수신소 배 수(또는 반경 3 km 배 수),
    설명 몫 = `explained_shares()`(분산 분해, 합성 데이터 검사 tests/datagen_view/cause_share_check.py).
  · 배 점(`risk_ships()`)·항적(`risk_track()`) — 시간 모드용. 분 모드는 브라우저가 요약표에서 만든다.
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
# 2026-10-09 코드 재정의 2(A2): 데이터 선택은 ds_015(평가) · 실해역 뿐 — ds_011·ds_008 은 코드 체계(29코드)가 달라 목록에서 뺐다
# (옛 결과 파일은 output/datagen/_backup_20261009/).
# 2026-10-28 A4: ds_024(학습 ds_016~023, 룰 §5-3 ②③·정식 국 양쪽·TX_WEAK 입도) 추가 — ds_015 항목은 비교용으로 남김
# 2026-10-30 A6: ds_033(학습 ds_025~032, SPOOF_BASE_STATION 룰 전담 · 생성기 정답 3건 수정) 추가 — ds_024·ds_015 는 비교용으로 남김
DATASETS = {"ds_033": {"key": "ds033", "label": "생성 데이터 ds_033 (평가 — 학습 ds_025~032 · 코드 15 · A6)"},
            "ds_024": {"key": "ds024", "label": "생성 데이터 ds_024 (평가 — 학습 ds_016~023 · 코드 15 · A4)"},
            "ds_015": {"key": "ds015", "label": "생성 데이터 ds_015 (평가 — 학습 ds_012~014 · 코드 15 · A2)"},
            "real": {"key": "real", "label": "부산 실해역"}}
TRUTH_DATASETS = ("ds_033", "ds_024", "ds_015")      # 정답지가 있는 벌
CODES = TH.ml_codes()            # 위협 엔진 15코드 (2026-10-09 코드 재정의 — 동결 룰베이스 EVENT9 는 참고 열)
# 코드별 속성(kind) 열 — 룰 판정의 rule_<속성>, 정답의 truth_<속성>. 화면 필터는 "CODE:속성=값" (2026-10-09 A2 (d)-11)
KIND_ATTRS = {c: tuple(a) for c, a in R.ATTR_OF_CODE.items()}
# 위반이 아닌 갈래 — 지도·표에서 위반 색이 아니라 환경 지표 색으로(결정 문서 §2-1)
NONVIOL_KINDS = {"REPORT_RATE_SLOW": frozenset({"ENV_LOSS", "UNKNOWN"}), "SPOOF_BASE_STATION": frozenset({"VDO_NA"})}
KIND_LABELS = {"ENV_LOSS": "환경성 유실", "UNKNOWN": "미상", "CONFIRMED": "과소 보고 확정", "TX_WEAK": "송신기 약함",
               "VDO_NA": "대조 불가(VDO 없음)"}
VERSIONS = ("G", "R")
JUDGES = {"rule": "룰(위협 엔진)", "xgb": "XGBoost", "knn": "kNN", "truth": "정답지(생성 벌)"}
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
    "snr_resid_med": {"label": "SNR 잔차 중앙값", "unit": "dB", "desc": "관측 SNR − 거리 기대 SNR(dB, RSSI 와 같은 거리 모델). 배별 중앙값 → 칸 중앙값. 거리 효과를 뺀 환경·혼잡 영향", "higher_is_worse": False},
    "pos_effect": {"label": "위치 효과 (전체 기간 고정)", "unit": "dB", "desc": "칸마다 전체 기간 배별 SNR 잔차 중앙값 → 칸 중앙값. 시간 창을 움직여도 안 변함 — 늘 낮은 칸 = 지리 환경(가림)", "higher_is_worse": False, "fixed": True},
}
MINUTE_COLS = ("minute", "mmsi", "lat", "lon", "n_rows", "snr_med", "rssi_resid_med", "snr_resid_med", "dist_km",
               "rule", "xgb_G", "xgb_R", "knn_G", "knn_R", "truth", "knn_unk_G", "knn_unk_R")
# + 속성(kind) 비트 열 krule_<속성>·ktruth_<속성> (비트 i = meta.kinds[code][속성][i]) — 2026-10-09 A2 (d)-11
NEAR_KM = 3.0                       # 원인 나누기 보조 x — 같은 분, 그 배 반경 3 km 안 배 수
CAUSE_BINS = 10                     # 배 수 구간(분위) 수
CAUSE_POINTS = 4000                 # 원인 패널 산점도에 보내는 점 표본 수
LAYERS_R = {
    "viol_rate": {"label": "위반 선박 비율", "unit": "%", "desc": "위반 1건 이상인 배 ÷ 칸의 배 (필터: 위협/코드)"},
    "impact":    {"label": "영향등급 가중 점수", "unit": "", "desc": "배별 최고 등급 H=3·M=2·L=1 의 합 ÷ 배 수 (임시 가중치)"},
    "unknown":   {"label": "kNN Unknown 비율", "unit": "%", "desc": "행 중 Unknown 인 비율의 배별 평균 → 칸 평균 (kNN 판정기일 때)"},
    "fp":        {"label": "오탐 지도 (생성 벌)", "unit": "%", "desc": "판정기 위반·정답 정상인 배 비율"},
    "fn":        {"label": "미탐 지도 (생성 벌)", "unit": "%", "desc": "정답 위반·판정기 정상인 배 비율"},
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
        if "snr_resid" not in df.columns:          # 후속 전 표 — build_risk_map.py 를 다시 돌리면 생긴다
            df["snr_resid"] = np.float32(np.nan)
        # 28코드(2026-10-08) 전에 만든 표나 룰베이스 판정이 없는 표(실해역)는 그 코드 열이 없다 — 0 으로 채워
        # 화면이 살아 있게 하고 meta 에 "없는 코드"를 적는다(집계에서는 양성 0 = 그 코드 판정 없음).
        absent = [c for c in CODES if f"y_rule__{c}" not in df.columns]
        if absent:
            fill = {}
            for c in absent:
                fill[f"y_rule__{c}"] = np.int8(0)
                if f"y_truth__{CODES[0]}" in df.columns:
                    fill[f"y_truth__{c}"] = np.int8(0)
                for v in VERSIONS:
                    if f"xgb_{v}__{CODES[0]}" in df.columns:
                        fill[f"xgb_{v}__{c}"] = np.int8(0); fill[f"xgb_p_{v}__{c}"] = np.float32(np.nan)
                        fill[f"knn_{v}__{c}"] = np.int8(0); fill[f"knn_p_{v}__{c}"] = np.float32(np.nan)
            df = pd.concat([df, pd.DataFrame(fill, index=df.index)], axis=1)
        hour = df["vsi_time"].dt.floor("h")
        df["hour"] = hour
        df["hod"] = hour.dt.hour.astype("int8")
        df["date"] = hour.dt.strftime("%Y-%m-%d")
        meta = json.loads(mj.read_text(encoding="utf-8")) if mj.exists() else {}
        meta["file_mtime"] = datetime.datetime.fromtimestamp(pq.stat().st_mtime).isoformat(timespec="seconds")
        meta["absent_codes"] = absent
        # 속성(kind) 열 — 표에 없으면(옛 표) 빈 열. kind 목록은 룰·정답 값의 합집합(코드별·속성별, 정렬)
        kinds: dict = {}
        for c, attrs in KIND_ATTRS.items():
            for a in attrs:
                for pfx in ("rule_", "truth_") if meta.get("has_truth") else ("rule_",):
                    col = f"{pfx}{a}"
                    if col not in df.columns:
                        df[col] = pd.Series(pd.NA, index=df.index, dtype="string")
                    # 결측은 "" 로 — object 배열 비교(==)에서 pd.NA 가 TypeError 를 내지 않게(분 요약표·집계)
                    df[col] = df[col].astype("string").str.replace(r"\.0$", "", regex=True).fillna("").astype(str)
                vals = set(df[f"rule_{a}"].unique().tolist())
                if meta.get("has_truth"):
                    vals |= set(df[f"truth_{a}"].unique().tolist())
                vals = sorted(v for v in vals if v != "")
                if vals:
                    kinds.setdefault(c, {})[a] = vals
        meta["kinds"] = kinds
        meta["nonviol_kinds"] = {c: sorted(v) for c, v in NONVIOL_KINDS.items()}
        _cache[key] = (df, meta)
        return df, meta


def run_commands(dataset: str) -> list[str]:
    k = DATASETS[dataset]["key"]
    cmds = ["# 설정은 저장소 뿌리 .env.local 에서 읽는다 — 없으면: Copy-Item .env.example .env.local"]
    if dataset == "real":
        cmds.append("./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --real --name real --site 1")
    else:
        cmds.append(f"# ml_table_{k}.parquet 는 모델 성능 탭 때 만든 것을 그대로 쓴다 (docs/datagen/2026-10-08-retrain-RUN.md)")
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


def kind_of(filt: str | None) -> dict | None:
    """필터 "CODE:속성=값" → {code, attr, kind, nonviol}. 아니면 None (2026-10-09 A2 (d)-11 속성 필터)."""
    if not filt or ":" not in filt:
        return None
    code, rest = filt.split(":", 1)
    if code not in CODES or "=" not in rest:
        raise HTTPException(422, f"속성 필터는 'CODE:속성=값' — 받은 값 '{filt}'")
    attr, kind = rest.split("=", 1)
    if attr not in KIND_ATTRS.get(code, ()):
        raise HTTPException(422, f"{code} 에 속성 {attr} 이 없습니다 ({KIND_ATTRS.get(code, ())})")
    return {"code": code, "attr": attr, "kind": kind, "nonviol": kind in NONVIOL_KINDS.get(code, ())}


def resolve_filter(filt: str | None) -> list[str]:
    """all | T1..T5 | <CODE>[,<CODE>…] | <CODE>:속성=값 → 코드 목록."""
    if not filt or filt == "all":
        return list(CODES)
    if filt.upper().startswith("T") and filt[1:].isdigit():
        rank = int(filt[1:])
        codes = [c for c in CODES if (TH.threat_of(c) or TH.Threat("", 0, "", "", "", "", "")).rank == rank]
        if not codes:
            raise HTTPException(422, f"위협 {rank} 에 배정된 코드가 없습니다")
        return codes
    k = kind_of(filt)
    if k:
        return [k["code"]]
    codes = [c for c in filt.split(",") if c]
    bad = [c for c in codes if c not in CODES]
    if bad:
        raise HTTPException(422, f"없는 코드 {bad}")
    return codes


def kind_mask(df: pd.DataFrame, judge: str, k: dict) -> np.ndarray:
    """속성 필터의 행 마스크 — 정답 판정기는 truth_<속성>, 룰·XGB·kNN 은 룰의 rule_<속성>(ML 은 코드만 예측하므로 kind 는 룰 것을 빌린다)."""
    col = f"{'truth' if judge == 'truth' else 'rule'}_{k['attr']}"
    if col not in df.columns:
        return np.zeros(len(df), bool)
    return (df[col].astype(str) == k["kind"]).to_numpy(bool)


def flags_matrix(df: pd.DataFrame, cols: dict[str, str], codes: list[str], judge: str, filt: str | None = None) -> np.ndarray:
    """행 × 코드 0/1 — 판정기 열 그대로. 속성 필터가 있으면 그 코드 열을 kind 로 자른다
    (위반 아닌 갈래 — ENV_LOSS·UNKNOWN·VDO_NA — 는 코드 플래그가 0 이므로 kind 열 자체가 마스크)."""
    F = df[[cols[c] for c in codes]].to_numpy(np.int8) if len(codes) else np.zeros((len(df), 0), np.int8)
    k = kind_of(filt)
    if k and k["code"] in codes:
        j = codes.index(k["code"])
        m = kind_mask(df, judge, k)
        F = F.copy()
        F[:, j] = m.astype(np.int8) if k["nonviol"] else (F[:, j] & m.astype(np.int8))
    return F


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
            raise HTTPException(422, f"정답지(truth)는 생성 벌({'·'.join(TRUTH_DATASETS)})에만 있습니다")
        raise HTTPException(422, f"예측 열이 없습니다({missing[0]} …) — predict_ml.py --version {version} 을 먼저")
    return cols


# ── 선박 단위 집계 ──────────────────────────────────────────────────────
def _row_level(df: pd.DataFrame, cols: dict[str, str], codes: list[str], judge: str, version: str,
               meta: dict, filt: str | None = None) -> dict[str, np.ndarray]:
    """행 단위 파생 — 위반 여부, 영향 가중치, 정답 위반 여부, Unknown. filt 에 속성(kind)이 있으면 그 갈래만."""
    F = flags_matrix(df, cols, codes, judge, filt)
    any_v = F.max(axis=1) > 0 if len(codes) else np.zeros(len(df), bool)
    w = np.array([IMPACT_W.get((TH.threat_of(c) or TH.Threat("", 0, "", "L", "", "", "")).impact, 1) for c in codes], np.int8)
    k = kind_of(filt)
    if k and k["nonviol"]:
        w = np.zeros(len(codes), np.int8)        # 위반 아닌 갈래 — 영향 점수 0
    imp = (F * w).max(axis=1) if len(codes) else np.zeros(len(df), np.int8)
    out = {"viol": any_v, "imp": imp}
    if meta.get("has_truth"):
        T = flags_matrix(df, {c: f"y_truth__{c}" for c in codes}, codes, "truth", filt)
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
    sub = df.loc[mask, ["mmsi", "lat", "lon", "snr", "rssi_resid", "snr_resid", "hour"]].copy()
    ix, iy = cell_index(sub["lat"].to_numpy(float), sub["lon"].to_numpy(float), g)
    sub["ix"], sub["iy"] = ix, iy
    for k, v in rl.items():
        sub[k] = v[mask]
    keys = ["ix", "iy"] + (["hour"] if by_hour else []) + ["mmsi"]
    agg = {"n": ("snr", "size"), "snr_med": ("snr", "median"), "resid_med": ("rssi_resid", "median"),
           "snr_resid_med": ("snr_resid", "median"), "viol": ("viol", "max"), "imp": ("imp", "max")}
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
    if "snr_resid_med" in S.columns:
        agg["snr_resid_med"] = ("snr_resid_med", "median")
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
    rl = _row_level(df, cols, codes, judge, version, meta, filt)
    S = ship_cells(df, meta, g, mask, rl)
    C = cell_level(S, ["ix", "iy"], st["snr_threshold_db"])
    fields = [c for c in C.columns if c not in ("ix", "iy")]
    cells = [{"ix": int(r.ix), "iy": int(r.iy), **{f: _clean(getattr(r, f)) for f in fields}}
             for r in C.itertuples(index=False)]
    n_ships_total = int(df.loc[mask, "mmsi"].nunique())
    pe = pos_effect(dataset, site, grid)
    res = {"dataset": dataset, "label": DATASETS[dataset]["label"], "site": site, "date": date or "all",
           "hour": "all" if hod is None else hod, "grid": g, "judge": judge, "version": version,
           "filter": filt or "all", "codes": codes, "kind": kind_of(filt), "cells": cells,
           "pos_cells": pe["cells"], "pos_effect_n_ships": pe["n_ships"],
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
            "n_codes": len(CODES), "code_scheme": "코드 15(2026-10-09 재정의)",
            # 실해역: SPOOF_POSITION_RSSI (A) 절대 잔차 경로 미적용 배지 · SPOOF_BASE_STATION 대조 불가(VDO 없음) 배지 (A2 (d)-11·12-1)
            "pos_rssi_abs_path": meta.get("pos_rssi_abs_path", True),
            "sbs_vdo_na": meta.get("sbs_vdo_na"),
            # 룰 전담 코드(2026-10-30 ①-A) — 지도용 표가 그 코드의 ML 칸에 룰 값을 실었다(build_risk_map). 화면은 "룰 전담" 배지
            "rule_only": meta.get("rule_only") or {},
            "snr_fit": _snr_fit_summary(meta.get("snr_fit")),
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
    rl = _row_level(df, cols, codes, judge, version, meta, filt)
    S = ship_cells(df, meta, g, mask, rl, by_hour=True)
    C = cell_level(S, ["ix", "iy", "hour"], st["snr_threshold_db"])
    if layer_l == "pos_effect":
        pe = pos_effect(dataset, site, grid)["map"]
        C["pos_effect"] = [pe.get((int(a), int(b))) for a, b in zip(C["ix"], C["iy"])]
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
    rl = _row_level(df, cols, codes, judge, version, meta, filt)
    FM = flags_matrix(df, cols, codes, judge, filt)[mask]
    # 시간별: 배별 SNR 중앙값 → 시간 중앙값, 배 수
    sh = sub.assign(viol=rl["viol"][mask]).groupby(["hour", "mmsi"]).agg(snr=("snr", "median"), viol=("viol", "max"), sr=("snr_resid", "median")).reset_index()
    hourly = sh.groupby("hour").agg(snr_med=("snr", "median"), n_ships=("mmsi", "size"), n_viol=("viol", "sum"), snr_resid_med=("sr", "median")).reset_index()
    rows_h = sub.groupby("hour").size()
    hourly["n_rows"] = hourly["hour"].map(rows_h).astype(int)
    # 잔차 분포(배별 중앙값 히스토그램)
    rs = sub.groupby("mmsi")["rssi_resid"].median().dropna()
    edges = np.arange(-30, 31, 2.0)
    hist, _ = np.histogram(np.clip(rs.to_numpy(), -30, 30), bins=edges)
    rs2 = sub.groupby("mmsi")["snr_resid"].median().dropna()
    hist2, _ = np.histogram(np.clip(rs2.to_numpy(), -30, 30), bins=edges)
    # 코드별 위반 배 수 (+ 속성별 갈래 — 룰 kind, 정답 판정기면 정답 kind)
    per_code = {}
    kcol = "truth" if judge == "truth" else "rule"
    for j, c in enumerate(codes):
        f = FM[:, j] > 0
        rec = {"ships": int(sub.loc[f, "mmsi"].nunique()), "rows": int(f.sum())}
        for a in KIND_ATTRS.get(c, ()):
            col = f"{kcol}_{a}"
            if col in sub.columns and f.any():
                vc = sub.loc[f, col].dropna()
                if len(vc):
                    rec.setdefault("kinds", {})[a] = {str(k_): int(v_) for k_, v_ in vc.value_counts().items()}
        per_code[c] = rec
    # 배 목록
    F = FM
    ships = []
    for m, idx in sub.groupby("mmsi").indices.items():
        fm = F[idx].max(axis=0)
        cl = [codes[i] for i in np.flatnonzero(fm)]
        ships.append({"mmsi": int(m), "rows": int(len(idx)), "codes": cl,
                      "snr_med": _clean(np.nanmedian(sub["snr"].to_numpy(float)[idx])) if np.isfinite(sub["snr"].to_numpy(float)[idx]).any() else None,
                      "resid_med": _clean(np.nanmedian(sub["rssi_resid"].to_numpy(float)[idx])) if np.isfinite(sub["rssi_resid"].to_numpy(float)[idx]).any() else None,
                      "snr_resid_med": _clean(np.nanmedian(sub["snr_resid"].to_numpy(float)[idx])) if np.isfinite(sub["snr_resid"].to_numpy(float)[idx]).any() else None,
                      "unknown": _clean(float(sub[f"knn_unknown_{version}"].to_numpy(bool)[idx].mean())) if f"knn_unknown_{version}" in sub else None})
    ships.sort(key=lambda s: (-len(s["codes"]), -s["rows"]))
    return {"ix": ix, "iy": iy, "grid": g, "judge": judge, "version": version, "codes": codes,
            "lat": float(g["lat0"] + (iy + 0.5) * g["dlat"]), "lon": float(g["lon0"] + (ix + 0.5) * g["dlon"]),
            "n_rows": int(mask.sum()), "n_ships": len(ships),
            "hourly": [{"hour": str(r.hour)[:13], "snr_med": _clean(r.snr_med), "n_ships": int(r.n_ships),
                        "n_viol": int(r.n_viol), "n_rows": int(r.n_rows), "snr_resid_med": _clean(r.snr_resid_med)} for r in hourly.itertuples(index=False)],
            "resid_hist": {"edges": edges.tolist(), "counts": hist.tolist(), "n": int(len(rs))},
            "snr_resid_hist": {"edges": edges.tolist(), "counts": hist2.tolist(), "n": int(len(rs2))},
            "pos_effect": pos_effect(dataset, site, grid)["map"].get((ix, iy)),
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
                       snr_resid_med=("snr_resid", "median"),
                       lat=("lat", "mean"), lon=("lon", "mean"), site_id=("site_id", "first")).reset_index()
        for v in vers:
            base[f"unk_{v}"] = grp[f"knn_unknown_{v}"].mean().to_numpy()
        parts = []

        def first_kind(s: pd.Series):
            s = s[(s != "") & s.notna()]
            return s.iloc[0] if len(s) else None

        for c in CODES:
            agg = {"rule_n": (f"y_rule__{c}", "sum")}
            if has_truth:
                agg["truth_n"] = (f"y_truth__{c}", "sum")
            for v in vers:
                agg[f"xgb_{v}_n"] = (f"xgb_{v}__{c}", "sum")
                agg[f"xgb_{v}_p"] = (f"xgb_p_{v}__{c}", "max")
                agg[f"knn_{v}_n"] = (f"knn_{v}__{c}", "sum")
                agg[f"knn_{v}_p"] = (f"knn_p_{v}__{c}", "max")
            # 속성(kind): 그 (배, 시간대) 의 룰 kind(첫 값) — 정답 kind 도 같이. 위반 아닌 갈래(ENV_LOSS·UNKNOWN·VDO_NA)는 행 수를 따로 센다
            attrs = KIND_ATTRS.get(c, ())
            for a_ in attrs:
                agg[f"k_{a_}"] = (f"rule_{a_}", first_kind)
                if has_truth:
                    agg[f"kt_{a_}"] = (f"truth_{a_}", first_kind)
            nv = NONVIOL_KINDS.get(c)
            if nv and attrs:
                a0 = attrs[0]
                df[f"_nv_{c}"] = df[f"rule_{a0}"].isin(list(nv)).astype(np.int8)
                agg["nonviol_n"] = (f"_nv_{c}", "sum")
            a = grp.agg(**agg)
            if nv and attrs:
                del df[f"_nv_{c}"]
            pos = a[[k for k in a.columns if k.endswith("_n") and k != "nonviol_n"]].sum(axis=1) > 0
            if "nonviol_n" in a.columns:
                pos |= a["nonviol_n"] > 0
            a = a[pos].reset_index()
            a.insert(2, "code", c)
            # kind 표시 열 하나로(속성 여럿이면 "속성=값" 을 "·" 로)
            a["kind"] = [" · ".join(f"{a_}={r[f'k_{a_}']}" for a_ in attrs if r.get(f"k_{a_}") is not None) or None
                         for r in a.to_dict("records")]
            a["truth_kind"] = ([" · ".join(f"{a_}={r[f'kt_{a_}']}" for a_ in attrs if r.get(f"kt_{a_}") is not None) or None
                                for r in a.to_dict("records")] if has_truth else None)
            a["nonviol"] = (a["nonviol_n"] > 0) & (a[[k for k in a.columns if k.endswith("_n") and k != "nonviol_n"]].sum(axis=1) == 0) if "nonviol_n" in a.columns else False
            a = a.drop(columns=[k for k in a.columns if k.startswith("k_") or k.startswith("kt_")])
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
               hours: str | None = None, kind: str | None = None):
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
            raise HTTPException(422, f"정답지는 생성 벌({'·'.join(TRUTH_DATASETS)})에만")
        m &= D[judge].fillna(False).to_numpy(bool)
    if threat and threat != "all":
        m &= D["threat"].to_numpy() == int(threat.lstrip("T"))
    if code and code != "all":
        m &= D["code"].to_numpy() == code
    if kind and kind != "all":
        # kind = "속성=값" — 룰 kind(ML 도 룰 것을 빌림). 정답 판정기면 정답 kind
        kc = D["truth_kind"] if (judge == "truth" and "truth_kind" in D.columns) else D["kind"]
        m &= kc.fillna("").astype(str).str.contains(kind, regex=False).to_numpy()
    if "nonviol" in D.columns and not (kind and kind != "all"):
        # 위반 아닌 갈래만 있는 행(ENV_LOSS·UNKNOWN·VDO_NA)은 갈래 필터를 걸었을 때만 — 기본 표는 위반·판정 양성만(옛 동작 그대로)
        m &= ~D["nonviol"].fillna(False).to_numpy(bool)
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
    if "nonviol" not in D.columns:
        D = D.assign(nonviol=False, kind=None, truth_kind=None)
    cols_out = ["hour_s", "mmsi", "code", "kind", "truth_kind", "nonviol", "threat", "impact", "provisional", "rule", "xgb", "xgb_p", "knn", "knn_p", "unk",
                "truth", "site_id", "cell", "snr_med", "resid_med", "snr_resid_med", "n_rows", "rule_n", "review", "review_memo"]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["시간대", "mmsi", "코드", "갈래(룰)", "갈래(정답)", "위반아님", "위협", "영향등급", "잠정", "룰", "XGB", "XGB확률", "kNN", "kNN투표", "Unknown비율",
                    "정답", "수신소", "칸", "SNR중앙값", "RSSI잔차중앙값", "SNR잔차중앙값", "행", "룰양성행", "우선처리점수(2단계)", "확인", "메모"])
        for r in D[cols_out].itertuples(index=False):
            r = list(r)
            w.writerow(r[:23] + [""] + r[23:])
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
        # 속성(kind)별 행·배 — 룰 kind(ML 도 빌림). 위반 아닌 갈래(ENV_LOSS·UNKNOWN·VDO_NA)는 코드 플래그와 무관하게 그 kind 행 전부
        for a in KIND_ATTRS.get(c, ()):
            col = f"rule_{a}"
            if col not in df.columns:
                continue
            kv = df[col].to_numpy(object)
            for kd in meta.get("kinds", {}).get(c, {}).get(a, []):
                nonviol = kd in NONVIOL_KINDS.get(c, ())
                mk = (kv == kd) if nonviol else ((kv == kd) & f)
                if mk.any():
                    rec.setdefault("kinds", []).append({"attr": a, "kind": kd, "nonviolation": nonviol,
                                                        "rows": int(mk.sum()), "ships": int(len(np.unique(mm[mk])))})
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
            "impact_weights": IMPACT_W, "meta": band_meta(meta), "kind_labels": KIND_LABELS,
            "nonviol_kinds": {c: sorted(v) for c, v in NONVIOL_KINDS.items()}}



# ── 후속 2026-10-08: SNR 잔차 요약 · 위치 효과 ─────────────────────────────
def _snr_fit_summary(f: dict | None) -> dict | None:
    """build_risk_map.py 가 meta 에 남긴 SNR 거리 모델 검증값 — 띠·범례용."""
    if not f or f.get("skipped") or not f.get("model"):
        return None
    return {"fit_rows": f.get("fit_rows"), "resid_med_all": f.get("resid_med_all"),
            "resid_med_normal": f.get("resid_med_normal"), "normal_ships": f.get("normal_ships"),
            "resid_std": f.get("resid_std"), "by_dist": f.get("by_dist")}


def pos_effect(dataset: str, site: int | None, grid: float) -> dict:
    """위치 효과 — <b>전체 기간 고정</b>. 칸마다 배별 SNR 잔차 중앙값 → 칸 중앙값(배 MIN_SHIPS 미만 칸은 값 없음).

    시간 창과 무관하다(창을 움직여도 안 변함). 늘 낮은 칸 = 지리 환경(가림)."""
    df, meta = load(dataset)
    key = ("pos", dataset, meta.get("file_mtime"), site, grid)
    if key in _cache:
        return _cache[key]
    g = grid_spec(grid)
    mask = _subset(df, meta, site, None, None)
    sub = df.loc[mask, ["mmsi", "lat", "lon", "snr_resid"]]
    ix, iy = cell_index(sub["lat"].to_numpy(float), sub["lon"].to_numpy(float), g)
    S = sub.assign(ix=ix, iy=iy).groupby(["ix", "iy", "mmsi"], sort=False)["snr_resid"].median().reset_index()
    C = S.groupby(["ix", "iy"], sort=False).agg(pos_effect=("snr_resid", "median"), n_ships=("mmsi", "size")).reset_index()
    C["thin"] = C["n_ships"] < MIN_SHIPS
    cells, pmap = [], {}
    for r in C.itertuples(index=False):
        v = None if (r.thin or not np.isfinite(r.pos_effect)) else float(r.pos_effect)
        cells.append({"ix": int(r.ix), "iy": int(r.iy), "pos_effect": _clean(v), "n_ships": int(r.n_ships), "thin": bool(r.thin)})
        pmap[(int(r.ix), int(r.iy))] = v
    res = {"grid": g, "cells": cells, "map": pmap, "n_ships": int(sub["mmsi"].nunique()), "n_cells": len(cells)}
    _cache[key] = res
    return res


# ── 배×분 요약표 (분 모드) ─────────────────────────────────────────────────
def _minute_t0(df: pd.DataFrame, mask: np.ndarray, date: str | None) -> pd.Timestamp:
    """분 번호의 기준 시각 — 날짜를 고르면 그 날 00:00, 전체면 첫 행의 분."""
    if date and date != "all":
        return pd.Timestamp(date)
    return pd.Timestamp(df.loc[mask, "vsi_time"].min()).floor("min")


def _judge_cols(df: pd.DataFrame, meta: dict) -> dict[str, dict[str, str]]:
    """요약표에 넣을 판정기별 코드 열 — 표에 있는 것만."""
    out = {"rule": {c: f"y_rule__{c}" for c in CODES}}
    for v in VERSIONS:
        if f"xgb_{v}__{CODES[0]}" in df.columns:
            out[f"xgb_{v}"] = {c: f"xgb_{v}__{c}" for c in CODES}
            out[f"knn_{v}"] = {c: f"knn_{v}__{c}" for c in CODES}
    if meta.get("has_truth"):
        out["truth"] = {c: f"y_truth__{c}" for c in CODES}
    return out


def _bitmask(df: pd.DataFrame, cols: dict[str, str]) -> np.ndarray:
    """코드별 0/1 열 → 비트마스크(비트 i = CODES[i])."""
    F = df[[cols[c] for c in CODES]].to_numpy(np.int8).astype(np.int32)
    return (F * (1 << np.arange(len(CODES), dtype=np.int32))).sum(axis=1).astype(np.int32)


def _minute_table(dataset: str, site: int | None, date: str | None) -> tuple[pd.DataFrame, dict]:
    """배×분 요약표 — 행 = (분, mmsi) 중 그 분에 행이 있는 것. 열은 MINUTE_COLS.

    값은 분 안 행들의 평균(lat·lon, 소수 4자리)·중앙값(snr·잔차·거리, 소수 2자리)·합(n_rows, knn_unk_*)·
    비트 OR(rule·xgb_*·knn_*·truth). 브라우저와 서버(risk_window)가 <b>같은 반올림 값</b>을 쓴다."""
    df, meta = load(dataset)
    key = ("min", dataset, meta.get("file_mtime"), site, date)
    if key in _cache:
        return _cache[key]
    with _lock:
        if key in _cache:
            return _cache[key]
        t0_ = time.time()
        mask = _subset(df, meta, site, date, None)
        sub = df.loc[mask]
        t0 = _minute_t0(df, mask, date)
        minute = ((sub["vsi_time"] - t0).dt.total_seconds() // 60).astype("int32").to_numpy()
        jc = _judge_cols(df, meta)
        T = pd.DataFrame({"minute": minute, "mmsi": sub["mmsi"].to_numpy(), "lat": sub["lat"].to_numpy(float),
                          "lon": sub["lon"].to_numpy(float), "snr": sub["snr"].to_numpy(float),
                          "rssi_resid": sub["rssi_resid"].to_numpy(float), "snr_resid": sub["snr_resid"].to_numpy(float),
                          "dist": sub["dist_site_km"].to_numpy(float)})
        masks = {k: _bitmask(sub, c) for k, c in jc.items()}
        # 속성(kind) 비트 — 코드마다 속성마다 kind 목록 순서의 비트. 룰 것과(정답 있으면) 정답 것
        for c, attrs in meta.get("kinds", {}).items():
            for a, kl in attrs.items():
                for pfx, kcol in (("krule_", f"rule_{a}"), ("ktruth_", f"truth_{a}")):
                    if kcol not in sub.columns:
                        continue
                    v = sub[kcol].to_numpy(object)
                    bits = np.zeros(len(sub), np.int32)
                    for i, kd in enumerate(kl):
                        bits |= ((v == kd).astype(np.int32) << i)
                    masks[f"{pfx}{a}"] = bits
        unk = {v: sub[f"knn_unknown_{v}"].to_numpy(bool).astype(np.int32) for v in VERSIONS if f"knn_unknown_{v}" in sub.columns}
        order = np.lexsort((T["mmsi"].to_numpy(), T["minute"].to_numpy()))
        T = T.iloc[order].reset_index(drop=True)
        keys = np.c_[T["minute"].to_numpy(), T["mmsi"].to_numpy()]
        starts = np.r_[0, np.flatnonzero((keys[1:] != keys[:-1]).any(axis=1)) + 1]
        grp = T.groupby(["minute", "mmsi"], sort=True)
        A = grp.agg(lat=("lat", "mean"), lon=("lon", "mean"), n_rows=("snr", "size"), snr_med=("snr", "median"),
                    rssi_resid_med=("rssi_resid", "median"), snr_resid_med=("snr_resid", "median"),
                    dist_km=("dist", "median")).reset_index()
        assert len(A) == len(starts), "요약표 그룹 수가 맞지 않는다"
        for k, arr in masks.items():
            A[k] = np.bitwise_or.reduceat(arr[order], starts)
        for v, arr in unk.items():
            A[f"knn_unk_{v}"] = np.add.reduceat(arr[order], starts)
        A["lat"] = A["lat"].round(4)
        A["lon"] = A["lon"].round(4)
        for c in ("snr_med", "rssi_resid_med", "snr_resid_med", "dist_km"):
            A[c] = A[c].round(2)
        A["minute"] = A["minute"].astype("int32")
        A["mmsi"] = A["mmsi"].astype("int64")
        A["n_rows"] = A["n_rows"].astype("int32")
        info = {"t0": t0.isoformat(timespec="seconds"), "n_minutes": int(A["minute"].max()) + 1 if len(A) else 0,
                "n": int(len(A)), "n_rows": int(len(sub)), "n_ships": int(sub["mmsi"].nunique()),
                "judges": list(jc), "versions": [v for v in VERSIONS if f"xgb_{v}" in jc],
                "has_truth": "truth" in jc, "seconds": round(time.time() - t0_, 2)}
        _cache[key] = (A, info)
        return A, info


def _nan_none(a) -> list:
    out = a.tolist() if hasattr(a, "tolist") else list(a)
    return [None if (isinstance(v, float) and not math.isfinite(v)) else v for v in out]


def risk_minutes_json(dataset: str, site: int | None, date: str | None) -> bytes:
    """`/api/risk_minutes` 본문(JSON bytes, 캐시) — 열 배열. GZip 은 app.py 의 미들웨어."""
    df, meta = load(dataset)
    key = ("minjson", dataset, meta.get("file_mtime"), site, date, settings()["snr_threshold_db"])
    if key in _cache:
        return _cache[key]
    A, info = _minute_table(dataset, site, date)
    t0_ = time.time()
    cols = {}
    for c in list(MINUTE_COLS) + [k for k in A.columns if k.startswith("krule_") or k.startswith("ktruth_")]:
        if c not in A.columns:
            continue
        cols[c] = _nan_none(A[c].to_numpy()) if A[c].dtype.kind == "f" else A[c].astype("int64").tolist()
    st = settings()
    w = [IMPACT_W.get((TH.threat_of(c) or TH.Threat("", 0, "", "L", "", "", "")).impact, 1) for c in CODES]
    rk = [(TH.threat_of(c).rank if TH.threat_of(c) else None) for c in CODES]
    doc = {"dataset": dataset, "site": site, "date": date or "all", **info, "codes": CODES, "impact_w": w, "threat_rank": rk,
           "kinds": meta.get("kinds", {}), "nonviol_kinds": meta.get("nonviol_kinds", {}),
           "columns": cols, "grid_origin": {"lat0": _mask()["lat0"], "lon0": _mask()["lon0"]},
           "settings": {"min_ships": MIN_SHIPS, "resid_x_db": RESID_X_DB, "snr_threshold_db": st["snr_threshold_db"]},
           "definition": "분 모드 = 배별 분 중앙값의 중앙값 → 칸 중앙값 (칸 정의는 시간 모드 cell_level 과 같음)",
           "serialize_seconds": None}
    body = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    doc["serialize_seconds"] = round(time.time() - t0_, 2)
    _cache[key] = body
    return body


def _impact_of_bits(bits: np.ndarray, codes: list[str]) -> np.ndarray:
    """비트마스크 → 필터 코드 중 켜진 코드의 최고 영향 가중치."""
    out = np.zeros(len(bits), np.int8)
    for c in codes:
        i = CODES.index(c)
        w = IMPACT_W.get((TH.threat_of(c) or TH.Threat("", 0, "", "L", "", "", "")).impact, 1)
        out = np.maximum(out, (((bits >> i) & 1) * w).astype(np.int8))
    return out


def risk_window(dataset: str, site: int | None, date: str | None, grid: float, m0: int, m1: int,
                judge: str, version: str, filt: str | None) -> dict:
    """분 창 [m0, m1) 의 칸 집계 — 브라우저와 <b>같은 요약표·같은 정의</b>로 서버가 계산(검사용).

    배 값 = 그 배의 분 중앙값들의 중앙값(snr·잔차), 위반/정답 = 비트 OR 가 필터와 겹치면, 영향 = 켜진 코드 최고 가중치의
    최댓값, Unknown = Σ knn_unk / Σ n_rows. 그다음은 시간 모드의 `cell_level` 그대로. 값은 반올림하지 않는다."""
    df, meta = load(dataset)
    _check(df, judge, version, meta)
    if grid not in GRIDS:
        raise HTTPException(422, f"grid(km) 는 {list(GRIDS)} 중 하나")
    codes = resolve_filter(filt)
    A, info = _minute_table(dataset, site, date)
    jcol = {"rule": "rule", "truth": "truth", "xgb": f"xgb_{version}", "knn": f"knn_{version}"}[judge]
    if jcol not in A.columns:
        raise HTTPException(422, f"요약표에 {jcol} 이 없습니다")
    g = grid_spec(grid)
    W = A[(A["minute"] >= m0) & (A["minute"] < m1)]
    bits = sum(1 << CODES.index(c) for c in codes)
    ix, iy = cell_index(W["lat"].to_numpy(float), W["lon"].to_numpy(float), g)
    k = kind_of(filt)
    kb = None
    kcol_r = kcol_t = None
    if k:
        kl = meta.get("kinds", {}).get(k["code"], {}).get(k["attr"], [])
        kb = (1 << kl.index(k["kind"])) if k["kind"] in kl else 0
        kcol_r, kcol_t = f"krule_{k['attr']}", f"ktruth_{k['attr']}"

    def violf(jc_, kc_):
        j = W[jc_].to_numpy(np.int64)
        if not k:
            return (j & bits) > 0
        km_ = (W[kc_].to_numpy(np.int64) & kb) > 0 if kc_ in W.columns else np.zeros(len(W), bool)
        return km_ if k["nonviol"] else (((j & bits) > 0) & km_)
    fl = violf(jcol, kcol_t if (k and judge == "truth") else kcol_r)
    imp0 = _impact_of_bits(W[jcol].to_numpy(np.int64), codes)
    imp = imp0 if not k else (np.zeros(len(W), np.int8) if k["nonviol"] else (imp0 * fl).astype(np.int8))
    S = W.assign(ix=ix, iy=iy, viol=fl, imp=imp)
    agg = {"n": ("n_rows", "sum"), "snr_med": ("snr_med", "median"), "resid_med": ("rssi_resid_med", "median"),
           "snr_resid_med": ("snr_resid_med", "median"), "viol": ("viol", "max"), "imp": ("imp", "max")}
    if "truth" in A.columns:
        S = S.assign(truth=violf("truth", kcol_t))
        agg["truth"] = ("truth", "max")
    if judge == "knn":
        S = S.assign(unk_n=W[f"knn_unk_{version}"].to_numpy())
        agg["unk_n"] = ("unk_n", "sum")
    S = S.groupby(["ix", "iy", "mmsi"], sort=False).agg(**agg).reset_index()
    if judge == "knn":
        S["unk"] = S["unk_n"] / S["n"]
    C = cell_level(S, ["ix", "iy"], settings()["snr_threshold_db"])
    fields = [c for c in C.columns if c not in ("ix", "iy")]
    cells = []
    for r in C.itertuples(index=False):
        d = {"ix": int(r.ix), "iy": int(r.iy)}
        for f in fields:
            v = getattr(r, f)
            if isinstance(v, (np.bool_, bool)):
                d[f] = bool(v)
            elif isinstance(v, (np.integer, int)):
                d[f] = int(v)
            else:
                d[f] = None if (v is None or not np.isfinite(v)) else float(v)
        cells.append(d)
    return {"dataset": dataset, "site": site, "date": date or "all", "m0": m0, "m1": m1, "t0": info["t0"], "grid": g,
            "judge": judge, "version": version, "filter": filt or "all", "cells": cells, "n_cells": len(cells),
            "n_ship_minutes": int(len(W)), "n_ships": int(W["mmsi"].nunique())}


# ── 원인 나누기 (§4 (c)(d)) ───────────────────────────────────────────────
def _quantile_bins(x: np.ndarray, nbins: int) -> tuple[np.ndarray, np.ndarray]:
    """x 를 분위 구간으로 — 같은 값이 많아 경계가 겹치면 구간이 줄어든다. (구간 번호, 경계)."""
    edges = np.unique(np.quantile(x, np.linspace(0, 1, nbins + 1)))
    if len(edges) < 2:
        return np.zeros(len(x), int), edges
    b = np.searchsorted(edges[1:-1], x, side="right")
    return b, edges


def explained_shares(r, pos, x, nbins: int = CAUSE_BINS) -> dict:
    """SNR 저하 분산 나누기 — 배×분 행 단위.

        r   = SNR 잔차(거리 효과를 뺀 dB)
        pos = 그 행이 있던 칸의 위치 효과(전체 기간 칸 중앙값)           r2 = r − pos
        x   = 그 분의 배 수(수신소 전체 또는 반경 3 km)                   r3 = r2 − median(r2 | x 의 분위 구간)

        위치 %   = (Var r  − Var r2) / Var r
        혼잡 %   = (Var r2 − Var r3) / Var r
        나머지 % = Var r3 / Var r                      (셋의 합 = 100 %)

    중앙값으로 빼므로 분산이 늘 줄지는 않는다 — 음수가 나오면 0 으로 보이되 raw 값을 같이 돌려준다.
    합성 검사: 위치만 있는 데이터 → 위치 ≈ 100 %, 혼잡만 → 혼잡 ≈ 100 % (tests/datagen_view/cause_share_check.py)."""
    r = np.asarray(r, float); pos = np.asarray(pos, float); x = np.asarray(x, float)
    ok = np.isfinite(r) & np.isfinite(pos) & np.isfinite(x)
    r, pos, x = r[ok], pos[ok], x[ok]
    n = int(len(r))
    if n < 10 or np.var(r) <= 0:
        return {"n": n, "pos": None, "cong": None, "rest": None, "bins": []}
    v0 = float(np.var(r))
    r2 = r - pos
    v1 = float(np.var(r2))
    b, edges = _quantile_bins(x, nbins)
    med = np.zeros(len(edges) + 1)
    bins = []
    for k in range(int(b.max()) + 1):
        m = b == k
        if not m.any():
            continue
        med[k] = float(np.median(r2[m]))
        q = np.percentile(r2[m], [25, 50, 75])
        bins.append({"bin": k, "x_min": float(x[m].min()), "x_max": float(x[m].max()), "x_med": float(np.median(x[m])),
                     "n": int(m.sum()), "q25": float(q[0]), "med": float(q[1]), "q75": float(q[2])})
    r3 = r2 - med[b]
    v2 = float(np.var(r3))
    raw = {"pos": (v0 - v1) / v0, "cong": (v1 - v2) / v0, "rest": v2 / v0}
    clip = {k: max(0.0, v) for k, v in raw.items()}
    tot = sum(clip.values()) or 1.0
    return {"n": n, "var_total": v0, "var_after_pos": v1, "var_after_cong": v2,
            "pos": clip["pos"] / tot, "cong": clip["cong"] / tot, "rest": clip["rest"] / tot, "raw": raw, "bins": bins,
            "r2_med": float(np.median(r2))}


def _near_counts(A: pd.DataFrame, km: float) -> np.ndarray:
    """같은 분, 그 배 위치 반경 km 안의 다른 배 수(요약표의 분 평균 위치 기준)."""
    out = np.zeros(len(A), np.int32)
    lat = np.radians(A["lat"].to_numpy(float)); lon = np.radians(A["lon"].to_numpy(float))
    minute = A["minute"].to_numpy()
    starts = np.r_[0, np.flatnonzero(minute[1:] != minute[:-1]) + 1, len(A)]
    for s, e in zip(starts[:-1], starts[1:]):
        la, lo = lat[s:e], lon[s:e]
        dlat = la[:, None] - la[None, :]
        dlon = lo[:, None] - lo[None, :]
        a = np.sin(dlat / 2) ** 2 + np.cos(la)[:, None] * np.cos(la)[None, :] * np.sin(dlon / 2) ** 2
        d = 6371.0 * 2 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
        out[s:e] = (d <= km).sum(axis=1) - 1
    return out


def risk_cause(dataset: str, site: int | None, date: str | None, grid: float) -> dict:
    """원인 나누기 — 배×분 r2 = SNR 잔차 − 위치 효과, x = 그 분 수신소 배 수(x1) / 반경 3 km 배 수(x2).
    구간별 중앙값·사분위, 시간대 선, 설명 몫(explained_shares). 캐시."""
    df, meta = load(dataset)
    if grid not in GRIDS:
        raise HTTPException(422, f"grid(km) 는 {list(GRIDS)} 중 하나")
    key = ("cause", dataset, meta.get("file_mtime"), site, date, grid)
    if key in _agg_cache:
        return _agg_cache[key]
    t0_ = time.time()
    A, info = _minute_table(dataset, site, date)
    g = grid_spec(grid)
    pe = pos_effect(dataset, site, grid)
    ix, iy = cell_index(A["lat"].to_numpy(float), A["lon"].to_numpy(float), g)
    pm = pd.DataFrame([(k[0], k[1], v) for k, v in pe["map"].items()], columns=["ix", "iy", "pos"])
    pos = pd.DataFrame({"ix": ix, "iy": iy}).merge(pm, on=["ix", "iy"], how="left")["pos"].to_numpy(float)
    r = A["snr_resid_med"].to_numpy(float)
    # x1 — 그 분에 수신소가 들은 배 수(위치 없는 행 포함)
    mask_all = _subset(df, meta, site, date, None, need_pos=False)
    t0 = pd.Timestamp(info["t0"])
    mn_all = ((df.loc[mask_all, "vsi_time"] - t0).dt.total_seconds() // 60).astype("int32")
    ships_per_min = df.loc[mask_all].groupby(mn_all.to_numpy())["mmsi"].nunique()
    x1 = A["minute"].map(ships_per_min).to_numpy(float)
    # x2 — 반경 3 km 안 배 수
    x2 = _near_counts(A, NEAR_KM).astype(float)
    sh1 = explained_shares(r, pos, x1)
    sh2 = explained_shares(r, pos, x2)
    ok = np.isfinite(r) & np.isfinite(pos)
    r2 = np.where(ok, r - pos, np.nan)
    # 시간대 선 — 분마다 수신소 배 수·r2 중앙값, 10분 이동 중앙값(가운데 맞춤)
    tm = pd.DataFrame({"minute": A["minute"].to_numpy(), "r2": r2}).groupby("minute")["r2"].median()
    mins = np.arange(0, info["n_minutes"])
    r2m = tm.reindex(mins)
    roll = r2m.rolling(10, center=True, min_periods=3).median()
    series = {"minute": mins.tolist(), "ships": _nan_none(ships_per_min.reindex(mins).to_numpy(float)),
              "r2_med": _nan_none(r2m.to_numpy()), "r2_roll10": _nan_none(roll.to_numpy())}
    # 점 표본
    idx = np.flatnonzero(ok)
    rng = np.random.default_rng(0)
    if len(idx) > CAUSE_POINTS:
        idx = np.sort(rng.choice(idx, CAUSE_POINTS, replace=False))
    pts = {"x1": _nan_none(x1[idx]), "x2": _nan_none(x2[idx]), "r2": _nan_none(r2[idx]),
           "mmsi": A["mmsi"].to_numpy()[idx].astype(int).tolist(), "minute": A["minute"].to_numpy()[idx].astype(int).tolist()}
    res = {"dataset": dataset, "label": DATASETS[dataset]["label"], "site": site, "date": date or "all", "grid": g,
           "t0": info["t0"], "n_ship_minutes": info["n"], "n_used": int(ok.sum()),
           "n_excluded_thin": int((~np.isfinite(pos)).sum()), "near_km": NEAR_KM, "bins": CAUSE_BINS,
           "shares": {"site_ships": sh1, "near_ships": sh2}, "series": series, "points": pts,
           "limit_note": "실해역 16시간 — 밤(배 적음)과 밤의 전파 환경을 완전히 가를 수 없음",
           "formula": "위치 % = (Var r − Var(r − 위치효과)) / Var r · 혼잡 % = (Var r2 − Var(r2 − 배 수 구간 중앙값)) / Var r · 나머지 = 그 나머지 (r = 배×분 SNR 잔차)",
           "snr_fit": _snr_fit_summary(meta.get("snr_fit")), "seconds": round(time.time() - t0_, 2), "meta": band_meta(meta)}
    _agg_cache[key] = res
    return res


# ── 배 점 · 항적 (시간 모드용 — 분 모드는 브라우저가 요약표에서 만든다) ─────────
def risk_ships(dataset: str, site: int | None, date: str | None, hour: str | None, judge: str, version: str,
               filt: str | None) -> dict:
    """선택(날짜·시간대) 안 배마다 마지막 위치 한 점 + 위반 여부·코드·행 수·SNR·잔차·Unknown.

    2026-10-27(A3 §1-1): 정답이 있는 벌(has_truth)이면 같은 필터로 정답 `truth`(bool)·`truth_codes` 를 함께 붙이고
    4분류 `cls`(tp·fp·fn·tn) 를 매긴다 — 단위는 <b>현재 필터 안 · 배 × 선택 창</b>(판정 1건↑ vs 정답 1건↑, 위치 있는 행).
    실해역(정답 없음)은 truth=None · cls = pos/neg. 📋 표의 행 단위 F1 과 수치가 다른 것이 정상이다."""
    df, meta = load(dataset)
    hod = None if (hour is None or hour == "all") else int(hour)
    cols = _check(df, judge, version, meta)
    codes = resolve_filter(filt)
    key = _params_key("ships", dataset, meta.get("file_mtime"), site, date, hod, judge, version, filt)
    if key in _agg_cache:
        return _agg_cache[key]
    t0_ = time.time()
    has_truth = bool(meta.get("has_truth")) and all(f"y_truth__{c}" in df.columns for c in codes)
    mask = _subset(df, meta, site, date, hod)
    FA = flags_matrix(df, cols, codes, judge, filt)
    order = np.argsort(df.loc[mask, "vsi_time"].to_numpy(), kind="stable")
    sub = df.loc[mask].iloc[order]
    F = FA[mask][order]
    S = sub.assign(**{f"f{i}": F[:, i] for i in range(len(codes))})
    agg = {"lat": ("lat", "last"), "lon": ("lon", "last"), "t_last": ("vsi_time", "last"), "n_rows": ("lat", "size"),
           "snr_med": ("snr", "median"), "resid_med": ("rssi_resid", "median"), "snr_resid_med": ("snr_resid", "median")}
    for i in range(len(codes)):
        agg[f"f{i}"] = (f"f{i}", "max")
    if has_truth:
        # 정답 — 같은 코드 목록·같은 갈래 필터(ktruth_ 는 kind_mask 가 judge="truth" 일 때 truth_<속성> 열을 쓴다)
        TA = flags_matrix(df, {c: f"y_truth__{c}" for c in codes}, codes, "truth", filt)[mask][order]
        S = S.assign(**{f"t{i}": TA[:, i] for i in range(len(codes))})
        for i in range(len(codes)):
            agg[f"t{i}"] = (f"t{i}", "max")
    if judge == "knn":
        agg["unk"] = (f"knn_unknown_{version}", "mean")
    G = S.groupby("mmsi", sort=False).agg(**agg).reset_index()
    ships = []
    n_cls = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for r in G.itertuples(index=False):
        cl = [codes[i] for i in range(len(codes)) if getattr(r, f"f{i}") > 0]
        rec = {"mmsi": int(r.mmsi), "lat": round(float(r.lat), 5), "lon": round(float(r.lon), 5),
               "t": str(r.t_last)[11:19], "n_rows": int(r.n_rows), "viol": bool(cl), "codes": cl,
               "snr_med": _clean(r.snr_med), "resid_med": _clean(r.resid_med), "snr_resid_med": _clean(r.snr_resid_med),
               "unk": _clean(float(r.unk)) if judge == "knn" else None}
        if has_truth:
            tl = [codes[i] for i in range(len(codes)) if getattr(r, f"t{i}") > 0]
            rec["truth"], rec["truth_codes"] = bool(tl), tl
            rec["cls"] = ("tp" if tl else "fp") if cl else ("fn" if tl else "tn")
            n_cls[rec["cls"]] += 1
        else:
            rec["truth"], rec["truth_codes"], rec["cls"] = None, None, ("pos" if cl else "neg")
        ships.append(rec)
    res = {"dataset": dataset, "site": site, "date": date or "all", "hour": "all" if hod is None else hod,
           "judge": judge, "version": version, "filter": filt or "all", "ships": ships, "n_ships": len(ships),
           "n_viol": sum(1 for s in ships if s["viol"]), "has_truth": has_truth,
           "n_truth": sum(1 for s in ships if s["truth"]) if has_truth else None,
           "n_cls": n_cls if has_truth else None,
           "unit": "현재 필터 안 · 배 × 선택 창(판정 1건↑ vs 정답 1건↑, 위치 있는 행) — 📋 행 단위 F1 과 다름",
           "seconds": round(time.time() - t0_, 3)}
    _agg_cache[key] = res
    return res


def risk_track(dataset: str, site: int | None, date: str | None, hour: str | None, mmsi: int, max_points: int = 4000) -> dict:
    """선택한 배의 선택 안 항적(시각순 위치)."""
    df, meta = load(dataset)
    hod = None if (hour is None or hour == "all") else int(hour)
    mask = _subset(df, meta, site, date, hod) & (df["mmsi"].to_numpy() == mmsi)
    sub = df.loc[mask, ["vsi_time", "lat", "lon", "snr", "snr_resid"]].sort_values("vsi_time")
    n = len(sub)
    if n > max_points:
        sub = sub.iloc[np.linspace(0, n - 1, max_points).astype(int)]
    return {"mmsi": mmsi, "n_rows": int(n), "n_points": int(len(sub)),
            "points": [[round(float(a), 5), round(float(b), 5), str(t)[11:19]] for a, b, t in zip(sub["lat"], sub["lon"], sub["vsi_time"])]}


def risk_state() -> dict:
    """탭이 처음 열릴 때 — 데이터 벌별 준비 상태, 타일, 설정, 코드·위협 목록, 육지 격자."""
    st = settings()
    ds = {}
    for name in DATASETS:
        pq, mj = dataset_files(name)
        if pq.exists():
            _, meta = load(name)
            ds[name] = {"ready": True, "label": DATASETS[name]["label"], **band_meta(meta),
                        "sites": [int(meta.get("site", 1))], "kinds": meta.get("kinds", {})}
        else:
            ds[name] = {"ready": False, "label": DATASETS[name]["label"], "commands": run_commands(name)}
    m = _mask()
    return {"datasets": ds, "settings": st, "tiles_ok": tiles_ok(st["tile_url"]),
            "tiles_ok_light": tiles_ok(st["tile_url_light"]) if st["tile_url_light"] else None,
            "codes": code_info(), "threats": threat_list(), "judges": JUDGES,
            "kind_attrs": {c: list(a) for c, a in KIND_ATTRS.items()}, "nonviol_kinds": {c: sorted(v) for c, v in NONVIOL_KINDS.items()},
            "kind_labels": KIND_LABELS, "code_scheme": "15코드(2026-10-09 재정의)",
            "layers_l": LAYERS_L, "layers_r": LAYERS_R, "near_km": NEAR_KM, "cause_bins": CAUSE_BINS,
            "sea_mask": {"cell_deg": m["cell_deg"], "lat0": m["lat0"], "lon0": m["lon0"], "cells": m["cells"]},
            "review_file": str(REVIEW_JSONL.relative_to(config.ROOT)).replace("\\", "/")}
