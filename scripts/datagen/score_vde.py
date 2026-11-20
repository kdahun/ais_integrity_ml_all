#!/usr/bin/env python3
"""VDE 룰 판정을 정답지와 대조 — 코드별·종류별 검출률·정밀도·F1 (벌마다).

    ./venv/Scripts/python.exe scripts/datagen/score_vde.py ds_025 … ds_032      # 학습 8벌
    ./venv/Scripts/python.exe scripts/datagen/score_vde.py ds_033 --out …       # 평가 벌(룰 열)

정답 라벨은 행의 `anomaly_types` 에 `코드:종류`. 채점은 코드 단위(종류 무관) + 종류별 보조표.
hold: 정답지 `hold_reasons` 가 그 코드의 보류면(ALLOC_UNHEARD → NO_ALLOC·SLOT_MISUSE, TXLOG_GAP → SHORE_SPOOF)
그 행은 <b>그 코드</b> 채점에서만 뺀다(행 전체 제외 금지 — CLAUDE.md). 룰이 스스로 보류한 행(`<코드>_hold`)은
"룰 음성"으로 센다(룰이 어려운 행을 스스로 빼서 점수를 올리지 못하게) — 개수는 따로 보여 준다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
OUT = ROOT / "output" / "datagen" / "vde"
TRUTH_DIR = ROOT / "output" / "datagen" / "truth_vde"

from aisint.engines.vde.rules import CODES, KINDS  # noqa: E402

KEY = ["mmsi", "frame", "vsi_slot", "leg"]
# 정답지 hold 사유 → 그 사유로 빼는 코드
# ALLOC_UNHEARD 는 생성기가 조각 행(NO_ALLOC)과 DSCH·DC_AS_RAC 행(SLOT_MISUSE)에 단다 — 둘 다 "#4 못 들음"
HOLD_CODE = {"ALLOC_UNHEARD": ("VDE_NO_ALLOC", "VDE_SLOT_MISUSE"), "TXLOG_GAP": ("VDE_SHORE_SPOOF",)}


def truth_labels(lab: pd.Series) -> dict[str, pd.Series]:
    """'A:X|B:Y' → 코드별 종류 문자열(없으면 None)."""
    out = {}
    s = lab.fillna("")
    for c in CODES:
        out[c] = s.map(lambda v, c=c: "|".join(x.split(":", 1)[1] if ":" in x else "" for x in v.split("|")
                                                if x.split(":", 1)[0] == c) or None)
    return out


def joined(run: str) -> pd.DataFrame:
    j = pd.read_parquet(OUT / run / "vde_df.parquet")
    t = pd.read_parquet(TRUTH_DIR / f"{run}.parquet")
    t = t[(t.site_id == 1) & t.received.astype(bool)]
    for d in (j, t):
        d["frame"] = pd.to_datetime(d["frame"])
        d["mmsi"] = d["mmsi"].astype("int64")
        d["vsi_slot"] = d["vsi_slot"].astype("int64")
    m = j.merge(t[KEY + ["anomaly_types", "hold_reasons", "station_role", "scenario_id", "session_key"]],
                on=KEY, how="left", validate="one_to_one")
    miss = m.anomaly_types.isna().mean()
    if miss > 0:
        print(f"  ⚠ {run}: 정답지와 안 맞은 행 {miss*100:.3f} %")
    return m


def score_frame(m: pd.DataFrame, pred_col=lambda c: c) -> tuple[list[dict], list[dict]]:
    lab = truth_labels(m.anomaly_types)
    holds = m.hold_reasons.fillna("")
    rows, krows = [], []
    for c in CODES:
        hold_t = holds.map(lambda v, c=c: any(c in HOLD_CODE.get(h, ()) for h in v.split("|") if h))
        keep = ~hold_t
        act = lab[c].notna() & keep
        pred = m[pred_col(c)].fillna(False).astype(bool) & keep
        tp = int((pred & act).sum()); fp = int((pred & ~act).sum()); fn = int((~pred & act).sum())
        rh = int(m[f"{c}_hold"].notna().sum()) if f"{c}_hold" in m else 0
        rows.append({"code": c, "actual": int(act.sum()), "pred": int(pred.sum()), "tp": tp, "fp": fp, "fn": fn,
                     "recall": tp / act.sum() if act.sum() else None,
                     "precision": tp / pred.sum() if pred.sum() else None,
                     "f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None,
                     "truth_hold": int(hold_t.sum()), "rule_hold": rh,
                     "senders": int(m.loc[act, "mmsi"].nunique())})
        for k in KINDS[c]:
            ak = act & lab[c].fillna("").str.split("|").map(lambda v, k=k: k in v)
            kc = f"{c}_kind"
            kind_ok = m[kc].fillna("").str.split("|").map(lambda v, k=k: k in v) if kc in m else pred
            krows.append({"code": c, "kind": k, "actual": int(ak.sum()), "senders": int(m.loc[ak, "mmsi"].nunique()),
                          "detected": int((pred & ak).sum()),
                          "recall": (pred & ak).sum() / ak.sum() if ak.sum() else None,
                          "kind_match": (pred & ak & kind_ok).sum() / ak.sum() if ak.sum() else None})
    return rows, krows


def show(run: str, rows: list[dict], krows: list[dict]) -> None:
    pct = lambda v: f"{v*100:6.1f}%" if v is not None else "     —"
    print(f"\n── {run} ─────────────────────────────────────────────")
    print(f"  {'코드':18s} {'정답':>7s} {'판정':>7s} {'검출률':>7s} {'정밀도':>7s} {'F1':>7s} {'정답hold':>8s} {'룰hold':>7s}")
    for r in rows:
        ok = (r["f1"] or 0) >= 0.85
        print(f"{'✓' if ok else '✗'} {r['code']:18s} {r['actual']:>7,} {r['pred']:>7,} {pct(r['recall'])} "
              f"{pct(r['precision'])} {pct(r['f1'])} {r['truth_hold']:>8,} {r['rule_hold']:>7,}")
    print(f"  {'종류':30s} {'정답':>7s} {'송신원':>6s} {'검출률':>7s} {'종류일치':>8s}")
    for k in krows:
        print(f"  {k['code'] + ':' + k['kind']:30s} {k['actual']:>7,} {k['senders']:>6,} {pct(k['recall'])} "
              f"{pct(k['kind_match'])}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--out", type=Path, default=OUT / "score_vde.json")
    a = ap.parse_args()
    res = {}
    allm = []
    for run in a.runs:
        m = joined(run)
        allm.append(m)
        rows, krows = score_frame(m)
        show(run, rows, krows)
        res[run] = {"codes": rows, "kinds": krows}
    if len(a.runs) > 1:
        rows, krows = score_frame(pd.concat(allm, ignore_index=True))
        show("합계 " + ",".join(a.runs), rows, krows)
        res["_all"] = {"codes": rows, "kinds": krows}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=2, default=float), encoding="utf-8")
    print(f"\n저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
