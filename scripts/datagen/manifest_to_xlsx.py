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
  한 시트가 엑셀 한도(1,048,576행)를 넘으면 _a · _b … 로 쪼갠다 (ds_004 의 AIS_01 이
  1,043,966행이라 헤더까지 치면 걸린다).

열은 manifest 의 전 필드다. 앞쪽에 사슬을 읽을 때 늘 보는 열을 고정 순서로 두고,
나머지는 manifest 등장 순서를 따른다. 없는 값은 빈칸이다.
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
            kept += 1
    return rows, list(order), n, kept


def column_order(all_keys: list[str]) -> list[str]:
    front = [c for c in FRONT if c in all_keys]
    rest = [c for c in all_keys if c not in front]
    return front + rest


def to_frame(recs: list[dict], cols: list[str]) -> pd.DataFrame:
    df = pd.DataFrame.from_records(recs)
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[cols]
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

    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        for name in sorted(rows):
            df = to_frame(rows[name], cols)
            parts = [df] if len(df) <= CHUNK else [df.iloc[i:i + CHUNK] for i in range(0, len(df), CHUNK)]
            for j, part in enumerate(parts):
                sheet = name if len(parts) == 1 else f"{name}_{chr(ord('a') + j)}"
                part.to_excel(xw, sheet_name=sheet, index=False)
                ws = xw.sheets[sheet]
                ws.freeze_panes = "A2"                       # 헤더 고정
                ws.auto_filter.ref = ws.dimensions            # 필터 버튼
                print(f"  {sheet:10s} {len(part):>9,}행")

    print(f"\n저장 {out}  ({out.stat().st_size / 2**20:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
