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

import argparse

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

# 룰베이스 위반 코드. events.parquet 의 code 값 그대로
RULE_CODES = ["RI_TOO_FAST", "RI_UNDER_REPORT", "RI_INTERVAL_BAD",
              "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE",
              "SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC", "SLOT_CHAIN_BAD",
              "CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL",
              "INTRUSION_OFFENSE", "INTRUSION_HABITUAL", "FATDMA_INTRUSION"]

# 학습 라벨에서 빼는 코드.
#
# FATDMA_INTRUSION — 생성 데이터에서 45만 건(전체의 86%)이 붙는다. 생성기의 Msg 20 이
# 실제로 예약한 66슬롯 대신 <b>644슬롯</b>을 선언해서다(블록의 increment 가 1·4 라
# 프레임 대부분이 예약으로 펼쳐진다). 선박이 그 자리를 정상적으로 쓰면 룰베이스는
# 규격대로 침범이라고 본다 — 룰이 틀린 게 아니라 <b>생성기가 틀렸다</b>.
# 이 라벨로 학습하면 ML 은 "거의 모든 행이 침범"을 배운다. 생성기를 고칠 때까지 뺀다.
LABEL_EXCLUDE = {"FATDMA_INTRUSION"}
THREAT_CODES = list(threat_rules.CODES)

KEY_TIME = ["site_id", "mmsi", "vsi_time"]
KEY_FRAME = ["site_id", "mmsi", "frame", "channel", "vsi_slot"]


def load_db() -> tuple[pd.DataFrame, pd.DataFrame]:
    with psycopg2.connect(**_dsn) as conn:
        df = pd.read_sql(LOAD_SQL, conn)
        sites = pd.read_sql(SITES_SQL, conn)
        if _WIN.since:
            df = df[df.vsi_time >= pd.Timestamp(_WIN.since)]
        if _WIN.until:
            df = df[df.vsi_time < pd.Timestamp(_WIN.until)]
        if _WIN.since or _WIN.until:
            print(f"판정 구간 {_WIN.since or '처음'} ~ {_WIN.until or '끝'}  {len(df):,}행")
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
        if c not in X.columns:
            X[c] = 0
        X[c] = X[c].fillna(0).astype("int8")
    return X


def _norm_key(d: pd.DataFrame) -> pd.DataFrame:
    """조인 키의 dtype 을 맞춘다.

    parquet 에서 온 문자열은 Arrow 백엔드(`ArrowStringArray`)라 numpy object 문자열과
    같은 값이어도 merge 가 어긋난다 — 조용히 일부만 붙어 라벨이 비는 사고가 난다.
    """
    d = d.copy()
    d["vsi_slot"] = d["vsi_slot"].astype("Int64")
    d["channel"] = d["channel"].astype(str)
    d["frame"] = pd.to_datetime(d["frame"])
    return d


def attach_threat_labels(X: pd.DataFrame) -> pd.DataFrame:
    t = pd.read_parquet(OUT / "threat_df.parquet")
    t = t[t.sentence_type == "VDM"]
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    X = _norm_key(X)
    t = _norm_key(t)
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
    t = _norm_key(t)
    key = ["mmsi", "frame", "vsi_slot", "channel"]
    t = t[key + ["anomaly_types", "vessel_labels", "split", "vessel_profile"]]
    t = t.drop_duplicates(subset=key)
    X = _norm_key(X)
    X = X.merge(t.rename(columns={"anomaly_types": "truth_msg",
                                  "vessel_labels": "truth_vessel"}),
                on=key, how="left")
    X["truth_matched"] = X["truth_msg"].notna()
    X["truth_msg"] = X["truth_msg"].fillna("")
    X["truth_vessel"] = X["truth_vessel"].fillna("")
    return X


