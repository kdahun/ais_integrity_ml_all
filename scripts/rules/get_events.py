"""규칙엔진 헤드리스 실행 → 라벨 원천 parquet 3종 + 규칙 메타 덤프.

설계서 §3.1 의 검증된 레시피(2026-08-11). 판정 로직은 건드리지 않고
실행 환경만 우회한다. 반드시 규칙엔진 전용 venv(Python 3.10)로 실행할 것:

  ~/dev/ais_real_analysis/ais_msg_parsing/venv/bin/python scripts/get_events.py

산출 (output/):
  df.parquet        행별 판정 (메시지 1건 = 1행)
  events.parquet    판정 1건 = 1행 (한 메시지가 여러 행 가능)
  vessels.parquet   선박 요약 (verdict)
  registry.json     코드 → {kind, group} + DEFAULTS  (이후 단계는 이것만 씀)

완료 판정 — 이벤트 619,558 / 선박 1,042 / 위반 메시지 285,998 (§9 Phase 0)
"""
import contextlib
import json
import os
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
OUT = Path(__file__).resolve().parents[2] / "output" / "shared"

# ① 접속정보 — 저장소 뿌리 .env.local 의 실해역 DB(AIS_REAL_DB_NAME)를 규칙엔진에 넘긴다.
#    (2026-10-01 — 다른 폴더의 secrets.toml 을 더는 읽지 않는다. db.py 는 AIS_DB_NAME 을 본다.)
from aisint import dbenv  # noqa: E402
_p = dbenv.db_params(dbenv.REAL)
os.environ["AIS_DB_NAME"] = _p["dbname"]

# ② 스피너 무력화 (streamlit 세션 컨텍스트가 없으므로)
import streamlit as st


@contextlib.contextmanager
def _noop(*a, **k):
    yield


st.spinner = _noop


from aisint.engines.rulebase import rules, registry  # noqa: E402
from aisint.engines.rulebase.registry import DEFAULTS as D  # noqa: E402

res = rules.get_results(D["grid_tol"], D["fast_factor"], D["decode_margin"],
                        D["r5_min_pairs"], D["r5_same_thr"], D["r5_skew_thr"])
df, ev, ves = res["df"], res["events"], res["vessels"]

OUT.mkdir(exist_ok=True)
df.to_parquet(OUT / "df.parquet")
ev.to_parquet(OUT / "events.parquet")
ves.to_parquet(OUT / "vessels.parquet")

meta = {
    "codes": {c: {"kind": r.kind, "group": r.group} for c, r in registry._R.items()},
    "defaults": {k: v for k, v in D.items()},
}
(OUT / "registry.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))

print(f"df      {len(df):>9,} 행")
print(f"events  {len(ev):>9,} 행")
print(f"vessels {len(ves):>9,} 행")
