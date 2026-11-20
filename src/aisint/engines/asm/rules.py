"""ASM(VDE-ASM) 위배 기준 6종 — ITU-R M.2092-2 Annex 3.

입력은 `data.load()` 가 만든 한 장의 표다. 각 규칙은 자기 코드의 양성 행 인덱스를
골라낸다 — AIS 쪽 `threat/rules.py` 와 같은 규약이라 채점·ML 코드를 그대로 쓴다.

## AIS 규칙과 결정적으로 다른 점 — 뺄셈이다

AIS 위협 규칙은 대부분 분포·문턱을 본다("이 배의 RSSI 표준편차가 작다"). ASM 은
<b>예고와 실제를 뺀다</b>. comm state 가 "다음 전송은 여기"라고 명시하고 그 자리에
실제로 왔는지 확인하면 끝이다. 추정이 아니라 계산이라 라벨이 정확하다.

그래서 문턱이 필요한 규칙이 하나도 없다 — 여섯 전부 결정적이다.

## 누적 참조 — 여기를 틀리면 전부 틀린다

AIS ITDMA 의 offset 은 전부 현재 슬롯 기준인데 MITDMA 는 <b>앞 increment 가
가리킨 슬롯이 다음 increment 의 기준</b>이다 (Table 20).

    SI1 → 현재 슬롯 + SI1        = 다음 전송
    SI2 → 그 자리   + SI2        = 그 다음      ← 현재 슬롯 기준이 아니다

`MitdmaCommState.resolve()` 를 그대로 옮긴 것이 `resolve_first()` 다.

## 관측자가 볼 수 있는 것만 쓴다

정답지의 `asm_announced_slot`·`asm_chain_id`·`asm_num_slots` 는 <b>쓰지 않는다</b>.
체인은 (mmsi, frame) 안의 block_id 로 재구성하고, 슬롯 수는 문장 길이에서 센다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# ── 규격 상수 (ITU-R M.2092-2 Annex 3) ──────────────────────────────
SLOTS_PER_FRAME = 2250
SI_MIN, SI_MAX = 20, 255          # Table 20 — 1~19 는 인코딩 금지 대역
MAX_BLOCKS = 15                   # Block ID 4비트(0~14)
MAX_SLOTS_PER_TX = 3              # A3-4.4.3.3
MAX_CHAIN_SLOTS = 1 + (MAX_BLOCKS - 1) * MAX_SLOTS_PER_TX      # 43
MOBILE_SLOT_BUDGET = 50           # A3-5.3 — 채널당 1분

CODES = [
    "ASM_INCREMENT_BAD",
    "ASM_PREDICT_MISMATCH",
    "ASM_CHAIN_OVERSIZE",
    "ASM_BUDGET_EXCEEDED",
    "ASM_QUIET_TIME_BAD",
    "ASM_SLOT_INTRUSION_AIS",
    # 2026-09-30 — AIS↔ASM 세기 불일치(S4). 판정은 threat.rules.spoof_asm_rssi
    # (거리 모델을 AIS 쪽과 공유한다). AIS 위치 표를 넘길 때만 돈다.
    "SPOOF_ASM_RSSI",
]

# 체인을 만드는 메시지. Msg 5(ACK)·7(기지국 예약 선언)은 comm state 가 없다
CHAIN_MSGS = (1, 3)

THRESHOLDS = {
    # 침묵시간 배수를 가르는 채널 부하 (A3-5.3.1 / Table 21)
    "quiet_load_low": 0.10,       # 이 미만이면 ×1
    "quiet_load_mid": 0.30,       # 이 미만이면 ×2, 이상이면 ×3
    # 관측 오차 여유 — VSI 시각은 1/100초까지만 실린다
    "quiet_tolerance_sec": 1.0,
}


def _empty(df: pd.DataFrame) -> pd.Series:
    return pd.Series(False, index=df.index)


# ── 누적 참조 해석 ──────────────────────────────────────────────────
def resolve_steps(d: pd.DataFrame) -> pd.DataFrame:
    """comm state 가 예고한 자리 <b>셋</b>을 누적 참조로 푼다 (Table 20).

        SI1 → 현재 슬롯 + SI1        = 다음 전송
        SI2 → 그 자리   + SI2        = 그 다음      ← 현재 슬롯 기준이 아니다
        SI3 → 또 그 자리 + SI3       = 그 다음

    셋을 다 푸는 이유는 <b>유실 때문</b>이다. 수신율이 53% 라 바로 다음 블록을
    못 들을 때가 많은데, 그때도 두 칸·세 칸 뒤를 예고가 짚어 준다 — MITDMA 가
    예고를 셋이나 싣는 이유가 그것이다. 하나만 쓰면 검출률이 그만큼 깎인다.

    주기 방송 모드(tbc=0 & ns1=0)는 SI1 이 SI2 의 상위 바이트가 되어 16비트
    간격 하나를 뜻한다 (A3-6.4.1 말미). 그때는 예고가 하나뿐이다.
    예고가 없는 자리(si=0)는 NaN.
    """
    cur = pd.to_numeric(d.vsi_slot, errors="coerce").astype("Float64")
    si1 = pd.to_numeric(d.si1, errors="coerce").astype("Float64")
    si2 = pd.to_numeric(d.si2, errors="coerce").astype("Float64")
    si3 = pd.to_numeric(d.si3, errors="coerce").astype("Float64")
    recurring = (d.tbc == 0) & (d.ns1 == 0)

    # <b>유효 대역(20~255)의 si 만 예고로 인정한다.</b> 1~19 는 인코딩 금지 대역이라
    # 수신기가 예고로 쓰지 않는다 — 그 자체가 INCREMENT_BAD 의 관측이고, 그걸로
    # 슬롯을 계산하면 MISMATCH 가 같은 체인을 두 번 헛짚는다(실측: 오탐 688건,
    # 정밀도 75% → 24%). si=0 은 "예고 없음"이라 전과 같이 제외된다.
    step1 = si1.where(~recurring, si1 * 256 + si2)
    ok1 = step1.where(recurring, si1.where(si1 >= SI_MIN))
    r1 = ((cur + step1) % SLOTS_PER_FRAME).where((step1 > 0) & ok1.notna())
    # 주기 모드에서는 SI2 가 독립 increment 가 아니므로 두 번째·세 번째가 없다.
    # 누적 참조라 r1 이 무효면 r2·r3 도 성립하지 않는다 (NaN 이 저절로 전파된다).
    r2 = ((r1 + si2) % SLOTS_PER_FRAME).where((si2 >= SI_MIN) & ~recurring)
    r3 = ((r2 + si3) % SLOTS_PER_FRAME).where((si3 >= SI_MIN) & ~recurring)
    return pd.DataFrame({"r1": r1, "r2": r2, "r3": r3}, index=d.index)


def _propagate_to_chain(d: pd.DataFrame, hit: pd.Series,
                        out: pd.Series) -> pd.Series:
    """체인 안에서 한 블록이라도 걸리면 그 체인 전체를 표시한다.

    정답지 라벨이 <b>체인 단위</b>로 붙기 때문이다 — 생성기는 위반을 배정할 때
    체인의 모든 블록에 같은 라벨을 단다(AsmTraffic 의 `labelsOf(active)`).
    블록 하나만 표시하면 검출률이 체인 길이만큼 나눠져 실제보다 낮게 나온다.
    """
    if not hit.any():
        return out
    bad = set(zip(d.loc[hit, "mmsi"], d.loc[hit, "chain"]))
    mark = pd.Series(list(zip(d.mmsi, d.chain)), index=d.index).isin(bad)
    out.loc[d.index[mark]] = True
    return out


# ── ① 금지 대역 increment ───────────────────────────────────────────
def increment_bad(df: pd.DataFrame) -> pd.Series:
    """slot increment 가 1~19 — 규격이 인코딩 자체를 금지한 대역이다 (Table 20).

    정상 장비에서는 절대 나오지 않으므로 문턱이 필요 없다. 주기 방송 모드에서는
    SI1 이 독립된 increment 가 아니라 16비트 값의 상위 바이트라 <b>제외</b>한다 —
    거기서 SI1=5 는 combined 1280+SI2 라는 뜻이라 합법이다.
    """
    out = _empty(df)
    d = df[df.msg_type.isin(CHAIN_MSGS) & df.si1.notna()]
    if d.empty:
        return out
    recurring = (d.tbc == 0) & (d.ns1 == 0)
    bad = pd.Series(False, index=d.index)
    for col in ("si1", "si2", "si3"):
        v = pd.to_numeric(d[col], errors="coerce")
        bad |= v.between(1, SI_MIN - 1)
    # 주기 모드에서는 SI1·SI2 가 한 값이라 각각을 대역으로 볼 수 없다
    bad &= ~recurring
    out.loc[d.index[bad.fillna(False)]] = True
    return out


# ── ② 예고 불일치 ──────────────────────────────────────────────────
def predict_mismatch(df: pd.DataFrame) -> pd.Series:
    """comm state 가 예고한 슬롯에 다음 전송이 오지 않는다.

    블록 k 의 예고 셋(r1·r2·r3)을 k+1·k+2·k+3 의 실제 슬롯과 맞춘다. 유실로
    바로 다음을 못 들었어도 두 칸·세 칸 뒤로 이어 볼 수 있다.

    가장 <b>가까운</b> 예고 하나만 쓴다. 여러 예고가 같은 블록을 가리킬 때
    전부 세면 한 번의 어긋남이 여러 건으로 부풀어 정밀도가 떨어진다.

    표시는 체인 전체다 — 정답지 라벨이 체인 단위이기 때문이다.
    """
    out = _empty(df)
    d = df[df.msg_type.isin(CHAIN_MSGS) & df.block_id.notna()]
    if d.empty:
        return out
    d = _with_chain_id(d)
    d = d[~_broken_chains(d)]                    # 감긴 체인은 대조가 정의되지 않는다
    if d.empty:
        return out
    d = pd.concat([d, resolve_steps(d)], axis=1)

    g = d.groupby(["mmsi", "chain"], sort=False)
    hit = pd.Series(False, index=d.index)
    decided = pd.Series(False, index=d.index)
    for n in (1, 2, 3):
        prev_block = g["block_id"].shift(n)
        prev_ann = g[f"r{n}"].shift(n)
        usable = (~decided) & ((d.block_id - prev_block) == n) & prev_ann.notna()
        hit |= usable & (prev_ann != d.vsi_slot)
        decided |= usable.fillna(False)

    return _propagate_to_chain(d, hit.fillna(False), out)


# ── 체인 재구성 ────────────────────────────────────────────────────
def _with_chain_id(d: pd.DataFrame) -> pd.DataFrame:
    """체인마다 번호를 매긴다 — 체인 = <b>(mmsi, frame)</b>.

    체인은 한 프레임 안에서 끝나야 하고(A3-4.5.7.2), 끝난 뒤에는 체인 슬롯 수
    이상을 쉬어야 하므로(A3-5.3.1) 한 국이 같은 프레임에 두 체인을 보낼 수 없다.
    생성 데이터에서도 1,712개 체인 전부가 (mmsi, frame) 하나에 정확히 대응한다.

    순서는 <b>block_id 로 매긴다. 시각이 아니다.</b> 생성기가 체인을 프레임
    경계에서 modulo 로 되감아, 체인의 17.3% 는 뒤 블록의 시각이 앞 블록보다
    이르다(블록 3이 블록 0보다 55초 먼저 오는 식). 시각순으로 정렬하면 그
    체인들이 조각나 검출률이 통째로 깎인다 — 실제로 그렇게 만들어 봤다.
    정답지의 `asm_chain_id` 는 누설이라 쓰지 않는다.
    """
    d = d.sort_values(["mmsi", "frame", "block_id"]).copy()
    d["chain"] = d.groupby(["mmsi", "frame"], sort=False).ngroup()
    return d


def _broken_chains(d: pd.DataFrame) -> pd.Series:
    """재조립이 깨진 체인 — 같은 Block ID 가 두 번 온다 (행별 bool).

    Block ID 는 4비트라 15블록을 넘는 위반 체인에서 감긴다. 그 체인은 어느 행이
    "진짜 블록 0"인지, k 번째 다음이 어느 행인지 <b>정의되지 않는다</b> — 수신기도
    재조립하지 못한다. 그래서 예고↔실제 대조(MISMATCH)와 첫 슬롯 판정(INTRUSION)은
    이 체인들을 건너뛴다. 그 체인들의 위반은 CHAIN_OVERSIZE·BUDGET_EXCEEDED 가
    자기 관측(중복 ID·슬롯 합)으로 잡는다.

    이걸 빼기 전에는 감긴 블록 0 이 MISMATCH 3,677건(정답 232)·INTRUSION 헛짚기를
    만들었다 — 정밀도 75%→6%, 53%→18% 로 무너졌었다.
    """
    n_rows = d.groupby(["mmsi", "chain"])["block_id"].transform("size")
    n_uniq = d.groupby(["mmsi", "chain"])["block_id"].transform("nunique")
    return n_rows > n_uniq


# ── ③ 체인 과다 ────────────────────────────────────────────────────
def chain_oversize(df: pd.DataFrame) -> pd.Series:
    """체인이 규격 상한을 넘는다 — 블록 15개 · 슬롯 43개 (A3-4.5.7.2 / Table 20).

    셋 중 하나면 양성이다.
      · 한 체인의 블록 수가 15를 넘는다
      · 한 체인의 슬롯 합이 43을 넘는다
      · 같은 Block ID 가 두 번 온다 (4비트라 15를 넘으면 감긴다)

    asm_v5 까지는 이 규칙이 0건이었다 — 생성기가 15블록으로 잘라 내보내며 라벨만
    남겨, 나가는 데이터가 규격 안에 있었다. 생성기 3ad21b8 이 실제로 방출하도록
    고쳐 asm_v6 부터 잡힌다. 경위는 docs/datagen/RESULTS.md §11.
    """
    out = _empty(df)
    d = df[df.msg_type.isin(CHAIN_MSGS) & df.block_id.notna()]
    if d.empty:
        return out
    d = _with_chain_id(d)

    stat = d.groupby(["mmsi", "chain"]).agg(
        n_blocks=("block_id", "nunique"), n_rows=("block_id", "size"),
        slot_sum=("num_slots", "sum"))
    over = stat[(stat.n_blocks > MAX_BLOCKS)
                | (stat.slot_sum > MAX_CHAIN_SLOTS)
                | (stat.n_rows > stat.n_blocks)]        # Block ID 중복 = 감김
    if over.empty:
        return out
    key = pd.MultiIndex.from_frame(d[["mmsi", "chain"]])
    out.loc[d.index[key.isin(over.index)]] = True
    return out


# ── ④ 슬롯 예산 초과 ───────────────────────────────────────────────
def budget_exceeded(df: pd.DataFrame) -> pd.Series:
    """한 이동국이 1분·채널당 50슬롯을 넘겨 쓴다 (A3-5.3).

    기지국(Msg 7)은 FATDMA 로 예약해 쓰는 것이라 이 예산의 대상이 아니다.
    ACK(Msg 5)은 상대가 잡아준 자리에 한 발 쏘는 것이라 함께 센다.
    """
    out = _empty(df)
    d = df[df.msg_type != 7]
    if d.empty:
        return out
    used = d.groupby(["mmsi", "frame", "channel"])["num_slots"].transform("sum")
    out.loc[d.index[used > MOBILE_SLOT_BUDGET]] = True
    return out


# ── ⑤ 침묵시간 위반 ────────────────────────────────────────────────
def quiet_time_bad(df: pd.DataFrame, thr: dict) -> pd.Series:
    """체인을 끝낸 뒤 지켜야 할 침묵 안에 또 쏜다 (A3-5.3.1).

    침묵 = 체인 슬롯 수 × 배수, 배수는 채널 부하가 정한다 (부하 <10% ×1,
    <30% ×2, 그 이상 ×3). <b>블록 사이가 아니라 체인 종료 후</b>다.

    기산점은 체인의 마지막 블록이 아니라 <b>그 프레임의 끝</b>이다. 체인은 한
    프레임 안에서 끝나야 하고(A3-4.5.7.2), 침묵은 그 전송 전체가 끝난 뒤부터
    센다 — 마지막 블록 시각에서 재면 체인이 프레임 앞쪽에서 끝났을 때 침묵을
    실제보다 길게 요구해 정상 송신을 위반으로 본다.

    표시는 <b>너무 일찍 시작한 쪽</b>, 즉 뒤 체인 전체다.

    ## 부하 정의 — 2026-11-18 수정 (사용자 결정, 지시서 A8 · 이 함수만 승인)

    배수를 정하는 "채널 부하"(A3-5.3.1 / Table 21 — 체인 송신 뒤 침묵은 체인 슬롯 수 × 채널 부하 배수 1·2·3)는
    <b>이 국이 체인을 계획하는 프레임 시작 시점에 이미 점유된 슬롯</b>으로 잰다 — 생성기
    `MemorySlotSpace.load()`(= 그 시점 대장 점유 슬롯 / (2250 × 2채널))와 같은 정의다. 프레임 시작 시점에 대장에
    올라 있는 것은 기지국 ASM 예약(Msg 7, FATDMA)뿐이라(선박 체인은 그 프레임 안에서 계획·점유되고 다음 프레임에
    풀린다), 관측자는 그 프레임에 들린 <b>Msg 7 행의 슬롯 수를 두 채널 합쳐 4,500 으로</b> 나눈다.

    전에는 체인 자기 (프레임, 채널)에서 ASM 이 실제로 쓴 슬롯 비율(예산 위반 국의 100~200 슬롯 체인까지 포함)로
    재서 관측 부하가 자주 10 % 를 넘었고 배수 ×2·×3 을 요구해, 정상 체인을 침묵 위반으로 봤다 — 학습 벌 ds_025 에서
    룰 오탐 74,265행의 99.8 % 가 ×1 이면 정상이었다(docs/datagen/2026-11-18-asm-retrain-A8-CHANGES.md).
    """
    out = _empty(df)
    d = df[df.msg_type.isin(CHAIN_MSGS) & df.block_id.notna()]
    if d.empty:
        return out
    d = _with_chain_id(d)

    # 채널 부하(프레임 시작 시점 점유 = 기지국 Msg 7 예약, 두 채널 합) → 침묵 배수
    resv = df[df.msg_type == 7].groupby("frame")["num_slots"].sum() / (SLOTS_PER_FRAME * 2)
    load = resv.reindex(d["frame"].unique(), fill_value=0.0)
    mult = pd.cut(load, [-np.inf, thr["quiet_load_low"], thr["quiet_load_mid"], np.inf],
                  labels=[1, 2, 3]).astype(int)

    ch = d.groupby(["mmsi", "chain"]).agg(
        frame=("frame", "first"), channel=("channel", "first"),
        start=("vsi_time", "min"), slots=("num_slots", "sum")).reset_index()
    ch["mult"] = ch["frame"].map(mult)
    ch["quiet_sec"] = ch.slots * ch["mult"].fillna(1).astype(int)
    # 침묵이 풀리는 시각 = 프레임 끝 + 침묵
    ch["free_at"] = (ch.frame + pd.Timedelta(minutes=1)
                     + pd.to_timedelta(ch.quiet_sec, unit="s"))

    ch = ch.sort_values(["mmsi", "start"])
    g = ch.groupby("mmsi", sort=False)
    too_soon = ch.start < (g["free_at"].shift(1)
                           - pd.Timedelta(seconds=thr["quiet_tolerance_sec"]))

    bad = ch[too_soon.fillna(False)]
    if bad.empty:
        return out
    keys = set(zip(bad.mmsi, bad.chain))
    hit = pd.Series(list(zip(d.mmsi, d.chain)), index=d.index).isin(keys)
    out.loc[d.index[hit]] = True
    return out


# ── ⑥ 선택 규칙 위반 (AIS 점유 슬롯 선택) ──────────────────────────
def slot_intrusion_ais(df: pd.DataFrame, ais_slots: pd.DataFrame | None) -> pd.Series:
    """AIS 가 쓰고 있는 (frame, slot) 을 골랐다 — 선택 규칙 1~5 위반.

    ⚠ 이름이 "침범"이지만 <b>물리적 충돌은 없다</b>. ASM1/ASM2 는 AIS1/AIS2 와
    다른 주파수다. 규격(A3-4.5.3)이 금지한 것은 "AIS 에서 Free 인 자리를 후보로
    삼으라"는 선택 규칙을 어긴 것이고, 관측자는 그것을 "AIS 가 점유한 자리에
    ASM 이 있다" 로 본다. 이름 재검토는 NEXT_SESSION ⑤-5 미결.

    체인의 <b>첫 슬롯</b>만 규칙을 어긴 자리다(이후 블록은 정상 간격으로
    따라간다). 그 첫 슬롯이 AIS 점유 자리면 체인 전체를 표시한다 — 정답지
    라벨이 체인 단위이기 때문이다. 첫 블록이 유실됐으면 판정하지 않는다.
    """
    out = _empty(df)
    if ais_slots is None or ais_slots.empty:
        return out
    d = df[df.msg_type.isin(CHAIN_MSGS) & df.block_id.notna()]
    if d.empty:
        return out
    d = _with_chain_id(d)
    d = d[~_broken_chains(d)]                    # 감긴 체인은 "첫 블록"이 정의되지 않는다
    if d.empty:
        return out

    busy = set(zip(ais_slots.frame, ais_slots.vsi_slot))
    first = d.block_id == 0
    hit = first & pd.Series(list(zip(d.frame, d.vsi_slot)), index=d.index).isin(busy)
    return _propagate_to_chain(d, hit.fillna(False), out)


# ── 전체 실행 ───────────────────────────────────────────────────────
def detect_all(df: pd.DataFrame, thr: dict | None = None,
               ais_slots: pd.DataFrame | None = None,
               ais: pd.DataFrame | None = None,
               ctx: dict | None = None) -> pd.DataFrame:
    """일곱 규칙을 돌려 코드별 bool 컬럼 한 장으로 돌려준다.

    ais·ctx(선택) — threat 판정 표와 rx_sites. 있으면 SPOOF_ASM_RSSI 를 판정한다.
    """
    t = {**THRESHOLDS, **(thr or {})}
    if ais is not None:
        from ..threat.rules import spoof_asm_rssi
        asm_rssi = spoof_asm_rssi(df, ais, ctx or {})
    else:
        asm_rssi = _empty(df)
    return pd.DataFrame({
        "SPOOF_ASM_RSSI":         asm_rssi,
        "ASM_INCREMENT_BAD":      increment_bad(df),
        "ASM_PREDICT_MISMATCH":   predict_mismatch(df),
        "ASM_CHAIN_OVERSIZE":     chain_oversize(df),
        "ASM_BUDGET_EXCEEDED":    budget_exceeded(df),
        "ASM_QUIET_TIME_BAD":     quiet_time_bad(df, t),
        "ASM_SLOT_INTRUSION_AIS": slot_intrusion_ais(df, ais_slots),
    }, index=df.index)
