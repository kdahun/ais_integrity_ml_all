"""생성기 라벨 → 15코드 + 속성 — 별칭 표의 <b>한 곳</b> (2026-10-09 코드 재정의, 지시서 A1 §1 (a)-2).

생성기 정답지(`output/datagen/truth/<벌>.parquet` 의 anomaly_types)는 옛 이름(29코드 시절, ds_006 이하는
그보다 더 옛 이름)으로 남아 있다. 정답지를 다시 만들지 않고 **읽을 때** 이 표로 옮긴다 — 채점기(score_threat)와
학습표(build_ml_table.truth_labels)가 전부 여기를 거친다. 개발자 B 가 ds_012~015 에 넣는 새 라벨(TX_WEAK ·
POSITION_FROZEN · POSITION_ABSENT · NAV_INPUT_INVALID:* 등)도 같은 표에 미리 적어 두었다.

두 단계다.
  1. `canon_list`   — ds_006 이하의 옛 이름을 ds_007 이름으로 (2026-09-30 개명, OLD_TO_NEW). 세부(SPOOF_POSITION:*)가
                      있으면 상위 SPOOF_POSITION 은 버린다 — 안 버리면 순간이동 행이 위치 사칭 정답으로도 집계된다.
  2. `to_codes`     — ds_007 이름 → (15코드, 속성). 29 → 15 의 "옛 코드" 열(결정 문서 §7)을 그대로 옮긴 LABEL_TO_CODE.
                      한 행에 같은 코드의 kind 가 둘이면 KIND_PRIORITY 로 하나만 남긴다. GHOST_FLEET 은 코드가 아니라
                      <b>제외 집합</b>(EXCLUDE_LABELS) — 그 배의 행은 학습·채점에서 뺀다(옛 벌에서만 있는 라벨).

REPORT_RATE_SLOW 의 네 갈래 중 "위반"은 CONFIRMED·TX_WEAK 뿐이다(결정 문서 §2-1). 정답지 라벨에는 ENV_LOSS 가
없다 — 그 정답 창은 build_ml_table 이 manifest(received=false & lost_reason=WEAK)로 따로 만든다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

_SRC = Path(__file__).resolve().parents[2] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aisint.engines.threat.rules import ATTR_COLS, CODES  # noqa: E402

# ── 1단계: ds_006 이하 옛 이름 → ds_007 이름 (2026-09-30 §1 개명표 그대로) ───────────────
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
    """라벨 목록 하나를 ds_007 이름으로. 순서 유지·중복 제거."""
    labels = [x for x in labels if x]
    if any(x.startswith("SPOOF_POSITION:") for x in labels):
        labels = [x for x in labels if x != "SPOOF_POSITION"]
    out: list[str] = []
    for x in labels:
        y = OLD_TO_NEW.get(x, x)
        if y not in out:
            out.append(y)
    return out


def canon_str(joined: str) -> str:
    """'|' 로 이어진 라벨 문자열을 ds_007 이름으로 (정답지 parquet 의 저장 형식)."""
    if not joined:
        return joined
    return "|".join(canon_list(joined.split("|")))


# 피해·당사자 표시(지시서 B §1 "vessel_labels 표시") — ds_007 부터 진짜 배의 정상 행에
# vessel_labels 로만 붙는다. <b>위반이 아니다</b>: 복제당한 배(CLONE_VICTIM), 순간이동
# 사칭에 이름을 도용당한 배 자신(TELEPORT_SELF), ASM 을 도용당한 배(ASM_RSSI_VICTIM),
# 가짜 Msg 16 에 반응한 배(ASSIGNED_BY_UNAUTH).
VICTIM_MARKERS = frozenset({"CLONE_VICTIM", "TELEPORT_SELF", "ASM_RSSI_VICTIM",
                            "ASSIGNED_BY_UNAUTH"})


def violations_only(joined: str) -> str:
    """ds_007 이름으로 옮긴 뒤 피해·당사자 표시를 뺀 위반 라벨만."""
    if not joined:
        return joined
    return "|".join(x for x in canon_list(joined.split("|")) if x not in VICTIM_MARKERS)


# ── 2단계: ds_007 이름(생성기 라벨) → (15코드, 속성) — 결정 문서 §7 "옛 코드" 열 ─────────────
# 값: (코드, {속성 열: 값}). 속성 열 이름은 rules.ATTR_COLS 와 같다.
LABEL_TO_CODE: dict[str, tuple[str, dict]] = {
    # §1·§4 기지국 메시지 주체 — 넷 → UNAUTH_CONTROL_MSG, 정식 국 사칭만 SPOOF_BASE_STATION
    "UNAUTH_BASE_STATION":        ("UNAUTH_CONTROL_MSG", {"sender_kind": "SHIP_MMSI"}),
    "UNAUTH_ASSIGNMENT":          ("UNAUTH_CONTROL_MSG", {"sender_kind": "SHIP_MMSI", "ctrl_msg_type": "16"}),
    "UNAUTH_CHANNEL_MGMT":        ("UNAUTH_CONTROL_MSG", {"sender_kind": "SHIP_MMSI"}),
    "UNAUTH_RESERVATION":         ("UNAUTH_CONTROL_MSG", {"sender_kind": "SHIP_MMSI", "ctrl_msg_type": "20",
                                                          "ctrl_pattern": "RESERVATION_SQUAT"}),
    "SPOOF_BASE_STATION:FOREIGN": ("UNAUTH_CONTROL_MSG", {"sender_kind": "UNLISTED_STATION"}),
    "SPOOF_BASE_STATION":         ("SPOOF_BASE_STATION", {}),
    # §2 DOS·보고주기
    "SLOT_FLOOD":                 ("SLOT_FLOOD", {}),
    "INTERROGATION_FLOOD":        ("INTERROGATION_FLOOD", {}),
    "RI_TOO_FAST":                ("REPORT_RATE_FAST", {}),
    "RI_INTERVAL_BAD":            ("REPORT_INTERVAL_OFFGRID", {}),
    "RI_UNDER_REPORT":            ("REPORT_RATE_SLOW", {"slow_kind": "CONFIRMED"}),
    "TX_WEAK":                    ("REPORT_RATE_SLOW", {"slow_kind": "TX_WEAK"}),          # B 신설(ds_012~)
    # §3 항해 입력 이상 — B 신설. 세부가 없으면 kind 결측
    "NAV_INPUT_INVALID":          ("NAV_INPUT_INVALID", {}),
    "NAV_INPUT_INVALID:STATUS_STUCK":     ("NAV_INPUT_INVALID", {"nav_input_kind": "STATUS_STUCK"}),
    "NAV_INPUT_INVALID:STATUS_UNDEFINED": ("NAV_INPUT_INVALID", {"nav_input_kind": "STATUS_UNDEFINED"}),
    "NAV_INPUT_INVALID:SOG_NA":           ("NAV_INPUT_INVALID", {"nav_input_kind": "SOG_NA"}),
    "NAV_INPUT_INVALID:POS_DEFAULT":      ("NAV_INPUT_INVALID", {"nav_input_kind": "POS_DEFAULT"}),
    # §5 선박 사칭
    "SPOOF_POSITION_RSSI":        ("SPOOF_POSITION_RSSI", {"pos_kind": "REPORT"}),
    "SPOOF_ASM_RSSI":             ("SPOOF_POSITION_RSSI", {"pos_kind": "INTERP"}),   # ASM 행(asm 엔진 표)에만 있다
    "POSITION_ABSENT":            ("SPOOF_POSITION_RSSI", {"pos_kind": "ABSENT"}),   # B 신설
    "SPOOF_CLONE":                ("SPOOF_POSITION_JUMP", {"jump_kind": "CLONE"}),
    "SPOOF_TELEPORT":             ("SPOOF_POSITION_JUMP", {"jump_kind": "TELEPORT"}),
    "POSITION_FROZEN":            ("SPOOF_POSITION_JUMP", {"jump_kind": "FROZEN"}),  # B 신설
    "SPOOF_STATIC_DATA":          ("SPOOF_STATIC_DATA", {}),
    "ON_LAND":                    ("ON_LAND", {}),
    "CH_ALTERNATION_FAIL":        ("CH_ALTERNATION_FAIL", {}),
    # §6 슬롯·통신상태·침범
    "SLOT_OFFSET_MISMATCH":       ("SLOT_MAP_VIOLATION", {"slot_map_kind": "NUM_MISMATCH"}),
    "SLOT_SYNC_OFFSET":           ("SLOT_MAP_VIOLATION", {"slot_map_kind": "UTC_SYNC_OFFSET"}),
    "SLOT_OFFSET_NOT_KEPT":       ("SLOT_MAP_VIOLATION", {"slot_map_kind": "OFFSET_NOT_KEPT"}),   # B 신설
    "SLOT_RESELECT_OUT_OF_SI":    ("SLOT_MAP_VIOLATION", {"slot_map_kind": "RESELECT_OUT_OF_SI"}),
    "SLOT_INTRUSION_VESSEL":      ("SLOT_MAP_VIOLATION", {"slot_map_kind": "INTRUSION_VESSEL"}),
    "SLOT_INTRUSION_FATDMA":      ("SLOT_MAP_VIOLATION", {"slot_map_kind": "INTRUSION_FATDMA"}),
    "TIMEOUT_NOT_DECREMENTED":    ("SLOT_TIMEOUT_BAD", {"slot_timeout_kind": "NOT_DECREMENTED"}),
    "TIMEOUT_OUT_OF_RANGE":       ("SLOT_TIMEOUT_BAD", {"slot_timeout_kind": "REINIT_OUT_OF_RANGE"}),
}
# 옛 벌에서는 제외 집합 — 그 배의 행 전부를 학습·채점에서 뺀다(결정 문서 §2: GHOST_FLEET 제거).
EXCLUDE_LABELS = frozenset({"GHOST_FLEET"})
# 위협 표에 없는 행의 라벨(ASM 링크 — asm 엔진 표) — 코드가 안 나와도 오류가 아니다
ASM_ONLY_PREFIX = "ASM_"

# 한 행에 같은 코드의 kind 가 둘이면 앞쪽이 이긴다 (결정 문서 §6·§7 우선순위)
KIND_PRIORITY: dict[str, tuple[str, ...]] = {
    "slot_map_kind": ("UTC_SYNC_OFFSET", "NUM_MISMATCH", "OFFSET_NOT_KEPT", "RESELECT_OUT_OF_SI",
                      "INTRUSION_VESSEL", "INTRUSION_FATDMA"),
    "slot_timeout_kind": ("NOT_DECREMENTED", "REINIT_OUT_OF_RANGE"),
    "slow_kind": ("CONFIRMED", "TX_WEAK", "ENV_LOSS", "UNKNOWN"),
    "jump_kind": ("CLONE", "TELEPORT", "FROZEN"),
    "pos_kind": ("ABSENT", "REPORT", "INTERP"),
    "nav_input_kind": ("POS_DEFAULT", "SOG_NA", "STATUS_UNDEFINED", "STATUS_STUCK"),
    "sender_kind": ("SHIP_MMSI", "UNLISTED_STATION"),
}
# REPORT_RATE_SLOW 의 "위반" 갈래 — 코드 플래그(y_truth__/y_rule__)는 이 둘만 1. ENV_LOSS·UNKNOWN 은 slow_kind 만.
SLOW_VIOLATION_KINDS = frozenset({"CONFIRMED", "TX_WEAK"})


def _merge_attr(attrs: dict, new: dict) -> None:
    for k, v in new.items():
        if k not in attrs:
            attrs[k] = v
            continue
        order = KIND_PRIORITY.get(k)
        if order and v in order and attrs[k] in order and order.index(v) < order.index(attrs[k]):
            attrs[k] = v


def to_codes(labels: list[str]) -> dict[str, dict]:
    """ds_007 이름 라벨 목록 → {코드: 속성}. 피해 표시·ASM 라벨·제외 라벨은 코드를 내지 않는다.

    정답지는 관할 밖 국 행에 상위 SPOOF_BASE_STATION 과 하위 :FOREIGN 을 함께 단다(ds_007: 전부
    "SPOOF_BASE_STATION|SPOOF_BASE_STATION:FOREIGN") — 하위가 있으면 상위는 표기 중복이라 버린다(§4 둘로 나뉜 뒤
    FOREIGN 은 UNAUTH_CONTROL_MSG 다).
    """
    labels = canon_list(labels)
    if "SPOOF_BASE_STATION:FOREIGN" in labels:
        labels = [x for x in labels if x != "SPOOF_BASE_STATION"]
    out: dict[str, dict] = {}
    for x in labels:
        if x in VICTIM_MARKERS or x in EXCLUDE_LABELS or x.startswith(ASM_ONLY_PREFIX):
            continue
        hit = LABEL_TO_CODE.get(x)
        if hit is None:
            continue
        code, attrs = hit
        _merge_attr(out.setdefault(code, {}), attrs)
    return out


def is_excluded(labels: list[str]) -> bool:
    """이 행(또는 배)의 라벨에 제외 라벨(GHOST_FLEET)이 있나."""
    return any(x in EXCLUDE_LABELS for x in canon_list(labels))


def truth_frame(joined: pd.Series) -> pd.DataFrame:
    """'|' 라벨 문자열 Series → y_truth__<15코드>(int8) + truth_<속성> 열 + truth_exclude.

    REPORT_RATE_SLOW 는 slow_kind 가 위반 갈래(SLOW_VIOLATION_KINDS)일 때만 1 이다.
    """
    idx = joined.index
    cols = {f"y_truth__{c}": pd.Series(0, index=idx, dtype="int8") for c in CODES}
    attrs = {f"truth_{a}": pd.Series(pd.NA, index=idx, dtype="object") for a in ATTR_COLS}
    excl = pd.Series(False, index=idx)
    vals = joined.fillna("").astype(str).to_numpy()
    cache: dict[str, tuple[dict, bool]] = {}
    y = {c: cols[f"y_truth__{c}"].to_numpy().copy() for c in CODES}
    av = {a: attrs[f"truth_{a}"].to_numpy(dtype=object).copy() for a in ATTR_COLS}
    ex = excl.to_numpy().copy()
    for i, s in enumerate(vals):
        if not s:
            continue
        if s not in cache:
            labs = s.split("|")
            cache[s] = (to_codes(labs), is_excluded(labs))
        codes, e = cache[s]
        ex[i] = e
        for c, at in codes.items():
            if c == "REPORT_RATE_SLOW" and at.get("slow_kind") not in SLOW_VIOLATION_KINDS and at.get("slow_kind"):
                pass                      # 위반 아닌 갈래 — 플래그는 0, kind 만
            else:
                y[c][i] = 1
            for k, v in at.items():
                av[k][i] = v
    out = pd.DataFrame(index=idx)
    for c in CODES:
        out[f"y_truth__{c}"] = y[c].astype("int8")
    for a in ATTR_COLS:
        out[f"truth_{a}"] = av[a]
    out["truth_exclude"] = ex
    return out


def check_table() -> None:
    """별칭 표의 코드·속성 이름이 엔진과 같은지(어긋나면 멈춘다)."""
    bad = {k: v[0] for k, v in LABEL_TO_CODE.items() if v[0] not in CODES}
    if bad:
        raise ValueError(f"별칭 표의 코드가 엔진 CODES 에 없다: {bad}")
    bad_attr = {k: a for k, v in LABEL_TO_CODE.items() for a in v[1] if a not in ATTR_COLS}
    if bad_attr:
        raise ValueError(f"별칭 표의 속성 열이 엔진 ATTR_COLS 에 없다: {bad_attr}")


if __name__ == "__main__":
    check_table()
    print(f"별칭 표 {len(LABEL_TO_CODE)}라벨 → 코드 {len(set(v[0] for v in LABEL_TO_CODE.values()))}개 · 제외 {sorted(EXCLUDE_LABELS)}")
    for lab, (code, at) in LABEL_TO_CODE.items():
        print(f"  {lab:36s} → {code:24s} {at}")
