"""VDE 엔진 → 판정 계약.

규칙 판정(bool)을 확률·초과·등급 셋으로 옮긴다. `asm` 어댑터와 같은 모양이다 — 다섯 규칙 전부
결정적이라 확률은 0/1 뿐이고 위배 기준 §4 R3 경로("결정적 검출 1건이면 즉시 해당 등급")로 간다.

`detect()` 가 문맥을 인자로 못 받는 이유는 계약이 `detect(rows)` 하나로 고정돼 있어서다. 해안국
사칭(화이트리스트·수신소 좌표·송신 기록)은 생성자에 넘긴다 — 안 넘기면 그 코드만 음성이 된다.
"""
from __future__ import annotations

import pandas as pd

from ... import contract
from .rules import CODES, detect_all


class VdeDetector:
    """VDE-TER 위배 기준 5코드."""

    name = "vde"
    deterministic = True

    def __init__(self, ctx: dict | None = None, thr: dict | None = None):
        self._ctx = ctx or {}
        self._thr = thr

    def codes(self) -> list[str]:
        return list(CODES)

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        flags = detect_all(rows, ctx=self._ctx, thr=self._thr)
        out = pd.DataFrame(index=rows.index)
        for c in CODES:
            hit = flags[c].fillna(False).astype(bool)
            out[contract.prob_col(c)] = hit.astype(float)
            out[contract.over_col(c)] = hit
            out[contract.tier_col(c)] = "A"
        contract.validate(out, CODES, deterministic=True)
        return out
