"""DB 연결 검증 — 읽기 전용, 행 수만 확인. M1 첫 관문."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from aisint import dbenv

try:
    print("DB  ", dbenv.describe(dbenv.db_params(dbenv.REAL)))
    with dbenv.connect(dbenv.REAL, connect_timeout=5) as conn:
        cur = conn.cursor()
        cur.execute("SELECT (SELECT count(*) FROM ais_msg_1),"
                    " (SELECT count(*) FROM ais_msg_3),"
                    " (SELECT count(*) FROM rx_sites)")
        n1, n3, ns = cur.fetchone()
    print(f"OK — ais_msg_1: {n1:,} · ais_msg_3: {n3:,} · rx_sites: {ns}")
except dbenv.DbConfigError as e:
    print(f"FAIL — {e}")
    sys.exit(1)
except Exception as e:
    print(f"FAIL — {type(e).__name__}: {e}")
    sys.exit(1)
