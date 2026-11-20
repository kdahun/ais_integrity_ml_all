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

## 벌 단위 (2026-11-18 A8 덧붙임 — 인자 없으면 위 동작 그대로)

    ./venv/Scripts/python.exe scripts/datagen/build_asm_ml.py --dataset ds_025          # → output/datagen/asm/asm_ml_ds_025.parquet

판정은 `run_asm.py --runs` 산출(`output/datagen/asm/asm_df_<벌>.parquet`), 정답지는 그 벌 하나(`truth/<벌>.parquet`).
feature·라벨 붙이는 함수는 위와 같다. 분할(train/valid·가족 무리)은 여기서 하지 않는다 — `asm_ml.py merge` 가
`ship_groups.json` 으로 정한다(그래서 restratify 를 건너뛴다).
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


# ── A8 증거 feature (--evidence) — 관측자가 잴 수 있는 양만. 룰 판정값이 아니라 룰의 입력·측정값이다 ──
EVIDENCE = ["chain_start_s", "prev_chain_gap_s", "prev_chain_slot_sum", "prev_chain_load", "prev_quiet_slack_x1",
            "prev_quiet_slack_rule", "row_ais_busy", "row_ais_n", "chain_first_ais_busy", "chain_b0_seen",
            "chain_ais_busy_frac", "ais_rssi_diff", "chain_ais_rssi_diff", "ais_rssi_n", "st_ais_rssi_diff_30m",
            "row_ais_nbr3", "chain_first_ais_nbr3"]


