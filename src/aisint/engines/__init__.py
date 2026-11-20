"""판정 엔진 레지스트리.

엔진을 지연 로딩(lazy)하는 이유: 엔진마다 무거운 산출물을 물고 있다
(kNN 참조 지도 98MB, 코드별 엔진 63MB, XGBoost 모델 9종, 규칙엔진
events 14MB). 레지스트리를 import 하는 것만으로 전부 메모리에 올라오면
콘솔 기동이 느려지고, 산출물이 없는 환경에서는 아예 import 가 깨진다.

    from aisint.engines import get, available
    det = get("knn")            # 이 시점에 비로소 로딩된다
    result = det.detect(rows)   # 계약을 지킨 프레임
"""
from __future__ import annotations

from typing import Callable

from ..contract import Detector


def _knn() -> Detector:
    from .knn.adapter import KnnDetector
    return KnnDetector()


def _xgb() -> Detector:
    from .xgb.adapter import XgbDetector
    return XgbDetector()


def _rulebase() -> Detector:
    from .rulebase.adapter import RulebaseDetector
    return RulebaseDetector()


def _threat() -> Detector:
    from .threat.adapter import ThreatDetector
    return ThreatDetector()


def _asm() -> Detector:
    # ASM 은 AIS 슬롯맵 없이도 다섯 코드가 돈다. 선택 규칙 위반만 쓰려면
    # AsmDetector(ais_slots=...) 로 직접 만든다 — 레지스트리는 DB 를 안 건드린다.
    from .asm.adapter import AsmDetector
    return AsmDetector()


_FACTORIES: dict[str, Callable[[], Detector]] = {
    "knn": _knn, "xgb": _xgb, "rulebase": _rulebase, "threat": _threat,
    "asm": _asm,
}
_CACHE: dict[str, Detector] = {}


def available() -> list[str]:
    """등록된 엔진 이름. 실제로 로딩 가능한지는 보장하지 않는다."""
    return sorted(_FACTORIES)


def get(name: str) -> Detector:
    """엔진을 로딩해 돌려준다 (한 번 로딩하면 재사용)."""
    if name not in _FACTORIES:
        raise KeyError(f"모르는 엔진: {name} (등록된 것: {available()})")
    if name not in _CACHE:
        _CACHE[name] = _FACTORIES[name]()
    return _CACHE[name]


def register(name: str, factory: Callable[[], Detector]) -> None:
    """새 엔진 등록 — 위협 1~4 탐지기가 붙을 자리.

    계약만 지키면 위험군 층과 뷰는 손댈 필요가 없다. 그게 계약을 먼저
    못 박은 이유다.
    """
    _FACTORIES[name] = factory
    _CACHE.pop(name, None)


def _vde() -> Detector:
    # VDE-TER 5코드(2026-11-06). 문맥(화이트리스트·송신 기록)이 필요하면
    # VdeDetector(ctx=vde.data.load_context()) 로 직접 만든다 — 레지스트리는 DB 를 안 건드린다.
    from .vde.adapter import VdeDetector
    return VdeDetector()


register("vde", _vde)
