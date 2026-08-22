"""threat 엔진 → 판정 계약.

규칙 판정(bool)을 확률·초과·등급 셋으로 옮긴다. 이 엔진은 **결정적**이라 확률은
0/1 뿐이고, 위배 기준 §4 R3 경로("결정적 검출 1건이면 즉시 해당 등급")로 들어간다.
"""
from __future__ import annotations

import pandas as pd

from ... import contract
from .rules import CODES, detect_all


class ThreatDetector:
    """위협 1~3 + 룰베이스가 못 잡는 위협 5 둘."""

    name = "threat"
    deterministic = True

    def codes(self) -> list[str]:
        return list(CODES)

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        flags = detect_all(rows)
        out = pd.DataFrame(index=rows.index)
        for c in CODES:
            hit = flags[c].fillna(False).astype(bool)
            out[contract.prob_col(c)] = hit.astype(float)
            out[contract.over_col(c)] = hit
            # 결정적 검출은 전부 A 등급이다 — 보류 개념이 없다
            out[contract.tier_col(c)] = "A"
        contract.validate(out, CODES, deterministic=True)
        return out
