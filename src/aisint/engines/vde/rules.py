"""VDE-TER 위배 기준 5코드 — ITU-R M.2092-2 Annex 4 · IEC 63514 CDV.

기준표 원본은 생성기 `docs/refactor/2026-11-06-vde-violation-layer-spec-B.md` §3 (사용자·부장님 확정).
입력은 `data.load()` 가 만든 표 한 장 — 행 하나 = site 1 이 받은 VDE 패킷 하나(슬롯 하나).

    from aisint.engines.vde import rules
    out = rules.detect_all(df, ctx)     # 코드 bool · 코드_kind · 코드_hold 열

## 다섯 코드와 종류

| 코드 | 종류 | 한 줄 |
|---|---|---|
| VDE_NO_ALLOC | START · REJECTED | 할당(#4) 없이 데이터 조각(#74/75/76) |
| VDE_RR_FLOOD | INTERVAL · COUNT | 자원 요청(#90)을 7 s 안에 다시 · 무응답에 5번 이상 |
| VDE_SLOT_MISUSE | BBSC · RAC · ASC · DC · DSCH · DC_AS_RAC | 칸 기능에 안 맞는 송신 국·메시지 |
| VDE_BB_INVALID | EXPIRED · STALE · SIZE | 게시판(#20~22) 만료 · 60 분 넘은 시작 · 크기 불일치 |
| VDE_SHORE_SPOOF | UNKNOWN_ID · OUT_OF_RANGE · RSSI · TXLOG | 해안국 전용 메시지의 송신 국 신원·물리 대조 |

## 정상으로 두는 예외 셋 (부장님)

- 연속 전송: #76 continue=1 → DSCH #13+#4 → 다음 TDMA 프레임 — #90 이 없어도 #4 가 있으니 정상.
- 빈 DC = RAC: #4 가 가리키지 않는 DC 의 선박 #90·#92 는 RAC 로 본다 (IEC 9.3.4).
- 정당한 재시도: 무응답 → 7 s 이상 간격, 한 목적지에 #90 최대 4번 (IEC 9.3.5.3).

## 보류(hold) — 판정하지 않는 행

관측자가 못 들은 것 때문에 위반처럼 보이는 행은 판정하지 않고 `<코드>_hold` 에 사유를 적는다
(채점·학습에서 해당 코드만 뺀다 — CLAUDE.md 불변 규칙). 사유:

- ALLOC_UNHEARD: #4 는 못 들었지만 그 세션이 있었다는 다른 증거(같은 쌍의 #90 뒤 상대 #13,
  이전 프레임 continue=1)가 있다.
- TXLOG_GAP: 해안국 송신 기록이 빠진 구간이라 기록 대조를 못 한다.
- BB_START_UNHEARD / BB_FRAGMENT_UNHEARD: 게시판 #20 을 못 들어 시작 시각을 모른다 / 조각이 빠져 크기를 못 잰다.

## 관측자가 볼 수 있는 것만 쓴다

정답지 열(`station_role`·`tx_lat/lon`·`tx_antenna_m`·`anomaly_types`·`hold_reasons`·`session_key`·
`scenario_id`)은 이 모듈에 들어오지 않는다. 송신 국 = 패킷 첫 메시지의 Source ID(#90 은 Original
source). 칸 기능은 문장의 LC 가 아니라 슬롯맵으로 다시 계산한다.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict

import numpy as np
import pandas as pd

from ...vde import slotmap as M

CODES = ["VDE_NO_ALLOC", "VDE_RR_FLOOD", "VDE_SLOT_MISUSE", "VDE_BB_INVALID", "VDE_SHORE_SPOOF"]
KINDS = {
    "VDE_NO_ALLOC": ["START", "REJECTED"],
    "VDE_RR_FLOOD": ["INTERVAL", "COUNT"],
    "VDE_SLOT_MISUSE": ["BBSC", "RAC", "ASC", "DC", "DSCH", "DC_AS_RAC"],
    "VDE_BB_INVALID": ["EXPIRED", "STALE", "SIZE"],
    "VDE_SHORE_SPOOF": ["UNKNOWN_ID", "OUT_OF_RANGE", "RSSI", "TXLOG"],
}

FRAGMENTS = {74, 75, 76}
BB_MSGS = {20, 21, 22}
NO_RESOURCE = 255                       # 표 37 — LC Tx/Rx 255 = 자원 없음

# 칸 기능별 허용 메시지 (M.2092-2 A4-4.8.1~4.8.5 · 기준표 §3 정상 규칙)
ALLOWED = {
    "BBSC": BB_MSGS,                    # A4-4.8.1 해안국 #20/21/22 만
    "RAC": {90, 92, 93, 13},            # A4-4.8.2 선박 #90·#92·#93·#13
    "ASC": {90, 4, 0, 92, 93, 13},      # A4-4.8.3 해안국 #90·#4·#0·#92·#93·#13
    "DSCH": {13, 4},                    # A4-4.8.5 그 세션 상대국 #13·재할당 #4
}
DC_AS_RAC_MSGS = {90, 92}               # IEC 9.3.4 — 빈 DC 에서 RAC 처럼 써도 되는 것

THRESHOLDS = {
    # IEC 63514 9.3.5.3 — 무응답이면 7 s 기다려 재시도, 재시도 최대 3회(→ 한 목적지 #90 최대 4번)
    "rr_retry_wait_s": 7.0,
    "rr_max_requests": 4,
    # 재시도 사슬이 끊겼다고 보는 공백. 표준 숫자가 아니라 사슬 정의(가정 — 생성기 ASSUMED_REQUEST_CHAIN_GAP_SEC
    # 30 s 와 같다): 정당한 재시도는 7 s 남짓 간격이라 이보다 짧다. 응답(#4·#13)이 오면 사슬은 바로 끊긴다.
    "rr_chain_gap_s": 30.0,
    # VSI 시각 해상도(1 ms) — 경계 비교 여유
    "time_tol_s": 0.005,
    # IEC 63514 9.3.4 · 9.3.5.3 — #4 한 건의 유효 TDMA 프레임 수(조각 유효 [F+d, F+d+n−1] · RAC 금지 [F+1, F+n])
    "dc_reserved_tdma_broadcast": 1,
    "dc_reserved_tdma_addressed": 4,
    # IEC 63514 9.3.1 ③ — 게시판 시작 시각이 수신 60 분 이내
    "bb_stale_min": 60.0,
    # 할당 없는 조각 앞 이 시간 안에 같은 목적지 #90 이 있었으면 "요청은 했다"(REJECTED), 없으면 START.
    # 표준 숫자 없음 — 가정(생성기 VdeRules.ASSUMED_REQUEST_LOOKBACK_SEC 과 같은 30 s, 재시도 사슬 공백과 같다).
    "request_lookback_s": 30.0,
    # 전파 수평선 4.12(√h₁+√h₂) km — 4/3 유효 지구 반경 (ITU-R P.834). 안테나 높이는 화이트리스트에
    # 없어 가정값이다 — 생성기 설정(vde-layer.properties antenna.shore-m 120 · receiver-m 40)과 같게 둔다.
    # 이 높이로 수평선 71 km: 울산 53 km·통영 63 km 는 안, 관할 밖 국(포항 107 km~)은 전부 밖.
    "horizon_k": 4.12,
    "shore_antenna_m": 120.0,
    "site_antenna_m": 40.0,
    # SHORE_SPOOF:RSSI — 표준 숫자가 없어 학습 8벌의 진짜 국 송신(txlog 확인분) 잔차 분포로 정한다
    # (scripts/datagen/vde_rssi_thr.py → output/datagen/vde/rssi_thr.json: 국별 p99.9, 없는 국은 합친 p99.9).
    # 아래 기본값은 그 파일이 없을 때의 자리값이다.
    "spoof_rssi_db": 30.0,
    "spoof_rssi_db_by_station": None,
}


def _mmsi_is_shore(m) -> np.ndarray:
    """해안국형 ID — 00MIDxxxx (정수로 1천만 미만). 선박 MMSI 는 MIDxxxxxx(9자리)."""
    m = pd.to_numeric(pd.Series(m), errors="coerce")
    return ((m > 0) & (m < 10_000_000)).to_numpy()


def horizon_km(h1: float, h2: float, k: float = 4.12) -> float:
    return k * (np.sqrt(h1) + np.sqrt(h2))


def prepare(df: pd.DataFrame, smap: M.SlotMap | None = None) -> pd.DataFrame:
    """판정 공통 열 — 칸 기능·LC·TDMA 프레임·송신 국 종류."""
    smap = smap or M.default_map()
    d = df.copy()
    d["vsi_time"] = pd.to_datetime(d["vsi_time"])
    tab = smap.table()[["leg", "vsi_slot", "map_lc", "function", "tdma_channel"]]
    d = d.drop(columns=[c for c in ("map_lc", "function", "tdma_channel") if c in d.columns])
    d["vsi_slot"] = d["vsi_slot"].astype(int)
    d = d.reset_index().merge(tab, on=["leg", "vsi_slot"], how="left").set_index("index")
    d.index.name = None
    d = d.loc[df.index]
    d["abs_slot"] = d["abs_slot"].astype("int64")
    d["tdma_abs"] = d["abs_slot"] // M.SLOTS_PER_TDMA_FRAME
    d["is_shore_id"] = _mmsi_is_shore(d["mmsi"])
    d["t_s"] = d["abs_slot"] * (60.0 / M.SLOTS_PER_FRAME)       # 절대 초 (슬롯 시각)
    d["types"] = d["messages"].map(lambda ms: frozenset(m["type"] for m in ms) if isinstance(ms, list) else frozenset())
    return d


# ════════════════════════════════════════════════════════════════════
# 할당 장부 — 받은 #4 전부
# ════════════════════════════════════════════════════════════════════
def _allocations(d: pd.DataFrame) -> pd.DataFrame:
    """들린 #4 를 펼친다 — 할당 TDMA 프레임 = #4 가 실린 TDMA 프레임 + delay (표 37 필드 6)."""
    rows = []
    for idx, tf, ms in zip(d.index, d.tdma_abs.to_numpy(), d.messages):
        if not isinstance(ms, list):
            continue
        for m in ms:
            if m["type"] != 4:
                continue
            rej = m["lcTx"] == NO_RESOURCE or m["lcRx"] == NO_RESOURCE
            rows.append((idx, int(tf), int(tf) + int(m["tdmaFrameDelay"]), int(m["lcTx"]), int(m["lcRx"]),
                         int(m["source"]), int(m["destination"]), rej))
    return pd.DataFrame(rows, columns=["row", "tf4", "alloc_tf", "lc_tx", "lc_rx", "src", "dst", "rejected"])


