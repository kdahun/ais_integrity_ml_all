#!/usr/bin/env python3
"""VDE 디코더·문장 파서·슬롯맵 시험 — 생성기 GUI 기록(`out/vde_gui_*.jsonl`)과 한 줄씩 대조.

    ./venv/Scripts/python.exe tests/vde/decode_check.py

GUI 기록 한 줄 = 생성기가 실제로 보낸 패킷 하나와 그 메시지 필드·임시 문장. 우리 디코더가
생성기 코드를 쓰지 않고 표만 보고 짰으므로, 둘이 100 % 같으면 양쪽이 표를 같게 읽은 것이다.

대조 항목: CRC · 패킷 길이 · 메시지 종류·필드(이름·값 전부) · VTVDM 의 레그/물리채널/슬롯/LC/
Link ID/16진 · VTESI 시각·슬롯 · 슬롯맵 LC·기능 = GUI 의 lc·lc_function · 게시판 본문 재조립·디코드
(기본 슬롯맵과 같은가 · 계산 크기 = 실제 크기).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.paths import generator_out  # noqa: E402
from aisint.vde import decode as D  # noqa: E402
from aisint.vde import sentence as S  # noqa: E402
from aisint.vde import slotmap as M  # noqa: E402

fails: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        fails.append(msg)


def main() -> int:
    # CRC 검증 벡터 (ITU-T H.222.0 Annex A)
    check(D.crc32(b"123456789") == 0x0376E6E7, "CRC 검증 벡터")
    files = sorted(Path(generator_out()).glob("vde_gui_*.jsonl"))
    if not files:
        print("GUI 기록이 없다 — 생성기 out/vde_gui_*.jsonl")
        return 1
    smap = M.default_map()
    n = 0
    bb: dict[tuple, dict] = {}
    for f in files:
        for ln, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            g = json.loads(line)
            where = f"{f.name}:{ln}"
            n += 1
            raw = bytes.fromhex(g["packet_hex"])
            p = D.decode_packet(raw, g["link_id"])
            check(p.crc_ok, f"{where} CRC")
            check(p.error is None, f"{where} 디코드 실패 {p.error}")
            check(p.length == g["packet_len"], f"{where} 길이")
            check(f"{D.crc32(raw[:-4]):08X}" == g["packet_crc"], f"{where} CRC 값")
            check(p.msg_types == g["msg_types"], f"{where} 종류 {p.msg_types} ≠ {g['msg_types']}")
            for mine, theirs in zip(p.messages, g["messages"]):
                check(mine == theirs, f"{where} 필드 {mine} ≠ {theirs}")
            check(p.source == g["src_mmsi"], f"{where} 송신 국 {p.source} ≠ {g['src_mmsi']}")
            check(p.destination == g["dst_mmsi"], f"{where} 수신 국 {p.destination} ≠ {g['dst_mmsi']}")
            vdm = S.parse_vdm(g["sentences"][0])
            esi = S.parse_esi(g["sentences"][1])
            leg = "L" if g["leg"] == "LOWER" else "U"
            check(vdm.leg == leg and vdm.physical_channel == g["physical_channel"] and vdm.slot == g["slot"]
                  and vdm.lc == g["lc"] and vdm.link_id == g["link_id"] and vdm.packet_hex == g["packet_hex"],
                  f"{where} VTVDM")
            # Java LocalDateTime.toString 은 0 밀리초를 생략한다("23:40:40") — 시각으로 풀어 비교
            u = datetime.fromisoformat(g["utc"])
            check(esi.slot == g["slot"] and esi.hhmmss == u.strftime("%H%M%S.") + f"{u.microsecond // 1000:03d}",
                  f"{where} VTESI {esi}")
            check(smap.lc(leg, g["slot"]) == g["lc"], f"{where} 슬롯맵 LC {smap.lc(leg, g['slot'])} ≠ {g['lc']}")
            check(smap.function(leg, g["slot"]) == g["lc_function"], f"{where} 슬롯맵 기능")
            tf, k, _ = M.position(g["slot"])
            check(k == g["tdma_channel"], f"{where} TDMA 채널")
            # 게시판 조각 모으기 (세션·레그 단위)
            for m in p.messages:
                if m["type"] in (20, 21, 22):
                    key = (f.name, g["session_key"], leg)
                    fr = 0 if m["type"] == 20 else m["fragmentNumber"]
                    bb.setdefault(key, {})[fr] = (m, bytes.fromhex(m["payload_hex"]))
    nbb = 0
    for key, parts in bb.items():
        n_frag = parts[0][0]["numberOfFragments"] if 0 in parts else None
        check(n_frag == len(parts), f"게시판 {key} 조각 수 {len(parts)} ≠ {n_frag}")
        body = b"".join(parts[i][1] for i in sorted(parts))
        info = D.decode_bb_body(body)
        check(info["trailing_bits"] == 0, f"게시판 {key} 남는 비트")
        check(D.bb_expected_size(body) == len(body), f"게시판 {key} 크기 {D.bb_expected_size(body)} ≠ {len(body)}")
        sm = M.SlotMap(info["physicalChannels"])
        same = all(sm.lc(l, s) == smap.lc(l, s) and sm.function(l, s) == smap.function(l, s)
                   for l in "LU" for s in range(M.SLOTS_PER_FRAME))
        check(same, f"게시판 {key} 슬롯맵이 기본 배치와 다르다")
        nbb += 1
    print(f"패킷 {n:,}줄 · 게시판 {nbb}건 대조 — 실패 {len(fails)}")
    for x in fails[:30]:
        print("  ✗", x)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