def add_evidence(X: pd.DataFrame, judged: pd.DataFrame) -> pd.DataFrame:
    """침묵·AIS 점유·AIS↔ASM 세기 차의 증거를 붙인다 (output/datagen/asm/_ais_*.parquet 필요 — asm_ais_evidence.py).

    · 침묵 — 체인 시작 시각(프레임 안 초), 앞 체인 프레임 끝 → 이번 체인 시작까지 초, 앞 체인 관측 슬롯 합·그 (프레임, 채널)
      관측 ASM 부하, 여유 = 간격 − 앞 슬롯 합 × 배수(×1, 그리고 룰과 같은 부하 배수). 생성기 정답은 생성기 쪽 부하라 관측 부하
      와 어긋날 수 있다 — 그래서 문턱(룰 판정) 대신 측정값 자체를 준다.
    · AIS 점유 — 이 행 (프레임, 슬롯)에 AIS 가 관측됐는가·몇 행, 체인 첫 관측 블록 자리의 점유, 블록 0 관측 여부, 체인 점유 비율.
    · 세기 — 같은 MMSI 의 site 1 AIS 세기(가까운 시각 ±10 분, 최근 15개 중앙값)와 이 ASM 행 세기의 차, 체인 평균, 찾은 AIS 수.
    """
    from aisint.engines.asm.rules import THRESHOLDS
    ad = OUT / "asm"
    slots = pd.read_parquet(ad / "_ais_slots.parquet")
    arssi = pd.read_parquet(ad / "_ais_rssi.parquet")
    X = X.copy()
    X["frame"] = pd.to_datetime(X["frame"])
    t = pd.to_datetime(X["vsi_time"])
    # 체인 = (mmsi, frame) — rules._with_chain_id 와 같은 근거
    chain_start = t.groupby([X.mmsi, X.frame]).transform("min")
    X["chain_start_s"] = (chain_start - X.frame).dt.total_seconds()
    ch = (X.assign(_t=t).groupby(["mmsi", "frame"], sort=True)
          .agg(slot_sum=("num_slots", "sum"), start=("_t", "min"), channel=("channel", "first")).reset_index())
    load = (judged.assign(frame=pd.to_datetime(judged.frame)).groupby(["frame", "channel"])["num_slots"].sum() / SLOTS_PER_FRAME)
    load.index = load.index.set_levels([load.index.levels[0], load.index.levels[1].astype(str)])
    ch["load"] = pd.MultiIndex.from_frame(ch[["frame", "channel"]].astype({"channel": str})).map(load).astype(float)
    ch = ch.sort_values(["mmsi", "frame"])
    g = ch.groupby("mmsi", sort=False)
    prev_frame, prev_slots, prev_load = g["frame"].shift(1), g["slot_sum"].shift(1), g["load"].shift(1)
    gap = (ch.start - (prev_frame + pd.Timedelta(minutes=1))).dt.total_seconds()
    mult = np.where(prev_load < THRESHOLDS["quiet_load_low"], 1, np.where(prev_load < THRESHOLDS["quiet_load_mid"], 2, 3))
    ch["prev_chain_gap_s"] = gap
    ch["prev_chain_slot_sum"] = prev_slots
    ch["prev_chain_load"] = prev_load
    ch["prev_quiet_slack_x1"] = gap - prev_slots
    ch["prev_quiet_slack_rule"] = gap - prev_slots * mult
    cols = ["prev_chain_gap_s", "prev_chain_slot_sum", "prev_chain_load", "prev_quiet_slack_x1", "prev_quiet_slack_rule"]
    X = X.merge(ch[["mmsi", "frame"] + cols], on=["mmsi", "frame"], how="left")
    # AIS 점유
    slots = slots.assign(frame=pd.to_datetime(slots.frame), vsi_slot=slots.vsi_slot.astype("Int64"))
    X = X.merge(slots.rename(columns={"n_ais": "row_ais_n"}), on=["frame", "vsi_slot"], how="left")
    X["row_ais_n"] = X["row_ais_n"].fillna(0)
    X["row_ais_busy"] = (X["row_ais_n"] > 0).astype("int8")
    # 앞뒤 ±3 프레임의 같은 슬롯에 AIS 가 관측된 프레임 수 — AIS SOTDMA 는 같은 슬롯을 여러 프레임 이어 쓰므로,
    # 이번 프레임 AIS 를 못 들었어도 이웃 프레임에서 그 자리 점유가 보인다(관측 증거).
    busy = set(zip(slots.frame.to_numpy(), slots.vsi_slot.astype("int64").to_numpy()))
    fr = X.frame.to_numpy(); sl = pd.to_numeric(X.vsi_slot, errors="coerce").fillna(-1).astype("int64").to_numpy()
    nb = np.zeros(len(X), "int16")
    for k in (-3, -2, -1, 1, 2, 3):
        fk = fr + np.timedelta64(k, "m")
        nb += np.fromiter(((f, q) in busy for f, q in zip(fk, sl)), bool, len(X))
    X["row_ais_nbr3"] = nb
    order = X.assign(_b=pd.to_numeric(X.block_id, errors="coerce").fillna(99)).sort_values(["mmsi", "frame", "_b"])
    first = order.groupby(["mmsi", "frame"]).agg(chain_first_ais_busy=("row_ais_busy", "first"),
                                                 chain_first_ais_nbr3=("row_ais_nbr3", "first"),
                                                 _bmin=("_b", "min"), chain_ais_busy_frac=("row_ais_busy", "mean")).reset_index()
    first["chain_b0_seen"] = (first.pop("_bmin") == 0).astype("int8")
    X = X.merge(first, on=["mmsi", "frame"], how="left")
    # AIS↔ASM 세기 차
    arssi = arssi.sort_values(["mmsi", "vsi_time"]).copy()
    arssi["ais_med"] = arssi.groupby("mmsi")["vsi_rssi"].transform(lambda s: s.astype(float).rolling(15, min_periods=1).median())
    arssi["ais_cnt"] = arssi.groupby("mmsi").cumcount().clip(upper=15) + 1
    a = X[["mmsi", "vsi_time"]].assign(_i=np.arange(len(X)), vsi_time=t, mmsi=X.mmsi.astype("int64")).sort_values("vsi_time")
    b = arssi.assign(mmsi=arssi.mmsi.astype("int64")).sort_values("vsi_time")[["mmsi", "vsi_time", "ais_med", "ais_cnt"]]
    near = pd.merge_asof(a, b, on="vsi_time", by="mmsi", direction="nearest", tolerance=pd.Timedelta("10min"))
    near = near.sort_values("_i")
    X["ais_rssi_diff"] = pd.to_numeric(X["rssi"], errors="coerce").to_numpy() - near["ais_med"].to_numpy()
    X["ais_rssi_n"] = near["ais_cnt"].fillna(0).to_numpy()
    X["chain_ais_rssi_diff"] = X.groupby(["mmsi", "frame"])["ais_rssi_diff"].transform("mean")
    # 같은 MMSI 의 앞뒤 30 분 평균 차 — 룰(24 h 창 평균 차)처럼 여러 행을 모아야 세기 차가 잡음 위로 올라온다
    tmp = pd.DataFrame({"mmsi": X.mmsi.to_numpy(), "t": t.to_numpy(), "d": X["ais_rssi_diff"].to_numpy(), "_i": np.arange(len(X))})
    tmp = tmp.sort_values(["mmsi", "t"])
    roll = (tmp.set_index("t").groupby("mmsi")["d"]
            .transform(lambda s: s.rolling("30min", center=True, min_periods=3).mean()))
    tmp["r"] = roll.to_numpy()
    X["st_ais_rssi_diff_30m"] = tmp.sort_values("_i")["r"].to_numpy()
    return X


