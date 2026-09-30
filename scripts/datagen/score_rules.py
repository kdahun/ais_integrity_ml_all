#!/usr/bin/env python3
"""룰베이스 판정을 정답지와 대조한다 — 기준별 검출률·오탐률.

    ./venv/bin/python scripts/datagen/score_rules.py

무엇을 재나
  ① 메시지 단위 — 정답지가 이 기준이라고 한 메시지 중 룰이 대응 코드를 붙인 비율
  ② 선박 단위   — 그 배 전체를 위반으로 봤는가 (위반율 5% 이상, 최소 50건)
  ③ 오탐        — 정답지가 정상이라고 한 배를 위반으로 봤는가

왜 선박 단위도 재나
  룰베이스는 원래 선박 단위로 판정한다(§3-1). 그리고 간헐 위반(INTERMITTENT)은 정상
  구간 메시지에 라벨이 안 붙어 메시지 단위로만 재면 억울하게 낮게 나온다.

검출률은 **기준이 하나뿐인 선박**만으로 낸다. 기준을 둘 이상 가진 배는 모든 메시지에
그 라벨이 다 붙어, 어떤 주입이 어떤 판정을 불렀는지 가를 수 없기 때문이다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

from label_alias import canon_str, violations_only

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"

# 위배 기준 → 룰베이스 코드. 여러 코드가 대응하면 하나만 붙어도 검출로 친다.
# 출처: docs/datagen/DESIGN.md §5-2
CRITERION_TO_CODES = {
    "RI_TOO_FAST":             ["RI_TOO_FAST"],
    "RI_UNDER_REPORT":         ["RI_UNDER_REPORT"],
    "RI_INTERVAL_BAD":         ["RI_INTERVAL_BAD"],
    "TIMEOUT_NOT_DECREMENTED": ["TIMEOUT_NOT_DECREMENTED"],
    "TIMEOUT_OUT_OF_RANGE":    ["TIMEOUT_REINIT_OUT_OF_RANGE"],
    "SLOT_OFFSET_MISMATCH":    ["SLOT_NUM_MISMATCH", "SLOT_CHAIN_BAD"],
    "SLOT_SYNC_OFFSET":        ["SLOT_NUM_OFFSET_SYNC", "SLOT_NUM_MISMATCH"],
    "CH_ALTERNATION_FAIL":     ["CH_NO_ALTERNATION", "CH_SINGLE_CHANNEL"],
    "SLOT_INTRUSION_VESSEL":   ["INTRUSION_OFFENSE", "INTRUSION_HABITUAL"],
    "SLOT_INTRUSION_FATDMA":   ["FATDMA_INTRUSION"],
    # 아래는 룰베이스에 대응 코드가 없다 — threat 엔진이 맡는다 (Phase 6)
    # (이름은 2026-09-30 §1 개명 후 기준. 옛 정답지는 load_truth 가 별칭으로 옮긴다)
    "SPOOF_BASE_STATION":      [],
    "UNAUTH_BASE_STATION":     [],
    "SLOT_FLOOD":              [],
    "GHOST_FLEET":             [],
    "INTERROGATION_FLOOD":     [],
    "SPOOF_POSITION_RSSI":     [],
    "SPOOF_STATIC_DATA":       [],
    "ON_LAND":                 [],
    "SLOT_RESELECT_OUT_OF_SI": [],
}

VESSEL_MIN_MSG = 50        # 이보다 적게 들은 배는 판정하지 않는다
VESSEL_RATE = 0.05         # 위반율이 이 이상이면 그 배를 위반으로 본다


def load_truth(runs: list[str] | None = None) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    if runs:
        files = [f for f in files if f.stem in runs]
    if not files:
        sys.exit(f"정답지가 없다: {TRUTH_DIR}\n  to_txt.py 를 먼저 돌릴 것")
    print(f"정답지 {len(files)}벌: {', '.join(f.stem for f in files)}")
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    # 옛 벌의 라벨을 새 이름으로 (label_alias.py — 별칭 표 하나)
    t["anomaly_types"] = t["anomaly_types"].map(canon_str)
    # 선박 단위 분류(기준 1개 선박·정상 선박)에 쓰므로 피해·당사자 표시는 뺀다 — 위반이 아니다
    t["vessel_labels"] = t["vessel_labels"].map(violations_only)
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT / "score_rules.json")
    ap.add_argument("--runs", nargs="*", help="이 벌의 정답지만 쓴다 (기본 전부)")
    a = ap.parse_args()

    truth = load_truth(a.runs)
    truth = truth[truth.station_role == "SHIP"]            # 기지국은 채점 대상이 아니다
    df = pd.read_parquet(OUT / "df.parquet")
    ev = pd.read_parquet(OUT / "events.parquet")
    reg = json.loads((OUT / "registry.json").read_text())
    violation_codes = {c for c, v in reg["codes"].items() if v["kind"] == "violation"}

    print(f"룰베이스 판정 {len(df):,}행 · 이벤트 {len(ev):,}건")

    # ── 선박 단위 판정 ─────────────────────────────────────────────
    # df.vsi_time 은 KST. 정답지는 UTC 라 여기서만 맞춘다.
    per = df.groupby("mmsi").agg(n_msg=("is_violation", "size"),
                                 n_viol=("is_violation", "sum"))
    per["rate"] = per.n_viol / per.n_msg
    per["judged_violation"] = (per.n_msg >= VESSEL_MIN_MSG) & (per.rate >= VESSEL_RATE)

    # 코드별로 그 배가 몇 번 걸렸는지
    ev_v = ev[ev.code.isin(violation_codes)]
    by_code = ev_v.groupby(["mmsi", "code"]).size().unstack(fill_value=0)

    # ── 정답: 배마다 어떤 기준을 갖고 있나 ─────────────────────────
    lab = (truth.groupby("mmsi")["vessel_labels"].agg(lambda s: s.iloc[0])
           .str.split("|").map(lambda v: [x for x in v if x]))
    single = lab[lab.map(len) == 1].map(lambda v: v[0])
    normal = lab[lab.map(len) == 0].index

    rows = []
    for crit in sorted(set(single)):
        mmsis = single[single == crit].index
        mmsis = [m for m in mmsis if m in per.index]
        if not mmsis:
            continue
        codes = [c for c in CRITERION_TO_CODES.get(crit, []) if c in by_code.columns]
        hit = 0
        for m in mmsis:
            if codes and m in by_code.index and by_code.loc[m, codes].sum() > 0:
                hit += 1
        any_flag = sum(1 for m in mmsis if per.loc[m, "judged_violation"])
        rows.append({
            "기준": crit,
            "선박": len(mmsis),
            "대응코드": ",".join(CRITERION_TO_CODES.get(crit, [])) or "—",
            "코드검출": hit,
            "검출률": hit / len(mmsis),
            "위반판정": any_flag,
        })

    fp_mmsis = [m for m in normal if m in per.index]
    fp = sum(1 for m in fp_mmsis if per.loc[m, "judged_violation"])

    print("\n── 기준별 검출률 (기준이 하나뿐인 선박) ──")
    print(f"  {'기준':26s} {'선박':>5s} {'검출':>5s} {'검출률':>7s}  대응 코드")
    for r in sorted(rows, key=lambda x: -x["검출률"]):
        mark = "  " if r["대응코드"] == "—" else ("✓ " if r["검출률"] >= 0.7 else "✗ ")
        print(f"{mark}{r['기준']:26s} {r['선박']:>5,} {r['코드검출']:>5,} "
              f"{r['검출률']*100:>6.1f}%  {r['대응코드']}")
    print(f"\n  (정상 선박 오탐)          {len(fp_mmsis):>5,} {fp:>5,} "
          f"{fp / max(len(fp_mmsis),1)*100:>6.1f}%")

    msg_rate = df.is_violation.mean()
    print(f"\n  메시지 단위 위반율 {msg_rate*100:.2f}%  "
          f"(선박 단위 문턱: 위반율 {VESSEL_RATE:.0%} 이상 · 최소 {VESSEL_MIN_MSG}건)")

    a.out.write_text(json.dumps({
        "rows": rows,
        "false_positive": {"vessels": len(fp_mmsis), "flagged": fp},
        "message_violation_rate": float(msg_rate),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
