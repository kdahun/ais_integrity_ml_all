"""실해역 판정 점검표 — 정답이 없는 표에서 "판정이 말이 되는가"를 숫자로 본다 (2026-11-20, E1).

왜
    실해역(risk_map_real)에는 정답이 없어 F1 을 못 잰다. 대신 오탐의 흔적을 코드별로 센다.
      · 걸린 배 비율      — 위협 코드가 배의 수십 % 를 잡으면 그 자체로 이상
      · 위치 없는 행 비율 — GPS 미연결(기본값 위치) 배를 스푸핑으로 잡는지
      · 수신소 계단 전후  — 모든 배의 세기가 한꺼번에 바뀐 시각(수신소 쪽 사건) 앞뒤로 판정률이 달라지는지
      · 룰과 겹침         — ML 판정 중 룰도 잡은 비율
      · 메시지 종류       — 판정이 어느 메시지에 몰리는지

수신소 계단 찾기
    Msg 1·2·3 행에서 (RSSI − 그 배의 RSSI 중앙값) 의 1분 중앙값. 10분 경계마다 "뒤 60분 중앙값 − 앞 60분
    중앙값"을 재서 가장 큰 곳을 계단으로 본다(10분짜리 일시 하강은 계단이 아니다). |차이| < 3 dB 면 "없음"
    (비율은 전·후 대신 전체만).

    ./venv/Scripts/python.exe scripts/datagen/real_sanity_check.py            # real
    ./venv/Scripts/python.exe scripts/datagen/real_sanity_check.py ds033

읽기만 한다. 결과는 output/datagen/real_sanity_<src>.json (화면 출력은 요약 표).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "datagen"
PREFIXES = ("y_rule__", "xgb_G__", "knn_G__", "xgb_R__", "knn_R__")
STEP_MIN_DB = 3.0
POS_MSG = (1, 2, 3)


def detect_step(d: pd.DataFrame) -> dict:
    """수신소 전체 세기 계단 — 10분 중앙값의 이웃 차이 최대."""
    P = d[d.msg_type.isin(POS_MSG) & d.rssi.notna()]
    if P.empty:
        return {"found": False}
    own = P.rssi - P.groupby("mmsi").rssi.transform("median")
    m1 = own.groupby(P.t.dt.floor("min")).median()
    # 계단 = 지속되는 수준 변화. 경계마다 "뒤 60분 중앙값 − 앞 60분 중앙값" — 10분짜리 일시 하강(간섭 등)은 계단이 아니다
    best, at = 0.0, None
    for b in m1.index.floor("10min").unique()[1:]:
        pre = m1[(m1.index >= b - pd.Timedelta("60min")) & (m1.index < b)]
        post = m1[(m1.index >= b) & (m1.index < b + pd.Timedelta("60min"))]
        if len(pre) < 30 or len(post) < 30:
            continue
        s = float(post.median() - pre.median())
        if abs(s) > abs(best):
            best, at = s, b
    if at is None or abs(best) < STEP_MIN_DB:
        return {"found": False, "max_shift_db": round(best, 2), "at": str(at)}
    # 1분 단위로 다시 짚는다 — 앞 60분 중앙값과의 차이가 절반을 넘는 첫 분 (앞뒤 10분 안)
    prev = float(m1[(m1.index >= at - pd.Timedelta("60min")) & (m1.index < at)].median())
    w = m1[(m1.index >= at - pd.Timedelta("10min")) & (m1.index < at + pd.Timedelta("10min"))]
    cross = w[(w - prev).abs() >= abs(best) / 2]
    return {"found": True, "at": str(cross.index[0] if len(cross) else at), "size_db": round(best, 2)}


def table(d: pd.DataFrame, step: dict) -> list[dict]:
    n_ships = d.mmsi.nunique()
    after = d.t >= pd.Timestamp(step["at"]) if step.get("found") else None
    rows = []
    for col in d.columns:
        pre = next((p for p in PREFIXES if col.startswith(p)), None)
        if pre is None:
            continue
        code = col[len(pre):]
        x = d[col].fillna(0).astype(bool)
        if not x.any():
            continue
        rule = d.get(f"y_rule__{code}")
        r = {"model": pre.rstrip("_"), "code": code, "rows": int(x.sum()),
             "ships": int(d.mmsi[x].nunique()), "ship_share": round(d.mmsi[x].nunique() / n_ships, 3),
             "nopos_share": round(float((~d.has_pos[x].astype(bool)).mean()), 3),
             "overlap_rule": (round(float((x & rule.fillna(0).astype(bool)).sum() / x.sum()), 3)
                              if rule is not None and pre != "y_rule__" else None),
             "msg_top": {int(k): int(v) for k, v in d.msg_type[x].value_counts().head(3).items()}}
        if after is not None:
            r["rate_before"] = round(float(x[~after].mean()), 4)
            r["rate_after"] = round(float(x[after].mean()), 4)
        rows.append(r)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="?", default="real", help="risk_map_<src>.parquet 의 <src> (real·ds033 …)")
    a = ap.parse_args()
    path = OUT / f"risk_map_{a.src}.parquet"
    d = pd.read_parquet(path)
    d["t"] = pd.to_datetime(d.vsi_time)
    step = detect_step(d)
    rows = table(d, step)
    doc = {"src": a.src, "rows": len(d), "ships": int(d.mmsi.nunique()), "step": step, "codes": rows}
    (OUT / f"real_sanity_{a.src}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"{a.src}: {len(d):,}행 · {d.mmsi.nunique()}척 · 수신소 계단 "
          + (f"{step['at']} {step['size_db']:+.1f} dB" if step.get("found") else "없음"))
    T = pd.DataFrame(rows)
    cols = ["model", "code", "rows", "ships", "ship_share", "nopos_share", "overlap_rule"]
    if step.get("found"):
        cols += ["rate_before", "rate_after"]
    with pd.option_context("display.width", 200, "display.max_rows", 200):
        print(T[cols].sort_values(["code", "model"]).to_string(index=False))
    print(f"→ {OUT / f'real_sanity_{a.src}.json'}")


if __name__ == "__main__":
    main()
