#!/usr/bin/env python3
"""threat 엔진을 <b>실해역 DB 에 읽기 전용으로</b> 돌려 코드별 양성 건수를 센다.

    AISINT_BASE_WHITELIST=config/base_station_whitelist_real.csv \
        ./venv/bin/python scripts/datagen/measure_real_fp.py

왜 필요한가
  실해역에는 정답지가 없지만, 사칭·무허가 행동은 실측에 <b>없다고 보는 것</b>이 전제다.
  그래서 새 룰이 실해역에서 무엇이든 집으면 그것은 오탐 후보다(지시서 §3 "실해역
  3일치에서 새 룰 위반 건수를 표로 — 오탐 기준"). 문턱은 이 수치와 ds_007 의 F1 로 정한다.

무엇을 하지 않나
  · DB 에 쓰지 않는다 — SELECT 만. dbconf 는 실해역 DB 이름을 거부하므로(생성 데이터
    적재 사고 방지) 여기서는 접속 환경변수를 직접 세운다.
  · output/shared/ 의 실해역 판정 산출물(df·events)은 건드리지 않는다. 결과는
    output/datagen/real_threat_counts.json 한 파일에만 쓴다.

실해역 DB 는 2026-06-09·06-10(부산 site 1·2)과 07-30~31(여수 site 7·8) 사흘치다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

from aisint import dbenv  # noqa: E402

REAL_DB = dbenv.db_params(dbenv.REAL)["dbname"]      # .env.local 의 AIS_REAL_DB_NAME (기본 ais_analysis_db)


def _connect_env() -> None:
    """같은 서버·계정으로 DB 이름만 실해역으로 — 규칙엔진·위협 엔진은 AIS_DB_NAME 을 본다."""
    d = dbenv.db_params(dbenv.REAL)
    os.environ.update(AIS_DB_HOST=d["host"], AIS_DB_PORT=str(d["port"]),
                      AIS_DB_USER=d["user"], AIS_DB_PASSWORD=d["password"],
                      AIS_DB_NAME=REAL_DB)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "output" / "datagen" / "real_threat_counts.json")
    ap.add_argument("--codes", nargs="*", help="이 코드만 표에 (기본 전부)")
    a = ap.parse_args()
    _connect_env()

    import pandas as pd
    from aisint.engines.threat import data, rules
    from aisint.engines.threat.whitelist import _path as wl_path

    print(f"DB   {os.environ['AIS_DB_USER']}@{os.environ['AIS_DB_HOST']}/{REAL_DB} (읽기 전용)")
    print(f"화이트리스트 {wl_path()}")
    df = data.load()
    ctx = {"sites": data.load_sites(), "msg20": data.load_msg20_blocks(),
           "msg5": data.load_msg5()}
    print(f"조회 {len(df):,}행 · 타입 {sorted(int(x) for x in df.msg_type.unique())} · "
          f"site {sorted(int(x) for x in df.site_id.dropna().unique())}")
    detail: dict = {}
    flags = rules.detect_all(df, ctx=ctx, detail=detail)

    rows = []
    for c in (a.codes or rules.CODES):
        hit = flags[c]
        rows.append({"code": c, "rows": int(hit.sum()),
                     "mmsi": int(df.loc[hit, "mmsi"].nunique()),
                     "top_mmsi": {int(k): int(v) for k, v in
                                  df.loc[hit, "mmsi"].value_counts().head(5).items()}})
    print(f"\n{'코드':30s} {'양성 행':>9s} {'MMSI':>6s}  상위 MMSI")
    for r in rows:
        print(f"  {r['code']:28s} {r['rows']:>9,} {r['mmsi']:>6,}  {r['top_mmsi']}")
    parts = {k: int(v.sum()) for k, v in detail.get("SPOOF_BASE_STATION", {}).items()}
    print(f"\nSPOOF_BASE_STATION 근거별 {parts}")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"whitelist": str(wl_path()), "n_rows": len(df),
                                 "codes": rows, "spoof_base_station_parts": parts},
                                ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
