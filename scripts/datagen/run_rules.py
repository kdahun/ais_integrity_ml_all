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

import argparse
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
from aisint import dbenv  # noqa: E402

# 규칙엔진의 db.py 는 환경변수 폴백을 본다. dbconf 가 정한 값을 그리로 넘긴다.
# 2026-10-09 A2: `--real` 이면 실해역 DB(AIS_REAL_DB_NAME) — 실해역 표에 동결 룰베이스 9코드를 붙이기 위해(build_ml_table --real --rules-dir).
# build_ml_table._pick_db 와 같은 규칙: 실해역 모드에서 생성 DB 이름이면 거부한다. 산출은 --out-dir 로 따로(기본 output/datagen 은 안 쓴다).
_REAL = "--real" in sys.argv


def _pick_dsn() -> dict:
    if not _REAL:
        return dbconf.dsn()
    p = dbenv.db_params(dbenv.REAL)
    datagen_name = os.environ.get("AIS_DB_NAME", "").strip() or dbenv.DEFAULT_DATAGEN_DB
    if p["dbname"] == datagen_name or p["dbname"].startswith("ais_datagen"):
        raise SystemExit(f"--real 인데 AIS_REAL_DB_NAME 이 생성 데이터 DB({p['dbname']})입니다 — .env.local 의 AIS_REAL_DB_NAME 을 확인하세요.")
    return p


_dsn = _pick_dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]),
                  AIS_DB_USER=_dsn["user"], AIS_DB_PASSWORD=_dsn["password"],
                  AIS_DB_NAME=_dsn["dbname"])

# streamlit 세션 컨텍스트가 없으므로 스피너를 무력화한다(원본과 같은 우회)
import streamlit as st  # noqa: E402


@contextlib.contextmanager
def _noop(*a, **k):
    yield


st.spinner = _noop

import pandas as pd  # noqa: E402
from aisint.engines import rulebase as d1  # noqa: E402  (d1.data 를 통해 SQL 을 갈아 끼운다)
from aisint.engines.rulebase import rules, registry  # noqa: E402
from aisint.engines.rulebase.registry import DEFAULTS as D  # noqa: E402

OUT = ROOT / "output" / "datagen"


