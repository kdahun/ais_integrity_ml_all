#!/usr/bin/env python3
"""골든 프로브 — 한 저장소에서 v8 판정을 뽑아 지문을 남긴다.

동결본과 통합본 **양쪽에서** 이 스크립트를 각자의 venv 로 돌린 뒤,
`golden_check.py` 가 두 지문을 비교한다. 판정 출력만 비교하며 **채점은
하지 않는다** — test 원장 규율(재채점 금지)과 충돌하지 않게 하려는 것이다.

  # 동결본 (kNN 트랙)
  ~/dev/ais_integrity_loop/venv/bin/python tests/golden/probe.py \
      --repo ~/dev/ais_integrity_loop --flavor legacy --out /tmp/legacy.json

  # 통합본
  ./venv/bin/python tests/golden/probe.py \
      --repo . --flavor unified --out /tmp/unified.json

지문은 판정 결과의 **모든 확률 컬럼을 소수 9자리로 반올림한 뒤 SHA-256**
이다. 부동소수점 최말단 비트까지 요구하면 BLAS 스레드 수 같은 무관한
차이에도 깨지므로, 9자리에서 끊었다 — 실질적으로 같은 모델인지 판별하기에
충분하고, 진짜 로직 변화는 이 자리에서 반드시 드러난다.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import pandas as pd

N_ROWS = 20_000
"""표본 크기. 전수 판정은 느리고, 결정적 슬라이스면 회귀 검출에는 충분하다."""


def load_engine(repo: Path, flavor: str):
    sys.path.insert(0, str(repo / "src"))
    if flavor == "legacy":
        from loop import config                      # noqa: PLC0415
        from loop.classify import Engine             # noqa: PLC0415
        from loop.reference import load_table        # noqa: PLC0415
    else:
        from aisint.core import config               # noqa: PLC0415
        from aisint.engines.knn.classify import Engine        # noqa: PLC0415
        from aisint.engines.knn.reference import load_table   # noqa: PLC0415
    return config, Engine, load_table


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--flavor", choices=("legacy", "unified"), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rows", type=int, default=N_ROWS)
    args = ap.parse_args()

    repo = Path(args.repo).expanduser().resolve()
    config, Engine, load_table = load_engine(repo, args.flavor)

    table, _bucket = load_table()
    # 결정적 슬라이스 — 양쪽이 정확히 같은 행을 봐야 비교가 성립한다.
    # 정렬 키는 판정에 쓰이지 않는 메타라 순서를 고정해도 결과가 안 바뀐다.
    table = table.sort_values(["mmsi", "vsi_time"], kind="mergesort")
    rows = table.head(args.rows).reset_index(drop=True)

    engine = Engine()
    out = engine.judge(rows)

    prob_cols = sorted(c for c in out.columns if c.startswith("p_"))
    label_cols = sorted(c for c in out.columns
                        if c in getattr(engine, "label_cols", []))

    h = hashlib.sha256()
    for c in prob_cols:
        h.update(c.encode())
        h.update(out[c].round(9).to_numpy().tobytes())
    for c in label_cols:
        h.update(c.encode())
        h.update(out[c].to_numpy().tobytes())
    h.update(out["is_unknown"].to_numpy().tobytes())

    fingerprint = {
        "flavor": args.flavor,
        "repo": str(repo),
        "n_rows": int(len(rows)),
        "prob_cols": prob_cols,
        "label_cols": label_cols,
        "sha256": h.hexdigest(),
        # 사람이 눈으로도 대조할 수 있게 요약을 함께 남긴다.
        "n_unknown": int(out["is_unknown"].sum()),
        "n_violation": int((out["verdict"] == "VIOLATION").sum()),
        "n_normal": int((out["verdict"] == "NORMAL").sum()),
        "gate_score_mean": round(float(out["gate_score"].mean()), 9),
        "per_code_positive": {c: int(out[c].sum()) for c in label_cols},
        "model_version": json.loads(
            (config.ARTIFACTS / "model_version.json").read_text())
        if (config.ARTIFACTS / "model_version.json").exists() else None,
    }
    Path(args.out).write_text(json.dumps(fingerprint, indent=2, ensure_ascii=False))
    print(f"[probe:{args.flavor}] {len(rows):,}행 판정 · sha256 {h.hexdigest()[:16]}…")
    print(f"[probe:{args.flavor}] → {args.out}")


if __name__ == "__main__":
    main()
