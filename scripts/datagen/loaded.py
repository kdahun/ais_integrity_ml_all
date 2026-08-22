#!/usr/bin/env python3
"""이 RUN_ID 가 이미 DB 에 적재됐는가. 있으면 종료코드 0, 없으면 1.

collect.sh 가 중복 적재를 막는 데 쓴다. 적재기 자체도 src_file 단위로 멱등이지만,
여기서 먼저 걸러야 생성·검증에 드는 몇 분을 아낀다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import psycopg2

import dbconf

if len(sys.argv) != 2:
    sys.exit("사용법: loaded.py <RUN_ID>")

conn = psycopg2.connect(**dbconf.dsn())
with conn.cursor() as cur:
    cur.execute("SELECT to_regclass('ais_messages')")
    if cur.fetchone()[0] is None:
        sys.exit(1)
    cur.execute("SELECT count(*) FROM ais_messages WHERE src_file LIKE %s",
                (f"%/{sys.argv[1]}_%",))
    n = cur.fetchone()[0]
conn.close()
print(n)
sys.exit(0 if n else 1)
