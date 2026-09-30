#!/usr/bin/env python3
"""ASM 판정을 정답지와 대조한다 — 기준별 검출률·정밀도.

    ./venv/bin/python scripts/datagen/score_asm.py --runs asm_v5

`score_threat.py` 와 같은 규약이다. 메시지 단위로 재고, 조인 키도 같다.
다른 점은 <b>ASM 행만</b> 본다는 것 하나다 (`link == "ASM"`).

정답지 라벨 이름과 규칙 코드가 1:1 이라 이름 매핑표가 필요 없다 — AIS 쪽에서
`SLOT_SYNC_OFFSET_DIST` 같은 개명이 있었던 것과 다르다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

from aisint.engines.asm.rules import CODES  # noqa: E402

# 조인 키 — verify_load 와 같다. 시각이 아니라 프레임+슬롯으로 맞춘다
# (VSI 시각은 1/100초까지만 실려 밀리초로는 정답지와 정확히 같지 않다).
KEY = ["mmsi", "frame", "vsi_slot", "channel"]


def load_truth(runs: list[str] | None = None) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    if runs:
        files = [f for f in files if f.stem in runs]
    if not files:
        sys.exit(f"정답지가 없다: {TRUTH_DIR}")
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    # 옛 정답지에는 link 열이 없다 — 그때는 전부 AIS 였다
    if "link" not in t.columns:
        t["link"] = "AIS"
    t = t[t.link == "ASM"]
    print(f"정답지 {len(files)}벌 · ASM {len(t):,}행")
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT / "score_asm.json")
    ap.add_argument("--runs", nargs="*", help="이 벌의 정답지만 쓴다 (기본 전부)")
    a = ap.parse_args()

    truth = load_truth(a.runs)
    if truth.empty:
        sys.exit("정답지에 ASM 행이 없다 — ASM=1 로 생성한 벌인지 확인할 것")
    judged = pd.read_parquet(OUT / "asm_df.parquet")
    print(f"판정   {len(judged):,}행")

    # 정답지 frame 은 UTC, 판정 frame 은 KST(DB 저장 축)다. 여기서 맞춘다.
    truth = truth.copy()
    truth["frame"] = pd.to_datetime(truth["frame"])
    judged = judged.copy()
    judged["frame"] = pd.to_datetime(judged["frame"]) - pd.Timedelta(hours=9)
    for d in (truth, judged):
        d["vsi_slot"] = d["vsi_slot"].astype("Int64")
        d["mmsi"] = d["mmsi"].astype("int64")

    m = judged.merge(truth[KEY + ["anomaly_types", "asm_announced_slot",
                                  "asm_block_index", "asm_num_slots"]],
                     on=KEY, how="left", validate="one_to_one")
    matched = m.anomaly_types.notna().mean()
    print(f"정답지와 맞은 행 {matched*100:.2f}%\n")

    lab = m.anomaly_types.fillna("")
    rows = []
    for code in CODES:
        pred = m[code].fillna(False).to_numpy()
        act = lab.str.contains(rf"(?:^|\|){code}(?:\||$)", regex=True).to_numpy()
        tp = int((pred & act).sum()); fp = int((pred & ~act).sum())
        fn = int((~pred & act).sum())
        rows.append({
            "code": code, "actual": int(act.sum()), "pred": int(pred.sum()),
            "tp": tp, "fp": fp, "fn": fn,
            "recall": tp / act.sum() if act.sum() else None,
            "precision": tp / pred.sum() if pred.sum() else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None,
        })

    print(f"  {'코드':30s} {'정답':>8s} {'판정':>8s} {'검출률':>7s} {'정밀도':>7s} {'F1':>7s}")
    for r in rows:
        rc = f"{r['recall']*100:6.1f}%" if r["recall"] is not None else "     —"
        pr = f"{r['precision']*100:6.1f}%" if r["precision"] is not None else "     —"
        f1 = f"{r['f1']*100:6.1f}%" if r["f1"] is not None else "     —"
        # 합격선: 라벨별 F1 ≥ 85% (사용자 결정 2026-09-30)
        ok = (r["f1"] or 0) >= 0.85
        print(f"{'✓ ' if ok else '✗ '}{r['code']:28s} {r['actual']:>8,} "
              f"{r['pred']:>8,} {rc} {pr} {f1}")

    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
