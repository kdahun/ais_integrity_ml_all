"""실험 히스토리 조회 — 실행마다 쌓인 성적을 코드별 시간순 표로.

사용:  ./venv/bin/python scripts/show_history.py            # 전체
      ./venv/bin/python scripts/show_history.py RI_TOO_FAST # 한 코드만
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd

from aisint.core.codes import EVENT9

HISTORY = ROOT / "output/model_a/history.jsonl"


def main() -> None:
    if not HISTORY.exists():
        print("기록 없음 — train_model_a.py 를 먼저 실행할 것")
        return
    h = pd.DataFrame([json.loads(l) for l in HISTORY.read_text().splitlines()])
    codes = sys.argv[1:] or EVENT9
    for code in codes:
        sub = h[h.code == code].reset_index(drop=True)
        if sub.empty:
            continue
        sub["Δ PR-AUC"] = sub.pr_auc.diff().round(4)
        sub["Δ F1"] = sub.f1_tuned.diff().round(4)
        print(f"\n── {code}")
        print(sub[["ts", "git", "n_features", "pr_auc", "f1_tuned",
                   "Δ PR-AUC", "Δ F1"]].to_string(index=False, na_rep=""))


if __name__ == "__main__":
    main()
