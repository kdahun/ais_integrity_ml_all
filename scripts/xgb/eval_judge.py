"""통합 판정 래퍼 평가 — test 분할에서 end-to-end 실행 (ML_RATIONALE §6·§9).

확인하는 것:
  1. 코드별: 보정 확률 + Fβ 임계의 test 성능 (precision/recall/Fβ)
     — 기존 F1 임계와 무엇이 달라졌는지
  2. 캘리브레이션 품질: 보정 확률의 구간별 실제 위반율 (신뢰도 곡선 요약)
  3. 선박 단위: 위험 점수 분포·verdict 분포 (승격 컷 조정의 근거)

사용:  ./venv/bin/python scripts/eval_judge.py
산출:  output/model_a/judge_eval.md
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import pandas as pd
from sklearn.metrics import fbeta_score, precision_score, recall_score

from aisint.core.codes import EVENT9
from aisint.engines.xgb.judge import IntegrityJudge
from aisint.core.splits import split_by_mmsi

OUT = ROOT / "output" / "shared"
MODEL_DIR = OUT / "model_a"


def calib_summary(y, p, bins=(0, .2, .4, .6, .8, 1.001)) -> list[str]:
    """보정 확률 구간별 실제 위반율 — 0.6~0.8 구간의 실제율이 60~80%면 잘 보정."""
    rows = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (p >= lo) & (p < hi)
        if m.sum() < 30:
            continue
        rows.append(f"| {lo:.1f}~{hi:.1f} | {int(m.sum()):,} | {y[m].mean():.3f} |")
    return rows


def main() -> None:
    meta = json.loads((OUT / "train_meta.json").read_text())
    table = pd.read_parquet(OUT / "train_table.parquet")
    bucket = split_by_mmsi(table, EVENT9)
    te = (bucket == "test").to_numpy()
    rows = table[te]

    judge = IntegrityJudge.load()
    msg = judge.judge_messages(rows)
    ships = judge.judge_vessels(rows, msg)

    L = ["# 통합 판정 래퍼 평가 (test 분할)", "",
         "## 코드별 — 보정 확률 + Fβ 임계의 test 성능", "",
         "| 코드 | 등급 | β | 임계(보정) | precision | recall | Fβ |",
         "|---|---|---|---|---|---|---|"]
    for code, c in judge.cfg["codes"].items():
        grp = meta["code_group"][code]
        use = ~rows[f"hold_{grp}"].to_numpy()
        y = rows.loc[use, code].to_numpy()
        pred = msg.loc[use, f"over_{code}"].to_numpy()
        if y.sum() == 0:
            L.append(f"| {code} | {c['tier']} | {c['beta']} | {c['threshold']:.3f} "
                     f"| — | — | (test 양성 0) |")
            continue
        L.append(f"| {code} | {c['tier']} | {c['beta']} | {c['threshold']:.3f} "
                 f"| {precision_score(y, pred, zero_division=0):.3f} "
                 f"| {recall_score(y, pred):.3f} "
                 f"| {fbeta_score(y, pred, beta=c['beta']):.3f} |")

    L += ["", "## 캘리브레이션 — 보정 확률 구간별 실제 위반율",
          "(구간 0.6~0.8 의 실제율이 0.6~0.8 근처면 확률을 절대값으로 믿어도 된다)", ""]
    for code in ("RI_TOO_FAST", "SLOT_NUM_MISMATCH", "INTRUSION_OFFENSE"):
        grp = meta["code_group"][code]
        use = ~rows[f"hold_{grp}"].to_numpy()
        y = rows.loc[use, code].to_numpy()
        p = msg.loc[use, f"prob_{code}"].to_numpy()
        rows_md = calib_summary(y, p)
        L += [f"### {code}", "", "| 보정 확률 | n | 실제 위반율 |", "|---|---|---|",
              *rows_md, ""]

    L += ["## 선박 단위 — verdict 분포와 위험 점수", "",
          ships["verdict"].value_counts().to_frame("선박 수").to_markdown(), "",
          "위험 점수 분위수: " + ", ".join(
              f"p{q}={ships['risk_score'].quantile(q/100):.3f}"
              for q in (50, 75, 90, 95, 99)), "",
          "### 위험 점수 상위 10척", "",
          ships.nlargest(10, "risk_score")[
              ["mmsi", "n_msgs", "risk_score", "verdict"]].to_markdown(index=False)]

    path = MODEL_DIR / "judge_eval.md"
    path.write_text("\n".join(L))
    print("\n".join(L[:20]))
    print(f"\n… 전체 → {path}")


if __name__ == "__main__":
    main()
