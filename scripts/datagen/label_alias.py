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


# 피해·당사자 표시(지시서 B §1 "vessel_labels 표시") — ds_007 부터 진짜 배의 정상 행에
# vessel_labels 로만 붙는다. <b>위반이 아니다</b>: 복제당한 배(CLONE_VICTIM), 순간이동
# 사칭에 이름을 도용당한 배 자신(TELEPORT_SELF), ASM 을 도용당한 배(ASM_RSSI_VICTIM),
# 가짜 Msg 16 에 반응한 배(ASSIGNED_BY_UNAUTH). 선박 단위로 "위반 기준이 있는 배"를
# 셀 때(score_rules) 이 표시가 기준으로 잡히면 피해 배가 정상 선박 모수에서 빠진다.
VICTIM_MARKERS = frozenset({"CLONE_VICTIM", "TELEPORT_SELF", "ASM_RSSI_VICTIM",
                            "ASSIGNED_BY_UNAUTH"})


def violations_only(joined: str) -> str:
    """새 이름으로 옮긴 뒤 피해·당사자 표시를 뺀 위반 라벨만."""
    if not joined:
        return joined
    return "|".join(x for x in canon_list(joined.split("|")) if x not in VICTIM_MARKERS)

