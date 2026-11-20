#!/usr/bin/env python3
"""VDE ML 표 — 행 = site 1 이 받은 VDE 패킷 하나. feature(관측 증거) + 정답(G) · 룰(R) 라벨 + hold + 배 무리.

    ./venv/Scripts/python.exe scripts/datagen/build_vde_ml.py ds_025 … ds_033          # 벌별 표
    ./venv/Scripts/python.exe scripts/datagen/build_vde_ml.py --merge                   # 학습 병합·평가 표

산출 (output/datagen/vde/)
  ml_<벌>.parquet          벌별 표(전 행, 무리 표시)
  ml_table_train.parquet   학습 8벌(ds_025~032)의 무리 A·S 행 — 가족 4겹 OOF·최종 학습
  ml_table_eval.parquet    평가 벌(ds_033)의 무리 B·F·S 행 — 1회 채점

## 금지 feature (CLAUDE.md · 지시서 A7 §1)

mmsi 자체 · 룰 판정값(`VDE_*`·`_kind`·`_hold`) · 정답 전용 열(`station_role`·`tx_lat/lon`·`tx_antenna_m`·
`hold_reasons`·`session_key`·`scenario_id`). 배 위치가 필요한 축은 없다 — 해안국 거리는 화이트리스트 좌표(공개 목록)에서,
수신 세기 기준은 해안국 송신 기록(txlog)으로 확인된 그 국 패킷에서 잰다.

## 합법 feature = 증거 측정값

룰이 보는 원자료(메시지 필드)와 거기서 잰 양(마지막 #4 이후 TDMA 프레임 수, 최근 7 s #90 수, 국 기준 세기 대비 잔차,
주장 국까지 거리, txlog 에 같은 패킷이 있는가)은 판정값이 아니라 입력이다 — AIS 쪽과 같은 원칙.

## 배 무리(분할) — `output/datagen/ship_groups.json` 을 읽기만 한다

송신 국 MMSI → (그 벌 family_of 로) 항적 가족 → 무리 A(학습)·B(평가)·F(평가 벌 고유)·S(정식 국, 양쪽).
거기 없는 MMSI(가짜 해안국 ID·관할 밖 국 ID·VDE 에만 나오는 ID)는 MMSI md5 로 결정적으로 A/B(평가 60 %)에 배정하고 경고.
학습 표에는 A·S, 평가 표에는 B·F·S — 같은 단위가 학습·평가 양쪽에 들어가지 않는다(S 는 정식 국 예외, AIS 와 같다).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

import dbconf  # noqa: E402

_dsn = dbconf.dsn()
os.environ.update(AIS_DB_HOST=_dsn["host"], AIS_DB_PORT=str(_dsn["port"]), AIS_DB_USER=_dsn["user"],
                  AIS_DB_PASSWORD=_dsn["password"], AIS_DB_NAME=_dsn["dbname"])

from aisint.engines.vde import data, rules  # noqa: E402

OUT = ROOT / "output" / "datagen" / "vde"
TRUTH_DIR = ROOT / "output" / "datagen" / "truth_vde"
GROUPS = ROOT / "output" / "datagen" / "ship_groups.json"
TRAIN_RUNS = [f"ds_0{n}" for n in range(25, 33)]
EVAL_RUN = "ds_033"
KEY = ["mmsi", "frame", "vsi_slot", "leg"]
CODES = rules.CODES
# 정답지 hold 사유 → 그 사유로 빼는 코드들. ALLOC_UNHEARD 는 생성기가 조각 행(NO_ALLOC)과 DSCH·DC_AS_RAC 행
# (SLOT_MISUSE) 양쪽에 단다 — 둘 다 "#4 를 못 들어 판정 근거가 없다"는 같은 뜻.
HOLD_CODE = {"ALLOC_UNHEARD": ("VDE_NO_ALLOC", "VDE_SLOT_MISUSE"), "TXLOG_GAP": ("VDE_SHORE_SPOOF",)}
EVAL_SHARE = 0.6
LOOK = 1000          # 증거를 찾는 최대 TDMA 프레임(40 분). 없으면 NaN


def _h(x) -> str:
    return hashlib.md5(str(x).encode()).hexdigest()


# ════════════════════════════════════════════════════════════════════
# feature
# ════════════════════════════════════════════════════════════════════
def _since(sorted_list: list, x, inclusive=False) -> float:
    """정렬된 시각 목록에서 x 이전(포함 여부) 가장 가까운 것까지의 차. 없으면 NaN."""
    if not sorted_list:
        return np.nan
    i = np.searchsorted(sorted_list, x, side="right" if inclusive else "left")
    if i == 0:
        return np.nan
    v = x - sorted_list[i - 1]
    return float(v) if v <= LOOK else np.nan


def add_features(d: pd.DataFrame, ctx: dict) -> pd.DataFrame:
    """d = rules.prepare() 결과(CRC 통과 행). 반환 = 같은 인덱스의 feature 표."""
    F = pd.DataFrame(index=d.index)
    fn = d.function.fillna("NONE")
    F["leg_u"] = (d.leg == "U").astype("int8")
    for f in ("BBSC", "RAC", "ASC", "DC", "DSCH", "NONE"):
        F[f"fn_{f.lower()}"] = (fn == f).astype("int8")
    F["tdma_channel"] = d.tdma_channel.astype(float)
    F["tdma_slot"] = ((d.vsi_slot % 90) // 6).astype(float)
    F["link_id"] = d.link_id.astype(float)
    F["n_msgs"] = d.messages.map(len).astype(float)
    ty = d.types
    for name, s in (("m0", {0}), ("m4", {4}), ("m13", {13}), ("bb", rules.BB_MSGS), ("frag", rules.FRAGMENTS),
                    ("m90", {90}), ("m92", {92}), ("m93", {93})):
        F[f"has_{name}"] = ty.map(lambda t, s=s: bool(t & s)).astype("int8")
    F["has_rej4"] = d.messages.map(lambda ms: any(m["type"] == 4 and (m["lcTx"] == 255 or m["lcRx"] == 255)
                                                  for m in ms)).astype("int8")
    F["lc_mismatch"] = (pd.to_numeric(d.lc_sent, errors="coerce") != d.map_lc).astype("int8")
    F["sender_shore_id"] = d.is_shore_id.astype("int8")
    wl = ctx.get("whitelist")
    adj = dict(zip(wl.mmsi.astype("int64"), wl.adjacent.astype(int))) if wl is not None else {}
    F["sender_in_wl"] = d.mmsi.map(lambda m: int(int(m) in adj)).astype("int8")
    F["sender_adjacent"] = d.mmsi.map(lambda m: adj.get(int(m), -1)).astype(float)
    dst = pd.to_numeric(d.dest_mmsi, errors="coerce")
    F["dest_zero"] = (dst == 0).astype("int8")
    F["dest_shore_id"] = ((dst > 0) & (dst < 10_000_000)).astype("int8")
    F["rssi"] = pd.to_numeric(d.vsi_rssi, errors="coerce")
    F["snr"] = pd.to_numeric(d.vsi_snr, errors="coerce")

    # ── 할당 장부 증거 ───────────────────────────────────────────────
    al = rules._allocations(d)
    ok4 = al[~al.rejected]
    pair4 = defaultdict(list); rej4 = defaultdict(list); lc4 = defaultdict(list)
    by_dc = defaultdict(set); by_dc_any = defaultdict(int); by_dsch = defaultdict(set)
    rac_block = defaultdict(int)
    for r in ok4.itertuples(index=False):
        p = frozenset((r.src, r.dst))
        pair4[p].append(r.tf4); lc4[r.lc_tx].append(r.tf4)
        nf = rules.alloc_frames(r.dst, rules.THRESHOLDS)          # 조각 유효 [F+d, F+d+n−1] · RAC 금지 [F+1, F+n]
        for f in range(r.alloc_tf, r.alloc_tf + nf):
            by_dc[(f, r.lc_tx)].add(p); by_dc_any[(f, r.lc_tx)] += 1
            by_dsch[(f, r.lc_rx)].add(p)
        for f in range(r.tf4 + 1, r.tf4 + nf + 1):
            rac_block[(f, r.lc_tx)] += 1
    for r in al[al.rejected].itertuples(index=False):
        rej4[frozenset((r.src, r.dst))].append(r.tf4)
    req = defaultdict(list); ack = defaultdict(set); cont = {}
    req_t = defaultdict(list); resp_t = defaultdict(list); src_t = defaultdict(list)
    for row in d.itertuples():
        src_t[int(row.mmsi)].append(row.t_s)
        for m in row.messages:
            if m["type"] == 90:
                req[frozenset((m["originalSource"], m["originalDestination"]))].append(row.tdma_abs)
                if not row.is_shore_id:
                    req_t[(m["originalSource"], m["originalDestination"])].append(row.t_s)
            elif m["type"] in (4, 13):
                resp_t[(m["destination"], m["source"])].append(row.t_s)
                if m["type"] == 13 and row.function == "DSCH":
                    ack[(row.tdma_abs, row.tdma_channel)].add(frozenset((m["source"], m["destination"])))
        fr = [m for m in row.messages if m["type"] in rules.FRAGMENTS]
        if fr:
            k = (frozenset((fr[0]["source"], fr[0]["destination"])), row.tdma_abs)
            cont[k] = max(cont.get(k, 0), max(int(m.get("continueFlag", 0)) for m in fr))
    for dct in (pair4, rej4, lc4, req, req_t, resp_t, src_t):
        for v in dct.values():
            v.sort()
    cols = defaultdict(list)
    for row in d.itertuples():
        pair = frozenset((int(row.mmsi), int(row.dest_mmsi) if pd.notna(row.dest_mmsi) else -1))
        tf = row.tdma_abs
        cols["alloc_dc_pair"].append(float(pair in by_dc.get((tf, row.map_lc), ())))
        cols["alloc_dc_any"].append(float(by_dc_any.get((tf, row.map_lc), 0)))
        cols["alloc_dsch_pair"].append(float(pair in by_dsch.get((tf, row.map_lc), ())))
        cols["dc_rac_blocked"].append(float(rac_block.get((tf, row.map_lc), 0)))
        cols["tdma_since_4_pair"].append(_since(pair4.get(pair, []), tf, inclusive=True))
        cols["tdma_since_rej4_pair"].append(_since(rej4.get(pair, []), tf, inclusive=True))
        cols["tdma_since_90_pair"].append(_since(req.get(pair, []), tf, inclusive=True))
        cols["tdma_since_4_lc"].append(_since(lc4.get(row.map_lc, []), tf))
        cols["ack13_dsch_pair"].append(float(pair in ack.get((tf, row.tdma_channel), ())))
        cols["cont_prev_pair"].append(float(max(cont.get((pair, tf - q), 0) for q in (1, 2, 3))))
        # 요청 간격·횟수 (선박 #90 행만 뜻이 있다)
        key = (int(row.mmsi), int(row.dest_mmsi) if pd.notna(row.dest_mmsi) else -1)
        rq = req_t.get(key, [])
        t = row.t_s
        if 90 in row.types and rq:
            i = np.searchsorted(rq, t, side="left")
            prev = rq[i - 1] if i > 0 else np.nan
            lo7 = np.searchsorted(rq, t - 7.0, side="left")
            lo60 = np.searchsorted(rq, t - 60.0, side="left")
            rs = resp_t.get(key, [])
            got = (np.searchsorted(rs, t, side="right") - np.searchsorted(rs, prev, side="left")) if rs and i > 0 else 0
            cols["dt_prev90_pair"].append(float(t - prev) if i > 0 else np.nan)
            cols["n90_pair_7s"].append(float(i - lo7))
            cols["n90_pair_60s"].append(float(i - lo60))
            cols["resp_since_prev90"].append(float(got > 0))
        else:
            for c in ("dt_prev90_pair", "n90_pair_7s", "n90_pair_60s", "resp_since_prev90"):
                cols[c].append(np.nan)
        st = src_t[int(row.mmsi)]
        cols["src_pkts_60s"].append(float(np.searchsorted(st, t + 30, "right") - np.searchsorted(st, t - 30, "left")))
    for c, v in cols.items():
        F[c] = v
    # 사슬 위치 — 룰과 같은 정의의 측정값(응답 없이 이어진 몇 번째 요청인가)
    F["rr_chain_pos"] = _chain_pos(d)

    # ── 게시판 측정값 ────────────────────────────────────────────────
    for c in ("bb_age_min", "bb_valid_min", "bb_expire_margin_min", "bb_size_diff", "bb_frag_ratio", "bb_has_head"):
        F[c] = np.nan
    _bb_features(d, F)

    # ── 해안국 대조 측정값 ──────────────────────────────────────────
    from aisint.engines.threat.rssi import haversine_km
    shore_rows = rules.shore_only_rows(d)
    in_log = rules.txlog_match(d, ctx)
    gap = rules.in_txlog_gap(d, ctx)
    base = ctx.get("shore_rssi_base") or rules.shore_rssi_baseline(d[shore_rows], in_log[shore_rows])
    F["shore_msg"] = shore_rows.astype("int8")
    F["in_txlog"] = in_log.astype("int8")
    F["txlog_gap"] = gap.astype("int8")
    F["rssi_resid_station"] = rules.spoof_residual(d, {"shore_rssi_base": base})
    site = ctx.get("site1")
    if wl is not None and site is not None:
        la = dict(zip(wl.mmsi.astype("int64"), wl.lat)); lo = dict(zip(wl.mmsi.astype("int64"), wl.lon))
        lat = d.mmsi.map(lambda m: la.get(int(m), np.nan)).astype(float)
        lon = d.mmsi.map(lambda m: lo.get(int(m), np.nan)).astype(float)
        F["wl_dist_km"] = haversine_km(lat, lon, site[0], site[1])
        t = rules.THRESHOLDS
        F["horizon_margin_km"] = F["wl_dist_km"] - rules.horizon_km(t["shore_antenna_m"], t["site_antenna_m"],
                                                                    t["horizon_k"])
    else:
        F["wl_dist_km"] = np.nan
        F["horizon_margin_km"] = np.nan
    return F


def _chain_pos(d: pd.DataFrame) -> pd.Series:
    """선박 #90 의 응답 없는 사슬 안 순번(1부터). 다른 행 NaN. 사슬 정의는 rules.rr_flood 와 같다."""
    out = pd.Series(np.nan, index=d.index)
    t = rules.THRESHOLDS
    req, resp = [], defaultdict(list)
    for row in d.itertuples():
        for m in row.messages:
            if m["type"] == 90 and not row.is_shore_id:
                req.append((row.Index, m["originalSource"], m["originalDestination"], row.t_s))
            elif m["type"] in (4, 13):
                resp[(m["destination"], m["source"])].append(row.t_s)
    for v in resp.values():
        v.sort()
    if not req:
        return out
    R = pd.DataFrame(req, columns=["row", "src", "dst", "t"]).sort_values(["src", "dst", "t"])
    for (s, dd), g in R.groupby(["src", "dst"], sort=False):
        times = resp.get((s, dd), [])
        n, prev = 0, None
        for r in g.itertuples(index=False):
            new = prev is None or (r.t - prev) > t["rr_chain_gap_s"]
            if not new and times:
                i = np.searchsorted(times, prev, side="right")
                new = i < len(times) and times[i] <= r.t
            n = 1 if new else n + 1
            out.at[r.row] = n
            prev = r.t
    return out