def narrow(since: str | None, until: str | None) -> None:
    """판정 구간을 좁힌다 — <b>엔진은 건드리지 않고</b> 스크립트에서 SQL 만 감싼다.

    왜 필요한가 — 이 엔진에는 기간 인자가 없어 테이블 전체를 한 번에 들고
    enrich·잡음층·침범탐지를 돌린다. `ais_datagen_s1` 이 218만 행으로 커지면서
    파이썬 프로세스가 20 GB 를 넘겼고 시스템이 메모리 부족으로 죽였다(2026-09-07).
    정답지가 있는 벌만 판정하면 되므로 그 구간으로 자른다.

    CLAUDE.md 의 "엔진 본체는 건드리지 않는다"를 지키려고 모듈 상수만 바꿔 끼운다.
    판정 로직·파라미터는 그대로다.

    캐시 키도 함께 바꾼다. 지문(`_FINGERPRINT_SQL`)은 <b>테이블 전체의 행 수와
    마지막 시각</b>이라 구간을 좁혀도 값이 같다. 그대로 두면 좁혀서 만든 캐시를
    나중에 전체 판정이 재사용해 조용히 틀린 결과를 낸다.
    """
    if not (since or until):
        return
    lo = f" AND t.recv_time >= '{since}'" if since else ""
    hi = f" AND t.recv_time < '{until}'" if until else ""
    d1.data._LOAD_SQL = d1.data._LOAD_SQL.replace(
        "WHERE t.vsi_slot IS NOT NULL", "WHERE t.vsi_slot IS NOT NULL" + lo + hi)

    mlo = f" AND m.recv_time >= '{since}'" if since else ""
    mhi = f" AND m.recv_time < '{until}'" if until else ""
    d1.data._FRAME_SLOTS_SQL = d1.data._FRAME_SLOTS_SQL.replace(
        "WHERE m.ais_raw IS NOT NULL", "WHERE m.ais_raw IS NOT NULL" + mlo + mhi)

    # Msg 20(FATDMA 예약 선언)도 같은 구간으로 좁힌다.
    #
    # 이걸 빠뜨리면 <b>하루를 판정하면서 DB 안의 모든 벌의 예약을 펼친다.</b> 정확성
    # 문제이기도 하고(다른 벌의 예약이 이 판정에 섞인다), 메모리로도 치명적이다 —
    # fatdma_intrusions() 는 예약 블록을 파이썬 리스트로 펼치는데, 생성기 Msg 20 이
    # 실제 66슬롯 대신 644슬롯을 선언하는 미해결 결함(RESULTS §5-2) 탓에 한 행이
    # timeout 까지 곱해 최대 5,000 튜플이 된다. 2026-09-07 에 이것 하나로 판정이
    # 네 번 연속 메모리 부족으로 죽었다.
    if "WHERE" not in rules._MSG20_SQL:
        rules._MSG20_SQL = rules._MSG20_SQL.rstrip() + (
            f"\nWHERE true{mlo}{mhi}\n")

    # 캐시 파일 이름에 들어가므로 공백·콜론을 뺀다 — "2020-03-12 09:00" → 20200312T0900.
    # (2026-10-08: 시각까지 준 구간에서 파일명이 깨져 죽던 것. 날짜만 주면 예전 이름 그대로)
    def _safe(x: str | None, default: str) -> str:
        if not x:
            return default
        x = x.replace("-", "")
        return x.replace(" ", "T").replace(":", "") if (" " in x or ":" in x) else x
    tag = f"{_safe(since, 'begin')}_{_safe(until, 'end')}"
    base = d1.data._cache_key
    d1.data._cache_key = lambda: f"{base()}_w{tag}"
    print(f"판정 구간 {since or '처음'} ~ {until or '끝'}  (캐시 키 접미 w{tag})")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", help="이 시각부터 (예: 2020-03-05)")
    ap.add_argument("--until", help="이 시각까지 (예: 2020-03-07)")
    ap.add_argument("--out-dir", type=Path, default=OUT,
                    help="산출 폴더 (기본 output/datagen). 벌마다 따로 두려면 예: "
                         "output/datagen/rules_ds007 — 28코드 학습표(build_ml_table --rules-dir)가 읽는다")
    ap.add_argument("--real", action="store_true",
                    help="실해역 DB(AIS_REAL_DB_NAME)에 돌린다 — --out-dir 를 꼭 줄 것(예 output/datagen/rules_real)")
    ap.add_argument("--no-fatdma", action="store_true",
                    help="FATDMA_INTRUSION 판정을 건너뛴다. 이 라벨은 생성기 Msg 20 "
                         "결함(66슬롯 예약을 644슬롯으로 선언) 때문에 build_ml_table 의 "
                         "LABEL_EXCLUDE 에 이미 들어 있어 학습에 쓰지 않는다 — "
                         "만드는 비용만 크다")
    a = ap.parse_args()

    out = a.out_dir
    if a.real and out == OUT:
        raise SystemExit("--real 은 --out-dir 를 따로 줄 것 (예 output/datagen/rules_real) — 생성 데이터 산출을 덮어쓰지 않게")
    print(f"DB      {_dsn['user']}@{_dsn['host']}:{_dsn['port']}/{_dsn['dbname']}" + ("  (실해역 --real)" if a.real else ""))
    print(f"산출    {out}")
    narrow(a.since, a.until)
    if a.no_fatdma:
        rules.fatdma_intrusions = lambda: pd.DataFrame(
            columns=["mmsi", "site_id", "channel", "slot", "frame", "station"])
        print("FATDMA_INTRUSION 건너뜀 (--no-fatdma)")
    res = rules.get_results(D["grid_tol"], D["fast_factor"], D["decode_margin"],
                            D["r5_min_pairs"], D["r5_same_thr"], D["r5_skew_thr"])
    df, ev, ves = res["df"], res["events"], res["vessels"]

    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "df.parquet")
    ev.to_parquet(out / "events.parquet")
    ves.to_parquet(out / "vessels.parquet")
    (out / "registry.json").write_text(json.dumps({
        "codes": {c: {"kind": r.kind, "group": r.group} for c, r in registry._R.items()},
        "defaults": dict(D), "since": a.since, "until": a.until, "db": _dsn["dbname"],
    }, ensure_ascii=False, indent=2))

    print(f"\ndf      {len(df):>9,} 행")
    print(f"events  {len(ev):>9,} 행")
    print(f"vessels {len(ves):>9,} 행")
    viol = int(df["is_violation"].sum()) if "is_violation" in df else 0
    print(f"위반 메시지 {viol:,} ({viol / max(len(df), 1) * 100:.2f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
