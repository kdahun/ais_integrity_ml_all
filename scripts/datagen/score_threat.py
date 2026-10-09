#!/usr/bin/env python3
"""threat 엔진 판정을 정답지와 대조한다 — 15코드·속성(kind)별 검출률·정밀도·F1 (2026-10-09 코드 재정의).

    ./venv/Scripts/python.exe scripts/datagen/score_threat.py --runs ds_008        # run_threat.py 산출(threat_df.parquet) 기준
    ./venv/Scripts/python.exe scripts/datagen/score_threat.py --table ml_table_ds008   # build_ml_table 표(y_rule__·y_truth__) 기준

메시지 단위로 잰다. 룰베이스와 달리 이 규칙들은 대부분 "그 순간의 이 메시지"를 집으므로 선박 단위로 뭉개면 무엇을
잡았는지 흐려진다. 정답지 라벨 → 15코드·속성은 `label_alias.truth_frame` 한 곳이다(옛 29코드 이름은 거기에만 남는다).

    검출률(recall)  = 정답 양성 중 규칙이 집은 비율
    정밀도(precision) = 규칙이 집은 것 중 정답에 있던 비율
    합격선: 라벨별 F1 ≥ 85% (사용자 결정 2026-09-30)

속성(kind)별 줄은 그 kind 로 판정·라벨된 행끼리 대조한 것이다. REPORT_RATE_SLOW 의 ENV_LOSS·UNKNOWN 은 위반이 아니므로
코드 플래그와 무관하게 kind 열끼리만 대조한다.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from aisint.engines.threat.rules import ATTR_COLS, ATTR_OF_CODE, CODES  # noqa: E402
from label_alias import canon_str, truth_frame  # noqa: E402

OUT = ROOT / "output" / "datagen"
TRUTH_DIR = OUT / "truth"
KEY = ["mmsi", "frame", "vsi_slot", "channel"]


def load_truth(runs: list[str] | None = None) -> pd.DataFrame:
    files = sorted(TRUTH_DIR.glob("*.parquet"))
    if runs:
        files = [f for f in files if f.stem in runs]
    if not files:
        sys.exit(f"정답지가 없다: {TRUTH_DIR}")
    t = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    t["anomaly_types"] = t["anomaly_types"].map(canon_str)
    t["vessel_labels"] = t["vessel_labels"].map(canon_str)
    print(f"정답지 {len(files)}벌 · {len(t):,}행")
    return t


def _f1(p, a) -> dict:
    tp = int((p & a).sum()); fp = int((p & ~a).sum()); fn = int((~p & a).sum())
    return {"actual": int(a.sum()), "pred": int(p.sum()), "tp": tp, "fp": fp, "fn": fn,
            "recall": tp / a.sum() if a.sum() else None, "precision": tp / p.sum() if p.sum() else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None}


def score_frame(pred: pd.DataFrame, truth: pd.DataFrame, pred_prefix: str = "", attr_prefix: str = "") -> list[dict]:
    """pred: 코드 bool 열 + 속성 열 · truth: y_truth__<코드> + truth_<속성> (+ truth_exclude). 같은 index."""
    keep = ~truth["truth_exclude"].to_numpy() if "truth_exclude" in truth.columns else pd.Series(True, index=truth.index).to_numpy()
    rows = []
    for c in CODES:
        p = pred[f"{pred_prefix}{c}"].fillna(False).astype(bool).to_numpy()[keep]
        a = (truth[f"y_truth__{c}"].to_numpy() > 0)[keep]
        rows.append({"code": c, "kind": "", **_f1(p, a)})
        for attr in ATTR_OF_CODE.get(c, ()):
            norm = lambda x: x.astype("string").fillna("").astype(str).str.replace(r"\.0$", "", regex=True).to_numpy()[keep]   # noqa: E731
            ta = norm(truth[f"truth_{attr}"])
            ra = norm(pred[f"{attr_prefix}{attr}"])
            for kd in sorted((set(ta) | set(ra)) - {""}):
                if c == "REPORT_RATE_SLOW" and kd not in ("CONFIRMED", "TX_WEAK"):
                    pk, ak = ra == kd, ta == kd
                else:
                    pk, ak = (ra == kd) & p, (ta == kd) & a
                rows.append({"code": c, "kind": f"{attr}={kd}", **_f1(pk, ak)})
    return rows


def print_rows(rows: list[dict]) -> None:
    print(f"\n  {'코드':26s} {'kind':34s} {'정답':>8s} {'판정':>8s} {'검출률':>7s} {'정밀도':>7s} {'F1':>7s}")
    for r in rows:
        rc = f"{r['recall'] * 100:6.1f}%" if r["recall"] is not None else "     —"
        pr = f"{r['precision'] * 100:6.1f}%" if r["precision"] is not None else "     —"
        f1 = f"{r['f1'] * 100:6.1f}%" if r["f1"] is not None else "     —"
        ok = (r["f1"] or 0) >= 0.85
        mark = ("✓ " if ok else "✗ ") if not r["kind"] else "  "
        print(f"{mark}{r['code']:24s} {r['kind']:34s} {r['actual']:>8,} {r['pred']:>8,} {rc} {pr} {f1}")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT / "score_threat.json")
    ap.add_argument("--runs", nargs="*", help="이 벌의 정답지만 쓴다 (기본 전부)")
    ap.add_argument("--table", help="build_ml_table 표 이름(ml_table_<x>) — 그 표의 y_rule__·rule_·y_truth__·truth_ 열로 채점")
    a = ap.parse_args()

    if a.table:
        T = pd.read_parquet(OUT / f"{a.table}.parquet")
        pred = pd.DataFrame({c: T[f"y_rule__{c}"] > 0 for c in CODES}, index=T.index)
        for at in ATTR_COLS:
            pred[at] = T[f"rule_{at}"]
        truth = T[[f"y_truth__{c}" for c in CODES] + [f"truth_{at}" for at in ATTR_COLS]
                  + (["truth_exclude"] if "truth_exclude" in T.columns else [])]
        rows = score_frame(pred, truth)
        print(f"표 {a.table} {T.shape}")
    else:
        truth = load_truth(a.runs)
        judged = pd.read_parquet(OUT / "threat_df.parquet")
        print(f"판정   {len(judged):,}행")
        truth = truth[truth.sentence_type == "VDM"].copy()
        judged = judged[judged.sentence_type == "VDM"].copy()
        truth["frame"] = pd.to_datetime(truth["frame"])
        judged["frame"] = pd.to_datetime(judged["frame"]) - pd.Timedelta(hours=9)
        for d in (truth, judged):
            d["vsi_slot"] = d["vsi_slot"].astype("Int64")
        m = judged.merge(truth[KEY + ["anomaly_types"]], on=KEY, how="left", validate="one_to_one")
        print(f"정답지와 맞은 행 {m.anomaly_types.notna().mean() * 100:.2f}%\n")
        tf = truth_frame(m.anomaly_types.fillna(""))
        ex_mmsi = set(m.loc[tf.index[tf.truth_exclude], "mmsi"])
        tf["truth_exclude"] = m.mmsi.isin(ex_mmsi).to_numpy()
        rows = score_frame(m, tf)
    print_rows(rows)
    a.out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
