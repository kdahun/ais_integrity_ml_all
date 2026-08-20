"""HEBSCAN 산출물 판독 + 재실행 관리 (설계서 3장).

산출물 레이아웃 (HEBSCAN/output/<run>/):
  hdbscan/  cluster_summary.csv + 시각화 PNG
  data/     labeled_messages.parquet, train_dataset.parquet(+meta.json)
  xgb/      eval_metrics.json, eval_*.png, ship_verdicts*.csv
  knn/      〃 (XGBoost 와 동일 프로토콜)
  ship_verdicts*.csv / *.xlsx  (HDBSCAN 규칙 판정)

재실행은 subprocess 로 run_rf_pipeline --all 을 띄우고, 락 파일(pid+log)로
이중 실행을 막는다. 페이지는 로그 꼬리를 보여준다.
"""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

HEBSCAN = Path("/Users/dahun/dev/HEBSCAN")
OUT_ROOT = HEBSCAN / "output"
LOCK = OUT_ROOT / ".dash2_run.lock"
PY = sys.executable                       # dashboard2 를 띄운 venv 그대로 사용

LABEL_KO = {"NORMAL": "정상", "OVER_STRONG_SIGNAL": "과강 신호",
            "WEAK_SIGNAL": "과약 신호", "SIGNAL_DEGRADING": "신호 열화",
            "LOW_SNR_INTERFERENCE": "저SNR 간섭", "INSUFFICIENT": "표본부족",
            "NOISE_POINTS": "군집 미포함(노이즈)"}
LABEL_COLOR = {"NORMAL": "#8B949E", "OVER_STRONG_SIGNAL": "#F2A33C",
               "WEAK_SIGNAL": "#4D9FEC", "SIGNAL_DEGRADING": "#F2453C",
               "LOW_SNR_INTERFERENCE": "#B78BF2", "INSUFFICIENT": "#555B63",
               "NOISE_POINTS": "#555B63"}


def list_runs() -> list[Path]:
    """train_dataset 이 있는 실행 폴더들, 최신순."""
    if not OUT_ROOT.exists():
        return []
    runs = [d for d in OUT_ROOT.iterdir()
            if (d / "data" / "train_dataset.parquet").exists()]
    return sorted(runs, key=lambda d: d.stat().st_mtime, reverse=True)


@st.cache_data(show_spinner=False)
def load_run(run_dir_str: str, mtime: float) -> dict:
    """실행 폴더의 표·지표를 읽는다. mtime 은 캐시 무효화용."""
    run = Path(run_dir_str)
    out: dict = {"run": run.name}

    p = run / "hdbscan" / "cluster_summary.csv"
    out["cluster_summary"] = pd.read_csv(p) if p.exists() else None
    out["hdbscan_pngs"] = sorted((run / "hdbscan").glob("*.png")) \
        if (run / "hdbscan").exists() else []

    p = run / "data" / "train_dataset.parquet"
    if p.exists():
        # 공정 비교용 — 모델이 학습·평가에 실제로 쓴(신뢰도 필터 통과) 포인트.
        out["train_points"] = pd.read_parquet(p, columns=["mmsi", "label"])
    else:
        out["train_points"] = None

    p = run / "data" / "labeled_messages.parquet"
    if p.exists():
        # rx_time/lat/lon 포함 — 지도 탭이 이 데이터를 그대로 써서
        # xgb/knn/hdbscan ship_map PNG 와 완전히 같은 데이터가 되게 한다.
        cols = ["mmsi", "rx_time", "lat", "lon", "label", "cluster",
                "distance_km", "rssi", "rssi_residual", "snr"]
        lm = pd.read_parquet(p)
        out["labeled"] = lm[[c for c in cols if c in lm.columns]]
    else:
        out["labeled"] = None

    # 실측 파일명 기준: xgboost/eval_metrics.json + eval_*.png + xgb_ship_predictions.csv
    #                   knn/knn_metrics.json + knn_*.png + knn_ship_predictions.csv
    for key, dirname in (("xgb", "xgboost"), ("knn", "knn")):
        d = run / dirname
        m: dict = {"pngs": [], "verdicts": None, "metrics": None}
        if d.exists():
            mj = sorted(d.glob("*metrics*.json"))
            if mj:
                m["metrics"] = json.loads(mj[0].read_text())
            m["pngs"] = sorted(p for p in d.glob("*.png")
                               if "model" not in p.name)
            vs = (sorted(d.glob("*ship_predictions*.csv"))
                  + sorted(d.glob("ship_verdicts*.csv")))
            if vs:
                m["verdicts"] = pd.read_csv(vs[0])
        out[key] = m

    vs = (sorted((run / "hdbscan").glob("ship_report*.csv"))
          + sorted(run.glob("ship_verdicts*.csv")))
    out["hdb_verdicts"] = pd.read_csv(vs[0]) if vs else None
    return out


