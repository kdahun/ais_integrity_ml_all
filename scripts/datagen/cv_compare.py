#!/usr/bin/env python3
"""cv_eval.py 결과(output/datagen/cv/<what>_<tag>.json)를 조합별로 나란히 — 코드별 OOF F1 (겹 표준편차) 표와 평균.

    ./venv/Scripts/python.exe scripts/datagen/cv_compare.py --what xgb            # 모든 xgb_*.json
    ./venv/Scripts/python.exe scripts/datagen/cv_compare.py --what knn --version G
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
CV = ROOT / "output" / "datagen" / "cv"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--what", default="xgb")
    ap.add_argument("--version", default=None, help="G 또는 R (기본 둘 다)")
    ap.add_argument("--md", action="store_true", help="마크다운 표로")
    a = ap.parse_args()
    docs = {}
    for f in sorted(glob.glob(str(CV / f"{a.what}_*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        docs[d["tag"]] = d
    if not docs:
        raise SystemExit(f"결과 없음: {CV}/{a.what}_*.json")
    versions = sorted({v for d in docs.values() for v in d["results"]})
    if a.version:
        versions = [a.version]
    for v in versions:
        tags = [t for t, d in docs.items() if v in d["results"]]
        by = {t: {r["code"]: r for r in docs[t]["results"][v]["rows"]} for t in tags}
        codes = list(by[tags[0]])
        pct = lambda x: f"{x * 100:5.1f}" if x is not None else "    —"
        if a.md:
            print(f"\n**[{v}] {a.what} — 코드별 OOF F1 (겹 표준편차)**\n")
            print("| 코드 | 배 | " + " | ".join(tags) + " |")
            print("|---|---|" + "---|" * len(tags))
        else:
            print(f"\n[{v}] {a.what}  " + "".join(f"{t:>16s}" for t in tags))
        for c in codes:
            cells = []
            for t in tags:
                r = by[t].get(c, {})
                cells.append(f"{pct(r.get('oof_f1'))} (±{pct(r.get('fold_std')).strip()})")
            ships = by[tags[0]][c]["pos_ships"]
            if a.md:
                print(f"| `{c}` | {ships} | " + " | ".join(cells) + " |")
            else:
                print(f"  {c:28s} {ships:>3} " + "".join(f"{x:>16s}" for x in cells))
        # 평균 — 전 겹 학습 불가 코드(oof_f1 None 또는 untrained_folds == folds)는 뺀다(valid_report 와 같은 기준)
        means = {}
        for t in tags:
            vals = [r["oof_f1"] for r in by[t].values()
                    if r.get("oof_f1") is not None and r.get("untrained_folds", 0) < docs[t]["folds"]]
            means[t] = float(np.mean(vals)) if vals else None
        secs = {t: docs[t]["results"][v]["seconds"] for t in tags}
        if a.md:
            print("| **평균** | | " + " | ".join(f"**{pct(means[t])}** ({secs[t]:.0f}s)" for t in tags) + " |")
        else:
            print("  " + "평균".ljust(32) + "".join(f"{pct(means[t]):>10s} {secs[t]:>4.0f}s" for t in tags))
        unk = {t: docs[t]["results"][v].get("knn_unknown_rate_by_fold") for t in tags}
        if any(unk.values()):
            print("  Unknown(겹 평균): " + " · ".join(f"{t} {np.mean(u) * 100:.1f}%" for t, u in unk.items() if u))
    return 0


if __name__ == "__main__":
    sys.exit(main())