def _bb_features(d: pd.DataFrame, F: pd.DataFrame) -> None:
    """게시판 판(두 레그 합침 — rules.bb_instances)의 측정값을 그 판의 조각 행 전부에 붙인다."""
    for inst in rules.bb_instances(d):
        ids = inst["rows"]
        F.loc[ids, "bb_has_head"] = float(inst["head"] is not None)
        r = rules.bb_measure(inst)
        if r["age_min"] is not None:
            F.loc[ids, "bb_age_min"] = r["age_min"]
            F.loc[ids, "bb_valid_min"] = r["valid_min"]
            F.loc[ids, "bb_expire_margin_min"] = r["age_min"] - r["valid_min"]
        if r["frag_ratio"] is not None:
            F.loc[ids, "bb_frag_ratio"] = r["frag_ratio"]
        if r["size_diff"] is not None:
            F.loc[ids, "bb_size_diff"] = r["size_diff"]


# ════════════════════════════════════════════════════════════════════
# 라벨·무리
# ════════════════════════════════════════════════════════════════════
def load_groups() -> dict:
    return json.loads(GROUPS.read_text(encoding="utf-8"))


def group_of(run: str, mmsi: pd.Series, G: dict) -> tuple[pd.Series, pd.Series, list]:
    fam_of = {int(k): int(v) for k, v in (G.get("family_of", {}).get(run) or {}).items()}
    groups = G["groups"]
    fam = mmsi.astype("int64").map(lambda m: fam_of.get(int(m), int(m)))
    unknown = sorted({int(f) for f in fam.unique() if str(f) not in groups})
    def g(f):
        s = groups.get(str(f))
        if s is not None:
            return s
        return "B" if int(_h(f)[:8], 16) / 0xFFFFFFFF < EVAL_SHARE else "A"
    return fam, fam.map(g), unknown


