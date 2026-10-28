#!/usr/bin/env python3
"""🌊 왼쪽 배 점 4분류(배 × 시간 창) ↔ 📋 ML 결과 표(행 = 배 × 코드 × 시간대) 교차 검증 — 2026-10-27 A3 지시서 §3-14.

    ./venv/Scripts/python.exe tests/datagen_view/ship_cls_vs_table_check.py [--dataset ds_015] [--hour 12] [--version G]

같은 시간대 · 필터 `전체` · 판정기 G XGB 로
  (가) `risk_ships`(배 점) 의 배 단위 TP/FP/FN/TN 과
  (나) `risk_table`(📋 표) 를 "아무거나 양성"(judge=any) 으로 거른 뒤 배마다 손으로 센 것 — XGB 양성 행 1개↑ → 판정 위반,
      정답 양성 행 1개↑ → 정답 위반 — 의 배 집합
이 같은지 본다. 단위가 달라 <b>행 수는 다르지만 배 집합은 같아야</b> 한다. 표에는 어느 판정기든 양성인 (배, 코드, 시간대)만
있으므로 TN(둘 다 정상) 배는 표에 없다 — TP·FP·FN 집합만 대조하고 TN 은 "배 점 전체 − (TP∪FP∪FN)" 로 센다.

알려진 차이 하나: 배 점은 <b>위치 있는 행</b>(has_pos)만 집계하고(점을 찍어야 하므로) 📋 표는 모든 행을 센다. 위치 없는 행
(예: Msg 5 정적 자료)에서만 양성인 배는 표에만 있다 — 그 배 수를 따로 세어, 그것을 빼면 완전히 같은지 확인한다(세 번째 계산:
지도용 표 parquet 에서 직접). 서버 없이 `aisint.apps.console.risk` 를 그대로 부른다.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.apps.console import risk as RK  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="ds_015", choices=sorted(RK.DATASETS))
    ap.add_argument("--hour", default="12")
    ap.add_argument("--version", default="G")
    ap.add_argument("--judge", default="xgb")
    a = ap.parse_args()
    df, meta = RK.load(a.dataset)
    if not meta.get("has_truth"):
        print(f"{a.dataset} 은 정답지가 없어 교차 검증 대상이 아니다")
        return 2
    site = int(meta.get("site", 1))
    hod = int(a.hour)

    # (가) 배 점
    SH = RK.risk_ships(a.dataset, site, "all", a.hour, a.judge, a.version, "all")
    ships = {s["mmsi"]: s for s in SH["ships"]}
    cls_a = {k: {m for m, s in ships.items() if s["cls"] == k} for k in ("tp", "fp", "fn", "tn")}

    # (나) 📋 표 — 아무거나 양성, 같은 시간대, 전체 행(size 크게)
    T = RK.risk_table(a.dataset, a.version, "any", "all", "all", None, None, "all", a.hour, RK.DEFAULT_GRID, None, None,
                      False, False, "hour_s", False, 1, 10 ** 7)
    rows = pd.DataFrame(T["rows"])
    n_rows = len(rows)
    jcol = {"xgb": "xgb", "knn": "knn", "rule": "rule"}[a.judge]
    per = rows.groupby("mmsi").agg(v=(jcol, lambda s: bool(s.fillna(False).any())), t=("truth", lambda s: bool(s.fillna(False).any())))
    cls_b = {"tp": set(per.index[per.v & per.t]), "fp": set(per.index[per.v & ~per.t]), "fn": set(per.index[~per.v & per.t])}
    cls_b["tn"] = set(ships) - cls_b["tp"] - cls_b["fp"] - cls_b["fn"]      # 표에 없는 배 점 = 둘 다 정상

    # (다) parquet 에서 직접 — 위치 있는 행 / 모든 행 두 가지로 배 단위 OR
    cols = RK.flag_cols(a.judge, a.version)
    m_h = (df["hod"].to_numpy() == hod) & (df["site_id"].to_numpy() == site)
    m_p = m_h & df["has_pos"].to_numpy(bool)
    F = df[[cols[c] for c in RK.CODES]].to_numpy(np.int8).max(axis=1) > 0
    TR = df[[f"y_truth__{c}" for c in RK.CODES]].to_numpy(np.int8).max(axis=1) > 0
    mm = df["mmsi"].to_numpy()

    def by_ship(mask):
        d = pd.DataFrame({"mmsi": mm[mask], "v": F[mask], "t": TR[mask]}).groupby("mmsi").max()
        return {"tp": set(d.index[d.v & d.t]), "fp": set(d.index[d.v & ~d.t]), "fn": set(d.index[~d.v & d.t]), "tn": set(d.index[~d.v & ~d.t])}
    cls_c_pos, cls_c_all = by_ship(m_p), by_ship(m_h)

    print(f"{RK.DATASETS[a.dataset]['label']} · 수신소 {site} · {hod}시 · 필터 전체 · 판정기 {a.judge} {a.version}")
    print(f"배 점 {len(ships)}척 (위치 있는 행 {int(m_p.sum()):,}) · 📋 표(아무거나 양성·{hod}시) {n_rows:,}행 · 표의 배 {per.index.nunique()}척 · 모든 행 {int(m_h.sum()):,}")
    print("\n| 분류 | (가) 배 점 | (나) 📋 표 손 셈 | (다) parquet 위치 행 | (다′) parquet 모든 행 | (가)=(나) | (가)=(다) |")
    print("|---|---:|---:|---:|---:|:---:|:---:|")
    ok = True
    for k in ("tp", "fp", "fn", "tn"):
        same_ab = cls_a[k] == cls_b[k]
        same_ac = cls_a[k] == cls_c_pos[k]
        ok &= same_ac
        print(f"| {k.upper()} | {len(cls_a[k])} | {len(cls_b[k])} | {len(cls_c_pos[k])} | {len(cls_c_all[k])} | {'✓' if same_ab else '✗'} | {'✓' if same_ac else '✗'} |")
    # (가)≠(나) 인 배 — 위치 없는 행에서만 양성인 배인지
    diff = set()
    for k in ("tp", "fp", "fn", "tn"):
        diff |= cls_a[k] ^ cls_b[k]
    explained = []
    for m in sorted(diff):
        ka = next((k for k in cls_a if m in cls_a[k]), "-")            # '-' = 그 시간대에 위치 있는 행이 없어 배 점 자체가 없는 배
        kb = next((k for k in cls_b if m in cls_b[k]), "-")
        kc_all = next((k for k in cls_c_all if m in cls_c_all[k]), "-")
        explained.append((m, ka, kb, kc_all, kb == kc_all))
    n_expl = sum(1 for e in explained if e[4])
    n_nodot = sum(1 for e in explained if e[1] == "-")
    print(f"\n(가)≠(나) 배 {len(diff)}척 — 그중 '모든 행' 계산(다′)과 표가 같은 배 {n_expl}척 (= 위치 없는 행에서만 양성인 배, 설명됨) · "
          f"배 점이 아예 없는 배(그 시간대 위치 행 0) {n_nodot}척")
    for m, ka, kb, kc, e in explained[:15]:
        print(f"  - {m}: 배 점 {ka.upper()} · 표 {kb.upper()} · 모든 행 {kc.upper()} {'(설명됨)' if e else '(⚠ 설명 안 됨)'}")
    unexpl = len(diff) - n_expl
    print(f"\n결론: 배 점 4분류 = parquet 위치 행 직접 계산 {'완전 일치' if ok else '불일치'} · 📋 표와의 차이 {len(diff)}척은 "
          f"{'전부 위치 없는 행 효과' if unexpl == 0 else f'{unexpl}척 설명 안 됨'}")
    return 0 if (ok and unexpl == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
