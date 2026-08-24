"""ASM 엔진 → 판정 계약.

규칙 판정(bool)을 확률·초과·등급 셋으로 옮긴다. `threat` 어댑터와 같은 모양이다 —
여섯 규칙 전부 결정적이라 확률은 0/1 뿐이고, 위배 기준 §4 R3 경로("결정적 검출
1건이면 즉시 해당 등급")로 들어간다.

`detect()` 가 `ais_slots` 를 인자로 못 받는 이유는 계약이 `detect(rows)` 하나로
고정돼 있어서다. 선택 규칙 위반만 다른 링크를 봐야 하므로, 필요하면 생성자에
넘겨 둔다 — 안 넘기면 그 코드만 전부 음성이 된다(다른 다섯은 정상 동작).
"""
from __future__ import annotations

import pandas as pd

from ... import contract
from .rules import CODES, detect_all


class AsmDetector:
    """ASM(VDE-ASM) 위배 기준 6종."""

    name = "asm"
    deterministic = True

    def __init__(self, ais_slots: pd.DataFrame | None = None):
        # AIS 가 점유한 (frame, slot). ASM_SLOT_INTRUSION_AIS 에만 쓴다.
        self._ais_slots = ais_slots

    def codes(self) -> list[str]:
        return list(CODES)

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        flags = detect_all(rows, ais_slots=self._ais_slots)
        out = pd.DataFrame(index=rows.index)
        for c in CODES:
            hit = flags[c].fillna(False).astype(bool)
            out[contract.prob_col(c)] = hit.astype(float)
            out[contract.over_col(c)] = hit
            out[contract.tier_col(c)] = "A"
        contract.validate(out, CODES, deterministic=True)
        return out
