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

ASM 도 같은 방식으로 본다 (asm_messages → asm_msg_1·3·5·7)
  ASM 은 여기에 하나가 더 붙는다 — <b>comm state 38비트 날것</b>을 정답지의
  asm_comm_state 와 그대로 비교한다. 비트 배치를 한 칸이라도 잘못 짚으면 값이
  통째로 달라지므로, 이 한 줄이 파서 전체를 검사하는 셈이 된다.
  ASM 을 안 켠 벌에서는 이 절이 조용히 넘어간다.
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
sys.path.insert(0, str(REPO / "src"))
from aisint.paths import generator_out  # noqa: E402
DEFAULT_GEN = generator_out()      # .env.local AISINT_GENERATOR_OUT, 없으면 형제 저장소 out/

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

# Msg 2(할당 모드 위치 보고 — Msg 1 과 필드가 같다)는 이 분기 이후에 적재한 DB 에만
# 테이블이 있다. 구 DB 에서도 돌아가도록 있을 때만 union 에 끼운다.
MSG2_EXISTS_SQL = "SELECT to_regclass('ais_msg_2')"
MSG2_BRANCH = """  UNION ALL
  SELECT source_id, mmsi, 2, recv_time, vsi_hour, vsi_minute,
         vsi_second, vsi_slot, vsi_rssi, vsi_snr FROM ais_msg_2
"""

SRC_SQL = "SELECT DISTINCT src_file FROM ais_messages WHERE src_file LIKE %s"

# ── ASM ─────────────────────────────────────────────────────────────
# 네 테이블의 열 구성이 달라 UNION 이 맞도록 없는 것은 NULL 로 채운다.
# comm_state 는 Msg 1·3 에만, dest_mmsi 는 Msg 3·5 에만 있다.
ASM_SQL = """
SELECT t.mmsi, t.vsi_slot, t.vsi_rssi, t.vsi_snr, t.msg_type,
       t.comm_state, t.dest_mmsi,
       split_part(m.asm_raw, ',', 5) AS channel,
       t.recv_time, t.vsi_hour, t.vsi_minute, t.vsi_second
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, comm_state, NULL::INTEGER AS dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
    FROM asm_msg_1
  UNION ALL
  SELECT source_id, mmsi, 3, comm_state, dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
    FROM asm_msg_3
  UNION ALL
  SELECT source_id, mmsi, 5, NULL::BIGINT, dest_mmsi,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
    FROM asm_msg_5
  UNION ALL
  SELECT source_id, mmsi, 7, NULL::BIGINT, NULL::INTEGER,
         recv_time, vsi_hour, vsi_minute, vsi_second, vsi_slot, vsi_rssi, vsi_snr
    FROM asm_msg_7
) t
JOIN asm_messages m ON m.id = t.source_id
WHERE m.src_file = ANY(%s)
"""

ASM_SRC_SQL = "SELECT DISTINCT src_file FROM asm_messages WHERE src_file LIKE %s"

# ASM 테이블이 아직 없는 DB(이 분기 전에 적재한 것)에서 조용히 넘어가려고 먼저 본다.
ASM_EXISTS_SQL = "SELECT to_regclass('asm_msg_1')"


