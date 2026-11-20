#!/usr/bin/env python3
"""VDE-TER 층 적재 — 생성기 `ds_0NN.vde.*` → DB 세 테이블 + 정답지 parquet. <b>AIS·ASM 은 안 건드린다.</b>

    ./venv/Scripts/python.exe scripts/datagen/load_vde_raw.py ds_025 ds_026
    ./venv/Scripts/python.exe scripts/datagen/load_vde_raw.py ds_025 --force     # 그 벌 VDE 행만 지우고 다시

입력 (생성기 out/, 지시서 B §4 계약 — 이름 바꾸지 말 것)
  ds_0NN.vde.manifest.jsonl.gz      한 줄 = 패킷 × 수신소 (received·site_id·nmea·vsi_nmea·정답 열)
  ds_0NN.vde_shore_txlog.jsonl      진짜 인접 3국 송신 기록
  ds_0NN.vde_shore_txlog_gaps.json  기록이 빠진 구간

출력
  DB  vde_messages        site 1 이 받은 패킷만(received=true). 문장 원문 + 디코드 열. 정답 열은 넣지 않는다.
      vde_shore_txlog     송신 기록 그대로
      vde_shore_txlog_gaps
  output/datagen/truth_vde/<벌>.parquet   정답지(조인 키 mmsi·frame·vsi_slot·leg + 라벨·hold·정답 전용 열)

정답지를 DB 에 넣지 않고 parquet 으로 조인하는 것은 기존 규약이다(AIS·ASM 과 같다). 정답지 폴더를 AIS
(`truth/`)와 나눈 이유: `score_threat`·`score_asm` 이 `truth/*.parquet` 를 전부 읽는다 — VDE 행이 섞이면
link 열 없는 옛 규칙이 VDE 를 AIS 로 본다.

DB 에 넣는 열은 관측자가 가진 것뿐이다 — 문장 두 줄(VTVDM·VTESI), 수신소, 수신 시각. 수신 시각은
manifest `vsi_time`(UTC) 을 수신 기록 시각으로 쓰고 KST(+9 h)로 바꿔 recv_time 에 넣는다(AIS 적재와 같은 축).
판정 시각(vsi_utc)은 ESI 문장의 hhmmss.sss 에 그 날짜를 붙여 다시 만든다 — manifest 값을 그대로 쓰지 않는다.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402
import schema as Q  # noqa: E402
from psycopg2.extras import Json, execute_values  # noqa: E402

from aisint.paths import generator_out  # noqa: E402
from aisint.vde.sentence import SentenceError  # noqa: E402
from aisint.vde.table import packet_row  # noqa: E402

TRUTH_DIR = ROOT / "output" / "datagen" / "truth_vde"
SITE = 1
# 정답지에 남길 열 — 조인 키 + 라벨 + 정답 전용. 정답 전용 열은 DB·feature 에 절대 들어가지 않는다.
KEY = ["mmsi", "frame", "vsi_slot", "leg"]
TRUTH_COLS = ["seq", "run_id", "scenario_id", "is_anomaly", "anomaly_types", "vessel_labels", "hold_reasons",
              "received", "lost_reason", "site_id", "frame", "vsi_time", "abs_slot", "vsi_slot", "leg", "lc",
              "function", "tdma_channel", "link_id", "mmsi", "destination_mmsi", "msg_types", "session_key",
              "station_role", "tx_lat", "tx_lon", "tx_antenna_m", "vsi_rssi", "vsi_snr"]
PAGE = 5000


def _iso(s: str) -> datetime:
    """'2020-03-31T00:00:12.345Z' → naive UTC datetime."""
    return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)


def _leg(v) -> str:
    v = str(v)
    return {"LOWER": "L", "UPPER": "U"}.get(v, v[:1].upper())


def _join(v):
    if isinstance(v, (list, tuple)):
        return "|".join(str(x) for x in v)
    return v


def _open(p: Path):
    return gzip.open(p, "rt", encoding="utf-8") if p.suffix == ".gz" else open(p, encoding="utf-8")


def read_manifest(path: Path, run: str) -> tuple[list[tuple], pd.DataFrame, dict]:
    """manifest → (DB 행 튜플들, 정답지 표, 통계)."""
    db_rows, truth = [], []
    st = {"lines": 0, "received_site1": 0, "other_site": 0, "not_received": 0, "bad_sentence": 0}
    with _open(path) as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            st["lines"] += 1
            t = {k: r.get(k) for k in TRUTH_COLS}
            t["leg"] = _leg(t["leg"]) if t["leg"] is not None else None
            for k in ("anomaly_types", "vessel_labels", "hold_reasons", "msg_types"):
                t[k] = _join(t[k] or [])
            truth.append(t)
            if r.get("site_id") != SITE:
                st["other_site"] += 1
                continue
            if not r.get("received"):
                st["not_received"] += 1
                continue
            recv_utc = _iso(r["vsi_time"])
            try:
                p = packet_row(r["nmea"], r.get("vsi_nmea"), recv_utc)
            except (SentenceError, ValueError) as e:
                st["bad_sentence"] += 1
                if st["bad_sentence"] <= 5:
                    print(f"  ! 문장 깨짐 seq={r.get('seq')}: {e}")
                continue
            st["received_site1"] += 1
            db_rows.append((recv_utc + timedelta(hours=9), p["vsi_utc"], SITE, f"{run}.vde", r["nmea"],
                            r.get("vsi_nmea"), "VTVDM", "VDE", p["leg"], p["physical_channel"], p["vsi_slot"],
                            p["lc_sent"], p["link_id"], p["abs_slot"], p["vsi_rssi"], p["vsi_snr"],
                            p["packet_hex"], p["crc_ok"], p["decode_error"], p["msg_types"], p["mmsi"],
                            p["dest_mmsi"], Json(p["messages"])))
    tr = pd.DataFrame(truth)
    if len(tr):
        tr["frame"] = pd.to_datetime(tr["frame"].str.replace("Z", "", regex=False))
        tr["vsi_time"] = pd.to_datetime(tr["vsi_time"].str.replace("Z", "", regex=False))
        tr["vsi_slot"] = tr["vsi_slot"].astype("Int64")
        tr["mmsi"] = tr["mmsi"].astype("int64")
    return db_rows, tr, st


def read_txlog(path: Path, run: str) -> list[tuple]:
    rows = []
    if not path.exists():
        return rows
    with _open(path) as fh:
        for line in fh:
            if line.strip():
                r = json.loads(line)
                rows.append((f"{run}.vde", int(r["station_mmsi"]), int(r["abs_slot"]),
                             _iso(r["utc"]) if r.get("utc") else None, _leg(r["leg"]), r.get("function"),
                             _join(r.get("msg_types") or []), r["packet_sha256"]))
    return rows


def read_gaps(path: Path, run: str) -> list[tuple]:
    """빠진 구간 — 원소 키 {station_mmsi, start_utc, end_utc} (ISO ms Z, start 포함·end 미포함. 코디네이터 고정 2026-11-06)."""
    if not path.exists():
        return []
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw.get("gaps", raw) if isinstance(raw, dict) else raw
    rows = []
    for g in items:
        missing = {"station_mmsi", "start_utc", "end_utc"} - set(g)
        if missing:
            raise ValueError(f"빠진 구간 키가 계약과 다르다: 없음 {sorted(missing)} · 받은 {sorted(g)}")
        st = g["station_mmsi"]
        rows.append((f"{run}.vde", None if st in (None, "", 0) else int(st), _iso(g["start_utc"]), _iso(g["end_utc"])))
    return rows


def load(run: str, gen: Path, force: bool) -> int:
    mf = gen / f"{run}.vde.manifest.jsonl.gz"
    if not mf.exists():
        mf = gen / f"{run}.vde.manifest.jsonl"
    if not mf.exists():
        print(f"✖ manifest 가 없다: {gen / (run + '.vde.manifest.jsonl.gz')}")
        return 1
    src = f"{run}.vde"
    conn = dbconf.connect()
    with conn, conn.cursor() as cur:
        cur.execute(Q.SET_LOCK_TIMEOUT)
        cur.execute(Q.CREATE_VDE)
        cur.execute(Q.SELECT_VDE_LOADED)
        loaded = {r[0] for r in cur.fetchall()}
        if src in loaded and not force:
            print(f"· {src} 는 이미 적재됨 — 다시 넣으려면 --force (그 벌 VDE 행만 지운다)")
            return 0
        if src in loaded:
            for q in Q.DELETE_VDE_RUN:
                cur.execute(q, (src,))
            print(f"  {src} 기존 VDE 행 삭제")
    print(f"▶ {run}: manifest 읽기 {mf.name}")
    db_rows, truth, st = read_manifest(mf, run)
    tx = read_txlog(gen / f"{run}.vde_shore_txlog.jsonl", run)
    gaps = read_gaps(gen / f"{run}.vde_shore_txlog_gaps.json", run)
    print(f"  manifest {st['lines']:,}줄 · site 1 수신 {st['received_site1']:,} · 유실 {st['not_received']:,}"
          f" · 다른 수신소 {st['other_site']:,} · 문장 깨짐 {st['bad_sentence']:,}")
    print(f"  송신 기록 {len(tx):,}행 · 빠진 구간 {len(gaps):,}개")
    with conn, conn.cursor() as cur:
        execute_values(cur, Q.INSERT_VDE, db_rows, page_size=PAGE)
        if tx:
            execute_values(cur, Q.INSERT_VDE_TXLOG, tx, page_size=PAGE)
        if gaps:
            execute_values(cur, Q.INSERT_VDE_GAPS, gaps)
    conn.close()
    TRUTH_DIR.mkdir(parents=True, exist_ok=True)
    truth.to_parquet(TRUTH_DIR / f"{run}.parquet", index=False)
    print(f"  DB 적재 {len(db_rows):,}행 → vde_messages · 정답지 {len(truth):,}행 → {TRUTH_DIR / (run + '.parquet')}")
    return 0 if st["bad_sentence"] == 0 else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--gen-dir", type=Path, default=None, help="생성기 out/ (기본: aisint.paths.generator_out)")
    ap.add_argument("--force", action="store_true", help="이미 적재된 벌이면 그 벌 VDE 행만 지우고 다시")
    a = ap.parse_args()
    gen = a.gen_dir or Path(generator_out())
    print(f"DB  {dbconf.describe()}")
    rc = 0
    for r in a.runs:
        rc = max(rc, load(r, gen, a.force))
    conn = dbconf.connect()
    with conn, conn.cursor() as cur:
        cur.execute(Q.SUMMARY_VDE)
        print("\n벌         행수    송신국   처음                    끝                      CRC실패 디코드실패")
        for s, n, m, a0, b0, c, d in cur.fetchall():
            print(f"{s:10s} {n:>8,} {m:>6,}   {a0}   {b0}   {c:>6} {d:>6}")
    conn.close()
    return rc


if __name__ == "__main__":
    sys.exit(main())
