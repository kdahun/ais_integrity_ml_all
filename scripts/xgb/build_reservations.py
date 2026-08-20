"""Msg20 FATDMA 예약 블록 전개 → output/reservations.parquet.

규칙엔진 rules.py 의 fatdma_intrusions() 전개 로직을 그대로 미러링한다
(라벨을 만든 코드와 같은 의미론이어야 feature 가 라벨과 정합).
  · 채널: ais_messages.ais_raw 의 NMEA 5번 필드
  · 블록 4개: offset + j·increment 반복, number 연속 슬롯, timeout 분 유효
  · 120해리/Msg4 조건은 규칙엔진이 쓰지 않으므로 여기서도 안 쓴다

DB 접속 필요 (규칙엔진과 같은 secrets.toml). 사용:
  ./venv/bin/python scripts/build_reservations.py
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

import pandas as pd
from sqlalchemy import create_engine, text

SECRETS = os.path.expanduser(
    "~/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml")
SLOTS_PER_FRAME = 2250

MSG20_SQL = """
SELECT m20.mmsi AS station, m.site_id,
       split_part(m.ais_raw, ',', 5) AS channel,
       date_trunc('minute', m20.recv_time) AS frame,
       offset1, number1, timeout1, increment1,
       offset2, number2, timeout2, increment2,
       offset3, number3, timeout3, increment3,
       offset4, number4, timeout4, increment4
FROM ais_msg_20 m20
JOIN ais_messages m ON m.id = m20.source_id
"""


def expand(m20: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in m20.itertuples(index=False):
        for i in (1, 2, 3, 4):
            off = getattr(r, f"offset{i}")
            num = getattr(r, f"number{i}")
            tmo = getattr(r, f"timeout{i}")
            inc = getattr(r, f"increment{i}")
            if pd.isna(off) or pd.isna(num) or num == 0:
                continue
            off, num = int(off), int(num)
            inc = int(inc) if not pd.isna(inc) else 0
            tmo = int(tmo) if not pd.isna(tmo) else 0
            slots = set()
            j = 0
            while True:                          # 블록 반복 (increment 간격)
                base = off + j * inc
                if base >= SLOTS_PER_FRAME or len(slots) > SLOTS_PER_FRAME:
                    break
                slots.update((base + k) % SLOTS_PER_FRAME for k in range(num))
                j += 1
                if inc == 0:
                    break
            for t in range(0, tmo + 1):          # timeout 분 동안 유효
                fr = r.frame + pd.Timedelta(minutes=t)
                rows.extend((r.site_id, r.channel, s, fr, r.station)
                            for s in slots)
    res = pd.DataFrame(rows, columns=["site_id", "channel", "vsi_slot",
                                      "frame", "station"])
    return res.drop_duplicates(["site_id", "channel", "vsi_slot", "frame"])


def main() -> None:
    kv = dict(re.findall(r'^\s*(\w+)\s*=\s*"?([^"#\n]+?)"?\s*(?:#.*)?$',
                         open(SECRETS).read(), re.M))
    eng = create_engine(f"postgresql+psycopg2://{kv['user']}:{kv['password']}"
                        f"@{kv['host']}:{kv['port']}/{kv['dbname']}")
    with eng.connect() as conn:
        m20 = pd.read_sql(text(MSG20_SQL), conn)
    m20 = m20[m20["channel"].isin(["A", "B"])]
    print(f"Msg20 {len(m20):,}건 (채널 A/B)")

    res = expand(m20)
    out = ROOT / "output" / "reservations.parquet"
    res.to_parquet(out)
    print(f"예약 슬롯×프레임 {len(res):,}행 → {out}")
    print(res.groupby("site_id").size().rename("행").to_string())


if __name__ == "__main__":
    main()