def build_run(run: str, G: dict) -> pd.DataFrame:
    src = f"{run}.vde"
    df = data.load([src])
    if df.empty:
        raise SystemExit(f"{run}: VDE 행이 없다")
    ctx = data.load_context([src])
    ok = df.crc_ok.astype(bool) & df.decode_error.isna()
    d = rules.prepare(df[ok], ctx.get("slotmap") or None)
    F = add_features(d, ctx)
    j = pd.read_parquet(OUT / run / "vde_df.parquet")       # 룰 판정(run_vde.py)
    j = j.set_index("id").loc[d["id"].to_numpy()]
    X = pd.concat([d[["id", "mmsi", "dest_mmsi", "msg_types", "frame", "vsi_slot", "leg", "vsi_time", "function",
                      "vsi_rssi"]].reset_index(drop=True),
                   F.reset_index(drop=True)], axis=1)
    for c in CODES:
        X[f"y_rule__{c}"] = j[c].to_numpy().astype("int8")
        X[f"hold_rule__{c}"] = j[f"{c}_hold"].notna().to_numpy().astype("int8")
        X[f"rule_kind__{c}"] = j[f"{c}_kind"].to_numpy()
    # 정답지
    t = pd.read_parquet(TRUTH_DIR / f"{run}.parquet")
    t = t[(t.site_id == 1) & t.received.astype(bool)].copy()
    for dd in (t, X):
        dd["frame"] = pd.to_datetime(dd["frame"])
        dd["mmsi"] = dd["mmsi"].astype("int64")
        dd["vsi_slot"] = dd["vsi_slot"].astype("int64")
    X = X.merge(t[KEY + ["anomaly_types", "hold_reasons", "station_role"]], on=KEY, how="left", validate="one_to_one")
    miss = X.anomaly_types.isna().sum()
    if miss:
        print(f"  ⚠ {run}: 정답지와 안 맞은 행 {miss:,}")
    lab = X.anomaly_types.fillna("")
    hold = X.hold_reasons.fillna("")
    for c in CODES:
        X[f"y_truth__{c}"] = lab.map(lambda v, c=c: any(x.split(":", 1)[0] == c for x in v.split("|") if x)).astype("int8")
        X[f"truth_kind__{c}"] = lab.map(lambda v, c=c: "|".join(x.split(":", 1)[1] for x in v.split("|")
                                                                if x.split(":", 1)[0] == c and ":" in x) or None)
        X[f"hold_truth__{c}"] = hold.map(lambda v, c=c: any(c in HOLD_CODE.get(h, ()) for h in v.split("|") if h)).astype("int8")
    X = X.rename(columns={"station_role": "truth_station_role"})
    fam, grp, unknown = group_of(run, X.mmsi, G)
    X["ship_family"] = fam.to_numpy()
    X["grp"] = grp.to_numpy()
    X["run"] = run
    # 학습 안 조기 종료용 valid — 가족 md5 5칸 중 1칸 (AIS 표의 split 과 같은 역할)
    X["split"] = X.ship_family.map(lambda f: "valid" if int(_h(f)[:8], 16) % 5 == 0 else "train")
    if unknown:
        print(f"  ⚠ {run}: ship_groups.json 에 없는 송신 단위 {len(unknown)}개 → md5 로 A/B 배정 "
              f"(예: {unknown[:6]})")
    OUT.mkdir(parents=True, exist_ok=True)
    X.to_parquet(OUT / f"ml_{run}.parquet", index=False)
    print(f"  {run}: {len(X):,}행 · feature {len(F.columns)} · 무리 {X.grp.value_counts().to_dict()}")
    return X


