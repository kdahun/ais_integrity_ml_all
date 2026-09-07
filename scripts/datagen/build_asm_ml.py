#!/usr/bin/env python3
"""ASM ML 학습 테이블 — feature + 라벨 6종 + MMSI 층화 분할.

    ./venv/bin/python scripts/datagen/build_asm_ml.py

AIS 쪽 `build_ml_table.py` 와 같은 규약이되 **표를 따로 만든다.** ASM 행은 모집단이
다르다 — 위치보고가 아니라 체인이라 speed·heading 같은 축이 아예 없고, 반대로
comm state·블록 구조라는 AIS 에 없는 축이 있다. 한 표에 섞으면 결측 패턴 자체가
"ASM 인가" 를 누설해 모델이 그 지름길만 배운다.

라벨은 **ASM 엔진의 판정**(asm_df.parquet)이다. 정답지가 아니다 — 실해역에 옮겼을
때 학습과 운영이 같은 형태여야 하기 때문이다(설계 §0-1 결정 1). 정답지는 채점용
truth_* 열로만 붙는다.

## ML 이 여기서 할 일 — 유실 잔차

ASM 규칙은 결정적이고, 관측만 되면 거의 다 잡는다(INCREMENT 100%·MISMATCH 95%).
남는 것은 **예고 블록이 유실돼 규칙이 판정 자체를 못 한 자리**다 — 수신율 55% 라
체인의 앞 블록을 못 들으면 예고↔실제 대조가 성립하지 않는다. ML 은 라벨이 붙은
체인의 모양(블록 밀도·간격·수신 패턴)을 배워 그 빈자리를 메운다.

학습 실행은 기존 스크립트를 그대로 쓴다:

    train_ml.py --table output/datagen/asm_ml_table.parquet --prefix asm_ --min-pos 50
    eval_ml.py  --table output/datagen/asm_ml_table.parquet --prefix asm_
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from build_ml_table import _norm_key, parse_sites, restratify  # noqa: E402
from aisint.engines.asm.rules import CODES, SLOTS_PER_FRAME  # noqa: E402

OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

KEY = ["mmsi", "frame", "vsi_slot", "channel"]


def add_features(d: pd.DataFrame) -> pd.DataFrame:
    """관측자가 볼 수 있는 축만 쓴다 — 정답지 열(asm_*)은 넣지 않는다.

    규칙이 보는 원자료(si·block_id 등)는 feature 로 합법이다 — 금지는 규칙의
    <b>판정값</b>이지 입력이 아니다(CLAUDE.md). 다만 그것만으로는 룰의 그림자만
    배우므로(§5-1 교훈), 룰이 안 보는 축을 함께 넣는다: 수신 밀도(유실의 지문),
    신호 세기, 국 단위 이력.
    """
    d = d.sort_values(["mmsi", "vsi_time"]).reset_index(drop=True)
    X = d[KEY + ["vsi_time", "site_id", "msg_type"]].copy()

    # ── 원자료 — 규칙과 같은 축이지만 날것이다
    for c in ("num_slots", "tbc", "block_id", "si1", "ns1", "si2", "ns2",
              "si3", "ns3", "data_count"):
        X[c] = pd.to_numeric(d[c], errors="coerce")
    X["has_dest"] = d["dest_mmsi"].notna().astype("int8")
    X["rssi"] = pd.to_numeric(d["vsi_rssi"], errors="coerce")
    X["snr"] = pd.to_numeric(d["vsi_snr"], errors="coerce")

    # ── 체인 모양 — (mmsi, frame) 이 체인이다 (rules._with_chain_id 와 같은 근거)
    ch = d.groupby(["mmsi", "frame"])
    X["chain_rows"] = ch["vsi_slot"].transform("size")
    X["chain_uniq_bid"] = ch["block_id"].transform("nunique")
    X["chain_dup_bid"] = X["chain_rows"] - X["chain_uniq_bid"]        # 감김의 지문
    X["chain_slot_sum"] = ch["num_slots"].transform("sum")
    X["chain_bid_max"] = ch["block_id"].transform("max")
    # 유실의 지문 — 관측된 블록 수 / 있어야 할 블록 수(최대 block_id + 1)
    X["chain_recv_ratio"] = X["chain_rows"] / (X["chain_bid_max"] + 1)
    X["chain_span"] = ch["vsi_slot"].transform("max") - ch["vsi_slot"].transform("min")

    # ── 예고↔실제 최소 편차 — 직전 관측 블록의 예고(r1~r3)와 내 슬롯의 거리.
    #    유실로 몇 칸을 건너뛰었어도 셋 중 가장 가까운 것을 쓴다.
    from aisint.engines.asm.rules import resolve_steps
    steps = resolve_steps(d)
    dev = pd.Series(np.nan, index=d.index)
    g = d.groupby(["mmsi", "frame"], sort=False)
    for n in (1, 2, 3):
        ann = steps[f"r{n}"].groupby([d.mmsi, d.frame], sort=False).shift(n)
        diff = (pd.to_numeric(d.vsi_slot) - ann).abs()
        circ = np.minimum(diff, SLOTS_PER_FRAME - diff)               # 프레임은 원형이다
        dev = np.fmin(dev, circ)
    X["announce_dev"] = dev.astype(float)

    # ── 국 단위 이력 — 예산·침묵의 축
    st = d.groupby("mmsi", sort=False)
    X["station_slots_frame"] = d.groupby(["mmsi", "frame", "channel"])["num_slots"].transform("sum")
    frame_prev = st["frame"].shift(1)
    X["gap_min_prev"] = ((d["frame"] - frame_prev).dt.total_seconds() / 60.0)
    X["prev_chain_slots"] = st["num_slots"].shift(1)

    # ── 신호 세기 이동통계 — 룰이 안 보는 축
    X["rssi_std_20"] = st["vsi_rssi"].transform(
        lambda s: s.astype(float).rolling(20, min_periods=5).std())
    return X


def attach_labels(X: pd.DataFrame, judged: pd.DataFrame) -> pd.DataFrame:
    j = _norm_key(judged)[KEY + CODES].drop_duplicates(subset=KEY)
    X = _norm_key(X).merge(j, on=KEY, how="left")
    for c in CODES:
        X[c] = X[c].fillna(False).astype("int8")
    return X


def attach_truth(X: pd.DataFrame) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    if "link" not in t.columns:
        t["link"] = "AIS"
    t = t[t.link == "ASM"].copy()
    t["frame"] = pd.to_datetime(t["frame"]) + pd.Timedelta(hours=9)   # UTC → KST
    t = _norm_key(t)[KEY + ["anomaly_types", "split", "vessel_profile"]]
    t = t.drop_duplicates(subset=KEY)
    X = X.merge(t.rename(columns={"anomaly_types": "truth_msg"}), on=KEY, how="left")
    X["truth_matched"] = X["truth_msg"].notna()
    X["truth_msg"] = X["truth_msg"].fillna("")
    X["truth_vessel"] = ""                       # eval_ml 규약 맞춤 (ASM 은 선박 라벨이 없다)
    X["split"] = X["split"].fillna("n/a")
    return X


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--site", default="1",
                    help="학습에 쓸 수신소 id. 쉼표로 여럿, 'all' 이면 전체 "
                         "(기본 1 = 부산역호텔. 이유는 build_ml_table.filter_sites)")
    a = ap.parse_args()

    judged = pd.read_parquet(OUT / "asm_df.parquet")
    print(f"판정 {len(judged):,}행 (asm_df.parquet)")

    keep = parse_sites(a.site)
    if keep is not None:
        before = len(judged)
        judged = judged[judged.site_id.isin(keep)].copy()
        print(f"  수신소 {keep} 만 — {before:,}행 → {len(judged):,}행 "
              f"({len(judged)/before*100:.1f}%)")
        if judged.empty:
            raise SystemExit(f"수신소 {keep} 에 해당하는 행이 없습니다.")
    else:
        print(f"  수신소 전체 — {sorted(judged.site_id.dropna().unique().tolist())}")

    X = add_features(judged)
    X = attach_labels(X, judged)
    X = attach_truth(X)
    X = restratify(X, list(CODES))

    print(f"\n  {'라벨':30s} {'양성':>8s}")
    for c in CODES:
        print(f"  {c:30s} {int(X[c].sum()):>8,}")
    print(f"\n  split {X['split'].value_counts().to_dict()}")
    print(f"  정답지가 붙은 행 {X.truth_matched.mean()*100:.1f}%  (100% 여야 한다)")

    OUT.mkdir(parents=True, exist_ok=True)
    X.to_parquet(OUT / "asm_ml_table.parquet", index=False)
    (OUT / "asm_ml_codes.json").write_text(json.dumps(
        {"codes": list(CODES)}, ensure_ascii=False, indent=2))
    print(f"\n저장 {OUT / 'asm_ml_table.parquet'}  {X.shape}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
