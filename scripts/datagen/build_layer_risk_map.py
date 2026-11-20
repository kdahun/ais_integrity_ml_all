"""ASM·VDE 층 판정을 coast_ui 가 읽는 모양으로 내보낸다 — risk_map_<key>_asm.parquet · risk_map_<key>_vde.parquet (C3, 2026-11-18).

    ./venv/Scripts/python.exe scripts/datagen/build_layer_risk_map.py --dataset ds_033

**새 채점이 없다.** 이미 있는 산출물을 읽어 모양만 바꾼다(원장·model_compare·pred_eval 무변경).
  ASM (A8)  asm_ml.prep_run(<벌>) = asm_ml_<벌>.parquet 전 행 (룰 y_rule__ · 정답 y_truth__ · hold_truth__ · 무리 grp)
  VDE (A7)  output/datagen/vde/ml_<벌>.parquet 전 행 (룰·정답·종류·hold·grp)
            + output/datagen/vde/<벌>/vde_df.parquet (id 로 붙임 — 문장 LC·슬롯맵 LC·물리 채널·룰 보류 사유 글자)
  예측      G(xgb_G·knn_G) = <층>/pred_display_<key>.parquet (predict_layer_display.py — 저장된 최종 G 모델로 전 행 예측.
            무리 B·S 행은 pred_eval 과 모든 칸 같음을 그 스크립트가 확인) · R(xgb_R·knn_R) = <층>/pred_eval.parquet — 채점 대상 행만, 무리 A 는 빈 값
  위치      output/datagen/risk_map_<key>.parquet 의 site 1 위치 행(DB 값) · config/base_station_whitelist.csv(해안국 좌표)

행 = site 1 이 받은 ASM 문장 / VDE 패킷 **전 행**(AIS risk_map_<key> 과 같은 기준, 2026-11-18 코디네이터 결정). 무리 열 grp(A·B·S)와
채점 대상 여부 열 scored(평가 표에 들어가는 B·F·S = True). 무리 A 행의 ML 판정은 **화면 표시용**이다(학습에 본 가족 — 성능 근거 아님).
판정기별 양성 수 대조(model_compare tp+fp)는 scored 행에서만 한다.

열 이름은 AIS risk_map 규약 그대로: y_rule__C · xgb_G__C · knn_G__C · xgb_R__C · knn_R__C · y_truth__C (int8 0/1).
시각: vsi_time 은 AIS risk_map 과 같은 시계. VDE 는 원래 UTC 라 +9 h 해 맞췄다(원래 값 vsi_utc). frame 은 엔진 값 그대로.
보류: hold_rule(룰이 스스로 판정을 미룬 사유, "코드:사유|…") · hold_truth(정답지 hold 사유) — ASM 은 둘 다 없음.
위치(정답 위치 tx_lat/lon 은 쓰지 않는다 — 관측자가 모르는 값):
  pos_source = ais_nearest  배 송신원: 같은 MMSI 의 가장 가까운 시각 AIS 위치(site 1 DB 행), pos_dt_s = |시각 차| 초
             = shore        해안국 MMSI(00MIDXXXX, 정수 7자리 1,000,000~9,999,999) 이고 화이트리스트에 좌표가 있음(명의상 그 국 자리)
             = none         해안국 형식인데 화이트리스트에 없음(가짜 ID 등) · AIS 위치가 하나도 없는 배
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.risk import threats as TH  # noqa: E402

OUT = ROOT / "output" / "datagen"
# VDE 표의 vsi_time 은 ESI hhmmss(UTC) 그대로(src/aisint/vde/table.py), AIS·ASM 의 vsi_time 은 recv_time 과 같은 시계(+9 h,
# threat/data.py·asm/data.py 의 _VSI_TIME). ds_033 에서 vde_df.recv_time − vsi_time = 정확히 9 h(전 행). 같은 시각축에 놓으려고
# VDE 는 vsi_time = vsi_utc + 9 h 로 내보내고 원래 값은 vsi_utc 열에 남긴다.
VDE_TO_AIS_CLOCK = pd.Timedelta(hours=9)
SHORE_MIN, SHORE_MAX = 1_000_000, 10_000_000     # 00MIDXXXX 형식 해안국 MMSI 는 정수로 7자리
JUDGE_PRED = {"xgb_G": "G_xgb", "knn_G": "G_knn", "xgb_R": "R_xgb", "knn_R": "R_knn"}   # risk_map 이름 ← pred_eval 이름

# 메시지 이름 — 표 번호는 ITU-R M.2092-2 (VDE: Annex 4 표 36~51, ASM: Annex 3). 화면 표시용.
ASM_MSG_NAME = {1: "ASM #1 예약 방송(체인)", 3: "ASM #3 주소 지정(체인)", 5: "ASM #5 수신 확인(ACK)", 7: "ASM #7 기지국 예약 선언"}
VDE_MSG_NAME = {0: "#0 MAC 상태 방송", 4: "#4 자원 할당", 13: "#13 수신 확인(ACK/NACK)", 20: "#20 게시판 시작",
                21: "#21 게시판 이어짐", 22: "#22 게시판 끝", 74: "#74 데이터 시작 조각", 75: "#75 데이터 이어짐 조각",
                76: "#76 데이터 끝 조각", 90: "#90 자원 요청", 92: "#92 짧은 메시지(응답 요청)", 93: "#93 짧은 메시지(응답 없음)"}


def key_of(dataset: str) -> str:
    return dataset.replace("_", "")


def vde_msg_name(s: str) -> str:
    parts = [p for p in str(s).split("|") if p != ""]
    return " + ".join(VDE_MSG_NAME.get(int(p), f"#{p}") for p in parts)


def attach_position(df: pd.DataFrame, ais: pd.DataFrame, wl: pd.DataFrame) -> pd.DataFrame:
    """송신 MMSI → (lat, lon, pos_source, pos_dt_s, sender_kind)."""
    df = df.copy()
    df["sender_kind"] = np.where((df["mmsi"] >= SHORE_MIN) & (df["mmsi"] < SHORE_MAX), "shore", "ship")
    df["lat"] = np.nan; df["lon"] = np.nan; df["pos_source"] = "none"; df["pos_dt_s"] = np.nan
    # 배 — 같은 MMSI 의 가장 가까운 시각 AIS 위치
    ship = df["sender_kind"] == "ship"
    left = df.loc[ship, ["mmsi", "vsi_time"]].reset_index().sort_values("vsi_time")
    right = ais.rename(columns={"vsi_time": "ais_time"}).sort_values("ais_time")
    m = pd.merge_asof(left, right, left_on="vsi_time", right_on="ais_time", by="mmsi", direction="nearest")
    m = m.set_index("index")
    hit = m["lat"].notna()
    idx = m.index[hit]
    df.loc[idx, "lat"] = m.loc[hit, "lat"].to_numpy()
    df.loc[idx, "lon"] = m.loc[hit, "lon"].to_numpy()
    df.loc[idx, "pos_source"] = "ais_nearest"
    df.loc[idx, "pos_dt_s"] = (m.loc[hit, "vsi_time"] - m.loc[hit, "ais_time"]).abs().dt.total_seconds().to_numpy()
    # 해안국 — 화이트리스트 좌표(명의상 그 국)
    if wl is not None and len(wl):
        lat = dict(zip(wl["mmsi"].astype("int64"), wl["lat"])); lon = dict(zip(wl["mmsi"].astype("int64"), wl["lon"]))
        sh = (df["sender_kind"] == "shore") & df["mmsi"].isin(list(lat))
        df.loc[sh, "lat"] = df.loc[sh, "mmsi"].map(lat).to_numpy()
        df.loc[sh, "lon"] = df.loc[sh, "mmsi"].map(lon).to_numpy()
        df.loc[sh, "pos_source"] = "shore"
        names = dict(zip(wl["mmsi"].astype("int64"), wl["name"]))
        df["shore_name"] = df["mmsi"].map(names).where(df["sender_kind"] == "shore")
    return df


def code_cols(df: pd.DataFrame, pred: pd.DataFrame, codes: tuple[str, ...]) -> pd.DataFrame:
    out = {}
    for c in codes:
        out[f"y_rule__{c}"] = df[f"y_rule__{c}"].fillna(0).astype("int8").to_numpy()
        for name, pn in JUDGE_PRED.items():
            v = pred[f"{pn}__{c}"]
            if name.endswith("_R"):                 # R 은 채점 대상 행만 있다 — 무리 A 는 빈 값(<NA>)
                out[f"{name}__{c}"] = v.astype("boolean").astype("Int8").array
            else:
                assert v.notna().all(), f"{pn}__{c} 에 빈 값"
                out[f"{name}__{c}"] = v.astype(bool).astype("int8").to_numpy()
        out[f"y_truth__{c}"] = df[f"y_truth__{c}"].fillna(0).astype("int8").to_numpy()
        out[f"hold_truth__{c}"] = df[f"hold_truth__{c}"].fillna(0).astype("int8").to_numpy()
    return pd.DataFrame(out, index=df.index)


def preds_for(layer: str, dataset: str, t: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    """t 의 행 순서대로 G(표시용 전 행) + R(pred_eval, 채점 대상만) 예측."""
    d = OUT / layer
    disp_f = d / f"pred_display_{key_of(dataset)}.parquet"
    if not disp_f.exists():
        raise SystemExit(f"{disp_f.name} 이 없다 — 먼저 predict_layer_display.py --dataset {dataset}")
    disp = pd.read_parquet(disp_f)
    g = [c for c in disp.columns if c.startswith(("G_xgb__", "G_knn__"))]
    ev = pd.read_parquet(d / "pred_eval.parquet")
    ev = ev[ev["run"] == dataset]
    r = [c for c in ev.columns if c.startswith(("R_xgb__", "R_knn__"))]
    p = t[keys].merge(disp[keys + g + ["scored"]], on=keys, how="left", validate="one_to_one")
    p = p.merge(ev[keys + r], on=keys, how="left", validate="one_to_one")
    assert p["scored"].notna().all() and len(p) == len(t), f"{layer}: 표시용 예측과 행이 안 맞는다"
    assert int(p[r[0]].notna().sum()) == int(p["scored"].sum()) == len(ev), f"{layer}: pred_eval 행 = 채점 대상 행이 아니다"
    return p.set_index(t.index)


def build_asm(dataset: str, ais, wl) -> pd.DataFrame:
    sys.path.insert(0, str(ROOT / "scripts" / "datagen"))
    import asm_ml as AM
    G = json.loads(AM.GROUPS.read_text(encoding="utf-8"))
    t = AM.prep_run(dataset, G).reset_index(drop=True)
    keys = ["mmsi", "frame", "vsi_slot", "channel", "vsi_time"]
    p = preds_for("asm", dataset, t, keys)
    codes = TH.LAYER_CODES["asm"]
    base = pd.DataFrame({"layer": "asm", "run": t["run"], "mmsi": t["mmsi"].astype("int64"), "vsi_time": pd.to_datetime(t["vsi_time"]),
                         "frame": t["frame"], "vsi_slot": t["vsi_slot"], "channel": t["channel"], "site_id": t["site_id"].astype("int64"),
                         "msg_type": t["msg_type"].astype("int64"), "msg_name": t["msg_type"].map(ASM_MSG_NAME).fillna("ASM"),
                         "num_slots": t["num_slots"], "block_id": t["block_id"], "rssi": t["rssi"], "snr": t["snr"], "grp": t["grp"],
                         "scored": p["scored"].astype(bool)})
    df = pd.concat([base, code_cols(t, p, codes)], axis=1)
    df["hold_rule"] = ""                       # ASM 룰은 보류를 내지 않는다
    df["hold_truth"] = ""                      # ASM 정답지에 hold 사유 없음(A8 §1)
    return attach_position(df, ais, wl)


def build_vde(dataset: str, ais, wl) -> pd.DataFrame:
    d = OUT / "vde"
    t = pd.read_parquet(d / f"ml_{dataset}.parquet").reset_index(drop=True)
    p = preds_for("vde", dataset, t, ["id"])
    raw = pd.read_parquet(d / dataset / "vde_df.parquet")
    codes = TH.LAYER_CODES["vde"]
    rcols = ["id", "lc_sent", "map_lc", "physical_channel"] + [f"{c}_hold" for c in codes]
    raw = raw[rcols].drop_duplicates("id")
    t = t.merge(raw, on="id", how="left", validate="one_to_one")
    first = t["msg_types"].astype(str).str.split("|").str[0]
    base = pd.DataFrame({"layer": "vde", "run": t["run"], "id": t["id"], "mmsi": t["mmsi"].astype("int64"),
                         "dest_mmsi": t["dest_mmsi"], "vsi_time": pd.to_datetime(t["vsi_time"]) + VDE_TO_AIS_CLOCK,
                         "vsi_utc": pd.to_datetime(t["vsi_time"]), "frame": t["frame"],
                         "vsi_slot": t["vsi_slot"], "leg": t["leg"], "site_id": 1,
                         "msg_type": pd.to_numeric(first, errors="coerce").astype("Int64"), "msg_types": t["msg_types"].astype(str),
                         "msg_name": t["msg_types"].map(vde_msg_name), "function": t["function"], "lc_sent": t["lc_sent"],
                         "map_lc": t["map_lc"], "link_id": t["link_id"], "physical_channel": t["physical_channel"],
                         "rssi": t["rssi"], "snr": t["snr"], "grp": t["grp"], "scored": p["scored"].astype(bool)})
    df = pd.concat([base, code_cols(t, p, codes)], axis=1)
    for c in codes:
        df[f"rule_kind__{c}"] = t[f"rule_kind__{c}"].astype("object").where(t[f"rule_kind__{c}"].notna(), None)
        df[f"truth_kind__{c}"] = t[f"truth_kind__{c}"].astype("object").where(t[f"truth_kind__{c}"].notna(), None)
        df[f"hold_rule__{c}"] = t[f"hold_rule__{c}"].fillna(0).astype("int8")

    def reasons(row_codes):
        return "|".join(row_codes)
    hr = []
    for i in range(len(t)):
        parts = []
        for c in codes:
            if int(t.at[i, f"hold_rule__{c}"]):
                why = t.at[i, f"{c}_hold"]
                parts.append(f"{c}:{why if isinstance(why, str) and why else 'HOLD'}")
        hr.append(reasons(parts))
    df["hold_rule"] = hr
    df["hold_truth"] = t["hold_reasons"].fillna("").astype(str)
    return attach_position(df, ais, wl)


def load_ais_positions(key: str) -> pd.DataFrame:
    rm = OUT / f"risk_map_{key}.parquet"
    a = pd.read_parquet(rm, columns=["mmsi", "vsi_time", "site_id", "lat", "lon", "has_pos"])
    a = a[(a["site_id"] == 1) & a["has_pos"].astype(bool) & a["lat"].notna() & a["lon"].notna()]
    a["vsi_time"] = pd.to_datetime(a["vsi_time"])
    return a[["mmsi", "vsi_time", "lat", "lon"]].astype({"mmsi": "int64"})


def summary(df: pd.DataFrame, codes, compare_json: Path) -> dict:
    """행 수·판정기별 양성 수·model_compare 의 tp+fp 대조·위치 붙임 비율."""
    cmp = json.loads(compare_json.read_text(encoding="utf-8"))
    by_code = {c["code"]: c for c in cmp["codes"]}
    jname = {"y_rule": "룰", "xgb_G": "G XGB", "knn_G": "G kNN", "xgb_R": "R XGB", "knn_R": "R kNN"}
    checks, ok = [], True
    for c in codes:
        nh = (df[f"hold_truth__{c}"] == 0) & df["scored"]   # 채점 대상 행만 · 채점은 정답 hold 행을 뺀다
        for j, label in jname.items():
            mine = int(df.loc[nh, f"{j}__{c}"].sum())
            ref = by_code[c].get(label)
            want = int(ref["tp"] + ref["fp"]) if ref else None
            checks.append({"code": c, "judge": j, "pos": mine, "tp_fp": want, "same": mine == want})
            ok &= mine == want
    ship = df["sender_kind"] == "ship"
    dt = df.loc[df["pos_source"] == "ais_nearest", "pos_dt_s"]
    return {"rows": int(len(df)), "scored_rows": int(df["scored"].sum()), "grp": df["grp"].value_counts().to_dict(),
            "senders": int(df["mmsi"].nunique()), "ok_tp_fp": bool(ok), "checks": checks,
            "pos_source": df["pos_source"].value_counts().to_dict(),
            "ship_rows": int(ship.sum()), "ship_rows_with_ais": int((ship & (df["pos_source"] == "ais_nearest")).sum()),
            "ship_senders": int(df.loc[ship, "mmsi"].nunique()),
            "ship_senders_with_ais": int(df.loc[ship & (df["pos_source"] == "ais_nearest"), "mmsi"].nunique()),
            "dt_s_quantiles": {q: round(float(dt.quantile(q)), 1) for q in (0.5, 0.9, 0.99, 1.0)} if len(dt) else {},
            "dt_le_60s": float((dt <= 60).mean()) if len(dt) else None, "dt_le_600s": float((dt <= 600).mean()) if len(dt) else None,
            "t_min": str(df["vsi_time"].min()), "t_max": str(df["vsi_time"].max())}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", required=True, help="평가 벌 (ASM·VDE 판정이 있는 것은 ds_033 뿐)")
    ap.add_argument("--report", default=None, help="대조 결과 JSON 을 쓸 곳(선택 — 없으면 화면에만)")
    a = ap.parse_args()
    key = key_of(a.dataset)
    from aisint.engines.threat.whitelist import load_whitelist
    wl = load_whitelist()
    ais = load_ais_positions(key)
    rep = {"dataset": a.dataset, "created": pd.Timestamp.now().isoformat(timespec="seconds"), "ais_pos_rows": int(len(ais))}
    for layer, fn, cmpf in (("asm", build_asm, OUT / "asm" / "model_compare_asm.json"),
                            ("vde", build_vde, OUT / "vde" / "model_compare_vde.json")):
        df = fn(a.dataset, ais, wl)
        out = OUT / f"risk_map_{key}_{layer}.parquet"
        df.to_parquet(out, index=False)
        rep[layer] = summary(df, TH.LAYER_CODES[layer], cmpf) | {"file": out.name}
        r = rep[layer]
        print(f"[{layer}] {out.name}  행 {r['rows']:,} (무리 {r['grp']} · 채점 대상 {r['scored_rows']:,}) · 송신원 {r['senders']} · tp+fp 일치 {r['ok_tp_fp']} · 위치 {r['pos_source']}")
        print(f"        배 송신 행 {r['ship_rows']:,} 중 AIS 위치 {r['ship_rows_with_ais']:,} "
              f"({r['ship_rows_with_ais'] / max(1, r['ship_rows']):.1%}) · 시각 차 분위 {r['dt_s_quantiles']} · ≤60s {r['dt_le_60s']}")
        bad = [c for c in r["checks"] if not c["same"]]
        for c in bad:
            print("        ✗", c)
    if a.report:
        Path(a.report).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if rep["asm"]["ok_tp_fp"] and rep["vde"]["ok_tp_fp"] else 1


if __name__ == "__main__":
    sys.exit(main())