def merge() -> None:
    tr = pd.concat([pd.read_parquet(OUT / f"ml_{r}.parquet") for r in TRAIN_RUNS], ignore_index=True)
    ev = pd.read_parquet(OUT / f"ml_{EVAL_RUN}.parquet")
    tr = tr[tr.grp.isin(["A", "S"])].reset_index(drop=True)
    ev = ev[ev.grp.isin(["B", "F", "S"])].reset_index(drop=True)
    # 같은 단위가 양쪽에 있으면 안 된다(S 제외)
    both = (set(tr.ship_family[tr.grp != "S"]) & set(ev.ship_family[ev.grp != "S"]))
    if both:
        raise SystemExit(f"학습·평가 양쪽에 있는 단위 {len(both)}개 — 분할 위반 {sorted(both)[:5]}")
    tr.to_parquet(OUT / "ml_table_train.parquet", index=False)
    ev.to_parquet(OUT / "ml_table_eval.parquet", index=False)
    print(f"학습 표 {tr.shape} (가족 {tr.ship_family.nunique()}) · 평가 표 {ev.shape} (가족 {ev.ship_family.nunique()})")
    print(f"  {'코드':18s} {'학습 정답':>9s} {'학습 룰':>8s} {'평가 정답':>9s} {'학습 배':>7s} {'평가 배':>7s}")
    for c in CODES:
        print(f"  {c:18s} {int(tr[f'y_truth__{c}'].sum()):>9,} {int(tr[f'y_rule__{c}'].sum()):>8,} "
              f"{int(ev[f'y_truth__{c}'].sum()):>9,} {tr.loc[tr[f'y_truth__{c}'] > 0, 'mmsi'].nunique():>7} "
              f"{ev.loc[ev[f'y_truth__{c}'] > 0, 'mmsi'].nunique():>7}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("runs", nargs="*")
    ap.add_argument("--merge", action="store_true")
    a = ap.parse_args()
    G = load_groups()
    for r in a.runs:
        build_run(r, G)
    if a.merge:
        merge()
    return 0


if __name__ == "__main__":
    sys.exit(main())
