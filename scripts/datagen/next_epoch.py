#!/usr/bin/env python3
"""다음 데이터셋이 시작할 가상 시각을 찍는다 — DB 를 기준으로.

    EPOCH_BASE=$(scripts/datagen/next_epoch.py) RUN_ID=ds_001 SEED=1 ./run.sh generate

왜 필요한가
  생성기는 자기 `out/` 의 manifest 를 훑어 "직전 산출물보다 하루 뒤"에서 시작한다.
  그런데 적재가 끝나면 `out/` 은 용량(벌당 130MB) 때문에 지우게 되고, 그러면 기준이
  사라져 기점이 2020-01-01 로 되돌아간다. **이미 DB 에 있는 날짜와 겹친다** — 같은
  MMSI 가 같은 시각에 두 곳에 있는 꼴이라 순간이동으로 보인다.

  DB 는 지우지 않으므로 DB 의 마지막 시각이 가장 믿을 만한 기준이다. `out/` 에 남아
  있는 것도 함께 보고 둘 중 늦은 쪽을 쓴다.

규칙은 생성기(VirtualEpoch)와 같다 — 마지막 송신 시각에 하루를 더하고 날짜 경계로
올린 뒤 하루를 더 띄운다. 최소 24시간이 비고 날짜도 깔끔하게 나뉜다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import os
import re
import sys
from pathlib import Path

import psycopg2

import dbconf

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from aisint.paths import generator_out  # noqa: E402
DEFAULT_GEN = generator_out()      # .env.local AISINT_GENERATOR_OUT, 없으면 형제 저장소 out/
ORIGIN = dt.datetime(2020, 1, 1)
KST = dt.timedelta(hours=9)
STAMP = re.compile(rb'"vsi_time":"([^"]+)"')


def latest_in_db() -> dt.datetime | None:
    """DB 의 마지막 송신 시각(UTC). 테이블이 없거나 비었으면 None."""
    try:
        conn = psycopg2.connect(**dbconf.dsn())
    except psycopg2.Error as e:
        print(f"  DB 에 접속하지 못했다 — out/ 만 본다: {e}".rstrip(), file=sys.stderr)
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('ais_messages')")
            if cur.fetchone()[0] is None:
                return None
            cur.execute("SELECT max(recv_time) FROM ais_messages")
            got = cur.fetchone()[0]
            return got - KST if got else None      # 저장은 KST naive, 축은 UTC
    finally:
        conn.close()


def latest_in_out(gen_dir: Path) -> dt.datetime | None:
    """out/ 의 manifest 들에서 가장 늦은 vsi_time. JSON 파싱 없이 문자열만 훑는다."""
    if not gen_dir.is_dir():
        return None
    best = None
    for p in gen_dir.iterdir():
        n = p.name
        if not (n.endswith(".manifest.jsonl") or n.endswith(".manifest.jsonl.gz")):
            continue
        op = gzip.open if n.endswith(".gz") else open
        try:
            with op(p, "rb") as f:
                for line in f:
                    m = STAMP.search(line)
                    if not m:
                        continue
                    t = dt.datetime.strptime(m.group(1).decode(),
                                             "%Y-%m-%dT%H:%M:%S.%fZ")
                    if best is None or t > best:
                        best = t
        except OSError:
            continue
    return best


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--gen-dir", type=Path, default=DEFAULT_GEN)
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="어디서 무엇을 읽었는지 stderr 로 알린다")
    a = ap.parse_args()

    db = latest_in_db()
    out = latest_in_out(a.gen_dir)
    if a.verbose:
        print(f"  DB   마지막 송신: {db}", file=sys.stderr)
        print(f"  out/ 마지막 송신: {out}", file=sys.stderr)

    last = max([t for t in (db, out) if t], default=None)
    if last is None:
        base = ORIGIN
    else:
        # 생성기 VirtualEpoch 와 같은 규칙 — 하루 더하고 날짜 경계로, 다시 하루
        base = (last + dt.timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0) + dt.timedelta(days=1)

    if a.verbose:
        print(f"  → 다음 기점: {base}", file=sys.stderr)
    print(base.strftime("%Y-%m-%dT%H:%M"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
