"""문장 한 쌍(VTVDM + VTESI) → 판정 표 한 행.

적재기와 시험이 같은 함수를 쓴다 — 디코드 결과가 DB 에 들어가는 모양과 시험이 보는 모양이 달라지면
시험이 DB 를 대변하지 못한다.

시각: ESI 의 hhmmss.sss(UTC) 에 날짜를 붙인다. 날짜는 수신 기록 시각(`recv_utc`)에서 가져오고,
자정을 넘긴 경우(ESI 가 수신 시각보다 12 시간 넘게 앞서거나 뒤처지면)를 하루 보정한다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from . import decode as D
from . import sentence as S
from .slotmap import SLOTS_PER_FRAME

COLUMNS = ["vsi_utc", "vsi_slot", "abs_slot", "leg", "physical_channel", "lc_sent", "link_id",
           "vsi_rssi", "vsi_snr", "packet_hex", "crc_ok", "decode_error", "msg_types", "mmsi", "dest_mmsi",
           "messages"]

_EPOCH = datetime(1970, 1, 1)


def esi_datetime(hhmmss: str, recv_utc: datetime) -> datetime:
    h, m, s = int(hhmmss[0:2]), int(hhmmss[2:4]), float(hhmmss[4:])
    t = datetime(recv_utc.year, recv_utc.month, recv_utc.day, h, m) + timedelta(seconds=s)
    if t - recv_utc > timedelta(hours=12):
        t -= timedelta(days=1)
    elif recv_utc - t > timedelta(hours=12):
        t += timedelta(days=1)
    return t


def packet_row(vdm: str, esi: str | None, recv_utc: datetime) -> dict:
    """문장 → 열 dict. 문장이 깨졌으면 SentenceError 를 그대로 올린다(적재기가 센다)."""
    v = S.parse_vdm(vdm)
    e = S.parse_esi(esi) if esi else None
    t = esi_datetime(e.hhmmss, recv_utc) if e else recv_utc
    minute = int((t.replace(second=0, microsecond=0) - _EPOCH).total_seconds() // 60)
    p = D.decode_packet(bytes.fromhex(v.packet_hex), v.link_id)
    return {
        "vsi_utc": t, "vsi_slot": v.slot, "abs_slot": minute * SLOTS_PER_FRAME + v.slot, "leg": v.leg,
        "physical_channel": v.physical_channel, "lc_sent": v.lc, "link_id": v.link_id,
        "vsi_rssi": e.rssi if e else None, "vsi_snr": e.snr if e else None,
        "packet_hex": v.packet_hex, "crc_ok": p.crc_ok, "decode_error": p.error,
        "msg_types": "|".join(str(x) for x in p.msg_types) or None,
        "mmsi": p.source, "dest_mmsi": p.destination, "messages": p.messages,
    }
