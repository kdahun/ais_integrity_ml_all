"""kNN 엔진 → 판정 계약 어댑터.

kNN 은 이미 코드별 확률과 0/1 판정을 낸다. 계약과 다른 점은 두 가지뿐이다.

  ① 컬럼 이름 — `p_{code}` / `{code}` 대신 `prob_{code}` / `over_{code}`
  ② 등급이 없다 — kNN 에는 tier 개념 자체가 없었다. 등급은 모델 성능이
     아니라 정책이므로 `core.policy` 에서 가져온다. 보류(hold) 행은
     해당 규칙군 코드에 한해 강등한다 — 원장 규율과 같은 규칙이다.

Unknown 게이트는 kNN 에만 있는 것이라 계약의 선택 컬럼으로 그대로 싣는다.
위배 기준 §3 의 '미분류 반영'(Unknown 많은 배가 깨끗해 보이는 구멍 차단)이
이 값을 먹는다.
"""
from __future__ import annotations

import json

import pandas as pd

from ... import contract
from ...core import config, policy
from ...core.codes import EVENT9, code_groups
from .classify import Engine


class KnnDetector:
    """`contract.Detector` 구현. 엔진 본체(`classify.Engine`)는 손대지 않았다."""

    name = "knn"
    deterministic = False

    def __init__(self, engine: Engine | None = None):
        self._engine = engine or Engine()
        self._groups: dict[str, str] | None = None

    def codes(self) -> list[str]:
        # 승격된 신규 카테고리가 있으면 label_cols 가 9개보다 많다.
        return list(self._engine.label_cols)

    def _group_of(self) -> dict[str, str]:
        if self._groups is None:
            try:
                reg = json.loads(config.REGISTRY_JSON.read_text())
                self._groups = code_groups(reg)
            except (OSError, KeyError):
                self._groups = {}      # 규칙 메타가 없으면 강등 없이 진행
        return self._groups

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        raw = self._engine.judge(rows)
        out = pd.DataFrame(index=rows.index)

        for m in contract.META_COLS:
            if m in raw.columns:
                out[m] = raw[m].to_numpy()

        groups = self._group_of()
        for c in self.codes():
            out[contract.prob_col(c)] = raw[f"p_{c}"].to_numpy()
            out[contract.over_col(c)] = raw[c].astype(bool).to_numpy()

            tier = policy.tier_of(c)
            hold_col = f"hold_{groups.get(c, '')}"
            if hold_col in rows.columns:
                held = rows[hold_col].to_numpy(dtype=bool)
                out[contract.tier_col(c)] = [
                    policy.demote(tier) if h else tier for h in held]
            else:
                out[contract.tier_col(c)] = tier

        out[contract.UNKNOWN_COL] = raw["is_unknown"].to_numpy()
        out[contract.GATE_SCORE_COL] = raw["gate_score"].to_numpy()

        contract.validate(out, self.codes())
        return out