def add_threat_features(X: pd.DataFrame, raw: pd.DataFrame) -> pd.DataFrame:
    """룰이 <b>안 보는</b> 축을 넣는다 — 설계 §6-4.

    기존 52개 feature 는 전부 룰베이스가 판정에 쓰는 것과 같은 축이다. 그것만으로
    학습하면 ML 은 룰의 결정경계를 근사할 뿐이고, 룰이 침묵한 자리에서 집을 것이 없다.
    실제로 그렇게 나왔다(첫 학습에서 ML 이 룰을 넘은 코드가 하나도 없었다).

    여기 넣는 것은 규칙이 보지 않거나(신호 세기·항행수역) 규칙이 단일 문턱으로만 보는
    (프레임 점유·time-out 분포) 축이다.
    """
    from aisint.engines.threat.geo import on_land

    d = raw.sort_values(["mmsi", "vsi_time"])
    g = d.groupby("mmsi")

    # ── 신호 세기·잡음비 — 룰베이스는 RSSI 를 판정에 쓰지 않는다
    feat = pd.DataFrame(index=d.index)
    feat["rssi"] = d.vsi_rssi.astype(float)
    feat["snr"] = d.vsi_snr.astype(float)
    for w in (20, 100):
        feat[f"rssi_std_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).std())
        feat[f"rssi_mean_{w}"] = g["vsi_rssi"].transform(
            lambda s, w=w: s.astype(float).rolling(w, min_periods=5).mean())
    feat["rssi_dev"] = feat["rssi"] - feat["rssi_mean_100"]

    # ── 항행수역 — 좌표가 격자 밖인가
    m = d.lat.notna() & d.lon.notna()
    land = pd.Series(0.0, index=d.index)
    if m.any():
        land.loc[d.index[m]] = on_land(d.loc[m, "lat"].values,
                                       d.loc[m, "lon"].values).astype(float)
    feat["on_land_cell"] = land
    feat["on_land_rate"] = land.groupby(d.mmsi).transform("mean")

    # ── 프레임 점유 — 이 국이 이 프레임에서 몇 슬롯을 쓰나
    feat["slots_in_frame"] = d.groupby(["mmsi", "frame"])["vsi_slot"].transform("size")
    feat["frame_load"] = d.groupby("frame")["vsi_slot"].transform("size")

    # ── time-out 분포 — 규칙은 단일 문턱만 본다
    hi = (d.slot_timeout >= 3).astype(float)
    feat["timeout_hi_40"] = hi.groupby(d.mmsi).transform(
        lambda s: s.rolling(40, min_periods=10).mean())
    feat["timeout_hi_all"] = hi.groupby(d.mmsi).transform("mean")

    # ── 슬롯 오프셋이 37.5 의 배수인가 (시계 오차의 지문)
    diff = (d.vsi_slot - d.sub_message) % 2250
    signed = np.where(diff > 1125, diff - 2250, diff)
    k = np.round(signed / 37.5)
    feat["sync_mult_dev"] = np.abs(signed - k * 37.5)
    feat["sync_mult_k"] = k

    # ── 신규 MMSI 출현률 — 가짜 선박 무리
    first = d.groupby("mmsi")["frame"].transform("min")
    is_new = (d.frame == first).astype(float)
    feat["new_mmsi_in_frame"] = is_new.groupby(d.frame).transform("sum")
    span = (d.groupby("mmsi")["frame"].transform("max")
            - d.groupby("mmsi")["frame"].transform("min")).dt.total_seconds() / 60.0
    feat["residency_min"] = span

    feat = feat.reindex(raw.index)
    out = X.copy()
    for c in feat.columns:
        out[c] = feat[c].to_numpy()
    return out


def restratify(X: pd.DataFrame, codes: list[str], seed: int = 42) -> pd.DataFrame:
    """MMSI 단위 층화 재분할 — 생성기 split 을 그대로 쓰면 test 에 양성이 거의 없다.

    생성기는 위반을 배정할 때 split 을 고려하지 않는다. 그 결과 위반 선박이 train·
    valid 로 쏠려 test 선박이 40척, 양성이 코드당 0~4건까지 떨어졌다 — 그 수치로는
    아무것도 못 잰다. (kNN 트랙도 같은 문제를 로드맵 0번으로 잡아 두었다.)

    그래서 <b>선박이 가진 라벨 조합</b>을 층으로 삼아 6:2:2 로 다시 나눈다. 분할이
    MMSI 단위인 것은 그대로다 — 같은 배가 train 과 test 에 동시에 있으면 안 된다
    (CLAUDE.md 불변 규칙).
    """
    rng = np.random.default_rng(seed)
    per = X.groupby("mmsi")[codes].max()
    stratum = per.astype(int).astype(str).agg("".join, axis=1)

    assign = {}
    for key, grp in stratum.groupby(stratum):
        m = np.array(grp.index.to_numpy(), copy=True)
        rng.shuffle(m)
        n = len(m)
        n_tr = max(1, int(round(n * 0.6)))
        n_va = max(0, int(round(n * 0.2)))
        # 층에 배가 한둘뿐이면 train 을 우선 채운다 — 참조 지도가 비면 안 된다
        for i, mm in enumerate(m):
            assign[mm] = "train" if i < n_tr else ("valid" if i < n_tr + n_va else "test")
    X["split_gen"] = X["split"]
    X["split"] = X["mmsi"].map(assign).fillna("train")
    return X


# 판정 구간 — run_threat 과 같은 이유다(RESULTS §12). 이 표는 events·threat_events
# 와 <b>같은 범위</b>여야 한다. 한쪽만 두 벌이면 라벨이 없는 행이 정상으로 섞여
# 학습이 통째로 흔들린다.
def _window(ap):
    ap.add_argument("--since", help="이 시각부터 (예: 2020-02-12)")
    ap.add_argument("--until", help="이 시각까지 (예: 2020-02-14)")
    return ap


def main() -> int:
    print(f"DB {_dsn['dbname']}")
    df, sites = load_db()
    print(f"  조회 {len(df):,}행")

    df = enrich(df, sites)
    X = build_features(df)
    n0 = X.shape[1]
    # build_features 는 정렬 후 index 를 재설정한다. 같은 순서로 맞춰 붙인다.
    raw = df.sort_values(["site_id", "mmsi", "vsi_time"]).reset_index(drop=True)
    X = add_threat_features(X, raw)
    print(f"  feature {n0}열 + 위협용 {X.shape[1]-n0}열")

    ev = pd.read_parquet(OUT / "events.parquet")
    X = attach_rule_labels(X, ev)
    X = attach_threat_labels(X)
    X = attach_truth(X)

    codes = [c for c in RULE_CODES + THREAT_CODES if c not in LABEL_EXCLUDE]
    X = restratify(X, codes)
    print(f"\n  {'라벨':30s} {'양성':>10s}")
    for c in codes:
        print(f"  {c:30s} {int(X[c].sum()):>10,}")
    print(f"\n  split {X['split'].value_counts().to_dict()}")
    print(f"  정답지가 붙은 행   {X.truth_matched.mean()*100:.1f}%  "
          f"(조인 성공률 — 100% 여야 한다)")
    print(f"  그중 이상 라벨 보유 {X.truth_msg.ne('').mean()*100:.1f}%")

    OUT.mkdir(parents=True, exist_ok=True)
    X.to_parquet(OUT / "ml_table.parquet", index=False)
    import json
    (OUT / "ml_codes.json").write_text(json.dumps(
        {"codes": codes, "rule_codes": RULE_CODES, "threat_codes": THREAT_CODES},
        ensure_ascii=False, indent=2))
    print(f"\n저장 {OUT / 'ml_table.parquet'}  {X.shape}")
    return 0


_WIN = _window(argparse.ArgumentParser(description=__doc__.splitlines()[0])).parse_args() \
    if __name__ == "__main__" else argparse.Namespace(since=None, until=None)

if __name__ == "__main__":
    sys.exit(main())
