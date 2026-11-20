#!/usr/bin/env python3
"""ASM 룰 수정 전/후 판정 대조 (A8, 2026-11-18) — QUIET_TIME_BAD 부하 정의 수정이 다른 6코드를 안 바꿨는지.

    ./venv/Scripts/python.exe scripts/datagen/asm_rule_diff.py

전 = output/datagen/asm/pre_quietfix/asm_df_<벌>.parquet (수정 전 run_asm --runs)
후 = output/datagen/asm/asm_df_<벌>.parquet          (수정 후 run_asm --runs)
→ 벌마다 행 키·메타 열이 같은지, 코드별 판정이 다른 행 수. 결과는 output/datagen/asm/rule_diff_quietfix.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from aisint.engines.asm.rules import CODES  # noqa: E402

AD = ROOT / "output" / "datagen" / "asm"
RUNS = [f"ds_0{n}" for n in range(25, 34)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    doc, bad = {}, 0
    print(f"{'벌':7s} {'행':>8s} 메타같음 " + " ".join(f"{c.replace('ASM_', '')[:14]:>14s}" for c in CODES))
    for r in RUNS:
        a = pd.read_parquet(AD / "pre_quietfix" / f"asm_df_{r}.parquet")
        b = pd.read_parquet(AD / f"asm_df_{r}.parquet")
        meta = [c for c in a.columns if c not in CODES]
        # DB 의 ORDER BY mmsi, vsi_time 는 같은 (mmsi, 시각) 동점 행의 순서를 정하지 않는다 — 행 순서가 바뀐 것은
        # 내용 차이가 아니므로 전 메타 열로 정렬해 맞춘 뒤 비교한다(바뀐 위치 수는 따로 적는다).
        ne = a[meta].ne(b[meta]) & ~(a[meta].isna() & b[meta].isna())
        reordered = int(ne.any(axis=1).sum())
        a = a.sort_values(meta, kind="mergesort", na_position="first").reset_index(drop=True)
        b = b.sort_values(meta, kind="mergesort", na_position="first").reset_index(drop=True)
        same_meta = len(a) == len(b) and a[meta].equals(b[meta])
        diff = {c: int((a[c].to_numpy() != b[c].to_numpy()).sum()) for c in CODES}
        pos = {c: [int(a[c].sum()), int(b[c].sum())] for c in CODES}
        doc[r] = {"rows": len(a), "meta_equal": same_meta, "reordered_rows_before_align": reordered, "changed_rows": diff, "positives_before_after": pos}
        bad += (not same_meta) + sum(v for c, v in diff.items() if c != "ASM_QUIET_TIME_BAD")
        print(f"{r:7s} {len(a):>8,} {'예' if same_meta else '아니오':>6s}  " + " ".join(f"{diff[c]:>14,}" for c in CODES))
    others = sum(doc[r]["changed_rows"][c] for r in RUNS for c in CODES if c != "ASM_QUIET_TIME_BAD")
    print(f"\nQUIET 외 6코드 바뀐 행 합계 = {others} · 메타 불일치 벌 = {sum(not doc[r]['meta_equal'] for r in RUNS)}")
    (AD / "rule_diff_quietfix.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
