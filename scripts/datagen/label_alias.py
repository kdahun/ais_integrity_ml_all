"""옛 라벨 → 새 라벨 별칭 표 — 2026-09-30 사칭·무허가 개명(지시서 §1)의 한 곳.

옛 벌(ds_005c·ds_006 이하)의 정답지는 옛 이름으로 남아 있다. 정답지를 다시 만들지
않고 **읽을 때** 이 표로 옮긴다 — 채점기(score_threat·score_rules)와 학습표
(build_ml_table.attach_truth)가 전부 여기를 거친다.

ds_006 까지의 정답지는 세부 라벨 행에 상위 라벨이 같이 붙어 있다
(예: `SPOOF_POSITION|SPOOF_POSITION:TELEPORT`). 새 체계에서는 TELEPORT·CLONE 이
독립 라벨이므로, 세부가 있으면 맨 상위 `SPOOF_POSITION` 은 버린다 — 안 버리면
순간이동 행이 SPOOF_POSITION_RSSI 의 정답으로도 집계돼 두 라벨의 채점이 섞인다.
"""
from __future__ import annotations

# 옛 이름(정답지·코드) → 새 이름. 지시서 §1 의 "옛 → 새" 표 그대로.
OLD_TO_NEW = {
    "SPOOF_POSITION":            "SPOOF_POSITION_RSSI",
    "SPOOF_POSITION:FABRICATED": "SPOOF_POSITION_RSSI",
    "SPOOF_POSITION:KINEMATIC":  "SPOOF_POSITION_RSSI",
    "SPOOF_POSITION:TELEPORT":   "SPOOF_TELEPORT",
    "SPOOF_POSITION:CLONE":      "SPOOF_CLONE",
    "SPOOF_STATIC_TX":           "SPOOF_STATIC_DATA",
    "CONTROL_SPOOF_STATION":     "SPOOF_BASE_STATION",
    "CONTROL_UNAUTHORIZED_MMSI": "UNAUTH_BASE_STATION",
}


def canon_list(labels: list[str]) -> list[str]:
    """라벨 목록 하나를 새 이름으로. 순서 유지·중복 제거."""
    labels = [x for x in labels if x]
    # 세부(SPOOF_POSITION:*)가 있으면 상위 SPOOF_POSITION 은 중복 표기라 버린다
    if any(x.startswith("SPOOF_POSITION:") for x in labels):
        labels = [x for x in labels if x != "SPOOF_POSITION"]
    out: list[str] = []
    for x in labels:
        y = OLD_TO_NEW.get(x, x)
        if y not in out:
            out.append(y)
    return out


def canon_str(joined: str) -> str:
    """'|' 로 이어진 라벨 문자열을 새 이름으로 (정답지 parquet 의 저장 형식)."""
    if not joined:
        return joined
    return "|".join(canon_list(joined.split("|")))
