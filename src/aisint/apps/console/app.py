"""M4 — 판정 웹앱 (FastAPI).

실행: ./venv/bin/uvicorn loop.webapp.app:app --app-dir src --port 8765
사람이 서류철을 보고 승격/기각 → judgments.jsonl 저장 → 재학습 버튼 →
신규 카테고리 자동 분류 검증까지 이 화면에서 이뤄진다 (특허 도 5의 하단부).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from aisint.core import config
from aisint.engines.knn import registry
from aisint.engines.knn.classify import Engine
from aisint.core.codes import EVENT9
from aisint.engines.knn import retrain as retrain_mod

app = FastAPI(title="ais_integrity_loop 판정 콘솔")
STATIC = Path(__file__).parent / "static"

# 응답 GZip (2026-10-08 후속 §3) — 배×분 요약표(/api/risk_minutes, 실해역 ≈17 MB → 2 MB)가 이유.
# 1 KB 넘는 응답은 전부 압축하고 작은 응답·기존 응답에는 무해하다(브라우저가 알아서 푼다).
from starlette.middleware.gzip import GZipMiddleware  # noqa: E402
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=6)

_state: dict = {"engine": None, "table": None, "bucket": None,
                "engine_mtime": None, "table_mtime": None}

# 리뷰 결함 수정(2026-08-18): CLI 재학습·재ingest 후 웹앱이 stale 캐시로
# 두 아티팩트 세대를 섞던 문제 — 파일 mtime 이 바뀌면 자동 재로드한다.
_ENGINE_FILES = ("reference.joblib", "percode.joblib", "gate.json",
                 "thresholds.json")


def _mtime(*paths) -> tuple:
    return tuple(p.stat().st_mtime if p.exists() else None for p in paths)


def engine() -> Engine:
    now = _mtime(*(config.ARTIFACTS / f for f in _ENGINE_FILES))
    if _state["engine"] is None or _state["engine_mtime"] != now:
        _state["engine"] = Engine()
        _state["engine_mtime"] = now
    return _state["engine"]


def table() -> pd.DataFrame:
    now = _mtime(config.DATA / "table.parquet")
    if _state["table"] is None or _state["table_mtime"] != now:
        _state["table"] = pd.read_parquet(config.DATA / "table.parquet")
        _state["bucket"] = pd.read_parquet(
            config.ARTIFACTS / "buckets.parquet")["bucket"]
        _state["table_mtime"] = now
    return _state["table"]


def dossiers() -> dict:
    return json.load(open(config.DATA / "dossiers" / "dossiers.json"))


# ── 모델 성능 탭 (2026-10-01) — 생성 데이터 두 버전(G·R)의 kNN 홈과 채점 결과 ─────────
# 실해역 홈(AISINT_KNN_HOME)과 무관하게 output/knn/homes/ 아래 두 홈만 연다. 이름을 고정해
# 두는 것은 경로 조작(../)으로 다른 홈·원장을 읽지 못하게 하려는 것이다.
DATAGEN_HOMES = ("datagen_G", "datagen_R")
COMPARE_JSON = config.OUTPUT / "datagen" / "model_compare.json"
FEATURE_JSON = config.OUTPUT / "datagen" / "ml_features_percode.json"   # select_features.py 의 selection 블록
# 학습·평가 전이면 화면에 그대로 보여 줄 명령 — docs/datagen/2026-10-01-model-compare-RUN.md 와 같다
RUN_COMMANDS = [
    "# 설정은 저장소 뿌리 .env.local 에서 읽는다 — 없으면: Copy-Item .env.example .env.local",
    "# 전체 순서(학습 ds_025~032 · 평가 ds_033 · 15코드 · 2026-10-30 A6)는 docs/datagen/2026-10-30-retrain-ds025-033-RUN.md — 요지:",
    "./venv/Scripts/python.exe scripts/datagen/ship_groups.py --train ds_025,ds_026,ds_027,ds_028,ds_029,ds_030,ds_031,ds_032 --eval ds_033 --unit family --eval-share 0.6 --stations both",
    "./venv/Scripts/python.exe scripts/datagen/build_ml_table.py --name ds033 --truth ds_033 --role eval "
    "--since '2020-04-08 09:00' --until '2020-04-09 09:00' --groups output/datagen/ship_groups.json --rules-dir none --keep-groups A,B,F,S",
    "./venv/Scripts/python.exe scripts/datagen/merge_ml_tables.py --tables ds025,ds026,ds027,ds028,ds029,ds030,ds031,ds032 --name train",
    "./venv/Scripts/python.exe scripts/datagen/train_ml.py --target truth --table output/datagen/ml_table_train.parquet --refit-all",
    "./venv/Scripts/python.exe scripts/datagen/train_ml.py --target rule --table output/datagen/ml_table_train.parquet --refit-all",
    "./venv/Scripts/python.exe scripts/datagen/train_knn.py --target truth --table output/datagen/ml_table_train.parquet --metric cosine "
    "--eval-table output/datagen/ml_table_ds033.parquet",
    "./venv/Scripts/python.exe scripts/datagen/train_knn.py --target rule --table output/datagen/ml_table_train.parquet --metric cosine "
    "--eval-table output/datagen/ml_table_ds033.parquet",
    "./venv/Scripts/python.exe scripts/datagen/compare_models.py --train-table output/datagen/ml_table_train.parquet "
    "--eval-table output/datagen/ml_table_ds033.parquet --note 'A6 재학습 2026-10-30 (ds_025~032 → ds_033)'",
]


def _band(meta: dict) -> dict:
    """띠 — 학습 벌 · 평가 벌 · 시험지 채점 횟수 (2026-10-08 A2 §1-10). model_compare.json 의 meta 에서."""
    tr, ev = meta.get("train") or {}, meta.get("eval") or {}
    sc = meta.get("eval_scorings") or {}
    runs = lambda s: (s or "").replace("+", "·")
    return {"train": runs(tr.get("truth")) or tr.get("table"), "eval": runs(ev.get("truth")) or ev.get("table"),
            "eval_scorings": sc.get("count"), "eval_groups": ev.get("groups"), "eval_ships": ev.get("ships"),
            "eval_ships_in_table": ev.get("ships_in_table"), "group_unit": ev.get("group_unit"),
            "group_eval_share": ev.get("group_eval_share"),
            "n_codes": len(meta.get("codes") or []), "code_scheme": "코드 15(2026-10-09 재정의)" if len(meta.get("codes") or []) == 15 else f"코드 {len(meta.get('codes') or [])}",
            "text": f"학습 {runs(tr.get('truth')) or tr.get('table')} · 평가 {runs(ev.get('truth')) or ev.get('table')}"
                    + (f" · 시험지 채점 {sc['count']}회" if sc.get("count") else "")
                    + (" · 코드 15(2026-10-09 재정의)" if len(meta.get("codes") or []) == 15 else "")}


def _datagen_home(home: str):
    if home not in DATAGEN_HOMES:
        raise HTTPException(422, f"홈은 {list(DATAGEN_HOMES)} 중 하나 — 받은 값 '{home}'")
    return config.OUTPUT / "knn" / "homes" / home


def _home_dossiers(home: str) -> dict:
    f = _datagen_home(home) / "data" / "dossiers" / "dossiers.json"
    if not f.exists():
        raise HTTPException(404, f"{home} 지도 데이터 없음 — 아직 학습·평가 전입니다 "
                                 f"(scripts/datagen/train_knn.py --eval-table … 실행)")
    return json.loads(f.read_text(encoding="utf-8"))


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


# 탭별 스크립트(risk.js 등)는 /static 아래서 — 외부 CDN 없음(사내망)
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


@app.get("/api/state")
def state():
    d = dossiers()
    decisions = registry.latest_decisions()
    for item in d["dossiers"]:
        rec = decisions.get(item["id"])
        item["status"] = rec["decision"] if rec else "pending"
        item["category"] = rec.get("category") if rec else None
    store = pd.read_parquet(config.DATA / "unknown_store.parquet")
    return {
        "version": registry.model_version(),
        "categories": registry.load_categories(),
        "n_base_categories": len(EVENT9),
        "warehouse": {"n_unknown": int(len(store)),
                      "n_clustered": int((store["cluster"] >= 0).sum()),
                      "noise_rate": d["noise_rate"], "eps": d["eps"]},
        "gate": engine().gate,
        "dossiers": [{k: v for k, v in item.items() if k != "samples"}
                     for item in d["dossiers"]],
    }


@app.get("/api/map")
def cluster_map(method: str = "pca", home: str | None = None):
    """군집 조감도 — 참조 구름·Unknown 군집·중심점의 3D 투영.

    method 로 투영 방식을 고른다: pca(선형, 기본) · kpca · isomap · tsne(비선형).
    run_cluster 가 네 방식을 미리 계산해 두므로 여기서는 고르기만 한다. 예전
    dossiers.json(pca 뿐)도 그대로 읽힌다.

    home(선택, 2026-10-01) — datagen_G · datagen_R 이면 그 생성 데이터 홈의 지도를 연다
    (모델 성능 탭). 안 주면 예전과 같이 이 콘솔의 홈이다.
    """
    d = dossiers() if home is None else _home_dossiers(home)
    base = d.get("map")
    if not base:
        raise HTTPException(404, "지도 데이터 없음 — scripts/knn/run_cluster.py 를 "
                                 "다시 실행하면 생성됩니다")
    methods = base.get("methods") or [
        {"key": "pca", "label": "PCA", "kind": "선형", "note": ""}]
    if method == "pca":
        block = {k: v for k, v in base.items() if k not in ("alt", "methods")}
    else:
        block = (base.get("alt") or {}).get(method)
        if block is None:
            raise HTTPException(404, f"없는 투영 방식 '{method}' — "
                                     f"쓸 수 있는 것: {[m['key'] for m in methods]}")
        if "error" in block:
            raise HTTPException(422, f"'{method}' 투영이 실패했습니다: {block['error']}")
    return {"map": block, "method": method, "methods": methods,
            "eps": d["eps"], "noise_rate": d["noise_rate"]}


@app.get("/api/compare")
def compare(version: str = "G"):
    """모델 성능 — 한 버전의 19코드 × (룰·XGBoost·kNN) × 지표 (compare_models.py 산출물)."""
    if version not in ("G", "R"):
        raise HTTPException(422, "version 은 G 또는 R")
    home = f"datagen_{version}"
    map_ready = (_datagen_home(home) / "data" / "dossiers" / "dossiers.json").exists()
    if not COMPARE_JSON.exists():
        return {"ready": False, "version": version, "map_ready": map_ready, "home": home,
                "message": "아직 학습·평가 전 — 아래 명령을 실행하세요",
                "commands": RUN_COMMANDS}
    doc = json.loads(COMPARE_JSON.read_text(encoding="utf-8"))
    return {"ready": True, "version": version, "home": home, "map_ready": map_ready,
            "meta": doc.get("meta", {}), "band": _band(doc.get("meta", {})),
            "rows": [r for r in doc.get("rows", []) if r.get("version") == version],
            "fidelity": [r for r in doc.get("fidelity", []) if r.get("version") == version],
            "known_bad": doc.get("known_bad"), "commands": RUN_COMMANDS,
            # 속성(kind)별 F1 — 참고 표(2026-10-09 A2). 룰 행("-")은 두 버전에 같이
            "kind_rows": [r for r in doc.get("kind_rows", []) if r.get("version") in (version, "-")],
            "features": _feature_summary()}


def _feature_summary() -> dict | None:
    """코드별 핵심 feature 상위 5 + SHAP 몫 — ml_features_percode.json 의 selection (2026-10-08 §2-6)."""
    if not FEATURE_JSON.exists():
        return None
    cfg = json.loads(FEATURE_JSON.read_text(encoding="utf-8"))
    sel = cfg.get("selection")
    if not sel:
        return {"ready": False, "message": "아직 SHAP 거르기 전 — scripts/datagen/select_features.py 실행"}
    rows = []
    for c in cfg.get("codes", []):
        r = (sel.get("per_code") or {}).get(c) or {}
        share = r.get("shap_share") or {}
        kept = r.get("kept") or []
        top = sorted(((f, share.get(f, 0.0)) for f in kept), key=lambda x: -x[1])[:5]
        rows.append({"code": c, "trained": r.get("trained") is not False, "reason": r.get("reason"),
                     "n_candidates": len(r.get("candidates") or cfg.get("candidates") or []),
                     "n_kept": len(kept), "kept_share": round(sum(share.get(f, 0.0) for f in kept), 4) if share else None,
                     "top": [{"feature": f, "share": round(v, 4)} for f, v in top],
                     "reverted": r.get("reverted"), "f1_all": r.get("f1_all"), "f1_final": r.get("f1_final"),
                     "winsor": bool((r.get("winsorize") or {}).get("adopted"))})
    knn = sel.get("knn") or {}
    return {"ready": True, "meta": sel.get("meta"), "rows": rows,
            "knn": {"adopted": knn.get("adopted"), "n_kept": len(knn.get("kept") or []),
                    "n_baseline": len(knn.get("baseline") or cfg.get("knn") or [])},
            "forward": cfg.get("forward"), "desc": {k: v.get("desc") for k, v in (cfg.get("features") or {}).items()}}


# ── 거리 공식 비교 탭 (2026-10-06) — compare_knn_metrics.py 산출물을 버전별로 ─────────
KNN_METRICS_JSON = config.OUTPUT / "datagen" / "knn_metric_compare.json"
# 결과가 없으면 화면에 보여 줄 명령 — docs/datagen/2026-10-06-knn-metric-compare-RUN.md 와 같다
KNN_METRICS_COMMANDS = [
    "# 학습표·평가표(ml_table_train/ds033)는 모델 성능 탭 때 만든 것을 그대로 쓴다",
    "./venv/Scripts/python.exe scripts/datagen/compare_knn_metrics.py --fresh --eval-table output/datagen/ml_table_ds033.parquet",
    "# 오래 걸리면 공식 하나씩 (결과 파일에 합쳐진다):",
    "./venv/Scripts/python.exe scripts/datagen/compare_knn_metrics.py --metrics nca",
]


@app.get("/api/knn_metrics")
def knn_metrics(version: str = "G"):
    """거리 공식 비교 — 한 버전의 19코드 × 6공식 × (gated·ungated) 지표."""
    if version not in ("G", "R"):
        raise HTTPException(422, "version 은 G 또는 R")
    if not KNN_METRICS_JSON.exists():
        raise HTTPException(404, {"message": "아직 거리 공식 비교 전 — 아래 명령을 실행하세요",
                                  "commands": KNN_METRICS_COMMANDS})
    doc = json.loads(KNN_METRICS_JSON.read_text(encoding="utf-8"))
    cmp_meta = json.loads(COMPARE_JSON.read_text(encoding="utf-8")).get("meta", {}) if COMPARE_JSON.exists() else {}
    summary = [s for s in doc.get("summary", []) if s.get("version") == version]
    order = doc.get("meta", {}).get("metrics_order", [])
    present = {s["metric"] for s in summary}
    return {"version": version, "meta": doc.get("meta", {}), "band": _band(cmp_meta) if cmp_meta else None,
            "metrics": [m for m in order if m in present],
            "rows": [r for r in doc.get("rows", []) if r.get("version") == version],
            "summary": summary, "fair": doc.get("fair", {}),
            "commands": KNN_METRICS_COMMANDS}


# ── 위험 해역 지도 · ML 결과 표 · 위협 종별 집계 (2026-10-08) — 데이터 층은 risk.py ─────────
from . import risk as RK  # noqa: E402
from fastapi.responses import PlainTextResponse, Response  # noqa: E402


@app.get("/api/risk_state")
def risk_state():
    """탭 초기화 — 데이터 벌 준비 상태·타일 서버·설정(.env.local)·코드/위협 목록·육지 격자."""
    return RK.risk_state()


@app.get("/api/risk_map")
def risk_map(dataset: str = "ds_033", site: int | None = None, date: str | None = "all",
             grid: float = RK.DEFAULT_GRID, hour: str | None = "all", judge: str = "rule",
             version: str = "G", filter: str | None = "all"):
    """칸 집계 JSON — 왼쪽(수신 상태)·오른쪽(위반) 층 값을 칸마다 한 번에. 캐시: 표 mtime + 파라미터."""
    return RK.risk_map(dataset, site, date, float(grid), hour, judge, version, filter)


@app.get("/api/risk_scatter")
def risk_scatter(dataset: str = "ds_033", site: int | None = None, date: str | None = "all",
                 grid: float = RK.DEFAULT_GRID, judge: str = "rule", version: str = "G",
                 filter: str | None = "all", layer_l: str = "snr_med", layer_r: str = "viol_rate"):
    """칸×시간대 산점도 점."""
    return RK.risk_scatter(dataset, site, date, float(grid), judge, version, filter, layer_l, layer_r)


@app.get("/api/risk_cell")
def risk_cell(dataset: str, ix: int, iy: int, site: int | None = None, date: str | None = "all",
              grid: float = RK.DEFAULT_GRID, judge: str = "rule", version: str = "G", filter: str | None = "all"):
    """칸 클릭 상세."""
    return RK.risk_cell(dataset, site, date, float(grid), ix, iy, judge, version, filter)


@app.get("/api/risk_table")
def risk_table(dataset: str = "ds_033", version: str = "G", judge: str | None = "any", threat: str | None = "all",
               code: str | None = "all", p_min: float | None = None, p_max: float | None = None,
               date: str | None = "all", hour: str | None = "all", grid: float = RK.DEFAULT_GRID,
               cell: str | None = None, mmsi: int | None = None, diff_only: bool = False,
               unreviewed_only: bool = False, sort: str | None = None, desc: bool = False,
               page: int = 1, size: int = 50, format: str = "json", hours: str | None = None, kind: str | None = "all"):
    """ML 결과 표(§e) — 행 = 배 × 코드 × 시간대. format=csv 면 필터 적용분 CSV. cell 은 ";" 로 여럿, hours 는 "," 로 여럿.
    kind = "속성=값" 이면 그 갈래만(2026-10-09 A2 — 위반 아닌 갈래 ENV_LOSS·UNKNOWN·VDO_NA 는 이때만 표에 나온다)."""
    out = RK.risk_table(dataset, version, judge, threat, code, p_min, p_max, date, hour, float(grid), cell, mmsi,
                        diff_only, unreviewed_only, sort, desc, max(1, page), max(1, min(size, 2000)), format, hours, kind)
    if format == "csv":
        return PlainTextResponse(out, media_type="text/csv; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="risk_table_{dataset}_{version}.csv"'})
    return out


class RiskReview(BaseModel):
    dataset: str
    mmsi: int
    code: str
    hour: str                  # "YYYY-MM-DD HH"
    verdict: str               # correct | wrong | hold | clear
    memo: str = ""
    judge: str | None = None
    version: str | None = None


@app.get("/api/risk_review")
def risk_review_get(dataset: str = "ds_033"):
    """확인 표시 현재 값 — 같은 키(mmsi·code·hour)의 마지막 줄."""
    rv = RK.review_latest(dataset)
    return {"dataset": dataset, "n": len(rv), "items": [r for r in rv.values()]}


@app.post("/api/risk_review")
def risk_review_post(r: RiskReview):
    """확인 표시 저장 — output/datagen/risk_review.jsonl 에 append-only."""
    return RK.review_append(r.model_dump())


@app.get("/api/risk_summary")
def risk_summary(dataset: str = "ds_033", version: str = "G", model: str = "xgb"):
    """위협 종별 집계(§f)."""
    return RK.risk_summary(dataset, version, model)


# ── 후속 2026-10-08: 분 단위 창(브라우저 집계) · 위치/혼잡 원인 나누기 · 배 점 ───────────
@app.get("/api/risk_minutes")
def risk_minutes(dataset: str = "ds_033", site: int | None = None, date: str | None = "all"):
    """배×분 요약표 — 열 배열 JSON(GZip). 데이터·수신소·날짜가 바뀔 때만 받고, 창 집계는 브라우저가 한다.
    본문은 서버가 직렬화해 캐시해 둔 bytes 그대로."""
    return Response(content=RK.risk_minutes_json(dataset, site, date), media_type="application/json")


@app.get("/api/risk_window")
def risk_window(dataset: str = "ds_033", site: int | None = None, date: str | None = "all",
                grid: float = RK.DEFAULT_GRID, m0: int = 0, m1: int = 10, judge: str = "rule",
                version: str = "G", filter: str | None = "all"):
    """분 창 [m0, m1) 칸 집계 — 브라우저와 같은 요약표·같은 정의로 서버가 계산(검사용, 반올림 없음)."""
    return RK.risk_window(dataset, site, date, float(grid), m0, m1, judge, version, filter)


@app.get("/api/risk_cause")
def risk_cause(dataset: str = "ds_033", site: int | None = None, date: str | None = "all", grid: float = RK.DEFAULT_GRID):
    """원인 나누기 — 위치 효과(전체 기간 칸 중앙값) vs 혼잡(그 분 배 수) 설명 몫, 구간별 중앙값·사분위, 시간대 선."""
    return RK.risk_cause(dataset, site, date, float(grid))


@app.get("/api/risk_ships")
def risk_ships(dataset: str = "ds_033", site: int | None = None, date: str | None = "all", hour: str | None = "all",
               judge: str = "rule", version: str = "G", filter: str | None = "all"):
    """배 점(시간 모드) — 선택 안 배마다 마지막 위치·위반·코드·SNR·잔차."""
    return RK.risk_ships(dataset, site, date, hour, judge, version, filter)


@app.get("/api/risk_track")
def risk_track(dataset: str, mmsi: int, site: int | None = None, date: str | None = "all", hour: str | None = "all"):
    """선택한 배의 항적(시간 모드)."""
    return RK.risk_track(dataset, site, date, hour, mmsi)


@app.get("/api/dossier/{did}")
def dossier_detail(did: str):
    for item in dossiers()["dossiers"]:
        if item["id"] == did:
            rec = registry.latest_decisions().get(did)
            item["status"] = rec["decision"] if rec else "pending"
            item["judgment"] = rec
            return item
    raise HTTPException(404, f"서류철 {did} 없음")


class Judgment(BaseModel):
    dossier: str
    decision: str                 # promote | reject | hold
    category: str | None = None
    label_mode: str = "definition"
    definition: str | None = None
    note: str = ""
    by: str = "user"


@app.post("/api/judge")
def judge(j: Judgment):
    row_ids: list[int] | None = None
    if j.decision == "promote":
        if not j.category:
            raise HTTPException(422, "승격에는 카테고리 이름이 필요합니다")
        if j.label_mode == "rows":
            # 리뷰 결함 수정: cluster 번호는 휘발성 — 판정 시점 행을 스냅샷
            store = pd.read_parquet(config.DATA / "unknown_store.parquet")
            cluster = int(j.dossier[1:]) - 1
            row_ids = [int(i) for i in
                       store.loc[store["cluster"] == cluster, "row_id"]]
            if not row_ids:
                raise HTTPException(422, f"{j.dossier} 군집 행을 찾을 수 없습니다"
                                         " (재군집 후 서류철이 갱신됐는지 확인)")
        if j.label_mode == "definition":
            if not j.definition:
                raise HTTPException(422, "definition 방식에는 조건식이 필요합니다")
            try:
                m = table().eval(j.definition)
                n = int(pd.Series(m).fillna(False).astype(bool).sum())
            except Exception as e:
                raise HTTPException(422, f"조건식 오류: {e}")
            if n == 0:
                raise HTTPException(422, "조건식에 해당하는 행이 0건입니다")
    rec = j.model_dump()
    if row_ids is not None:
        rec["row_ids"] = row_ids
    return registry.append_judgment(rec)


@app.post("/api/retrain")
def retrain():
    result = retrain_mod.run()
    _state["engine"] = None          # 새 참조 지도 로드
    return result


@app.get("/api/preview_definition")
def preview_definition(q: str):
    """조건식이 몇 행에 해당하는지 미리보기 (승격 폼 도우미)."""
    try:
        m = pd.Series(table().eval(q)).fillna(False).astype(bool)
    except Exception as e:
        raise HTTPException(422, f"조건식 오류: {e}")
    return {"n_rows": int(m.sum())}


@app.get("/api/verify/{category}")
def verify(category: str):
    """성공 기준 검증 — 승격 카테고리가 재분류에서 자동 부여되는가.

    검증 표본: 카테고리에 해당하지만 **참조 지도에 편입되지 않은** 행
    (승격 행의 나머지 절반) → 재학습된 엔진으로 judge → 부여율 보고.
    """
    cats = registry.load_categories()
    if category not in cats:
        raise HTTPException(404, f"{category} 는 등록된 카테고리가 아닙니다")
    t = table()
    c = cats[category]
    if c["label_mode"] == "definition":
        m = pd.Series(t.eval(c["definition"])).fillna(False).astype(bool)
    else:
        store = pd.read_parquet(config.DATA / "unknown_store.parquet")
        cluster = int(c["source_dossier"][1:]) - 1
        m = pd.Series(False, index=t.index)
        m.loc[store.loc[store["cluster"] == cluster, "row_id"]] = True
    import joblib
    art = joblib.load(config.ARTIFACTS / "reference.joblib")
    in_ref = pd.Index(art.get("extra_ref_rows", {}).get(category, []))
    cand = t.index[m].difference(in_ref)
    if len(cand) == 0:
        return {"category": category, "n_eval": 0,
                "message": "참조 밖 해당 행이 없어 검증 불가"}
    rng = np.random.default_rng(0)
    if len(cand) > 500:
        cand = pd.Index(rng.choice(cand.to_numpy(), 500, replace=False))
    out = engine().judge(t.loc[cand])
    assigned = float((out[category] == 1).mean()) if category in out else 0.0
    return {"category": category, "n_eval": int(len(cand)),
            "assigned_rate": round(assigned, 3),
            "verdicts": out["verdict"].value_counts().to_dict(),
            "mean_prob": round(float(out[f"p_{category}"].mean()), 3)
            if f"p_{category}" in out else None}


# ── VDE-TER 5코드 (2026-11-06 A7) — 📊 비교 표의 VDE 블록 · 📡 VDE 판정 목록 ─────────
# AIS 탭들과 따로 읽는다(파일이 따로다). 산출물이 없으면 ready=False 와 실행 명령만 — 기존 탭 동작은 그대로.
VDE_DIR = config.OUTPUT / "datagen" / "vde"
VDE_COMMANDS = [
    "# 전체 순서는 docs/datagen/2026-11-06-vde-pipeline-RUN.md — 요지:",
    r".\load_vde.ps1 ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033",
    "./venv/Scripts/python.exe scripts/datagen/run_vde.py ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033",
    "./venv/Scripts/python.exe scripts/datagen/build_vde_ml.py ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033 --merge",
    "./venv/Scripts/python.exe scripts/datagen/vde_ml.py final",
    "./venv/Scripts/python.exe scripts/datagen/vde_ml.py score",
]
VDE_MODELS = {"rule": "룰", "G_xgb": "G XGBoost", "G_knn": "G kNN", "R_xgb": "R XGBoost", "R_knn": "R kNN"}
_vde_cache: dict = {"mtime": None, "rows": None}


@app.get("/api/vde_compare")
def vde_compare():
    """VDE 5코드 × (룰 · G XGB · G kNN · R XGB · R kNN) F1 — vde_ml.py score 산출물(model_compare_vde.json)."""
    p = VDE_DIR / "model_compare_vde.json"
    if not p.exists():
        return {"ready": False, "message": "VDE 층 아직 채점 전", "commands": VDE_COMMANDS}
    doc = json.loads(p.read_text(encoding="utf-8"))
    return {"ready": True, **{k: doc.get(k) for k in ("created", "eval_truth", "scope", "eval_rows", "groups", "codes",
                                                      "kinds", "id_split", "means", "chosen")},
            "models": VDE_MODELS}


def _vde_rows() -> pd.DataFrame:
    e, p = VDE_DIR / "ml_table_eval.parquet", VDE_DIR / "pred_eval.parquet"
    now = _mtime(e, p)
    if _vde_cache["rows"] is None or _vde_cache["mtime"] != now:
        E = pd.read_parquet(e)
        P = pd.read_parquet(p)
        keep = ["id", "mmsi", "dest_mmsi", "msg_types", "vsi_time", "leg", "vsi_slot", "function", "vsi_rssi", "grp"]
        from aisint.engines.vde.rules import CODES
        cols = keep + [c for c in E.columns if c.startswith(("y_truth__", "y_rule__", "truth_kind__", "rule_kind__",
                                                              "hold_truth__"))]
        R = E[cols].copy()
        for c in CODES:
            for v in ("G", "R"):
                for m in ("xgb", "knn"):
                    R[f"{v}_{m}__{c}"] = P[f"{v}_{m}__{c}"].to_numpy()
        _vde_cache.update(rows=R, mtime=now)
    return _vde_cache["rows"]


def _s(v):
    """빈 칸(NaN·None) → None — JSON 은 NaN 을 못 싣는다."""
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


@app.get("/api/vde_rows")
def vde_rows(code: str = "VDE_NO_ALLOC", model: str = "rule", cls: str = "all", kind: str | None = None,
             limit: int = 300, offset: int = 0):
    """VDE 평가 벌(ds_033)의 패킷 행 — 시각 · 송신원 · 칸 기능 · 메시지 · 판정 · 정답. cls = all|tp|fp|fn|pos(정답 양성)."""
    from aisint.engines.vde.rules import CODES
    if code not in CODES:
        raise HTTPException(422, f"code 는 {CODES} 중 하나")
    if model not in VDE_MODELS:
        raise HTTPException(422, f"model 은 {list(VDE_MODELS)} 중 하나")
    if not (VDE_DIR / "pred_eval.parquet").exists():
        return {"ready": False, "message": "VDE 층 아직 채점 전", "commands": VDE_COMMANDS}
    R = _vde_rows()
    R = R[R[f"hold_truth__{code}"] == 0]
    act = R[f"y_truth__{code}"].astype(bool)
    pred = (R[f"y_rule__{code}"] > 0) if model == "rule" else R[f"{model}__{code}"].astype(bool)
    sel = {"all": act | pred, "tp": act & pred, "fp": ~act & pred, "fn": act & ~pred, "pos": act}.get(cls)
    if sel is None:
        raise HTTPException(422, "cls 는 all|tp|fp|fn|pos")
    if kind:
        sel &= R[f"truth_kind__{code}"].fillna("").str.split("|").map(lambda s: kind in s)
    S = R[sel].sort_values("vsi_time")
    counts = {"tp": int((act & pred).sum()), "fp": int((~act & pred).sum()), "fn": int((act & ~pred).sum())}
    page = S.iloc[offset:offset + min(limit, 2000)]
    rows = [{"time": str(r.vsi_time)[:23], "mmsi": int(r.mmsi),
             "dest": None if pd.isna(r.dest_mmsi) else int(r.dest_mmsi), "leg": r.leg, "slot": int(r.vsi_slot),
             "function": _s(r.function), "msg": _s(r.msg_types), "rssi": None if pd.isna(r.vsi_rssi) else float(r.vsi_rssi),
             "grp": r.grp, "pred": bool(p), "truth": bool(a),
             "truth_kind": _s(getattr(r, f"truth_kind__{code}")), "rule_kind": _s(getattr(r, f"rule_kind__{code}"))}
            for r, p, a in zip(page.itertuples(index=False), pred[sel].loc[page.index], act[sel].loc[page.index])]
    return {"ready": True, "code": code, "model": model, "model_label": VDE_MODELS[model], "cls": cls,
            "total": int(len(S)), "counts": counts, "offset": offset, "rows": rows}


# ── 「코드별 지표」 통합 표 — AIS 아래에 ASM 7코드 · VDE 5코드 (2026-11-18 A8) ─────────
# AIS 15코드는 /api/compare 그대로(숫자 불변). ASM·VDE 는 AIS 와 따로 학습·채점한 모델(평가 ds_033 각 층 1회)이라
# 여기서 같은 행 모양(code·model·accuracy·precision·recall·f1·tp·fp·fn·n_true)으로만 바꿔 준다.
ASM_DIR = config.OUTPUT / "datagen" / "asm"
ASM_COMMANDS = [
    "# 전체 순서는 docs/datagen/2026-11-18-asm-retrain-A8-RUN.md — 요지:",
    "./venv/Scripts/python.exe scripts/datagen/run_asm.py --runs ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033",
    "./venv/Scripts/python.exe scripts/datagen/asm_ml.py rule",
    "./venv/Scripts/python.exe scripts/datagen/build_asm_ml.py --dataset ds_025   (… ds_033 까지 벌마다)",
    "./venv/Scripts/python.exe scripts/datagen/asm_ml.py merge",
    "./venv/Scripts/python.exe scripts/datagen/asm_ml.py final",
    "./venv/Scripts/python.exe scripts/datagen/asm_ml.py score",
]
ASM_MODELS = VDE_MODELS
_LAYER_COL = {"rule": "룰", "G_xgb": "G XGB", "G_knn": "G kNN", "R_xgb": "R XGB", "R_knn": "R kNN"}


def _layer_rows(doc: dict, version: str, accuracy_from_rows: bool) -> list[dict]:
    """model_compare_{asm,vde}.json 의 코드 행 → AIS /api/compare 행 모양 (룰 · 그 버전 XGB · kNN).

    VDE 파일에는 정확도·TN 이 없다 → TN = (평가 행 − 그 코드 정답 hold 행) − TP − FP − FN 으로 계산
    (vde_ml.py score 의 채점 모집단 = 평가 표 전 행 중 정답 hold 가 아닌 행)."""
    out = []
    n_eval = int(doc.get("eval_rows") or 0)
    for r in doc.get("codes", []):
        for model, key in (("rule", "룰"), ("xgb", f"{version} XGB"), ("knn", f"{version} kNN")):
            m = r.get(key) or {}
            tp, fp, fn = m.get("tp"), m.get("fp"), m.get("fn")
            if accuracy_from_rows and None not in (tp, fp, fn):
                n = n_eval - int(r.get("truth_hold") or 0)
                tn = n - tp - fp - fn
                acc = (tp + tn) / n if n else None
            else:
                tn, acc = m.get("tn"), m.get("accuracy")
            out.append({"code": r["code"], "model": model, "trained": m.get("f1") is not None or tp is not None,
                        "accuracy": acc, "precision": m.get("precision"), "recall": m.get("recall"), "f1": m.get("f1"),
                        "tp": tp, "fp": fp, "fn": fn, "tn": tn, "n_pred": (tp or 0) + (fp or 0) if tp is not None else None,
                        "n_true": r.get("actual"), "senders": r.get("senders")})
    return out


@app.get("/api/layer_compare")
def layer_compare(version: str = "G"):
    """ASM·VDE 코드별 지표 — 「코드별 지표」 통합 표의 ASM·VDE 줄(메시지 열). AIS 줄은 /api/compare."""
    if version not in ("G", "R"):
        raise HTTPException(422, "version 은 G 또는 R")
    layers = []
    for name, p, acc_rows, cmds in (("ASM", ASM_DIR / "model_compare_asm.json", False, ASM_COMMANDS),
                                    ("VDE", VDE_DIR / "model_compare_vde.json", True, VDE_COMMANDS)):
        if not p.exists():
            layers.append({"message": name, "ready": False, "commands": cmds})
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        layers.append({"message": name, "ready": True, "created": doc.get("created"), "eval_truth": doc.get("eval_truth"),
                       "eval_rows": doc.get("eval_rows"), "chosen": doc.get("chosen"),
                       "rows": _layer_rows(doc, version, acc_rows),
                       # F1 85 미만 코드의 원인 한 줄(있으면) — <층 폴더>/f1_causes.json {코드: 문장}
                       "causes": (json.loads((p.parent / "f1_causes.json").read_text(encoding="utf-8"))
                                  if (p.parent / "f1_causes.json").exists() else {})})
    return {"version": version, "layers": layers}


@app.get("/api/asm_compare")
def asm_compare():
    """ASM 7코드 × (룰 · G XGB · G kNN · R XGB · R kNN) — asm_ml.py score 산출물(model_compare_asm.json)."""
    p = ASM_DIR / "model_compare_asm.json"
    if not p.exists():
        return {"ready": False, "message": "ASM 층 아직 채점 전", "commands": ASM_COMMANDS}
    doc = json.loads(p.read_text(encoding="utf-8"))
    return {"ready": True, **{k: doc.get(k) for k in ("created", "eval_truth", "scope", "eval_rows", "train_rows", "groups",
                                                      "codes", "means", "chosen")}, "models": ASM_MODELS}


_asm_cache: dict = {"mtime": None, "rows": None}


def _asm_rows() -> pd.DataFrame:
    e, p = ASM_DIR / "ml_table_eval.parquet", ASM_DIR / "pred_eval.parquet"
    now = _mtime(e, p)
    if _asm_cache["rows"] is None or _asm_cache["mtime"] != now:
        from aisint.engines.asm.rules import CODES
        E = pd.read_parquet(e)
        P = pd.read_parquet(p)
        keep = ["mmsi", "vsi_time", "frame", "msg_type", "channel", "vsi_slot", "block_id", "num_slots", "rssi", "grp", "truth_msg"]
        R = E[keep + [c for c in E.columns if c.startswith(("y_truth__", "y_rule__", "hold_truth__"))]].copy()
        for c in CODES:
            for v in ("G", "R"):
                for m in ("xgb", "knn"):
                    R[f"{v}_{m}__{c}"] = P[f"{v}_{m}__{c}"].to_numpy()
        _asm_cache.update(rows=R, mtime=now)
    return _asm_cache["rows"]


@app.get("/api/asm_rows")
def asm_rows(code: str = "ASM_CHAIN_OVERSIZE", model: str = "rule", cls: str = "all", limit: int = 300, offset: int = 0):
    """ASM 평가 벌(ds_033)의 문장 행 — 시각 · 송신국 · 메시지 · 채널·슬롯 · 블록 · 판정 · 정답. cls = all|tp|fp|fn|pos."""
    from aisint.engines.asm.rules import CODES
    if code not in CODES:
        raise HTTPException(422, f"code 는 {CODES} 중 하나")
    if model not in ASM_MODELS:
        raise HTTPException(422, f"model 은 {list(ASM_MODELS)} 중 하나")
    if not (ASM_DIR / "pred_eval.parquet").exists():
        return {"ready": False, "message": "ASM 층 아직 채점 전", "commands": ASM_COMMANDS}
    R = _asm_rows()
    R = R[R[f"hold_truth__{code}"] == 0]
    act = R[f"y_truth__{code}"].astype(bool)
    pred = (R[f"y_rule__{code}"] > 0) if model == "rule" else R[f"{model}__{code}"].astype(bool)
    sel = {"all": act | pred, "tp": act & pred, "fp": ~act & pred, "fn": act & ~pred, "pos": act}.get(cls)
    if sel is None:
        raise HTTPException(422, "cls 는 all|tp|fp|fn|pos")
    S = R[sel].sort_values("vsi_time")
    counts = {"tp": int((act & pred).sum()), "fp": int((~act & pred).sum()), "fn": int((act & ~pred).sum())}
    page = S.iloc[offset:offset + min(limit, 2000)]
    rows = [{"time": str(r.vsi_time)[:23], "mmsi": int(r.mmsi), "msg": int(r.msg_type), "channel": r.channel,
             "slot": None if pd.isna(r.vsi_slot) else int(r.vsi_slot),
             "block": None if pd.isna(r.block_id) else int(r.block_id),
             "num_slots": None if pd.isna(r.num_slots) else int(r.num_slots),
             "rssi": None if pd.isna(r.rssi) else float(r.rssi), "grp": r.grp, "pred": bool(p), "truth": bool(a),
             "truth_all": _s(r.truth_msg) or None}
            for r, p, a in zip(page.itertuples(index=False), pred[sel].loc[page.index], act[sel].loc[page.index])]
    return {"ready": True, "code": code, "model": model, "model_label": ASM_MODELS[model], "cls": cls,
            "total": int(len(S)), "counts": counts, "offset": offset, "rows": rows}
