"""TEMP VDE 문장 파서 — <b>형식이 확정되면 이 파일만 바뀐다.</b>

생성기 `TempVdeSentenceFormatter` 가 내는 임시 문장(사용자가 최종 형식을 아직 정하지 않았다):

    !VTVDM,<레그 L/U>,<물리채널>,<슬롯>,<LC>,<Link ID>,<패킷 16진>*hh
    $VTESI,<hhmmss.sss>,<슬롯>,<RSSI>,<SNR>*hh

다른 모듈은 문장 문자열을 직접 쪼개지 말고 `parse_vdm`·`parse_esi` 만 부를 것 — 형식이 바뀌면
여기 두 함수만 고치면 되게 하려는 격리다. 체크섬은 NMEA 와 같은 XOR(`$`/`!` 와 `*` 사이).
"""
from __future__ import annotations

from dataclasses import dataclass


class SentenceError(ValueError):
    """문장이 TEMP 형식이 아니다."""


def checksum(body: str) -> str:
    c = 0
    for ch in body:
        c ^= ord(ch)
    return f"{c:02X}"


def _split(s: str, head: str) -> list[str]:
    s = s.strip()
    if not s or s[0] not in "!$":
        raise SentenceError(f"문장 시작 기호가 없다: {s[:20]!r}")
    if "*" not in s:
        raise SentenceError("체크섬이 없다")
    body, cs = s[1:].rsplit("*", 1)
    if checksum(body).upper() != cs.strip().upper():
        raise SentenceError(f"체크섬 불일치: {cs} ≠ {checksum(body)}")
    f = body.split(",")
    if f[0] != head:
        raise SentenceError(f"{head} 문장이 아니다: {f[0]}")
    return f


@dataclass(frozen=True)
class Vdm:
    leg: str              # "L" 하향 / "U" 상향
    physical_channel: int
    slot: int             # 분 안 슬롯 0..2249
    lc: int               # 송신 쪽이 적은 논리 채널 번호 (판정은 슬롯맵에서 다시 계산한다)
    link_id: int
    packet_hex: str


@dataclass(frozen=True)
class Esi:
    hhmmss: str           # "hhmmss.sss" (UTC)
    slot: int
    rssi: float | None
    snr: float | None


def parse_vdm(s: str) -> Vdm:
    f = _split(s, "VTVDM")
    if len(f) != 7:
        raise SentenceError(f"VTVDM 필드 수 {len(f)} ≠ 7")
    leg = f[1]
    if leg not in ("L", "U"):
        raise SentenceError(f"레그 값이 L/U 가 아니다: {leg}")
    return Vdm(leg, int(f[2]), int(f[3]), int(f[4]), int(f[5]), f[6].lower())


def _num(x: str) -> float | None:
    x = x.strip()
    return float(x) if x else None


def parse_esi(s: str) -> Esi:
    f = _split(s, "VTESI")
    if len(f) != 5:
        raise SentenceError(f"VTESI 필드 수 {len(f)} ≠ 5")
    return Esi(f[1], int(f[2]), _num(f[3]), _num(f[4]))