# ════════════════════════════════════════════════════════════════════
# VDE_NO_ALLOC · VDE_SLOT_MISUSE:DC/DSCH/DC_AS_RAC — DC·DSCH 판정을 한 번에
# ════════════════════════════════════════════════════════════════════
def alloc_frames(dst: int, t: dict) -> int:
    """#4 한 건이 유효한 TDMA 프레임 수 — 주소 지정 4 · 방송 1 (IEC 63514 9.3.5.3 · 9.3.4)."""
    return int(t["dc_reserved_tdma_broadcast"] if dst == 0 else t["dc_reserved_tdma_addressed"])


def data_channel_rules(d: pd.DataFrame, t: dict, smap: M.SlotMap) -> dict:
    """DC 의 조각·DSCH·빈 DC 를 할당 장부(들린 #4)와 맞춘다.

    #4 한 건(실린 TDMA 프레임 F, delay d, 유효 n = 주소 4 · 방송 1):
      조각 유효 구간 [F+d, F+d+n−1] (IEC 9.3.5.3 + 표 37 주) — 그 LC Tx(DC)·LC Rx(DSCH) 를 그 쌍이 쓴다.
      RAC 금지 구간 [F+1, F+n] (IEC 9.3.4) — 그 DC 를 RAC 로 쓰면 안 된다.

    조각 행(DC 칸의 #74/75/76) 판정 순서:
      ① 그 TDMA 프레임·LC 를 유효 구간으로 덮는 #4 가 있고 쌍이 맞으면 정상.
      ② 덮는 #4 가 있는데 다른 쌍뿐이면 SLOT_MISUSE:DC (할당 안 받은 국이 조각).
      ③ 덮는 #4 가 없다 —
         같은 쌍의 거절 #4(LC 255)가 30 s 안에 있었다 → NO_ALLOC:REJECTED.
         상대가 그 프레임 DSCH 에 #13 을 냈거나 같은 쌍이 직전 1~3 프레임에 continue=1 이었다
         (세션이 실제로 열려 있었다 — #4 만 못 들은 것) → 보류 ALLOC_UNHEARD.
         조각 송신 국이 같은 목적지로 30 s 안에 #90 을 냈다(요청했으나 할당 없음·무응답) → NO_ALLOC:REJECTED.
         아무것도 없다(요청 없이 시작) → NO_ALLOC:START.
    """
    n = len(d)
    idx = d.index
    na = {"no_alloc": pd.Series(False, index=idx), "no_alloc_kind": pd.Series(None, index=idx, dtype=object),
          "no_alloc_hold": pd.Series(None, index=idx, dtype=object),
          "misuse": pd.Series(False, index=idx), "misuse_kind": pd.Series(None, index=idx, dtype=object),
          "misuse_hold": pd.Series(None, index=idx, dtype=object)}
    if n == 0:
        return na
    al = _allocations(d)
    tdma_s = 60.0 / M.TDMA_FRAMES_PER_FRAME            # 2.4 s
    by_dc: dict[tuple, set] = defaultdict(set)          # (TDMA 프레임, DC LC) → 쌍들 (조각 유효 구간)
    by_dsch: dict[tuple, set] = defaultdict(set)        # (TDMA 프레임, DSCH LC) → 쌍들
    rac_block: dict[tuple, bool] = {}                   # (TDMA 프레임, DC LC) → RAC 금지
    rej_t: dict[frozenset, list] = defaultdict(list)    # 쌍 → 거절 #4 시각(초)
    for r in al.itertuples(index=False):
        pair = frozenset((r.src, r.dst))
        if r.rejected:
            rej_t[pair].append(r.tf4 * tdma_s)
            continue
        nf = alloc_frames(r.dst, t)
        for f in range(r.alloc_tf, r.alloc_tf + nf):
            by_dc[(f, r.lc_tx)].add(pair)
            by_dsch[(f, r.lc_rx)].add(pair)
        for f in range(r.tf4 + 1, r.tf4 + nf + 1):
            rac_block[(f, r.lc_tx)] = True
    req_t: dict[tuple, list] = defaultdict(list)        # (요청 국, 목적지) → #90 시각(초)
    dsch_ack: dict[tuple, set] = defaultdict(set)       # (TDMA 프레임, k) → #13 쌍
    cont: dict[tuple, int] = {}
    frag_rows = []
    for row in d.itertuples():
        ms = row.messages
        if not isinstance(ms, list):
            continue
        for m in ms:
            if m["type"] == 90:
                req_t[(int(m["originalSource"]), int(m["originalDestination"]))].append(row.t_s)
            elif m["type"] == 13 and row.function == "DSCH":
                dsch_ack[(row.tdma_abs, row.tdma_channel)].add(frozenset((m["source"], m["destination"])))
        fr = [m for m in ms if m["type"] in FRAGMENTS]
        if fr:
            src, dst = int(fr[0]["source"]), int(fr[0]["destination"])
            pair = frozenset((src, dst))
            c = max(int(m.get("continueFlag", 0)) for m in fr)
            key = (pair, row.tdma_abs)
            cont[key] = max(cont.get(key, 0), c)
            frag_rows.append((row.Index, row.function, row.map_lc, row.tdma_abs, row.tdma_channel, pair, src, dst,
                              row.t_s))
    for v in list(rej_t.values()) + list(req_t.values()):
        v.sort()
    look = float(t["request_lookback_s"])

    def recent(lst, ts):
        if not lst:
            return False
        i = np.searchsorted(lst, ts, side="right")
        return i > 0 and ts - lst[i - 1] <= look

    for ridx, fn, lc, tf, k, pair, src, dst, ts in frag_rows:
        if fn != "DC":
            continue            # DC 밖 조각은 칸 규칙(slot_rules·DSCH)이 본다
        pairs = by_dc.get((tf, lc))
        if pairs:
            if pair not in pairs:
                na["misuse"].at[ridx] = True
                na["misuse_kind"].at[ridx] = "DC"
            continue
        if recent(rej_t.get(pair, []), ts):
            na["no_alloc"].at[ridx] = True
            na["no_alloc_kind"].at[ridx] = "REJECTED"
            continue
        acked = pair in dsch_ack.get((tf, k), ())
        cont_prev = any(cont.get((pair, tf - q), 0) == 1 for q in (1, 2, 3))
        if acked or cont_prev:
            na["no_alloc_hold"].at[ridx] = "ALLOC_UNHEARD"
            continue
        na["no_alloc"].at[ridx] = True
        na["no_alloc_kind"].at[ridx] = "REJECTED" if recent(req_t.get((src, dst), []), ts) else "START"

    # ── DC 의 조각 아닌 송신 · DSCH ─────────────────────────────────
    frag_pair_at: dict[tuple, set] = defaultdict(set)   # (TDMA 프레임, k) → 그 DC 조각 쌍
    for ridx, fn, lc, tf, k, pair, *_ in frag_rows:
        if fn == "DC":
            frag_pair_at[(tf, k)].add(pair)
    for row in d.itertuples():
        ms = row.messages
        if not isinstance(ms, list) or not ms:
            continue
        types = row.types
        if row.function == "DC" and not (types & FRAGMENTS):
            if types <= DC_AS_RAC_MSGS:
                # 빈 DC 는 RAC(IEC 9.3.4) — 단 그 DC 를 가리킨 #4 뒤 [F+1, F+n] 이면 RAC 아님
                if rac_block.get((row.tdma_abs, row.map_lc)):
                    na["misuse"].at[row.Index] = True
                    na["misuse_kind"].at[row.Index] = "DC_AS_RAC"
            else:
                na["misuse"].at[row.Index] = True          # DC 에 #13 등 신호(A4-4.8.4)
                na["misuse_kind"].at[row.Index] = "DC"
        elif row.function == "DSCH":
            if types & FRAGMENTS or not types <= ALLOWED["DSCH"]:
                na["misuse"].at[row.Index] = True
                na["misuse_kind"].at[row.Index] = "DSCH"
                continue
            pairs = by_dsch.get((row.tdma_abs, row.map_lc), set()) | frag_pair_at.get((row.tdma_abs, row.tdma_channel), set())
            if pairs and not any(row.mmsi in p for p in pairs):
                na["misuse"].at[row.Index] = True              # 세션 무관 국(A4-4.8.5)
                na["misuse_kind"].at[row.Index] = "DSCH"
            elif not pairs:
                # 그 칸을 쓰는 세션이 안 보인다 — #13·#4 는 세션 신호라 #4 를 못 들은 것으로 보고 보류
                na["misuse_hold"].at[row.Index] = "ALLOC_UNHEARD"
    return na


