"""표준 규격 기반 판정 사후 검증 — 학습 모델(XGBoost·kNN)의 판정을 규격 상한으로 한 번 더 확인한다 (2026-11-21 사용자 결정).

모델은 다시 학습하지 않는다. 모델이 낸 판정(0/1) 가운데 **규격상 정상 장비도 낼 수 있는 범위**에 든 행은 판정을 내린다.
확률(`xgb_p__`·`knn_p__`)은 그대로 둔다 — 모델이 본 것은 남기고, 최종 판정만 규격으로 거른다.

근거 틀: von Rueden et al., "Informed Machine Learning – A Taxonomy and Survey of Integrating Prior Knowledge into
Learning Systems", IEEE TKDE 35(1), 2023 — 사전 지식을 학습 파이프라인의 **최종 가설(final hypothesis)** 단계에 넣는 방식.

    SLOT_FLOOD  그 배의 그 프레임 위치 보고(Msg 1·2·3) 수 > rules.THRESHOLDS["slot_flood_per_frame"](31) 일 때만 인정.
                ITU-R M.1371-6 Table 1 최단 2 s → Rr 30, 송신 슬롯 SI = NS ± 0.1·NI → 프레임 경계로 1개까지 넘어와 31 이하.

규칙 엔진(`engines/threat/rules.py`)은 같은 문턱을 규칙 자체로 쓴다. 이 모듈은 학습 모델 출력에만 붙는다.
`compare_models.predict_xgb`·`predict_knn` 끝에서 부르므로 채점·예측·valid 가 같은 판정을 본다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.engines.threat import rules as R  # noqa: E402

POS_MSG = (1, 2, 3)
ENABLED = True          # 끄면 모델 판정 그대로(옛 채점 재현용)
CODES = ("SLOT_FLOOD",)


def pos_per_frame(E: pd.DataFrame) -> np.ndarray:
    """행마다 그 배(mmsi)·그 프레임의 위치 보고 수."""
    isp = E["msg_type"].isin(POS_MSG).astype("int32")
    return isp.groupby([E["mmsi"], E["frame"]]).transform("sum").to_numpy()


def masks(E: pd.DataFrame) -> dict[str, np.ndarray]:
    """코드 → 판정을 인정할 행(True). 필요한 열이 없으면 그 코드는 거르지 않는다."""
    out: dict[str, np.ndarray] = {}
    if {"mmsi", "frame", "msg_type"} <= set(E.columns):
        out["SLOT_FLOOD"] = pos_per_frame(E) > int(R.THRESHOLDS["slot_flood_per_frame"])
    return out


def apply(preds: dict, E: pd.DataFrame, stats: dict | None = None, label: str = "") -> dict:
    """preds {code: bool 배열 또는 None} 을 제자리에서 거른다. stats 를 주면 코드별 (전, 후) 양성 수를 담는다."""
    if not ENABLED:
        return preds
    for c, ok in masks(E).items():
        p = preds.get(c)
        if p is None:
            continue
        p = np.asarray(p, dtype=bool)
        q = p & ok
        if stats is not None:
            stats[f"{label}{c}"] = {"before": int(p.sum()), "after": int(q.sum()),
                                    "rule": f"위치 보고/프레임 > {R.THRESHOLDS['slot_flood_per_frame']}"}
        preds[c] = q
    return preds
