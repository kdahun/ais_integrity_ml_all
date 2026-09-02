#!/usr/bin/env python3
"""ML 을 정답지로 채점한다 — 이 프로젝트의 핵심 지표.

    ./venv/bin/python scripts/datagen/eval_ml.py

## 왜 이 표가 핵심인가

ML 은 <b>룰베이스가 붙인 라벨</b>로 배웠다. 그러니 "룰과 얼마나 같은가"는 기본기일
뿐이고, 값어치는 <b>룰이 침묵한 자리에서 무엇을 집었는가</b>에 있다. 실해역에서는
그 칸을 채울 수 없다 — 정답이 없으니 ML 이 더 잡은 것이 발견인지 오탐인지 영원히
모른다. 생성 데이터의 존재 이유가 여기 있다.

    ML   룰   정답 |  뜻
    ─────────────┼──────────────────────────────────
    양성 양성 양성 |  룰 재현 (기본기)
    양성 음성 양성 |  ★ ML 의 가치 — 미분류 이벤트 탐지
    양성 음성 음성 |  오탐
    음성 양성 양성 |  ML 퇴보

두 번째 줄의 건수와 비율이 이 프로젝트가 답해야 할 물음이다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen"

# 룰 코드 → 정답지 기준 이름 (이름이 다른 것만 옮긴다)
CODE_TO_CRITERION = {
    "TIMEOUT_REINIT_OUT_OF_RANGE": "TIMEOUT_OUT_OF_RANGE",
    "SLOT_NUM_MISMATCH": "SLOT_OFFSET_MISMATCH",
    "SLOT_NUM_OFFSET_SYNC": "SLOT_SYNC_OFFSET",
    "CH_NO_ALTERNATION": "CH_ALTERNATION_FAIL",
    "CH_SINGLE_CHANNEL": "CH_ALTERNATION_FAIL",
    "INTRUSION_OFFENSE": "SLOT_INTRUSION_VESSEL",
    "FATDMA_INTRUSION": "SLOT_INTRUSION_FATDMA",
    "SLOT_SYNC_OFFSET_DIST": "SLOT_SYNC_OFFSET",
    "TIMEOUT_DIST_BAD": "TIMEOUT_OUT_OF_RANGE",
    "RI_DIST_BAD": "RI_TOO_FAST",
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table.parquet")
    ap.add_argument("--split", default="test")
    ap.add_argument("--prefix", default="", help="train_ml 과 같은 접두 (예: asm_)")
    a = ap.parse_args()

    import xgboost as xgb

    X = pd.read_parquet(a.table)
    feats = json.loads((OUT / f"{a.prefix}ml_features.json").read_text())
    report = {r["code"]: r for r in json.loads((OUT / f"{a.prefix}ml_report.json").read_text())}
    X = X[X.split == a.split].reset_index(drop=True)
    print(f"{a.split} {len(X):,}행\n")

    dm = xgb.DMatrix(X[feats])
    rows = []
    for code, meta in report.items():
        if not meta.get("trained"):
            continue
        bst = xgb.Booster(); bst.load_model(str(OUT / "models" / f"{code}.json"))
        prob = bst.predict(dm)
        ml = prob >= meta["threshold"]
        rule = X[code].to_numpy().astype(bool)
        crit = CODE_TO_CRITERION.get(code, code)
        truth = X.truth_msg.str.contains(
            rf"(?:^|\|){crit}(?::|\||$)", regex=True).to_numpy()

        both = int((ml & rule & truth).sum())
        found = int((ml & ~rule & truth).sum())      # ★ ML 의 가치
        fp = int((ml & ~rule & ~truth).sum())
        miss = int((~ml & rule & truth).sum())
        rows.append({
            "code": code, "criterion": crit,
            "rule_pos": int(rule.sum()), "ml_pos": int(ml.sum()),
            "truth_pos": int(truth.sum()),
            "both_correct": both, "ml_only_correct": found,
            "ml_only_wrong": fp, "ml_missed": miss,
            "ml_recall": float((ml & truth).sum() / truth.sum()) if truth.sum() else None,
            "rule_recall": float((rule & truth).sum() / truth.sum()) if truth.sum() else None,
            "ml_precision": float((ml & truth).sum() / ml.sum()) if ml.sum() else None,
        })

    print(f"  {'코드':30s} {'룰검출':>7s} {'ML검출':>7s} {'★발견':>8s} {'오탐':>8s}")
    for r in rows:
        rr = f"{r['rule_recall']*100:6.1f}%" if r["rule_recall"] is not None else "     —"
        mr = f"{r['ml_recall']*100:6.1f}%" if r["ml_recall"] is not None else "     —"
        print(f"  {r['code']:30s} {rr} {mr} {r['ml_only_correct']:>8,} {r['ml_only_wrong']:>8,}")

    tot_found = sum(r["ml_only_correct"] for r in rows)
    tot_fp = sum(r["ml_only_wrong"] for r in rows)
    print(f"\n  ★ 룰이 침묵한 자리에서 ML 이 집은 정답  {tot_found:,}건")
    print(f"    그 자리에서 헛집은 것                 {tot_fp:,}건")
    if tot_found + tot_fp:
        print(f"    정밀도                              {tot_found/(tot_found+tot_fp)*100:.1f}%")

    (OUT / f"{a.prefix}ml_eval.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    print(f"\n저장 {OUT / (a.prefix + 'ml_eval.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