# ════════════════════════════════════════════════════════════════════
# VDE_SLOT_MISUSE — BBSC · RAC · ASC (+ DC 밖 조각)
# ════════════════════════════════════════════════════════════════════
def slot_rules(d: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    hit = pd.Series(False, index=d.index)
    kind = pd.Series(None, index=d.index, dtype=object)
    for row in d.itertuples():
        types = row.types
        if not types:
            continue
        fn = row.function
        if fn == "BBSC":
            bad = (not row.is_shore_id) or not types <= ALLOWED["BBSC"] or int(row.link_id) != 11
        elif fn == "RAC":
            bad = not types <= ALLOWED["RAC"]
        elif fn == "ASC":
            bad = (not row.is_shore_id) or not types <= ALLOWED["ASC"]
        else:
            continue
        if bad:
            hit.at[row.Index] = True
            kind.at[row.Index] = fn
    return hit, kind


# ════════════════════════════════════════════════════════════════════
# VDE_RR_FLOOD — #90 재시도 간격·횟수
# ════════════════════════════════════════════════════════════════════
def rr_flood(d: pd.DataFrame, t: dict) -> tuple[pd.Series, pd.Series]:
    """선박 #90 사슬 — 같은 (요청 국, 목적지) 의 #90 이 응답 없이 이어진 것.

    응답 = 목적지가 요청 국에게 보낸 #4(거절 포함)·#13. 응답이 오면 사슬이 끊긴다.
    INTERVAL: 사슬 안 직전 #90 과 7 s 미만 · COUNT: 사슬의 5번째부터.
    """
    hit = pd.Series(False, index=d.index)
    kind = pd.Series(None, index=d.index, dtype=object)
    req, resp = [], []
    for row in d.itertuples():
        ms = row.messages
        if not isinstance(ms, list):
            continue
        for m in ms:
            if m["type"] == 90 and not row.is_shore_id:
                req.append((row.Index, m["originalSource"], m["originalDestination"], row.t_s))
            elif m["type"] in (4, 13):
                resp.append((m["source"], m["destination"], row.t_s))
    if not req:
        return hit, kind
    rsp = defaultdict(list)
    for s, dd, ts in resp:
        rsp[(dd, s)].append(ts)          # 요청 국(dd) ← 목적지(s)
    for v in rsp.values():
        v.sort()
    R = pd.DataFrame(req, columns=["row", "src", "dst", "t"]).sort_values(["src", "dst", "t"])
    wait, tol, gap = t["rr_retry_wait_s"], t["time_tol_s"], t["rr_chain_gap_s"]
    for (s, dd), g in R.groupby(["src", "dst"], sort=False):
        times = rsp.get((s, dd), [])
        n_in_chain, prev = 0, None
        for r in g.itertuples(index=False):
            new_chain = prev is None or (r.t - prev) > gap
            if not new_chain and times:
                i = np.searchsorted(times, prev, side="right")
                if i < len(times) and times[i] <= r.t:
                    new_chain = True          # 직전 요청 뒤에 응답이 왔다(같은 슬롯 시각 포함 — 다른 레그)
            n_in_chain = 1 if new_chain else n_in_chain + 1
            ks = []
            if not new_chain and (r.t - prev) < wait - tol:
                ks.append("INTERVAL")
            if n_in_chain > t["rr_max_requests"]:
                ks.append("COUNT")
            if ks:
                hit.at[r.row] = True
                kind.at[r.row] = "|".join(ks)
            prev = r.t
    return hit, kind


# ════════════════════════════════════════════════════════════════════
# VDE_BB_INVALID — 게시판 재조립
# ════════════════════════════════════════════════════════════════════
def bb_instances(d: pd.DataFrame, gap_s: float = 5.0) -> list[dict]:
    """게시판 한 판(같은 송신 국·버전의 #20 + #21… + #22)을 <b>두 레그를 합쳐</b> 묶는다.

    해안국은 같은 본문을 하향·상향 BBSC 에 한 벌씩 보낸다(M.2092-2 A4-4.8.1 — 생성기 VdeSessionEngine.bulletinBoard).
    한 레그에서 조각을 못 들어도 다른 레그 사본으로 메울 수 있다 — 먼 국(통영)은 유실이 많아 레그 하나만 보면
    시작(#20)·조각을 놓쳐 판정을 못 하는 판이 많다. 판 구분: 같은 (송신 국, 버전)의 게시판 조각이 gap_s(5 s) 넘게
    끊기면 새 판 — 한 판은 BBSC 칸(TDMA 프레임마다 3칸)에 실려 2~3 s 안에 끝나고, 같은 ID 의 다른 송신(가짜 송신기)은
    ds_025 에서 10 s 뒤에도 왔다. 또 본문이 다른 #20 이 오면(두 레그 사본은 같다) 그 자리에서 새 판.

    반환: [{rows: 행 인덱스들, head: #20 메시지(없으면 None), head_t: #20 수신 시각, parts: {조각 번호: bytes}}]
    """
    rows = []
    for row in d.itertuples():
        ms = row.messages
        if not isinstance(ms, list):
            continue
        for m in ms:
            if m["type"] in BB_MSGS:
                rows.append((row.Index, int(m["source"]), int(m["bbVersion"]), m, row.t_s, row.vsi_time))
    out = []
    if not rows:
        return out
    rows.sort(key=lambda r: (r[1], r[2], r[4]))
    cur, last = None, None
    for idx, src, ver, m, ts, vt in rows:
        other_head = (m["type"] == 20 and cur is not None and cur["head"] is not None
                      and m["payload_hex"] != cur["head"]["payload_hex"])
        if cur is None or (src, ver) != cur["key"] or ts - last > gap_s or other_head:
            cur = {"key": (src, ver), "rows": [], "head": None, "head_t": None, "parts": {}}
            out.append(cur)
        cur["rows"].append(idx)
        fn = 0 if m["type"] == 20 else int(m["fragmentNumber"])
        if m["type"] == 20 and cur["head"] is None:
            cur["head"], cur["head_t"] = m, vt
        cur["parts"].setdefault(fn, bytes.fromhex(m["payload_hex"]))
        last = ts
    return out


def bb_measure(inst: dict) -> dict:
    """한 판의 측정값 — 경과 분·유효 분·만료 여유·크기 차(계산 − 실제)·조각 수신 비율."""
    from ...vde.decode import bb_expected_size
    r = {"age_min": None, "valid_min": None, "size_diff": None, "frag_ratio": None, "complete": False}
    head = inst["head"]
    if head is None:
        return r
    b0 = inst["parts"].get(0, b"")
    if len(b0) >= 6:
        start = pd.Timestamp("2000-01-01") + pd.Timedelta(seconds=int.from_bytes(b0[:4], "big"))
        r["age_min"] = (inst["head_t"] - start).total_seconds() / 60.0
        r["valid_min"] = float(int.from_bytes(b0[4:6], "big"))
    nf = int(head["numberOfFragments"])
    parts = inst["parts"]
    r["frag_ratio"] = len([k for k in parts if k < nf]) / nf if nf else None
    if nf and set(parts) == set(range(nf)):
        body = b"".join(parts[i] for i in range(nf))
        exp = bb_expected_size(body)
        r["size_diff"] = float((exp if exp is not None else -1) - len(body))
        r["complete"] = True
    return r


def bb_invalid(d: pd.DataFrame, t: dict) -> tuple[pd.Series, pd.Series, pd.Series]:
    """게시판 무효 — 판 단위 판정을 그 판의 조각 행 전부(두 레그)에 붙인다.

    EXPIRED: 수신 시각 > 시작 + 유효 분 (IEC 9.3.1 ②) · STALE: 수신 − 시작 > 60 분 (③) ·
    SIZE: 채널·LC 수로 계산한 크기 ≠ 실제 본문 (⑧). #20 을 두 레그 모두 못 들으면 BB_START_UNHEARD 보류,
    시각은 됐지만 조각이 빠져 크기를 못 재면 BB_FRAGMENT_UNHEARD 보류(시각 위반이 있으면 그것으로 양성).
    """
    hit = pd.Series(False, index=d.index)
    kind = pd.Series(None, index=d.index, dtype=object)
    hold = pd.Series(None, index=d.index, dtype=object)
    for inst in bb_instances(d):
        ids = inst["rows"]
        if inst["head"] is None:
            hold.loc[ids] = "BB_START_UNHEARD"
            continue
        r = bb_measure(inst)
        ks = []
        if r["age_min"] is not None:
            if r["age_min"] > r["valid_min"]:
                ks.append("EXPIRED")
            if r["age_min"] > t["bb_stale_min"]:
                ks.append("STALE")
        if r["size_diff"] is not None and r["size_diff"] != 0:
            ks.append("SIZE")
        if ks:
            hit.loc[ids] = True
            kind.loc[ids] = "|".join(ks)
        elif not r["complete"]:
            hold.loc[ids] = "BB_FRAGMENT_UNHEARD"
    return hit, kind, hold


# ════════════════════════════════════════════════════════════════════
# VDE_SHORE_SPOOF — 해안국 전용 메시지의 송신 국 대조
# ════════════════════════════════════════════════════════════════════
def shore_only_rows(d: pd.DataFrame) -> pd.Series:
    """해안국 전용 메시지(#20~22 · #0 · ASC 의 #90·#4)를 싣고 해안국형 ID 로 온 패킷."""
    t = d.types
    shore_msg = t.map(lambda s: bool(s & (BB_MSGS | {0}))) | ((d.function == "ASC") & t.map(lambda s: bool(s & {90, 4})))
    return shore_msg & pd.Series(d.is_shore_id, index=d.index)


def packet_sha256(hex_: str) -> str:
    return hashlib.sha256(bytes.fromhex(hex_)).hexdigest()


def spoof_residual(d: pd.DataFrame, ctx: dict) -> pd.Series:
    """잔차 = 관측 RSSI − 그 국 기준 세기. 기준 = txlog 로 확인된(진짜) 그 국 패킷의 site 1 RSSI 중앙값.

    거리 모델(선박 위치 보고 적합)을 쓰지 않는 이유: 해안국 안테나는 선박보다 훨씬 높아 같은 거리에서도
    세다 — 선박 모델로 재면 진짜 국이 늘 +로 치우친다. 기준 국이 고정 위치라 자기 기록으로 기준을 잡는 게
    가장 곧다(관측자에게 합법 — txlog 는 해안국 자신의 송신 기록).
    """
    base = ctx.get("shore_rssi_base") or {}
    r = pd.to_numeric(d.vsi_rssi, errors="coerce")
    b = d.mmsi.map(lambda m: base.get(int(m), np.nan)).astype(float)
    return r - b


def shore_rssi_baseline(d: pd.DataFrame, in_log: pd.Series) -> dict:
    """txlog 로 확인된 패킷의 국별 RSSI 중앙값 {mmsi: dBm}."""
    ok = in_log & pd.to_numeric(d.vsi_rssi, errors="coerce").notna()
    if not ok.any():
        return {}
    return d[ok].groupby("mmsi").vsi_rssi.median().astype(float).to_dict()


def txlog_match(d: pd.DataFrame, ctx: dict) -> pd.Series:
    """이 패킷이 그 국 송신 기록에 있는가 — (국, 절대 슬롯, 레그, 패킷 sha256) 이 모두 같아야."""
    log = ctx.get("txlog")
    out = pd.Series(False, index=d.index)
    if log is None or log.empty:
        return out
    keys = set(zip(log.station_mmsi.astype("int64"), log.abs_slot.astype("int64"), log.leg, log.packet_sha256))
    sha = d.packet_hex.map(packet_sha256)
    k = list(zip(d.mmsi.astype("int64"), d.abs_slot.astype("int64"), d.leg, sha))
    return pd.Series([x in keys for x in k], index=d.index)


def in_txlog_gap(d: pd.DataFrame, ctx: dict) -> pd.Series:
    gaps = ctx.get("txlog_gaps")
    out = pd.Series(False, index=d.index)
    if gaps is None or gaps.empty:
        return out
    t = d.vsi_time
    for g in gaps.itertuples(index=False):
        m = (t >= g.start_utc) & (t < g.end_utc)          # start 포함 · end 미포함(계약)
        st = getattr(g, "station_mmsi", None)
        if st is not None and not pd.isna(st):
            m &= d.mmsi == int(st)
        out |= m
    return out


def shore_spoof(d: pd.DataFrame, t: dict, ctx: dict) -> tuple[pd.Series, pd.Series, pd.Series, dict]:
    """종류 우선순위: UNKNOWN_ID > OUT_OF_RANGE > RSSI > TXLOG (코드는 하나라도면 양성).

    RSSI 와 TXLOG 는 증거가 겹친다(가까운 가짜도 기록에는 없다) — 종류는 앞선 것 하나만 쓴다.
    """
    hit = pd.Series(False, index=d.index)
    kind = pd.Series(None, index=d.index, dtype=object)
    hold = pd.Series(None, index=d.index, dtype=object)
    wl = ctx.get("whitelist")
    rows = shore_only_rows(d)
    in_log = txlog_match(d, ctx)
    gap = in_txlog_gap(d, ctx)
    ctx = dict(ctx)
    if "shore_rssi_base" not in ctx:
        ctx["shore_rssi_base"] = shore_rssi_baseline(d[rows], in_log[rows])
    resid = spoof_residual(d, ctx)
    detail = {"in_txlog": in_log, "txlog_gap": gap, "rssi_resid": resid, "shore_rows": rows,
              "shore_rssi_base": ctx["shore_rssi_base"]}
    if wl is None or not rows.any():
        return hit, kind, hold, detail
    known = dict(zip(wl.mmsi.astype("int64"), wl.adjacent.astype(int)))
    lat = dict(zip(wl.mmsi.astype("int64"), wl.lat)); lon = dict(zip(wl.mmsi.astype("int64"), wl.lon))
    site = ctx.get("site1")
    hz = horizon_km(t["shore_antenna_m"], t["site_antenna_m"], t["horizon_k"])
    from ..threat.rssi import haversine_km
    for i in d.index[rows]:
        m = int(d.at[i, "mmsi"])
        if m not in known:
            k = "UNKNOWN_ID"
        else:
            far = False
            if site is not None and not pd.isna(lat.get(m)):
                far = float(haversine_km(lat[m], lon[m], site[0], site[1])) > hz
            if far:
                k = "OUT_OF_RANGE"
            elif known[m] != 1:
                k = None        # 관할 밖 목록이지만 수평선 안 — 거리로는 못 가른다(현 목록엔 없음)
            elif np.isfinite(resid.at[i]) and resid.at[i] > float((t.get("spoof_rssi_db_by_station") or {}).get(
                    str(m), t["spoof_rssi_db"])):
                k = "RSSI"
            elif not in_log.at[i]:
                if gap.at[i]:
                    hold.at[i] = "TXLOG_GAP"
                    k = None
                else:
                    k = "TXLOG"
            else:
                k = None
        if k:
            hit.at[i] = True
            kind.at[i] = k
    return hit, kind, hold, detail


# ════════════════════════════════════════════════════════════════════
# 전체 실행
# ════════════════════════════════════════════════════════════════════
def detect_all(df: pd.DataFrame, ctx: dict | None = None, thr: dict | None = None,
               detail: dict | None = None) -> pd.DataFrame:
    """다섯 코드 bool · `<코드>_kind` · `<코드>_hold` 열 한 장 (df 와 같은 인덱스).

    ctx: whitelist(화이트리스트 표) · site1((lat, lon)) · txlog · txlog_gaps · slotmap(없으면 기본 배치) ·
    shore_rssi_base(없으면 이 데이터의 txlog 확인분으로 잰다).
    CRC 실패·디코드 실패 패킷은 판정하지 않는다(관측자가 내용을 모른다).
    """
    ctx = ctx or {}
    t = {**THRESHOLDS, **(thr or {})}
    smap = ctx.get("slotmap") or M.default_map()
    ok = df["crc_ok"].fillna(False).astype(bool) & df["decode_error"].isna()
    d = prepare(df[ok], smap)
    out = pd.DataFrame(index=df.index)
    for c in CODES:
        out[c] = False
        out[f"{c}_kind"] = pd.Series(None, index=df.index, dtype=object)
        out[f"{c}_hold"] = pd.Series(None, index=df.index, dtype=object)
    if d.empty:
        return out

    dc = data_channel_rules(d, t, smap)
    sh, sk = slot_rules(d)
    rr, rk = rr_flood(d, t)
    bb, bk, bh = bb_invalid(d, t)
    sp, spk, sph, sdet = shore_spoof(d, t, ctx)

    misuse = sh | dc["misuse"]
    mk = sk.where(sk.notna(), dc["misuse_kind"])
    # DC 밖 칸에 조각이 오면 칸 규칙이 잡는다(RAC/ASC/BBSC 허용 목록에 조각이 없다). DSCH 조각은 위에서.
    sets = {
        "VDE_NO_ALLOC": (dc["no_alloc"], dc["no_alloc_kind"], dc["no_alloc_hold"]),
        "VDE_RR_FLOOD": (rr, rk, None),
        "VDE_SLOT_MISUSE": (misuse, mk, dc["misuse_hold"]),
        "VDE_BB_INVALID": (bb, bk, bh),
        "VDE_SHORE_SPOOF": (sp, spk, sph),
    }
    for c, (h, k, hd) in sets.items():
        out.loc[d.index, c] = h.astype(bool).to_numpy()
        out.loc[d.index, f"{c}_kind"] = k.to_numpy()
        if hd is not None:
            out.loc[d.index, f"{c}_hold"] = hd.to_numpy()
    # 판정된 행은 보류가 아니다
    for c in CODES:
        out.loc[out[c], f"{c}_hold"] = None
    if detail is not None:
        detail.update({k: v.reindex(df.index) if isinstance(v, pd.Series) else v for k, v in sdet.items()})
        detail["function"] = d["function"].reindex(df.index)
        detail["map_lc"] = d["map_lc"].reindex(df.index)
    return out