# ── 재실행 (락 + 로그) ───────────────────────────────────────

def running_job() -> dict | None:
    """진행 중인 재실행이 있으면 {pid, log, station} 반환, 없으면 None."""
    if not LOCK.exists():
        return None
    try:
        info = json.loads(LOCK.read_text())
        os.kill(info["pid"], 0)               # 살아 있는지 확인만
        return info
    except (OSError, ValueError, KeyError):
        LOCK.unlink(missing_ok=True)          # 죽은 락 정리
        return None


def start_run(station: str) -> dict:
    """run_rf_pipeline --all 을 백그라운드로 시작한다 (이중 실행 방지)."""
    if (job := running_job()) is not None:
        return job
    OUT_ROOT.mkdir(exist_ok=True)
    log = OUT_ROOT / f".dash2_run_{station}.log"
    env = dict(os.environ, HEBSCAN_PLOT_LANG="en")   # PNG 라벨 영어 고정(깨짐 방지)
    proc = subprocess.Popen(
        [PY, str(HEBSCAN / "scripts" / "run_rf_pipeline.py"),
         "--station", station, "--all"],
        cwd=HEBSCAN, env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT,
        start_new_session=True)
    info = {"pid": proc.pid, "log": str(log), "station": station}
    LOCK.write_text(json.dumps(info))
    return info


def stop_run() -> None:
    if (job := running_job()) is not None:
        try:
            os.killpg(os.getpgid(job["pid"]), signal.SIGTERM)
        except OSError:
            pass
    LOCK.unlink(missing_ok=True)


def log_tail(job: dict, lines: int = 30) -> str:
    try:
        txt = Path(job["log"]).read_text(errors="ignore").splitlines()
        return "\n".join(txt[-lines:])
    except OSError:
        return "(로그 없음)"


# ── 공정 비교: 같은 배·같은 기준으로 HDBSCAN vs 모델 판정 ──────

ANOMALY_TYPES = ["OVER_STRONG_SIGNAL", "WEAK_SIGNAL",
                 "LOW_SNR_INTERFERENCE", "SIGNAL_DEGRADING"]


def verdicts_from_points(lm: "pd.DataFrame", mmsis, min_points: int) -> "pd.DataFrame":
    """HEBSCAN ship_verdicts 와 같은 규칙(50%/20%)을 labeled 포인트에 적용.

    XGB/KNN 예측 CSV 와 같은 선박·같은 min_points 로 HDBSCAN 판정을 다시 내서
    '기간·표본 차이'를 제거한 공정 비교의 기준을 만든다.
    반환: [mmsi, verdict, dominant_frac, anomaly_frac, n]
    """
    import numpy as np
    d = lm[lm["mmsi"].isin(mmsis) & lm["label"].notna()
           & (lm["label"] != "NOISE_POINTS")]
    n = d.groupby("mmsi").size().rename("n")
    frac = pd.crosstab(d["mmsi"], d["label"], normalize="index")
    for lbl in ANOMALY_TYPES:
        if lbl not in frac:
            frac[lbl] = 0.0
    an = frac[ANOMALY_TYPES]
    out = pd.DataFrame({
        "n": n, "anomaly_frac": an.sum(axis=1),
        "dominant_type": an.idxmax(axis=1), "dominant_frac": an.max(axis=1)})
    out["verdict"] = np.select(
        [out["n"] < min_points, out["dominant_frac"] >= 0.5,
         out["anomaly_frac"] >= 0.2],
        ["INSUFFICIENT", "", "SUSPECT"], default="NORMAL")
    dom = out["verdict"] == ""
    out.loc[dom, "verdict"] = out.loc[dom, "dominant_type"]
    return out.reset_index()
