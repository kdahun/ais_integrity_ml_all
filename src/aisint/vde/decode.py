"""VDE-TER 패킷 디코더 — ITU-R M.2092-2 Annex 4 표 35~51 · §A2-1.2.5 CRC-32.

관측자(수신소)가 받은 패킷 바이트 하나를 메시지 목록으로 푼다. 생성기
(`integrity_msg_generator` 의 `VdeMessageCodec`)와 <b>독립으로</b> 표만 보고 짰다 —
같은 코드를 옮겨 오면 생성기 결함이 판정기에도 그대로 들어가 서로를 검증하지 못한다.

    from aisint.vde.decode import decode_packet
    p = decode_packet(bytes.fromhex(hex_), link_id=11)
    p.crc_ok, p.messages[0]["type"]

## 패킷 모양 (§A4-4.6, 그림 24)

    [메시지 1][메시지 2]…[#81 패딩 …][CRC-32 4 B]       길이 = Link ID 가 정한 슬롯 용량

- 모든 메시지(#81 제외)는 Type 1 B + Length 2 B(메시지 전체 바이트, Type·Length 포함)로 시작한다.
- 다바이트 필드는 MSB 먼저(§A4-4.5).
- #81 은 1 B 패딩. 첫 #81 뒤는 전부 81 이어야 한다.

## 메시지 dict 의 키

필드 이름은 생성기 레코드 이름(camelCase)을 그대로 쓴다 — GUI 기록(`vde_gui_*.jsonl`)과
한 글자도 바꾸지 않고 대조하기 위해서다. 본문(payload)은 `payload_len`·`payload_hex` 둘로.
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ── Link ID → 슬롯당 패킷 바이트 (CRC 포함) — §A4-4.6, 표 8 (100 kHz 지상 링크) ──
PACKET_BYTES = {11: 54, 17: 234, 19: 702}
CRC_BYTES = 4

# ── CRC-32 (§A2-1.2.5) — 다항식 0x04C11DB7, 초기 0xFFFFFFFF, MSB 먼저, 반사·최종 XOR 없음 ──
_POLY = 0x04C11DB7
_TABLE = []
for _i in range(256):
    _c = _i << 24
    for _ in range(8):
        _c = ((_c << 1) ^ _POLY) if (_c & 0x80000000) else (_c << 1)
    _TABLE.append(_c & 0xFFFFFFFF)


def crc32(data: bytes) -> int:
    """MPEG-2 CRC-32. 검증 벡터 b"123456789" → 0x0376E6E7. 데이터+CRC 전체에 돌리면 0."""
    crc = 0xFFFFFFFF
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _TABLE[((crc >> 24) ^ b) & 0xFF]
    return crc


# ── 메시지 고정부 (표 36~51). (필드 이름, 바이트 수) 순서 그대로 ────────────
# 뒤에 본문이 붙는 메시지는 HAS_PAYLOAD 에 넣는다 (Length − 고정부 = 본문).
_FIELDS: dict[int, list[tuple[str, int]]] = {
    0: [("source", 4), ("maPriority", 1), ("raSelectionInterval", 2),            # 표 36 MAC, 12 B
        ("shortMessageLimit", 1), ("systemStatus", 1)],
    4: [("source", 4), ("destination", 4), ("lcTx", 1), ("lcRx", 1),             # 표 37 자원 할당, 17 B
        ("linkId", 1), ("tdmaFrameDelay", 1), ("sessionId", 1), ("cqi", 1)],
    13: [("source", 4), ("destination", 4), ("sessionId", 1), ("mask0", 2),      # 표 38 ACK/NACK, 21 B
         ("mask1", 2), ("mask2", 2), ("cqi", 1), ("acmEdn", 1), ("power", 1)],
    20: [("source", 4), ("controlStationId", 1), ("serviceCapability", 1),       # 표 42 게시판 시작, 12 B
         ("bbVersion", 2), ("numberOfFragments", 1)],
    21: [("source", 4), ("controlStationId", 1), ("bbVersion", 2),               # 표 45 게시판 이어짐, 11 B
         ("fragmentNumber", 1)],
    22: [("source", 4), ("controlStationId", 1), ("bbVersion", 2),               # 표 46 게시판 끝, 11 B
         ("fragmentNumber", 1)],
    74: [("source", 4), ("sessionId", 1), ("destination", 4),                    # 표 49 시작 조각, 15 B
         ("fragmentsInFrame", 1), ("fragmentNumber", 1), ("continueFlag", 1)],
    75: [("source", 4), ("sessionId", 1), ("destination", 4),                    # 표 50 이어짐 조각, 15 B
         ("fragmentsInFrame", 1), ("indexInFrame", 1), ("fragmentNumber", 1)],
    76: [("source", 4), ("sessionId", 1), ("destination", 4),                    # 표 51 끝 조각, 15 B
         ("fragmentsInFrame", 1), ("fragmentNumber", 1), ("continueFlag", 1)],
    90: [("originalSource", 4), ("nodeSource", 4), ("nodeDestination", 4),       # 표 39 자원 요청, 24 B
         ("originalDestination", 4), ("priority", 1), ("terminalCapabilities", 4)],
    92: [("source", 4), ("sessionId", 1), ("destination", 4),                    # 표 40 짧은 메시지(응답), 13 B
         ("retransmission", 1)],
    93: [("source", 4), ("sessionId", 1), ("destination", 4)],                   # 표 41 짧은 메시지(무응답), 12 B
}
HAS_PAYLOAD = {20, 21, 22, 74, 75, 76, 92, 93}
PADDING = 81
FIXED_LEN = {t: 3 + sum(n for _, n in f) for t, f in _FIELDS.items()}     # Type+Length 포함

# 메시지별 "송신 국"·"수신 국" 필드 — 판정이 한 이름으로 읽게 한다
SOURCE_FIELD = {t: ("originalSource" if t == 90 else "source") for t in _FIELDS}
DEST_FIELD = {0: None, 20: None, 21: None, 22: None, 90: "originalDestination",
              4: "destination", 13: "destination", 74: "destination", 75: "destination",
              76: "destination", 92: "destination", 93: "destination"}


class VdeDecodeError(ValueError):
    """패킷이 표대로 풀리지 않는다."""


@dataclass
class Packet:
    """패킷 하나의 디코드 결과."""
    link_id: int
    length: int
    crc_ok: bool
    messages: list[dict] = field(default_factory=list)
    error: str | None = None          # 디코드 실패 사유 (CRC 는 crc_ok 로 따로)

    @property
    def msg_types(self) -> list[int]:
        return [m["type"] for m in self.messages]

    @property
    def source(self) -> int | None:
        """첫 메시지의 송신 국(Source ID). 패킷 송신자 = 첫 메시지 송신자로 본다."""
        if not self.messages:
            return None
        m = self.messages[0]
        return m.get(SOURCE_FIELD[m["type"]])

    @property
    def destination(self) -> int | None:
        """첫 메시지의 수신 국. 방송·게시판은 0."""
        if not self.messages:
            return None
        m = self.messages[0]
        f = DEST_FIELD[m["type"]]
        return 0 if f is None else m.get(f)


def decode_message(buf: bytes, off: int) -> tuple[dict, int]:
    """buf[off] 에서 메시지 하나를 읽는다 → (dict, 차지한 바이트)."""
    if off >= len(buf):
        raise VdeDecodeError("메시지 자리가 비었다")
    t = buf[off]
    if t == PADDING:
        return {"type": PADDING}, 1
    if t not in _FIELDS:
        raise VdeDecodeError(f"알 수 없는 VDE 메시지 종류 #{t}")
    if off + 3 > len(buf):
        raise VdeDecodeError(f"#{t} Length 자리가 모자란다")
    length = int.from_bytes(buf[off + 1:off + 3], "big")
    fixed = FIXED_LEN[t]
    if length < fixed or off + length > len(buf):
        raise VdeDecodeError(f"#{t} Length {length} 이 잘못됐다 (고정부 {fixed})")
    if t not in HAS_PAYLOAD and length != fixed:
        raise VdeDecodeError(f"#{t} 는 고정 길이 {fixed} 인데 Length {length}")
    m: dict = {"type": t}
    p = off + 3
    for name, n in _FIELDS[t]:
        m[name] = int.from_bytes(buf[p:p + n], "big")
        p += n
    if t in HAS_PAYLOAD:
        body = buf[p:off + length]
        m["payload_len"] = len(body)
        m["payload_hex"] = body.hex()
    return m, length


def decode_packet(data: bytes, link_id: int | None = None) -> Packet:
    """패킷 바이트 → Packet. 디코드가 실패해도 예외 대신 `error` 에 사유를 담는다.

    link_id 를 주면 길이가 그 Link ID 의 슬롯 용량과 맞는지도 본다(안 맞으면 error).
    """
    n = len(data)
    crc_ok = n > CRC_BYTES and crc32(data) == 0
    pk = Packet(link_id=link_id if link_id is not None else -1, length=n, crc_ok=crc_ok)
    if link_id is not None and PACKET_BYTES.get(link_id) not in (None, n):
        pk.error = f"Link ID {link_id} 패킷 길이가 아니다: {n} B (표 8: {PACKET_BYTES[link_id]} B)"
        return pk
    end = n - CRC_BYTES
    pos = 0
    try:
        while pos < end:
            m, used = decode_message(data, pos)
            pos += used
            if m["type"] == PADDING:
                if any(b != PADDING for b in data[pos:end]):
                    raise VdeDecodeError("패딩 뒤에 다른 바이트")
                break
            pk.messages.append(m)
        if not pk.messages:
            raise VdeDecodeError("메시지가 없다")
    except VdeDecodeError as e:
        pk.error = str(e)
    return pk


# ════════════════════════════════════════════════════════════════════
# 게시판 본문 — 표 43 (+ 표 44 서비스 구역 · 표 47 물리 채널 · 표 48 LC 정의)
# ════════════════════════════════════════════════════════════════════
class _Bits:
    """MSB 먼저 비트 읽기 (§A4-4.5)."""

    def __init__(self, b: bytes):
        self.b, self.pos, self.limit = b, 0, len(b) * 8

    def get(self, n: int) -> int:
        if self.pos + n > self.limit:
            raise VdeDecodeError(f"비트가 모자란다: 필요 {n}, 남음 {self.limit - self.pos}")
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.b[self.pos >> 3] >> (7 - (self.pos & 7))) & 1)
            self.pos += 1
        return v

    def signed(self, n: int) -> int:
        v = self.get(n)
        return v - (1 << n) if v & (1 << (n - 1)) else v

    @property
    def remaining(self) -> int:
        return self.limit - self.pos


BB_HEAD_BYTES = 4 + 2 + 1 + 1          # 시작 시각 32 b · 유효 16 b · TDMA 프레임 크기 8 b · PC 수 8 b
BB_TAIL_BYTES = 1 + 9 + 6 + 64         # 프로토콜 버전 · 서비스 구역(표 44) · 인증서 지문 · 인증 시퀀스
TDMA_CHANNELS = 6
# LC 기능 코드 — 표 48 "LC function" 3 b
LC_FUNCTIONS = {0: "BBSC", 1: "RAC", 2: "ASC", 3: "DC", 4: "DSCH", 5: "RC"}


def pc_bytes(n_lc: int) -> int:
    """물리 채널 정의 하나의 바이트 수 — 표 47(40 b) + TDMA 채널 6개 LC 수(6×6 b) + LC 정의(12 b씩)
    + 표 48 패딩(LC 정의 수가 짝수면 4 b). 바이트 정렬된다."""
    bits = 40 + 6 * TDMA_CHANNELS + 12 * n_lc + (4 if n_lc % 2 == 0 else 0)
    return bits // 8


def bb_expected_size(body: bytes) -> int | None:
    """게시판 본문의 <b>채널 수·LC 수로 계산한 크기</b>(IEC 63514 9.3.1 ⑧). 계산할 만큼 바이트가
    없으면 None. 실제 본문 길이와 비교해 크기 불일치를 판정한다."""
    try:
        r = _Bits(body)
        r.get(32); r.get(16); r.get(8)
        n_pc = r.get(8)
        size = BB_HEAD_BYTES
        for _ in range(n_pc):
            start = r.pos
            r.get(40)
            counts = [r.get(6) for _ in range(TDMA_CHANNELS)]
            n = sum(counts)
            nb = pc_bytes(n)
            size += nb
            r.pos = start + nb * 8            # LC 정의를 건너뛴다(크기만 본다)
            if r.pos > r.limit:
                return None
        return size + BB_TAIL_BYTES
    except VdeDecodeError:
        return None


def decode_bb_body(body: bytes) -> dict:
    """게시판 본문 → dict. 실패하면 VdeDecodeError.

    반환: startTimeSec2000 · validityMinutes · tdmaFrameSize · physicalChannels(list) ·
    protocolVersions · serviceArea(dict) · trailing_bits(남은 비트 — 0 이 정상).
    physicalChannels 의 각 원소: pcNumber · channelCode · bandwidthCode · txFlag ·
    raSelectionInterval · shortMessageLimit · lcs(TDMA 채널 6개 × [(function, repeat, duration)]).
    """
    r = _Bits(body)
    out = {"startTimeSec2000": r.get(32), "validityMinutes": r.get(16), "tdmaFrameSize": r.get(8)}
    n_pc = r.get(8)
    pcs = []
    for _ in range(n_pc):
        pc = {"pcNumber": r.get(8), "channelCode": r.get(12)}
        r.get(1)
        pc["bandwidthCode"] = r.get(2)
        pc["txFlag"] = bool(r.get(1))
        pc["raSelectionInterval"] = r.get(9)
        pc["shortMessageLimit"] = r.get(7)
        counts = [r.get(6) for _ in range(TDMA_CHANNELS)]
        lcs = []
        for c in counts:
            lst = []
            for _ in range(c):
                f = r.get(3)
                rep = bool(r.get(1))
                dur = r.get(8)
                lst.append((LC_FUNCTIONS.get(f, f"?{f}"), rep, dur))
            lcs.append(lst)
        if sum(counts) % 2 == 0:
            r.get(4)
        pc["lcs"] = lcs
        pcs.append(pc)
    out["physicalChannels"] = pcs
    out["protocolVersions"] = r.get(8)
    out["serviceArea"] = {"neLon10min": r.signed(18), "neLat10min": r.signed(17),
                          "swLon10min": r.signed(18), "swLat10min": r.signed(17), "priority": r.get(2)}
    r.get(6 * 8)
    r.get(64 * 8)
    out["trailing_bits"] = r.remaining
    return out