def attach_labels(X: pd.DataFrame, judged: pd.DataFrame) -> pd.DataFrame:
    j = _norm_key(judged)[KEY + CODES].drop_duplicates(subset=KEY)
    X = _norm_key(X).merge(j, on=KEY, how="left")
    for c in CODES:
        X[c] = X[c].fillna(False).astype("int8")
    return X


def attach_truth(X: pd.DataFrame, runs: list[str] | None = None) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    if runs:                                     # A8 — 그 벌 정답지만
        files = [f for f in files if f.stem in runs]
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
    ap.add_argument("--dataset", default=None,
                    help="벌 하나(A8) — output/datagen/asm/asm_df_<벌>.parquet 을 읽고 그 벌 정답지만 붙인다")
    ap.add_argument("--judged", type=Path, default=None, help="판정 parquet (기본 --dataset 에 맞춘 경로)")
    ap.add_argument("--evidence", action="store_true",
                    help="--dataset 전용(A8): 침묵·AIS 점유·세기 차 증거 feature 를 더한다(asm_ais_evidence.py 산출 필요)")
    ap.add_argument("--out", type=Path, default=None,
                    help="산출 parquet (기본: --dataset 이면 output/datagen/asm/asm_ml_<벌>.parquet, 아니면 asm_ml_table.parquet)")
    a = ap.parse_args()
    if a.dataset:
        return main_dataset(a)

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


def main_dataset(a) -> int:
    """A8 — 벌 하나의 표. 기존 산출물(asm_ml_table*)은 건드리지 않는다."""
    src = a.judged or (OUT / "asm" / f"asm_df_{a.dataset}.parquet")
    dst = a.out or (OUT / "asm" / f"asm_ml_{a.dataset}.parquet")
    if dst.resolve() in {(OUT / "asm_ml_table.parquet").resolve(), (OUT / "asm_df.parquet").resolve()}:
        raise SystemExit("기존 산출물 경로에는 쓰지 않는다 — --out 을 바꿀 것")
    judged = pd.read_parquet(src)
    print(f"{a.dataset}: 판정 {len(judged):,}행 ({src.name})")
    keep = parse_sites(a.site)
    if keep is not None:
        before = len(judged)
        judged = judged[judged.site_id.isin(keep)].copy()
        print(f"  수신소 {keep} 만 — {before:,}행 → {len(judged):,}행 ({len(judged)/before*100:.1f}%)")
    X = add_features(judged)
    if a.evidence:
        n0 = len(X)
        X = add_evidence(X, judged)
        assert len(X) == n0, "증거 조인이 행을 늘렸다"
        print(f"  증거 feature {len(EVIDENCE)}개 — 결측 비율 " +
              ", ".join(f"{c} {X[c].isna().mean() * 100:.0f}%" for c in EVIDENCE if X[c].isna().any()))
    X = attach_labels(X, judged)
    X = attach_truth(X, [a.dataset])
    X["run"] = a.dataset
    print(f"  정답지가 붙은 행 {X.truth_matched.mean()*100:.2f}%  (100% 여야 한다)")
    print(f"  {'라벨':30s} {'룰 양성':>8s} {'정답 양성':>9s}")
    lab = X.truth_msg.fillna("")
    for c in CODES:
        n_t = int(lab.str.contains(rf"(?:^|\|){c}(?:\||$)", regex=True).sum())
        print(f"  {c:30s} {int(X[c].sum()):>8,} {n_t:>9,}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    X.to_parquet(dst, index=False)
    print(f"  저장 {dst}  {X.shape}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
