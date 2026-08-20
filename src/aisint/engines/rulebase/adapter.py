"""규칙엔진 → 판정 계약 어댑터.

셋 중 유일한 **결정적(deterministic)** 엔진이다. 규칙엔진에는 확률이
없다 — 규격을 지켰거나 안 지켰거나 둘 중 하나다. 그래서 확률은 1.0/0.0
으로만 나오고, `deterministic = True` 가 붙는다.

이 플래그가 왜 필요한가. 위배 기준 §3 의 위험 점수는 확률가중 초과율을
쓰는데, 결정적 판정을 p=1 로 밀어넣으면 규칙 증거가 ML 증거보다 항상
무거워진다. §4 **R3** 이 이 경우를 따로 다룬다 — "결정적 검출 1건 이상
확인 → 즉시 해당 위협의 영향 등급 부여. 비율 산출 없음. 확률적(ML)
탐지는 제외." 위험군 층은 `deterministic` 을 보고 §3 비율 경로 대신
R3 경로로 보낸다.

입력은 규칙엔진이 이미 뽑아 둔 `events` 프레임이다. 규칙을 다시 돌리지
않는 이유는 라벨 원천과 판정이 어긋나면 안 되기 때문 — 학습에 쓴 라벨과
같은 산출물을 그대로 쓴다. 규칙을 새로 돌리려면
`scripts/rules/get_events.py` 로 events 를 다시 만든 뒤 여기에 넣는다.
"""
from __future__ import annotations

import json

import pandas as pd

from ... import contract
from ...core import config, policy
from ...core.codes import EVENT9, code_groups
from ...core.labels import attach_hold_flags, attach_labels


class RulebaseDetector:
    """`contract.Detector` 구현 — 규칙 29개 중 이벤트형 9코드."""

    name = "rulebase"
    deterministic = True

    def __init__(self, events: pd.DataFrame | None = None):
        self._events = (events if events is not None
                        else pd.read_parquet(config.EVENTS_PARQUET))
        try:
            self._groups = code_groups(json.loads(config.REGISTRY_JSON.read_text()))
        except (OSError, KeyError):
            self._groups = {}

    def codes(self) -> list[str]:
        return list(EVENT9)

    def detect(self, rows: pd.DataFrame) -> pd.DataFrame:
        # 규칙엔진의 판정은 곧 **라벨**이다 — 학습 라벨을 만든 산출물이
        # 바로 이 엔진의 출력이기 때문이다. 그래서 이미 라벨이 붙어 있는
        # 행(data/table.parquet 은 ingest 가 붙여 둔다)을 받으면 다시
        # 조인하지 않는다. 재조인하면 컬럼이 충돌할 뿐 아니라, 같은 값을
        # 두 경로로 구해 어긋날 여지를 만든다.
        if all(c in rows.columns for c in self.codes()):
            work = rows
        else:
            # 조인 로직을 여기서 새로 짜지 않는 이유도 같다 — 학습 라벨을
            # 만든 것과 같은 코드라야 판정과 라벨이 어긋나지 않는다.
            work = attach_labels(rows.copy(), self._events)
        if not any(c.startswith("hold_") for c in work.columns):
            work = attach_hold_flags(work.copy() if work is rows else work,
                                     self._events)

        out = pd.DataFrame(index=rows.index)
        for m in contract.META_COLS:
            if m in rows.columns:
                out[m] = rows[m].to_numpy()

        for c in self.codes():
            hit = work[c].fillna(0).astype(bool).to_numpy()
            out[contract.prob_col(c)] = hit.astype("float32")
            out[contract.over_col(c)] = hit

            tier = policy.tier_of(c)
            hold_col = f"hold_{self._groups.get(c, '')}"
            if hold_col in work.columns:
                held = work[hold_col].fillna(False).to_numpy(dtype=bool)
                out[contract.tier_col(c)] = [
                    policy.demote(tier) if h else tier for h in held]
            else:
                out[contract.tier_col(c)] = tier

        # 규칙엔진은 "모르는 것" 이라는 상태가 없다 — 규칙에 걸리거나 아니거나.
        out[contract.UNKNOWN_COL] = False

        contract.validate(out, self.codes(), deterministic=True)
        return out
