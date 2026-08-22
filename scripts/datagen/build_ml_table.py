#!/usr/bin/env python3
"""ML 학습 테이블 — 생성 데이터의 feature + 라벨 20종 + 분할.

    ./venv/bin/python scripts/datagen/build_ml_table.py

무엇을 만드나
  행 = 메시지 1건. 열 = feature(기존 52개 + 위협용 추가) + 라벨 20개 + split.

라벨은 <b>룰베이스와 threat 엔진의 판정</b>이다. 정답지가 아니다 — 실해역에 옮겼을
때 학습과 운영이 같은 형태여야 하기 때문이다(설계 §0-1 결정 1). 정답지는 채점에만
쓰고 별도 컬럼(`truth_*`)으로 붙여 둔다. 학습에서는 반드시 빼야 한다.

feature 금지 (CLAUDE.md)
  mmsi 자체 · 규칙엔진 판정값(ri_reason·actual_gap·is_violation·chain_kind) ·
  정답지 라벨. 여기서는 `FEATURE_EXCLUDE` 로 걸러 낸다.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

import psycopg2  # noqa: E402

from aisint.core.enrich import enrich  # noqa: E402
from aisint.core.features import build_features  # noqa: E402
from aisint.core.ingest import LOAD_SQL, SITES_SQL  # noqa: E402
from aisint.engines.threat import rules as threat_rules  # noqa: E402

OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

# 룰베이스 9코드 (위협 5). events.parquet 의 code 값 그대로
RULE_CODES = ["RI_TOO_FAST", "RI_UNDER_REPORT", "RI_INTERVAL_BAD",
              "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE",
              "SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC",
              "CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL",
              "INTRUSION_OFFENSE", "FATDMA_INTRUSION"]
THREAT_CODES = list(threat_rules.CODES)

KEY_TIME = ["site_id", "mmsi", "vsi_time"]
KEY_FRAME = ["site_id", "mmsi", "frame", "channel", "vsi_slot"]


def load_db() -> tuple[pd.DataFrame, pd.DataFrame]:
    with psycopg2.connect(**_dsn) as conn:
        df = pd.read_sql(LOAD_SQL, conn)
        sites = pd.read_sql(SITES_SQL, conn)
    df["vsi_time"] = pd.to_datetime(df["vsi_time"])
    return df, sites


def attach_rule_labels(X: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """룰베이스 events → 코드별 0/1. 시각 키와 프레임 키를 나눠 조인한다.

    침범 2코드는 프레임·슬롯이 키다 — 시각으로 조인하면 오라벨이 난다(core/labels.py
    가 같은 이유로 두 계열을 나눈다).
    """
    ev = events.copy()
    ev["time"] = pd.to_datetime(ev["time"])
    frame_codes = ["INTRUSION_OFFENSE", "FATDMA_INTRUSION"]
    time_codes = [c for c in RULE_CODES if c not in frame_codes]

    a = (ev[ev.code.isin(time_codes)].rename(columns={"time": "vsi_time"})
         .assign(v=1).pivot_table(index=KEY_TIME, columns="code", values="v",
                                  aggfunc="max", fill_value=0)
         .reindex(columns=time_codes, fill_value=0).reset_index())
    X = X.merge(a, on=KEY_TIME, how="left")

    b = (ev[ev.code.isin(frame_codes)]
         .rename(columns={"time": "frame", "slot": "vsi_slot"})
         .assign(v=1).pivot_table(index=KEY_FRAME, columns="code", values="v",
                                  aggfunc="max", fill_value=0)
         .reindex(columns=frame_codes, fill_value=0).reset_index())
    X = X.merge(b, on=KEY_FRAME, how="left")

    for c in RULE_CODES:
        X[c] = X[c].fillna(0).astype("int8")
    return X


def attach_threat_labels(X: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_parquet(OUT / "threat_df.parquet")
    t = t[t.sentence_type == "VDM"]
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    t = t[key + THREAT_CODES].drop_duplicates(subset=key)
    X = X.merge(t, on=key, how="left")
    for c in THREAT_CODES:
        X[c] = X[c].fillna(False).astype("int8")
    return X


def attach_truth(X: pd.DataFrame) -> pd.DataFrame:
    """정답지 — 채점 전용. 학습 feature 에서는 반드시 빼야 한다."""
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    t = t[t.sentence_type == "VDM"].copy()
    t["frame"] = pd.to_datetime(t["frame"]) + pd.Timedelta(hours=9)   # UTC → KST
    t["vsi_slot"] = t["vsi_slot"].astype("Int64")
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    t = t[key + ["anomaly_types", "vessel_labels", "split", "vessel_profile"]]
    t = t.drop_duplicates(subset=key)
    X["vsi_slot"] = X["vsi_slot"].astype("Int64")
    X = X.merge(t.rename(columns={"anomaly_types": "truth_msg",
                                  "vessel_labels": "truth_vessel"}),
                on=key, how="left")
    X["truth_msg"] = X["truth_msg"].fillna("")
    X["truth_vessel"] = X["truth_vessel"].fillna("")
    return X


def main() -> int:
    print(f"DB {_dsn['dbname']}")
    df, sites = load_db()
    print(f"  조회 {len(df):,}행")

    df = enrich(df, sites)
    X = build_features(df)
    print(f"  feature {X.shape[1]}열")

    ev = pd.read_parquet(OUT / "events.parquet")
    X = attach_rule_labels(X, ev)
    X = attach_threat_labels(X)
    X = attach_truth(X)

    codes = RULE_CODES + THREAT_CODES
    print(f"\n  {'라벨':30s} {'양성':>10s}")
    for c in codes:
        print(f"  {c:30s} {int(X[c].sum()):>10,}")
    print(f"\n  split {X['split'].value_counts().to_dict()}")
    print(f"  정답지 붙은 행 {X.truth_msg.ne('').mean()*100:.1f}%")

    OUT.mkdir(parents=True, exist_ok=True)
    X.to_parquet(OUT / "ml_table.parquet", index=False)
    import json
    (OUT / "ml_codes.json").write_text(json.dumps(
        {"codes": codes, "rule_codes": RULE_CODES, "threat_codes": THREAT_CODES},
        ensure_ascii=False, indent=2))
    print(f"\n저장 {OUT / 'ml_table.parquet'}  {X.shape}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