def load_truth(path: Path) -> tuple[dict, dict, Counter]:
    """manifest → (AIS 정답지, ASM 정답지, 유실 사유 분포).

    link 로 먼저 가른다. ASM 의 Msg 1·3 은 AIS 의 1·3 과 <b>번호만 같고 다른
    메시지</b>라, 한 사전에 섞으면 엉뚱한 행끼리 붙는다.

    received=false 행은 지금처럼 <b>DB 에 없는 것이 정답</b>이다 — 정답지 사전에
    안 넣으므로, 유실 행이 실수로 적재되면 "정답지에 없음"으로 잡힌다. 대신
    `lost_reason`(ds_007 부터: WEAK 커버리지 공백 · CAPTURED 세기 차 ≥10 dB 로
    센 쪽만 수신 · DESTROYED 상호 파괴) 분포를 세어 보고에 찍는다.
    """
    op = gzip.open if path.suffix == ".gz" else open
    ais, asm = {}, {}
    lost: Counter = Counter()
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            d = json.loads(line)
            if not d.get("received"):
                # 옛 manifest(ds_006 이하)에는 lost_reason 이 없다
                lost[d.get("lost_reason") or "(옛 벌 — 사유 없음)"] += 1
                continue
            key = (d["mmsi"], d["frame"], d["vsi_slot"],
                   d["channel"], d["sentence_type"])
            # 옛 manifest 에는 link 가 없다 — 그때는 전부 AIS 였다
            if d.get("link", "AIS") == "ASM":
                asm[key] = d
            elif d["msg_type"] in (1, 2, 3):
                ais[key] = d
    return ais, asm, lost


def _vsi_frame(recv, h, mi, se) -> str:
    """DB 행의 (recv_time KST, VSI 시각) → 정답지 frame 문자열(UTC)."""
    utc_date = (recv - dt.timedelta(hours=9)).date()
    vsi = (dt.datetime.combine(utc_date, dt.time())
           + dt.timedelta(hours=h, minutes=mi, seconds=float(se)))
    return vsi.strftime("%Y-%m-%dT%H:%M:00Z")


