#!/usr/bin/env python3
"""적재 결과를 정답지와 대조한다 — 적재 파이프라인의 마지막 관문.

    scripts/datagen/verify_load.py fix_v3

왜 필요한가
  적재는 행 수가 맞아도 <b>값이 남의 것</b>일 수 있다. VDM 과 VSI 를 잘못 짝지으면
  슬롯·RSSI·수신 시각이 다른 메시지의 값이 되는데, 총 행수·타입별 합계는 그대로다.
  그래서 DB 행 하나하나를 생성기가 남긴 정답지와 맞춰 본다.

대상 범위
  DB 에는 여러 벌이 함께 쌓여 있다. `src_file` 로 이번 벌만 골라 낸다 — 안 그러면
  다른 벌의 행이 전부 "정답지에 없음"으로 잡힌다.

  `LIKE '%/RUN_%'` 로 거르면 앞에 와일드카드가 붙어 인덱스를 못 탄다(200만 행을
  통째로 훑는다). 그래서 해당하는 `src_file` 목록을 먼저 뽑고 `= ANY(...)` 로 넘긴다.

조인 키
  (mmsi, frame, vsi_slot, channel, sentence_type)

  시각이 아니라 <b>프레임+슬롯</b>으로 맞춘다. VSI 의 시각 필드는 1/100초까지만 실려
  (실측 장비는 1/1,000,000초) 밀리초 단위로는 정답지와 정확히 같지 않기 때문이다.
  프레임과 슬롯은 그 송신의 물리적 자리라 반올림의 영향을 받지 않는다.
"""
from __future__ import annotations

import argparse
import datetime as dt
import gzip
import json
import math
import os
import sys
from collections import Counter
from pathlib import Path

import psycopg2

import dbconf

REPO = Path(__file__).resolve().parents[2]
DEFAULT_GEN = Path(os.getenv("AISINT_GENERATOR_OUT",
                             REPO.parent / "integrity_msg_generator_datagen" / "out"))

SQL = """
SELECT t.mmsi, t.vsi_slot, t.vsi_rssi, t.vsi_snr, t.msg_type,
       m.sentence_type, split_part(m.ais_raw, ',', 5) AS channel,
       t.recv_time, t.vsi_hour, t.vsi_minute, t.vsi_second
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, recv_time, vsi_hour, vsi_minute,
         vsi_second, vsi_slot, vsi_rssi, vsi_snr FROM ais_msg_1
  UNION ALL
  SELECT source_id, mmsi, 3, recv_time, vsi_hour, vsi_minute,
         vsi_second, vsi_slot, vsi_rssi, vsi_snr FROM ais_msg_3
) t
JOIN ais_messages m ON m.id = t.source_id
WHERE m.src_file = ANY(%s)
"""

SRC_SQL = "SELECT DISTINCT src_file FROM ais_messages WHERE src_file LIKE %s"


def load_truth(path: Path) -> dict:
    op = gzip.open if path.suffix == ".gz" else open
    truth = {}
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if not d.get("received") or d["msg_type"] not in (1, 3):
                continue
            truth[(d["mmsi"], d["frame"], d["vsi_slot"],
                   d["channel"], d["sentence_type"])] = d
    return truth


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_id")
    ap.add_argument("--gen-dir", type=Path, default=DEFAULT_GEN)
    a = ap.parse_args()

    man = a.gen_dir / f"{a.run_id}.manifest.jsonl.gz"
    if not man.exists():
        man = a.gen_dir / f"{a.run_id}.manifest.jsonl"
    if not man.exists():
        sys.exit(f"manifest 가 없다: {man}")

    print(f"정답지: {man}")
    truth = load_truth(man)
    print(f"  Msg 1·3 수신분 {len(truth):,}행")

    conn = psycopg2.connect(**dbconf.dsn())
    with conn.cursor() as c0:
        c0.execute(SRC_SQL, (f"%/{a.run_id}_%",))
        files = [r[0] for r in c0.fetchall()]
    if not files:
        print(f"\033[31m✗ DB 에 {a.run_id} 의 파일이 없다\033[0m")
        return 1
    print(f"  대상 파일 {len(files)}개")

    cur = conn.cursor(name="verify")     # 서버 커서 — 64만 행을 한 번에 안 올린다
    cur.itersize = 50_000
    cur.execute(SQL, (files,))

    st = Counter()
    for (mmsi, slot, rssi, snr, mtype, sent, ch,
         recv, h, mi, se) in cur:
        st["DB 행"] += 1
        utc_date = (recv - dt.timedelta(hours=9)).date()
        vsi = (dt.datetime.combine(utc_date, dt.time())
               + dt.timedelta(hours=h, minutes=mi, seconds=float(se)))
        key = (mmsi, vsi.strftime("%Y-%m-%dT%H:%M:00Z"), slot, ch, sent)
        t = truth.get(key)
        if t is None:
            st["정답지에 없음"] += 1
            continue
        st["맞음"] += 1
        # 생성기는 Math.round(=floor(x+0.5)) 로 정수화한다. manifest 는 소수 1자리를
        # 남기므로 1 dB 차이가 날 수 있다 — 2 이상 벌어지면 짝이 틀린 것이다.
        if abs(round(t["vsi_rssi"]) - rssi) > 1: st["RSSI 어긋남"] += 1
        if abs(round(t["vsi_snr"]) - snr) > 1:   st["SNR 어긋남"] += 1
        if t["msg_type"] != mtype:               st["msg_type 어긋남"] += 1
    conn.close()

    print("\n── 대조 결과 ──")
    n = st["DB 행"]
    if n == 0:
        print(f"\033[31m✗ DB 에 {a.run_id} 의 행이 없다 — 적재됐는지 확인할 것\033[0m")
        return 1
    for k in ("DB 행", "맞음", "정답지에 없음", "RSSI 어긋남", "SNR 어긋남", "msg_type 어긋남"):
        print(f"  {k:16s} {st[k]:>9,}  ({st[k] / n * 100:6.3f}%)")

    bad = st["정답지에 없음"] + st["RSSI 어긋남"] + st["SNR 어긋남"] + st["msg_type 어긋남"]
    print()
    if bad:
        print(f"\033[31m✗ 어긋난 행 {bad:,} — VDM↔VSI 짝짓기를 의심할 것\033[0m")
        return 1
    print("\033[32m✓ DB 전 행이 정답지와 일치한다\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
