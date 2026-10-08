#!/usr/bin/env python3
"""threat 엔진 판정을 정답지와 대조한다 — 기준별 검출률·오탐률.

    ./venv/bin/python scripts/datagen/score_threat.py

메시지 단위로 잰다. 룰베이스와 달리 이 규칙들은 대부분 "그 순간의 이 메시지"를
집으므로 선박 단위로 뭉개면 무엇을 잡았는지 흐려진다.

    검출률(recall)  = 정답 양성 중 규칙이 집은 비율
    정밀도(precision) = 규칙이 집은 것 중 정답에 있던 비율

정답지 라벨과 규칙 코드가 이름이 다른 둘은 여기서 이어 준다 —
`SLOT_SYNC_OFFSET_DIST` 와 `TIMEOUT_DIST_BAD` 는 룰베이스의 기존 코드와 구분하려고
새 이름을 쓴다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

from label_alias import canon_str

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

# threat 코드 → 정답지 기준 이름. 정답지는 load_truth 에서 label_alias 로
# 새 이름(2026-09-30 §1)으로 옮겨 두므로 여기 값도 전부 새 이름이다.
CODE_TO_CRITERION = {
    "UNAUTH_BASE_STATION":       "UNAUTH_BASE_STATION",
    "SPOOF_BASE_STATION":        "SPOOF_BASE_STATION",
    "SLOT_FLOOD":                "SLOT_FLOOD",
    "GHOST_FLEET":               "GHOST_FLEET",
    "INTERROGATION_FLOOD":       "INTERROGATION_FLOOD",
    "SPOOF_POSITION_RSSI":       "SPOOF_POSITION_RSSI",
    "SPOOF_STATIC_DATA":         "SPOOF_STATIC_DATA",
    "ON_LAND":                   "ON_LAND",
    "SLOT_RESELECT_OUT_OF_SI":   "SLOT_RESELECT_OUT_OF_SI",
    "SLOT_SYNC_OFFSET_DIST":     "SLOT_SYNC_OFFSET",
    "TIMEOUT_DIST_BAD":          "TIMEOUT_OUT_OF_RANGE",
    "RI_DIST_BAD":               "RI_TOO_FAST",
    # 2026-09-30 신설
    "SPOOF_BASE_STATION:FOREIGN": "SPOOF_BASE_STATION:FOREIGN",
    "UNAUTH_ASSIGNMENT":         "UNAUTH_ASSIGNMENT",
    "UNAUTH_CHANNEL_MGMT":       "UNAUTH_CHANNEL_MGMT",
    "UNAUTH_RESERVATION":        "UNAUTH_RESERVATION",
    "SPOOF_CLONE":               "SPOOF_CLONE",
    "SPOOF_TELEPORT":            "SPOOF_TELEPORT",
    "CH_ALTERNATION_FAIL":       "CH_ALTERNATION_FAIL",
    # 2026-10-08 ML 통합 §4-2 — 동결 RI_UNDER_REPORT 의 분포 기반 짝
    "RI_DIST_SLOW":              "RI_UNDER_REPORT",
}

# 조인 키. VDO 는 VSI 가 없어 slot 이 비므로 슬롯을 뺀 키를 쓴다.
KEY = ["mmsi", "frame", "vsi_slot", "channel"]


def load_truth(runs: list[str] | None = None) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    if runs:
        files = [f for f in files if f.stem in runs]
    if not files:
        sys.exit(f"정답지가 없다: {TRUTH_DIR}")
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    # 옛 벌(ds_006 이하)의 라벨을 새 이름으로 — 별칭 표 하나(label_alias.py)
    t["anomaly_types"] = t["anomaly_types"].map(canon_str)
    t["vessel_labels"] = t["vessel_labels"].map(canon_str)
    print(f"정답지 {len(files)}벌 · {len(t):,}행")
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT / "score_threat.json")
    ap.add_argument("--runs", nargs="*", help="이 벌의 정답지만 쓴다 (기본 전부)")
    a = ap.parse_args()

    truth = load_truth(a.runs)
    judged = pd.read_parquet(OUT / "threat_df.parquet")
    print(f"판정   {len(judged):,}행")

    # VDM 만 대조한다. VDO 는 무선으로 관측된 것이 아니라 유선 사본이라,
    # "이 메시지를 탐지했는가" 라는 물음의 대상이 아니다.
    truth = truth[truth.sentence_type == "VDM"].copy()
    judged = judged[judged.sentence_type == "VDM"].copy()
    # 정답지 frame 은 UTC, 판정 frame 은 KST(DB 저장 축)다. 여기서 맞춘다.
    truth["frame"] = pd.to_datetime(truth["frame"])
    judged["frame"] = pd.to_datetime(judged["frame"]) - pd.Timedelta(hours=9)
    for d in (truth, judged):
        d["vsi_slot"] = d["vsi_slot"].astype("Int64")

    m = judged.merge(truth[KEY + ["anomaly_types", "vessel_labels"]],
                     on=KEY, how="left", validate="one_to_one")
    matched = m.anomaly_types.notna().mean()
    print(f"정답지와 맞은 행 {matched*100:.2f}%\n")

    lab = m.anomaly_types.fillna("")
    rows = []
    for code, crit in CODE_TO_CRITERION.items():
        pred = m[code].fillna(False).to_numpy()
        # 정답지의 라벨 목록에 이 기준이 <b>정확히</b> 들어 있는가. 옛 벌의 세부 라벨
        # (SPOOF_POSITION:*)은 load_truth 의 별칭이 이미 새 이름으로 옮겼으므로 접지
        # 않는다 — 접으면 SPOOF_BASE_STATION 이 :FOREIGN 까지 집어 두 라벨이 섞인다.
        act = lab.str.contains(rf"(?:^|\|){re.escape(crit)}(?:\||$)", regex=True).to_numpy()
        tp = int((pred & act).sum()); fp = int((pred & ~act).sum())
        fn = int((~pred & act).sum())
        rows.append({
            "code": code, "criterion": crit,
            "actual": int(act.sum()), "pred": int(pred.sum()),
            "tp": tp, "fp": fp, "fn": fn,
            "recall": tp / act.sum() if act.sum() else None,
            "precision": tp / pred.sum() if pred.sum() else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None,
        })

    print(f"  {'코드':28s} {'정답':>9s} {'판정':>9s} {'검출률':>7s} {'정밀도':>7s} {'F1':>7s}")
    for r in rows:
        rc = f"{r['recall']*100:6.1f}%" if r["recall"] is not None else "     —"
        pr = f"{r['precision']*100:6.1f}%" if r["precision"] is not None else "     —"
        f1 = f"{r['f1']*100:6.1f}%" if r["f1"] is not None else "     —"
        # 합격선: 라벨별 F1 ≥ 85% (사용자 결정 2026-09-30)
        ok = (r["f1"] or 0) >= 0.85
        print(f"{'✓ ' if ok else '✗ '}{r['code']:26s} {r['actual']:>9,} "
              f"{r['pred']:>9,} {rc} {pr} {f1}")

    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
