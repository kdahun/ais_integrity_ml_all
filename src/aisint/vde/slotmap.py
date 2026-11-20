"""VDE-TER 슬롯맵 — (레그, 분 안 슬롯) → 논리 채널(LC) 번호·기능.

근거: ITU-R M.2092-2 §A4-4.12–4.14, 그림 25~28 (기본 배치) · IEC 63514 Annex A · 표 47/48(게시판의
물리 채널·LC 정의). 판정기는 송신 쪽이 문장에 적은 LC 를 믿지 않고 <b>여기서 슬롯으로 다시 계산</b>한다.

## 시간 구조 (§A4-4.1, 그림 23)

    프레임(1 분) = 2250 슬롯 · 헥스슬롯 = 6 슬롯 · TDMA 채널 k = 헥스슬롯 안 k 번째(0..5)
    TDMA 프레임 = 15 헥스슬롯 = 90 슬롯(2.4 s), 1 분에 25 개 · TDMA 슬롯 j = 채널별 순번(0..14)
    슬롯 = TDMA 프레임 × 90 + j × 6 + k

## LC 배치 규칙 (표 48 해석)

TDMA 채널 안에서 LC 정의를 적힌 순서대로 각자 duration 슬롯씩 놓고, 15 슬롯이 남으면 repeat=1 인
LC 들만 순서대로 되풀이한다. 그림 28 상향 TDMA 0 의 "BBSC 3 + RAC/ASC 번갈아"가 이 규칙으로
[BBSC 3, RAC 1 반복, ASC 1 반복] 세 정의가 된다. LC 번호는 게시판의 물리 채널 순서 → TDMA 채널
순서 → 정의 순서로 0 부터 — 기본 배치에서 하향 LC 0..11, 상향 LC 12..24.

## 기본 배치 (그림 27·28)

    하향 TDMA 0 : j 0..2 BBSC(LC0) · j 3..14 RAC(LC1)
    하향 TDMA k : j 0..13 DC · j 14 DSCH   (k=1..5 → LC 2/3 … 10/11)
    상향 TDMA 0 : j 0..2 BBSC(LC12) · 이어 RAC(LC13)·ASC(LC14) 번갈아 (j3 RAC, j4 ASC, …)
    상향 TDMA k : j 0..13 DC · j 14 DSCH   (k=1..5 → LC 15/16 … 23/24)
"""
from __future__ import annotations

from dataclasses import dataclass

SLOTS_PER_FRAME = 2250
SLOTS_PER_HEXSLOT = 6
TDMA_CHANNELS = 6
TDMA_SLOTS = 15
SLOTS_PER_TDMA_FRAME = 90
TDMA_FRAMES_PER_FRAME = 25

LOWER, UPPER = "L", "U"
# 물리 채널 번호(표 47) ↔ 레그. 기본 게시판은 하향 0, 상향 1. M.1084 채널 번호 1284/2284.
PC_NUMBER = {LOWER: 0, UPPER: 1}
CHANNEL_CODE = {LOWER: 1284, UPPER: 2284}
LEG_OF_PC = {v: k for k, v in PC_NUMBER.items()}


def position(slot: int) -> tuple[int, int, int]:
    """분 안 슬롯 → (TDMA 프레임 0..24, TDMA 채널 k 0..5, TDMA 슬롯 j 0..14)."""
    return slot // SLOTS_PER_TDMA_FRAME, slot % SLOTS_PER_HEXSLOT, (slot % SLOTS_PER_TDMA_FRAME) // SLOTS_PER_HEXSLOT


def slot_of(tdma_frame: int, k: int, j: int) -> int:
    return tdma_frame * SLOTS_PER_TDMA_FRAME + j * SLOTS_PER_HEXSLOT + k


@dataclass(frozen=True)
class Lc:
    number: int
    leg: str
    k: int                 # TDMA 채널
    function: str          # BBSC · RAC · ASC · DC · DSCH · RC
    slots: tuple[int, ...]  # TDMA 슬롯 j 들


