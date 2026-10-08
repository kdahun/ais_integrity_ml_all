#!/usr/bin/env python3
"""여러 벌의 29코드 표를 하나의 학습표로 합치고, 항적 가족 단위로 train/valid 를 다시 나눈다 (2026-10-08 A2 §1-3).

    ./venv/Scripts/python.exe scripts/datagen/merge_ml_tables.py \
        --tables ds007,ds008,ds009,ds010 --name train              # → ml_table_train.parquet (+ .meta.json)
    ./venv/Scripts/python.exe scripts/datagen/merge_ml_tables.py \
        --tables ds007,ds008,ds009,ds010 --name xval \
        --cross-train ds_007,ds_009 --cross-valid ds_008,ds_010      # 벌 교차 검증표 (§5 메모 2)

기본 모드 — 네 벌을 이어 붙이고(`run` 열 보존) MMSI 단위 train/valid 를 **벌을 섞어 항적 가족 단위로** 다시
나눈다(희귀 라벨부터 해시·시드 고정, build_ml_table.split_mmsi 와 같은 방식). 같은 가족(원본 + 합성 복제본)은 어느 벌에
있든 같은 쪽이다. 각 벌 표가 가진 split 은 버린다.

벌 교차 모드(`--cross-train`/`--cross-valid`) — 가족을 해시로 두 반으로 가른 뒤 train = cross-train 벌의 X 가족 행,
valid = cross-valid 벌의 Y 가족 행. valid 가 **다른 벌·다른 배**라 배 단위 상수 feature 가 주입 배를 외운 것이 드러난다
(코디네이터 메모 2: 한 벌 안의 train/valid 로만 고르면 속는다). 나머지 행은 버린다.

표의 feature·라벨 열은 벌마다 같아야 한다(다르면 멈춘다). 메타에 벌별·분할별 배 수, 코드별 양성 배 수(train/valid)를 적는다.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
OUT = ROOT / "output" / "datagen"


def split_family(T: pd.DataFrame, label_cols: list[str], valid_share: float, seed: int = 42) -> pd.Series:
    """build_ml_table.split_mmsi(unit=ship_family) 와 같은 규칙 — 여기 다시 두는 것은 DB 접속 없이 돌리기 위해서다."""
    rng = np.random.default_rng(seed)
    k = max(2, round(1 / valid_share))
    pattern = ["train", "valid"] + ["train"] * (k - 2)
    per = T.groupby("ship_family")[label_cols].max()
    assign: dict = {}
    for c in sorted(label_cols, key=lambda c: int(per[c].sum())):
        vs = [m for m in per.index[per[c] > 0] if m not in assign]
        for i, mm in enumerate(rng.permutation(np.array(vs, dtype="int64"))):
            assign[int(mm)] = pattern[i % len(pattern)]
    rest = np.array([m for m in per.index if m not in assign], dtype="int64")
    rng.shuffle(rest)
    for i, mm in enumerate(rest):
        assign[int(mm)] = pattern[i % len(pattern)]
    return T["ship_family"].map(assign)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tables", default="ds007,ds008,ds009,ds010", help="ml_table_<이름>.parquet 이름들")
    ap.add_argument("--name", default="train", help="→ output/datagen/ml_table_<name>.parquet")
    ap.add_argument("--valid-share", type=float, default=0.25)
    ap.add_argument("--cross-train", help="벌 교차 모드: train 으로 쓸 벌(run 값, 예 ds_007,ds_009)")
    ap.add_argument("--cross-valid", help="벌 교차 모드: valid 로 쓸 벌(예 ds_008,ds_010)")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()

    parts, metas = [], {}
    cols0 = None
    for n in a.tables.split(","):
        f = OUT / f"ml_table_{n}.parquet"
        if not f.exists():
            raise SystemExit(f"표가 없다: {f}")
        t = pd.read_parquet(f)
        if "run" not in t.columns or "ship_family" not in t.columns:
            raise SystemExit(f"{f.name} 에 run·ship_family 열이 없다 — build_ml_table.py --groups 로 다시 만들 것")
        cols = [c for c in t.columns if c != "split"]
        if cols0 is None:
            cols0 = cols
        elif set(cols) != set(cols0):
            raise SystemExit(f"{f.name} 의 열이 다르다: +{sorted(set(cols) - set(cols0))[:5]} -{sorted(set(cols0) - set(cols))[:5]}")
        mf = f.with_suffix(".meta.json")
        metas[n] = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {}
        parts.append(t[cols0 + ["split"]])
        print(f"  {f.name:24s} {len(t):>9,}행 · 배 {t.mmsi.nunique():>5} · 가족 {t.ship_family.nunique():>5} · run {t.run.iloc[0]}")
    T = pd.concat(parts, ignore_index=True)
    yt = [c for c in T.columns if c.startswith("y_truth__")]
    yr = [c for c in T.columns if c.startswith("y_rule__") and c.replace("y_rule__", "y_truth__") in yt]
    # 한 가족이 여러 벌에 걸쳐 있어도 같은 쪽으로 — 가족 단위 분할
    if a.cross_train or a.cross_valid:
        if not (a.cross_train and a.cross_valid):
            raise SystemExit("--cross-train 과 --cross-valid 를 함께 줄 것")
        ctr, cva = a.cross_train.split(","), a.cross_valid.split(",")
        h = lambda m: int(hashlib.md5(f"{a.seed}:{m}".encode()).hexdigest(), 16) % 2
        side = T.ship_family.map(h)                     # 0 = X(train 쪽) · 1 = Y(valid 쪽)
        split = pd.Series("drop", index=T.index)
        split[(side == 0) & T.run.isin(ctr)] = "train"
        split[(side == 1) & T.run.isin(cva)] = "valid"
        T["split"] = split
        T = T[T.split != "drop"].reset_index(drop=True)
        mode = {"mode": "cross", "cross_train": ctr, "cross_valid": cva, "rule": "가족 해시 반반 · train = X 가족 ∩ cross-train 벌 · valid = Y 가족 ∩ cross-valid 벌"}
    else:
        T["split"] = split_family(T, yt + yr, a.valid_share, a.seed)
        mode = {"mode": "merge", "valid_share": a.valid_share, "rule": "벌을 섞어 항적 가족 단위 · 희귀 라벨부터 · 시드 고정"}
    assert T.groupby("ship_family")["split"].nunique().max() == 1, "같은 항적 가족이 train·valid 에 동시에 있다"
    assert T.groupby("mmsi")["split"].nunique().max() == 1, "같은 MMSI 가 train·valid 에 동시에 있다"

    by_run = {r: {s: int(v) for s, v in g.groupby("split")["mmsi"].nunique().items()} for r, g in T.groupby("run")}
    rows_by = {s: int(v) for s, v in T.split.value_counts().items()}
    ships_by = {s: int(v) for s, v in T.groupby("split")["mmsi"].nunique().items()}
    fam_by = {s: int(v) for s, v in T.groupby("split")["ship_family"].nunique().items()}
    pos = {}
    for c in yt:
        code = c.replace("y_truth__", "")
        m = T[T[c] > 0]
        pos[code] = {"rows": {s: int(v) for s, v in m.groupby("split").size().items()},
                     "ships": {s: int(v) for s, v in m.groupby("split")["mmsi"].nunique().items()},
                     "families": {s: int(v) for s, v in m.groupby("split")["ship_family"].nunique().items()},
                     "ships_by_run": {r: int(v) for r, v in m.groupby("run")["mmsi"].nunique().items()}}
    print(f"\n  합침 {len(T):,}행 · 분할 행 {rows_by} · 배 {ships_by} · 가족 {fam_by}")
    print(f"  벌별 배(분할): {by_run}")
    print(f"\n  {'코드':28s} {'train 배':>8s} {'valid 배':>8s} {'train 행':>9s} {'valid 행':>9s}")
    for code, p in pos.items():
        print(f"  {code:28s} {p['ships'].get('train', 0):>8} {p['ships'].get('valid', 0):>8} "
              f"{p['rows'].get('train', 0):>9,} {p['rows'].get('valid', 0):>9,}")

    path = OUT / f"ml_table_{a.name}.parquet"
    T.to_parquet(path, index=False)
    first = metas[a.tables.split(",")[0]]
    meta = {"name": a.name, "tables": a.tables.split(","), "runs": sorted(T.run.unique().tolist()),
            "role": "train", "rows": len(T), "split": mode,
            "since": min((m.get("since") or "9999") for m in metas.values()), "until": max((m.get("until") or "") for m in metas.values()),
            "truth": "+".join(sorted({m.get("truth", "") for m in metas.values() if m.get("truth")})),
            "site": first.get("site"), "features": first.get("features"), "codes": first.get("codes"),
            "threat_codes": first.get("threat_codes"), "rule_codes": first.get("rule_codes"),
            "groups_kept": sorted({g for m in metas.values() for g in (m.get("groups_kept") or [])}),
            "group_unit": first.get("group_unit"), "group_eval_share": first.get("group_eval_share"), "groups_file": first.get("groups_file"),
            "rows_by_split": rows_by, "ships_by_split": ships_by, "families_by_split": fam_by, "ships_by_run_split": by_run,
            "positives_truth": {c: int(T[f"y_truth__{c}"].sum()) for c in pos},
            "positives_rule": {c: int(T[f"y_rule__{c}"].sum()) for c in pos if f"y_rule__{c}" in T.columns},
            "positives_truth_mmsi": {c: int(T.loc[T[f"y_truth__{c}"] > 0, "mmsi"].nunique()) for c in pos},
            "positives_by_split": pos, "per_table_meta": {n: {k: m.get(k) for k in ("rows", "since", "until", "truth", "groups_kept", "ships")} for n, m in metas.items()},
            "created": datetime.datetime.now().isoformat(timespec="seconds")}
    path.with_suffix(".meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장 {path}  {T.shape}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