def check_asm(conn, run_id: str, truth: dict) -> tuple[Counter, bool]:
    """ASM 원문 층 → 정답지 대조. ASM 이 없는 벌이면 (빈 Counter, True)."""
    st = Counter()
    with conn.cursor() as c0:
        c0.execute(ASM_EXISTS_SQL)
        if c0.fetchone()[0] is None:
            return st, True                      # 테이블 자체가 없다 = ASM 안 켠 DB
        c0.execute(ASM_SRC_SQL, (f"%/{run_id}_%",))
        files = [r[0] for r in c0.fetchall()]
    if not files and not truth:
        return st, True                          # DB 에도 정답지에도 없다 — 정상
    if not files:
        print(f"\033[31m✗ 정답지에 ASM {len(truth):,}행이 있는데 DB 에는 없다\033[0m")
        return st, False

    cur = conn.cursor(name="verify_asm")
    cur.itersize = 50_000
    cur.execute(ASM_SQL, (files,))
    for (mmsi, slot, rssi, snr, mtype, comm, dest, ch, recv, h, mi, se) in cur:
        st["DB 행"] += 1
        t = truth.get((mmsi, _vsi_frame(recv, h, mi, se), slot, ch, "ADM"))
        if t is None:
            st["정답지에 없음"] += 1
            continue
        st["맞음"] += 1
        if abs(round(t["vsi_rssi"]) - rssi) > 1: st["RSSI 어긋남"] += 1
        if abs(round(t["vsi_snr"]) - snr) > 1:   st["SNR 어긋남"] += 1
        if t["msg_type"] != mtype:               st["msg_type 어긋남"] += 1
        # 예고를 실은 38비트. 여기가 맞으면 헤더 비트 배치가 전부 맞은 것이다.
        if mtype in (1, 3) and comm != t.get("asm_comm_state"):
            st["comm state 어긋남"] += 1
        if mtype in (3, 5) and dest != t.get("peer_mmsi"):
            st["상대 MMSI 어긋남"] += 1
    cur.close()

    n = st["DB 행"]
    print(f"\n── ASM 대조 ({len(files)}개 파일) ──")
    if n == 0:
        print("  ASM 행 없음")
        return st, not truth
    for k in ("DB 행", "맞음", "정답지에 없음", "RSSI 어긋남", "SNR 어긋남",
              "msg_type 어긋남", "comm state 어긋남", "상대 MMSI 어긋남"):
        print(f"  {k:16s} {st[k]:>9,}  ({st[k] / n * 100:6.3f}%)")
    if n != len(truth):
        print(f"  ⚠ DB {n:,}행 ≠ 정답지 {len(truth):,}행 — 빠진 행이 있다")
    bad = sum(st[k] for k in st if k not in ("DB 행", "맞음"))
    return st, bad == 0 and n == len(truth)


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
    truth, asm_truth, lost = load_truth(man)
    print(f"  AIS Msg 1·2·3 수신분 {len(truth):,}행"
          + (f" · ASM 수신분 {len(asm_truth):,}행" if asm_truth else ""))
    if lost:
        total_lost = sum(lost.values())
        print(f"  유실(received=false) {total_lost:,}행 — DB 에 없는 것이 정답. 사유 분포:")
        for k, v in lost.most_common():
            print(f"    {k:24s} {v:>9,}  ({v / total_lost * 100:5.1f}%)")

    conn = psycopg2.connect(**dbconf.dsn())
    with conn.cursor() as c0:
        c0.execute(SRC_SQL, (f"%/{a.run_id}_%",))
        files = [r[0] for r in c0.fetchall()]
        c0.execute(MSG2_EXISTS_SQL)
        has_msg2 = c0.fetchone()[0] is not None
    if not files:
        print(f"\033[31m✗ DB 에 {a.run_id} 의 파일이 없다\033[0m")
        return 1
    print(f"  대상 파일 {len(files)}개")

    sql = (SQL.replace("FROM ais_msg_3\n", "FROM ais_msg_3\n" + MSG2_BRANCH, 1)
           if has_msg2 else SQL)
    cur = conn.cursor(name="verify")     # 서버 커서 — 64만 행을 한 번에 안 올린다
    cur.itersize = 50_000
    cur.execute(sql, (files,))

    st = Counter()
    for (mmsi, slot, rssi, snr, mtype, sent, ch,
         recv, h, mi, se) in cur:
        st["DB 행"] += 1
        t = truth.get((mmsi, _vsi_frame(recv, h, mi, se), slot, ch, sent))
        if t is None:
            st["정답지에 없음"] += 1
            continue
        st["맞음"] += 1
        # 생성기는 Math.round(=floor(x+0.5)) 로 정수화한다. manifest 는 소수 1자리를
        # 남기므로 1 dB 차이가 날 수 있다 — 2 이상 벌어지면 짝이 틀린 것이다.
        if abs(round(t["vsi_rssi"]) - rssi) > 1: st["RSSI 어긋남"] += 1
        if abs(round(t["vsi_snr"]) - snr) > 1:   st["SNR 어긋남"] += 1
        if t["msg_type"] != mtype:               st["msg_type 어긋남"] += 1
    cur.close()

    print("\n── AIS 대조 결과 ──")
    n = st["DB 행"]
    if n == 0:
        conn.close()
        print(f"\033[31m✗ DB 에 {a.run_id} 의 행이 없다 — 적재됐는지 확인할 것\033[0m")
        return 1
    for k in ("DB 행", "맞음", "정답지에 없음", "RSSI 어긋남", "SNR 어긋남", "msg_type 어긋남"):
        print(f"  {k:16s} {st[k]:>9,}  ({st[k] / n * 100:6.3f}%)")
    bad = st["정답지에 없음"] + st["RSSI 어긋남"] + st["SNR 어긋남"] + st["msg_type 어긋남"]

    asm_st, asm_ok = check_asm(conn, a.run_id, asm_truth)
    conn.close()

    print()
    if bad:
        print(f"\033[31m✗ AIS 어긋난 행 {bad:,} — VDM↔VSI 짝짓기를 의심할 것\033[0m")
    if not asm_ok:
        print("\033[31m✗ ASM 이 정답지와 어긋난다 — 비트 배치와 짝짓기를 의심할 것\033[0m")
    if bad or not asm_ok:
        return 1
    print("\033[32m✓ DB 전 행이 정답지와 일치한다"
          + (f" (AIS {n:,} · ASM {asm_st['DB 행']:,})" if asm_st["DB 행"] else "")
          + "\033[0m")
    return 0


if __name__ == "__main__":
    sys.exit(main())