def _expand(defs: list[tuple[str, bool, int]]) -> list[int]:
    """TDMA 채널 하나의 LC 정의 → j(0..14) 별 정의 순번. 미정의 칸은 -1."""
    out = [-1] * TDMA_SLOTS
    j = 0
    for i, (_, _, dur) in enumerate(defs):
        for _ in range(dur):
            if j >= TDMA_SLOTS:
                raise ValueError("LC 길이 합이 TDMA 프레임(15)을 넘는다")
            out[j] = i
            j += 1
    if any(rep for _, rep, _ in defs):
        while j < TDMA_SLOTS:
            for i, (_, rep, dur) in enumerate(defs):
                if not rep:
                    continue
                for _ in range(dur):
                    if j >= TDMA_SLOTS:
                        break
                    out[j] = i
                    j += 1
                if j >= TDMA_SLOTS:
                    break
    return out


class SlotMap:
    """게시판 물리 채널 정의(또는 기본 배치)에서 만든 슬롯맵."""

    def __init__(self, pcs: list[dict]):
        """pcs: `decode.decode_bb_body()['physicalChannels']` 모양 (pcNumber · lcs)."""
        self.lcs: list[Lc] = []
        # (leg, k, j) → LC 번호
        self._at: dict[tuple[str, int, int], int] = {}
        n = 0
        for pc in pcs:
            leg = LEG_OF_PC.get(pc["pcNumber"])
            if leg is None:
                raise ValueError(f"알 수 없는 물리 채널 번호: {pc['pcNumber']}")
            for k in range(TDMA_CHANNELS):
                defs = pc["lcs"][k]
                place = _expand(defs)
                for i, (fn, _, _) in enumerate(defs):
                    js = tuple(j for j in range(TDMA_SLOTS) if place[j] == i)
                    self.lcs.append(Lc(n + i, leg, k, fn, js))
                    for j in js:
                        self._at[(leg, k, j)] = n + i
                n += len(defs)
        # (leg, slot 0..2249) → (lc, function) 표를 미리 펼친다 — 행 수가 많아 조회가 잦다
        self._lc_of = {LOWER: [-1] * SLOTS_PER_FRAME, UPPER: [-1] * SLOTS_PER_FRAME}
        for leg in (LOWER, UPPER):
            for s in range(SLOTS_PER_FRAME):
                _, k, j = position(s)
                self._lc_of[leg][s] = self._at.get((leg, k, j), -1)

    def lc(self, leg: str, slot: int) -> int:
        return self._lc_of[leg][slot]

    def function(self, leg: str, slot: int) -> str | None:
        n = self._lc_of[leg][slot]
        return None if n < 0 else self.lcs[n].function

    def lc_info(self, number: int) -> Lc | None:
        return self.lcs[number] if 0 <= number < len(self.lcs) else None

    def lc_for(self, leg: str, k: int, function: str) -> Lc | None:
        for c in self.lcs:
            if c.leg == leg and c.k == k and c.function == function:
                return c
        return None

    def table(self):
        """(leg, slot) → lc·function 표 (pandas). 조인용."""
        import pandas as pd
        rows = []
        for leg in (LOWER, UPPER):
            for s in range(SLOTS_PER_FRAME):
                n = self._lc_of[leg][s]
                tf, k, j = position(s)
                rows.append((leg, s, n, None if n < 0 else self.lcs[n].function, tf, k, j))
        return pd.DataFrame(rows, columns=["leg", "vsi_slot", "map_lc", "function", "tdma_frame_in_min",
                                           "tdma_channel", "tdma_slot"])


def default_physical_channels(short_message_limit: int = 10) -> list[dict]:
    """기본 배치(그림 25~28) — 게시판 물리 채널 정의 모양으로."""
    lower = [[("BBSC", False, 3), ("RAC", False, 12)]] + \
            [[("DC", False, 14), ("DSCH", False, 1)] for _ in range(1, TDMA_CHANNELS)]
    upper = [[("BBSC", False, 3), ("RAC", True, 1), ("ASC", True, 1)]] + \
            [[("DC", False, 14), ("DSCH", False, 1)] for _ in range(1, TDMA_CHANNELS)]
    common = dict(bandwidthCode=2, txFlag=True, raSelectionInterval=0, shortMessageLimit=short_message_limit)
    return [dict(pcNumber=0, channelCode=1284, lcs=lower, **common),
            dict(pcNumber=1, channelCode=2284, lcs=upper, **common)]


def default_map() -> SlotMap:
    return SlotMap(default_physical_channels())
