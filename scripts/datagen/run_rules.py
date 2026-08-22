#!/usr/bin/env python3
"""룰베이스를 생성 데이터에 돌린다 — 판정 로직은 건드리지 않는다.

    ./venv/bin/python scripts/datagen/run_rules.py

`scripts/rules/get_events.py` 와 같은 일을 하되 **두 가지가 다르다.**

  ① 접속 DB 가 `ais_datagen_db` (dbconf.py). 원본은 secrets.toml 의 실측 DB 를 본다
  ② 산출 경로가 `output/datagen/`. 원본은 `output/shared/` 에 쓰는데, 그대로 돌리면
     실측 판정 결과(df·events·vessels·registry)가 통째로 날아간다

판정 로직·파라미터는 원본과 같은 `registry.DEFAULTS` 를 쓴다. 여기서 나온 수치를
실측과 나란히 놓고 볼 수 있어야 하기 때문이다.

산출 (output/datagen/)
  df.parquet        행별 판정 (메시지 1건 = 1행)
  events.parquet    판정 1건 = 1행 (한 메시지가 여러 행 가능)
  vessels.parquet   선박 요약
  registry.json     코드 → {kind, group} + DEFAULTS
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

# 규칙엔진의 db.py 는 환경변수 폴백을 본다. dbconf 가 정한 값을 그리로 넘긴다.
_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

# streamlit 세션 컨텍스트가 없으므로 스피너를 무력화한다(원본과 같은 우회)
import streamlit as st  # noqa: E402


@contextlib.contextmanager
def _noop(*a, **k):
    yield


st.spinner = _noop

from aisint.engines.rulebase import rules, registry  # noqa: E402
from aisint.engines.rulebase.registry import DEFAULTS as D  # noqa: E402

OUT = ROOT / "output" / "datagen"


def main() -> int:
    print(f"DB      {_dsn['user']}@{_dsn['host']}:{_dsn['port']}/{_dsn['dbname']}")
    print(f"산출    {OUT}")
    res = rules.get_results(D["grid_tol"], D["fast_factor"], D["decode_margin"],
                            D["r5_min_pairs"], D["r5_same_thr"], D["r5_skew_thr"])
    df, ev, ves = res["df"], res["events"], res["vessels"]

    OUT.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT / "df.parquet")
    ev.to_parquet(OUT / "events.parquet")
    ves.to_parquet(OUT / "vessels.parquet")
    (OUT / "registry.json").write_text(json.dumps({
        "codes": {c: {"kind": r.kind, "group": r.group} for c, r in registry._R.items()},
        "defaults": dict(D),
    }, ensure_ascii=False, indent=2))

    print(f"\ndf      {len(df):>9,} 행")
    print(f"events  {len(ev):>9,} 행")
    print(f"vessels {len(ves):>9,} 행")
    viol = int(df["is_violation"].sum()) if "is_violation" in df else 0
    print(f"위반 메시지 {viol:,} ({viol / max(len(df), 1) * 100:.2f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
