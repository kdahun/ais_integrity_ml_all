"""XGBoost 엔진 → 판정 계약 어댑터.

여기는 어댑터라 부르기 민망할 만큼 얇다. `IntegrityJudge.judge_messages`
가 이미 `prob_{code}` · `over_{code}` · `tier_{code}` 를 내기 때문이다.
계약의 컬럼 이름을 XGBoost 쪽 규약에 맞춘 것도 그래서다 — 셋 중 하나에는
맞춰야 하는데, 이미 등급까지 내고 있는 쪽에 맞추는 편이 손실이 적다.

하는 일은 셋뿐이다: 메타 컬럼을 붙이고, Unknown 없음을 명시하고, 계약을
검증한다. XGBoost 에는 Unknown 게이트가 없으므로 `is_unknown` 은 전부
False 다 — 컬럼을 빠뜨리는 것과 '해당 없음'을 명시하는 것은 다르다.
"""
from __future__ import annotations

import pandas as pd

from ... import contract
from .judge import IntegrityJudge


class XgbDetector:
    """`contract.Detector` 구현. 엔진 본체(`judge.IntegrityJudge`)는 손대지 않았다."""

    name = "xgb"
    deterministic = False

    def __init__(self, judge: IntegrityJudge | None = None):
        self._judge = judge or IntegrityJudge.load()

    def codes(self) -> list[str]:
        return list(self._judge.cfg["codes"])

    def detect(self, rows: pd.DataFrame, *, require_hold: bool = True) -> pd.DataFrame:
        # require_hold 는 그대로 흘려보낸다. 기본 True 인 이유는 보류 행이
        # A 등급 그대로 승격에 들어가는 침묵 사고를 막기 위해서다 (리뷰 0016).
        out = self._judge.judge_messages(rows, require_hold=require_hold)

        for m in contract.META_COLS:
            if m in rows.columns and m not in out.columns:
                out[m] = rows[m].to_numpy()

        out[contract.UNKNOWN_COL] = False

        contract.validate(out, self.codes())
        return out
