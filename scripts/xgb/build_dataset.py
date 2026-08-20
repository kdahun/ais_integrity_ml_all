"""Phase 1 — 전처리 파이프라인: df.parquet → 학습 테이블 (설계서 §4, §9).

사용:
  ./venv/bin/python scripts/build_dataset.py

입력  output/df.parquet, events.parquet, registry.json  (get_events.py 산출)
산출  output/train_table.parquet + train_meta.json

완료 판정 — 989,129행, 라벨 9개 양성 수가 §2.3(유일 키 기준)과 일치.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd

from aisint.core.codes import EVENT9, code_groups, load_registry
from aisint.core.features import FEATURE_COLS, META_COLS, build_features
from aisint.core.labels import attach_hold_flags, attach_labels, check_invariants

OUT = ROOT / "output" / "shared"


def main() -> None:
    df = pd.read_parquet(OUT / "df.parquet")
    events = pd.read_parquet(OUT / "events.parquet")
    registry = load_registry(OUT)

    resv_path = OUT / "reservations.parquet"
    reservations = pd.read_parquet(resv_path) if resv_path.exists() else None
    if reservations is None:
        print("⚠️ reservations.parquet 없음 — is_reserved 전부 NaN "
              "(scripts/build_reservations.py 로 생성 가능)")

    X = build_features(df, reservations)
    X = attach_labels(X, events)
    check_invariants(X)
    X = attach_hold_flags(X, events, registry)
    print("불변식 통과 — 행", f"{len(X):,}")

    hold_cols = [c for c in X.columns if c.startswith("hold_")]
    table = X[META_COLS + FEATURE_COLS + EVENT9 + hold_cols]
    table.to_parquet(OUT / "train_table.parquet")

    meta = {
        "feature_cols": FEATURE_COLS,
        "label_cols": EVENT9,
        "hold_cols": hold_cols,
        "code_group": code_groups(registry),
        "defaults": registry["defaults"],
        "n_rows": len(table),
    }
    (OUT / "train_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))

    pos = table[EVENT9].sum().astype(int)
    print("\n코드별 양성:")
    for c in EVENT9:
        print(f"  {c:<28} {pos[c]:>8,}")
    print("\nhold 플래그 행:")
    for c in hold_cols:
        print(f"  {c:<10} {int(table[c].sum()):>8,}")
    print(f"\n저장 → {OUT/'train_table.parquet'}")


if __name__ == "__main__":
    main()
