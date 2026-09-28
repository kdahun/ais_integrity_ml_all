#!/usr/bin/env python3
"""생성기 manifest → 메시지 종류별 시트로 나눈 엑셀 한 벌.

    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004
    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004 --mmsi 440142150 440300120
    ./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_004 --received-only

무엇을 위한 것인가
  "AIS 가 SOTDMA/ITDMA 보고 주기대로, ASM 이 MITDMA 대로 나가는가"를 사람이 직접
  대조하기 위한 것이다(2026-09-18 사용자 요청). 판정 결과가 아니라 한 선박의 송신을
  시간순으로 늘어놓은 표라, 엑셀에서 MMSI 하나를 필터 걸면 그 배의 사슬이 위에서
  아래로 읽힌다. 그래서 정렬은 (mmsi, vsi_time) 이다.

원천은 DB 가 아니라 manifest 다
  DB 는 수신소가 실제로 들은 행만 있어(수신율 ~64%) timeout 이 7→6→(유실)→4 로 보이면
  위반인지 못 들은 것인지 표만 봐서는 가를 수 없다. manifest 는 유실된 송신까지 전부
  있고 received 열로 갈린다. 정답지 라벨도 같은 행에 있다.

시트 나누기
  AIS_01 … AIS_23   msg_type 별. VDM(무선)·VDO(해안국 유선 사본)은 같은 시트에 두고
                    sentence_type 열로 가른다 — 같은 송신의 두 사본이라 나란히 봐야 한다.
  ASM_01 … ASM_07   !ABADM 의 ASM 메시지별. AIS 와 번호가 겹치므로 접두어로 구분한다.
  ASM_ALL           ASM 전부를 한 시트에 — 주소지정 체인(Msg 3)과 그 ACK(Msg 5)은 시트가
                    갈리는데, 한 배의 사슬을 시간순으로 읽으려면 섞여 있어야 한다.
  한 시트가 엑셀 한도(1,048,576행)를 넘으면 _a · _b … 로 쪼갠다 (ds_004 의 AIS_01 이
  1,043,966행이라 헤더까지 치면 걸린다).

열은 manifest 의 전 필드다. 앞쪽에 사슬을 읽을 때 늘 보는 열을 고정 순서로 두고,
나머지는 manifest 등장 순서를 따른다. 없는 값은 빈칸이다.

asm_comm_state(38비트 정수) 는 그대로는 못 읽으므로 바로 옆에 8개 필드(cs_tbc · cs_bid ·
cs_si1~3 · cs_ns1~3)와 누적 예고 슬롯 세 개(cs_pred1~3)를 풀어 둔다 — MITDMA 정합성은
cs_pred1/2/3 이 다음 세 블록의 vsi_slot 과, cs_ns1/2/3 이 그 블록의 asm_num_slots 과
같은가로 본다 (2026-09-21).

AIS 쪽 comm state 도 푼다 (2026-09-28 사용자 요청 — "AIS 메시지 comm state 다 풀어줘").
  manifest 의 slot_timeout·sub_message 는 생성기가 적어 준 값이라 sync 와 sub_message 의
  뜻(timeout 에 따라 슬롯 오프셋/UTC 시:분/슬롯 번호/수신국 수)이 없고 ITDMA 필드도 없다.
  그래서 nmea 원문의 19비트 comm state 를 직접 디코드해 slot_timeout 바로 옆에 둔다:
    ais_cs_kind      SOTDMA | ITDMA
    ais_cs_sync      0 UTC 직접 · 1 UTC 간접 · 2 기지국 · 3 다른 국
    ais_cs_timeout   SOTDMA slot time-out (7→0)
    ais_cs_sub_kind  timeout 0 → slot_offset · 1 → utc_hhmm · 2/4/6 → slot_number · 3/5/7 → received_stations
    ais_cs_sub       그 값 (utc_hhmm 은 "HH:MM")
    ais_cs_increment / ais_cs_slots / ais_cs_keep   ITDMA (Msg 3, 18/9 의 ITDMA 모드)
  Msg 15/16/20/22/23 은 페이로드 필드 전부를 dec_<필드> 열로 푼다 (Msg 20 은 offset/number/
  timeout/increment ×4 와 선언 슬롯 수 dec_declared_slots — 정상은 채널당 11).
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from collections import OrderedDict, defaultdict
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GEN_OUT = Path(r"C:\Develop\integrity_program\integrity_msg_generator\out")
OUT_DIR = ROOT / "output" / "datagen" / "xlsx"

EXCEL_MAX_ROWS = 1_048_576          # 헤더 포함 한도
CHUNK = EXCEL_MAX_ROWS - 1

# 사슬을 읽을 때 늘 보는 열 — 이 순서로 앞에 둔다. 나머지는 manifest 등장 순서.
FRONT = [
    "mmsi", "vsi_time", "frame", "vsi_slot", "channel", "sentence_type", "msg_type",
    "received", "slot_timeout", "sub_message",
    "ais_cs_kind", "ais_cs_sync", "ais_cs_timeout", "ais_cs_sub_kind", "ais_cs_sub",
    "ais_cs_increment", "ais_cs_slots", "ais_cs_keep", "ais_cs_from",
    "asm_chain_id", "asm_block_index", "asm_announced_slot", "asm_num_slots", "asm_comm_state",
    "peer_mmsi", "anomaly_types", "station_role", "link", "site_id",
]


def sheet_key(r: dict) -> str:
    prefix = "ASM" if r.get("link") == "ASM" else "AIS"
    return f"{prefix}_{int(r.get('msg_type') or 0):02d}"


def load(path: Path, mmsis: set[int] | None, received_only: bool):
    rows: dict[str, list] = defaultdict(list)
    order: "OrderedDict[str, None]" = OrderedDict()
    op = gzip.open if path.suffix == ".gz" else open
    n = kept = 0
    with op(path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            n += 1
            if mmsis and r.get("mmsi") not in mmsis:
                continue
            if received_only and not r.get("received"):
                continue
            for k in r:
                order.setdefault(k, None)
            rows[sheet_key(r)].append(r)
            if r.get("link") == "ASM":
                rows["ASM_ALL"].append(r)     # 종류를 섞어 한 배의 ASM 사슬을 시간순으로
            kept += 1
    return rows, list(order), n, kept


# ── AIS comm state (ITU-R M.1371 §3.3.7) — nmea 원문에서 직접 푼다 ─────────────────
AIS_CS_COLS = ["ais_cs_kind", "ais_cs_sync", "ais_cs_timeout", "ais_cs_sub_kind", "ais_cs_sub",
               "ais_cs_increment", "ais_cs_slots", "ais_cs_keep", "ais_cs_from"]
SOTDMA_TYPES = {1, 2, 4, 11}          # 19비트 SOTDMA 고정
ITDMA_TYPES = {3}                     # 19비트 ITDMA 고정
FLAG_TYPES = {9, 18}                  # comm state selector 비트로 갈림 (0 SOTDMA · 1 ITDMA)
DEC_TYPES = {15, 16, 20, 22, 23}      # 페이로드 필드 전부를 dec_* 로
SUB_KIND = {0: "slot_offset", 1: "utc_hhmm", 2: "slot_number", 3: "received_stations",
            4: "slot_number", 5: "received_stations", 6: "slot_number", 7: "received_stations"}


def _decode_nmea(nmea: str):
    """pyais 로 한 송신(다중 문장 포함)을 dict 로. 실패하면 None."""
    from pyais import decode
    try:
        parts = [x for x in nmea.split("\r\n") if x]
        return decode(*parts).asdict()
    except Exception:
        return None


def ais_comm_state(msg_type: int, d: dict | None):
    if not d or "radio" not in d or d["radio"] is None:
        return [None] * len(AIS_CS_COLS)
    r = int(d["radio"])
    if msg_type in SOTDMA_TYPES:
        itdma = False
    elif msg_type in ITDMA_TYPES:
        itdma = True
    elif msg_type in FLAG_TYPES:
        itdma = bool((r >> 19) & 0x1)          # Msg 9/18 은 20비트 — 맨 앞 1비트가 selector
        r &= 0x7FFFF
    else:
        return [None] * len(AIS_CS_COLS)
    sync = (r >> 17) & 0x3
    if itdma:
        inc, slots, keep = (r >> 4) & 0x1FFF, (r >> 1) & 0x7, r & 0x1
        return ["ITDMA", sync, None, None, None, inc, slots, keep, "nmea"]
    tmo, sub = (r >> 14) & 0x7, r & 0x3FFF
    kind = SUB_KIND[tmo]
    val = f"{(sub >> 9) & 0x1F:02d}:{(sub >> 2) & 0x3F:02d}" if tmo == 1 else sub
    return ["SOTDMA", sync, tmo, kind, val, None, None, None, "nmea"]


def ais_comm_state_from_manifest(msg_type: int, slot_timeout, sub_message):
    """nmea 가 없는 행(생성기는 유실된 선박 Msg 1/3/5 의 NMEA 를 만들지 않는다)은 manifest 의
    slot_timeout·sub_message 로 채운다. sync 는 알 수 없고, Msg 3 은 sub_message 가 increment 다."""
    if slot_timeout is None or slot_timeout != slot_timeout:
        return [None] * len(AIS_CS_COLS)
    tmo = int(slot_timeout)
    sub = None if sub_message is None or sub_message != sub_message else int(sub_message)
    if msg_type in ITDMA_TYPES:
        return ["ITDMA", None, None, None, None, sub, None, None, "manifest"]
    if msg_type in SOTDMA_TYPES:
        kind = SUB_KIND.get(tmo)
        val = (f"{(sub >> 9) & 0x1F:02d}:{(sub >> 2) & 0x3F:02d}" if (tmo == 1 and sub is not None) else sub)
        return ["SOTDMA", None, tmo, kind, val, None, None, None, "manifest"]
    return [None] * len(AIS_CS_COLS)


def _m20_declared(d: dict) -> int:
    """Msg 20 이 선언한 슬롯 수 — 블록마다 offset 부터 number 칸씩 increment 간격으로 프레임 끝까지."""
    n = 0
    for i in (1, 2, 3, 4):
        num, inc = d.get(f"number{i}") or 0, d.get(f"increment{i}") or 0
        if not num:
            continue
        base = d.get(f"offset{i}") or 0
        while base < 2250:
            n += num
            if not inc:
                break
            base += inc
    return n


def payload_fields(msg_type: int, d: dict | None) -> dict:
    """Msg 15/16/20/22/23 의 페이로드 필드를 dec_* 로."""
    if not d or msg_type not in DEC_TYPES:
        return {}
    out = {f"dec_{k}": v for k, v in d.items() if k not in ("msg_type", "repeat", "mmsi", "spare", "spare_1", "spare_2")}
    if msg_type == 20:
        out["dec_declared_slots"] = _m20_declared(d)
    return {k: (str(v) if isinstance(v, (bytes, bytearray)) else v) for k, v in out.items()}


# MITDMA comm state 38비트 (ITU-R M.2092-2 Annex 3 Table 20) — 생성기 MitdmaCommState 와 같은 배치.
#
#   비트  34   30   22    20   12    10    2     0
#         ├TBC─┼BID─┼SI1──┼NS1─┼SI2──┼NS2─┼SI3──┼NS3┤
#          4    4    8     2    8     2    8     2
#
#   TBC  남은 블록 수 (블록마다 1 감소, 마지막이 1)     BID  이 블록 번호 (= asm_block_index)
#   SIn  다음 n번째 전송까지 슬롯 간격 (20~255, 0=없음)  NSn  그 전송의 슬롯 수 (1~3)
#
# SI 는 <b>누적 참조</b>다 — 앞 SI 가 가리킨 슬롯이 다음 SI 의 기준이다 (AIS ITDMA 와 다르다).
# 그래서 예고 슬롯을 cs_pred1/2/3 로 미리 계산해 둔다: 다음 세 블록의 vsi_slot 과 같아야 한다.
# TBC=0 & NS1=0 은 주기 방송 모드 — SI1 이 SI2 의 상위 바이트(16비트 간격). 그 경우도 풀어 둔다.
CS_COLS = ["cs_tbc", "cs_bid", "cs_si1", "cs_ns1", "cs_si2", "cs_ns2", "cs_si3", "cs_ns3",
           "cs_pred1", "cs_pred2", "cs_pred3", "cs_mode"]


def decode_comm_state(v, cur_slot):
    if v is None or (isinstance(v, float) and v != v) or int(v) < 0:
        return [None] * len(CS_COLS)
    v = int(v)
    tbc, bid = (v >> 34) & 0xF, (v >> 30) & 0xF
    si1, ns1 = (v >> 22) & 0xFF, (v >> 20) & 0x3
    si2, ns2 = (v >> 12) & 0xFF, (v >> 10) & 0x3
    si3, ns3 = (v >> 2) & 0xFF, v & 0x3
    if tbc == 0 and ns1 == 0:                       # 주기 방송 모드 — 16비트 간격 하나
        gap = (si1 << 8) | si2
        pred1 = (int(cur_slot) + gap) % 2250 if cur_slot == cur_slot else None
        return [tbc, bid, si1, ns1, si2, ns2, si3, ns3, pred1, None, None, f"recurring(+{gap})"]
    preds, base = [], int(cur_slot) if cur_slot == cur_slot else None
    for si in (si1, si2, si3):
        if si == 0 or base is None:
            preds.append(None); continue
        base = (base + si) % 2250
        preds.append(base)
    return [tbc, bid, si1, ns1, si2, ns2, si3, ns3, *preds, "chain"]


def column_order(all_keys: list[str]) -> list[str]:
    front = [c for c in FRONT if c in all_keys]
    rest = [c for c in all_keys if c not in front]
    cols = front + rest
    if "asm_comm_state" in cols:                   # 풀어 쓴 열은 원본 바로 옆에
        i = cols.index("asm_comm_state") + 1
        cols = cols[:i] + CS_COLS + cols[i:]
    return cols


def to_frame(recs: list[dict], cols: list[str]) -> pd.DataFrame:
    df = pd.DataFrame.from_records(recs)
    if "msg_type" in df.columns and (df.get("link") == "AIS").any():
        types = df["msg_type"].fillna(0).astype(int)
        is_ais = df["link"] == "AIS"
        has_nmea = df["nmea"].notna() if "nmea" in df.columns else pd.Series(False, index=df.index)
        need = is_ais & types.isin(SOTDMA_TYPES | ITDMA_TYPES | FLAG_TYPES | DEC_TYPES) & has_nmea
        dec = {i: _decode_nmea(df.at[i, "nmea"]) for i in df.index[need]}
        cs = []
        for i in df.index:
            t = int(types[i])
            row = ais_comm_state(t, dec.get(i)) if need[i] else [None] * len(AIS_CS_COLS)
            if row[0] is None and is_ais[i] and t in (SOTDMA_TYPES | ITDMA_TYPES):
                row = ais_comm_state_from_manifest(t, df.at[i, "slot_timeout"] if "slot_timeout" in df else None,
                                                   df.at[i, "sub_message"] if "sub_message" in df else None)
            cs.append(row)
        df[AIS_CS_COLS] = pd.DataFrame(cs, index=df.index, columns=AIS_CS_COLS)
        if dec:
            extra = {i: payload_fields(int(types[i]), dec[i]) for i in dec}
            if any(extra.values()):
                ex = pd.DataFrame.from_dict(extra, orient="index")
                for c in ex.columns:
                    df[c] = ex[c]
    if "asm_comm_state" in df.columns:
        dec = [decode_comm_state(v, s) for v, s in zip(df["asm_comm_state"], df["vsi_slot"])]
        df[CS_COLS] = pd.DataFrame(dec, index=df.index, columns=CS_COLS)
    for c in cols:
        if c not in df.columns:
            df[c] = None
    tail = [c for c in df.columns if c not in cols]          # dec_* 처럼 시트마다 다른 열
    df = df[cols + sorted(tail)]
    # 리스트 값(anomaly_types · vessel_labels)은 엑셀에 못 들어간다 — '|' 로 잇는다
    for c in df.columns:
        if df[c].map(lambda v: isinstance(v, list)).any():
            df[c] = df[c].map(lambda v: "|".join(map(str, v)) if isinstance(v, list) else v)
    # 시각은 문자열 그대로 두되 정렬은 파싱해서 한다 — 엑셀이 밀리초를 잘라 먹지 않게
    key = pd.to_datetime(df["vsi_time"], errors="coerce") if "vsi_time" in df else None
    if key is not None:
        df = df.assign(_t=key).sort_values(["mmsi", "_t"], kind="mergesort").drop(columns="_t")
    return df.reset_index(drop=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_id", help="생성기 RUN_ID (예: ds_004)")
    ap.add_argument("--gen-dir", type=Path, default=GEN_OUT)
    ap.add_argument("--out", type=Path, default=None,
                    help=f"산출 파일 (기본 {OUT_DIR}/<run_id>.xlsx)")
    ap.add_argument("--mmsi", type=int, nargs="*", default=None,
                    help="이 MMSI 들만 (가벼운 파일로 먼저 볼 때)")
    ap.add_argument("--received-only", action="store_true",
                    help="수신된 행만 (기본은 유실 포함 — 사슬이 끊기지 않게)")
    a = ap.parse_args()

    path = a.gen_dir / f"{a.run_id}.manifest.jsonl.gz"
    if not path.exists():
        path = a.gen_dir / f"{a.run_id}.manifest.jsonl"
    if not path.exists():
        sys.exit(f"manifest 가 없다: {a.gen_dir}/{a.run_id}.manifest.jsonl[.gz]")

    tag = "" if not a.mmsi else "_" + "_".join(map(str, a.mmsi[:3])) + ("_etc" if len(a.mmsi) > 3 else "")
    tag += "_received" if a.received_only else ""
    out = a.out or (OUT_DIR / f"{a.run_id}{tag}.xlsx")
    out.parent.mkdir(parents=True, exist_ok=True)

    print(f"읽기  {path}")
    rows, keys, n, kept = load(path, set(a.mmsi) if a.mmsi else None, a.received_only)
    cols = column_order(keys)
    print(f"      {n:,}행 중 {kept:,}행 · 필드 {len(cols)}개 · 시트 {len(rows)}개")

    # 스트리밍으로 쓴다 (openpyxl write_only). pandas.to_excel 은 시트 전체를 메모리에
    # 만들었다가 마지막에 한 번에 저장하므로, 190만 행이면 17 GB 를 넘고 그동안 파일은
    # 0 바이트다 — 사용자가 그 빈 파일을 열어 "형식이 잘못됐다"는 오류를 봤다(2026-09-21).
    # 완성될 때까지는 .part 이름으로 쓰고 끝나면 바꾼다 — 최종 이름의 파일은 언제나 열린다.
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    part_path = out.with_name(out.name + ".part")
    wb = Workbook(write_only=True)
    try:
        for name in sorted(rows):
            df = to_frame(rows[name], cols)
            rows[name] = None                                 # 원본 dict 는 바로 놓는다
            n_parts = max(1, -(-len(df) // CHUNK))
            for j in range(n_parts):
                part = df.iloc[j * CHUNK:(j + 1) * CHUNK]
                sheet = name if n_parts == 1 else f"{name}_{chr(ord('a') + j)}"
                ws = wb.create_sheet(sheet)
                ws.freeze_panes = "A2"                                    # 헤더 고정
                ws.auto_filter.ref = f"A1:{get_column_letter(len(part.columns))}{len(part) + 1}"
                ws.append(list(part.columns))
                for rec in part.itertuples(index=False, name=None):
                    ws.append([None if (isinstance(v, float) and v != v) else v for v in rec])
                print(f"  {sheet:10s} {len(part):>9,}행", flush=True)
            del df
        wb.save(part_path)
    except BaseException:
        part_path.unlink(missing_ok=True)                     # 미완성 파일은 남기지 않는다
        raise
    part_path.replace(out)

    print(f"\n저장 {out}  ({out.stat().st_size / 2**20:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
