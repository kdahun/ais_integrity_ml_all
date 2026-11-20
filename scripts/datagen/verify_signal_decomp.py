"""신호 세기 분해 검증 — 생성 데이터의 TX_WEAK 정답으로 "송신 측 유효 세기 약함"을 채점한다 (2026-11-20, C2)

생성 데이터에서 정답으로 채점할 수 있는 것은 <b>송신 측 세기</b>뿐이다. 생성기는 가림(섀도)을 위치가 아니라 배 세션마다
시간에 무작위로 넣고, 혼잡·간섭 효과는 SNR 에 넣지 않는다 → 해역 지도·혼잡·간섭은 정답이 없다(이 스크립트는 보지 않는다).

배 단위 채점 (정답 = 그 배의 어느 행이든 truth_msg 에 TX_WEAK)
    ① 크기      tx_level == "약함"                      (식 (9)(10): a ≤ −5.5 dB · |a| ≥ 2·SE · 식별 · 간헐 제외)
                식별 = 격자 5칸 이상 또는 다른 배와 같이 지난 칸 1칸 이상 (2026-11-20 완화)
    ② 지속성    persist == "늘 약함"                     (식 (11): 약한 시간 비율 ≥ 80 %)
    ③ 둘 다
    비교 기준  기존 규칙 rule_slow_kind == TX_WEAK 인 배 (REPORT_RATE_SLOW 의 TX_WEAK 갈래)
민감도 — 설계값(경계 dB · 격자 수 · SE 배수 · 지속 비율)을 바꿔 F1 이 유지되는지

    ./venv/Scripts/python.exe scripts/datagen/verify_signal_decomp.py ds033
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "output" / "datagen"


def prf(pred: pd.Series, truth: pd.Series) -> dict:
    tp = int((pred & truth).sum()); fp = int((pred & ~truth).sum()); fn = int((~pred & truth).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 3), "recall": round(r, 3), "f1": round(f, 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", nargs="?", default="ds033")
    a = ap.parse_args()
    S = pd.read_parquet(OUT / f"signal_{a.src}_ships.parquet").set_index("mmsi")
    R = pd.read_parquet(OUT / f"risk_map_{a.src}.parquet", columns=["mmsi", "truth_msg", "rule_slow_kind"])
    truth_ships = set(R.mmsi[R.truth_msg.fillna("").str.contains("TX_WEAK")])
    rule_ships = set(R.mmsi[R.rule_slow_kind == "TX_WEAK"])
    truth = S.index.to_series().isin(truth_ships)
    print(f"[{a.src}] Class A 선박 {len(S):,} · TX_WEAK 정답 {int(truth.sum())} (전체 정답 {len(truth_ships)}) · "
          f"식별된 배 {int(S.identified.sum())} (정답 중 {int((truth & S.identified).sum())})")

    res = {}
    cases = {
        "① 크기(약함)": S.tx_level == "약함",
        "①′ 약함 + 약함(간헐)": S.tx_level.isin(["약함", "약함(간헐)"]),
        "①″ 옛 식별(격자 5칸만)": (S.n_cells >= 5) & S.tx_level.isin(["약함", "약함(간헐)"]),
        "② 지속성(늘 약함)": S.persist == "늘 약함",
        "③ 크기 + 지속성": (S.tx_level == "약함") & (S.persist == "늘 약함"),
        "기존 규칙 TX_WEAK": S.index.to_series().isin(rule_ships),
    }
    print("\n배 단위 (Class A 전체 — 구분 불가 배는 '약함 아님'으로 셈)")
    for k, p in cases.items():
        res[k] = prf(p, truth)
        print(f"  {k:<18} {res[k]}")
    idm = S.identified
    print("\n식별된 배만 (격자 5칸 이상 또는 다른 배와 같은 칸)")
    for k, p in cases.items():
        r = prf(p[idm], truth[idm])
        res[k + " · 식별"] = r
        print(f"  {k:<18} {r}")

    # 정답 배의 a 분포 — 생성기 TX_WEAK 는 −8~−15 dB
    print("\n정답 배의 a(dB):", S.a_db[truth].describe().round(2).to_dict())
    print("정답 아닌 배의 a(dB):", S.a_db[~truth].describe().round(2).to_dict())
    miss = S[truth & (S.tx_level != "약함")]
    print("놓친 정답 배의 이유:", miss.tx_level.value_counts().to_dict())

    # 민감도
    print("\n민감도 (① 크기, Class A 전체 기준 F1) — 열: 식별 방식 · 간헐 제외 · SE 배수")
    sens = []
    known = S.env_cells_known.fillna(0)
    steady = S.persist.isin(["늘 약함", "판정 불가"])
    for bound in (-3.5, -4.5, -5.5, -6.5, -8.0):
        for ident_k, ident in (("5칸만", S.n_cells >= 5), ("5칸|같은칸", (S.n_cells >= 5) | (known >= 1))):
            for drop in (False, True):
                for k in (1.5, 2.0, 2.5):
                    p = ident & (S.a_db <= bound) & (S.a_db.abs() >= k * S.se_db)
                    if drop:
                        p = p & steady
                    r = prf(p, truth)
                    sens.append({"bound_db": bound, "ident": ident_k, "drop_intermittent": drop, "se_k": k, **r})
    T = pd.DataFrame(sens)
    piv = T.pivot_table(index=["bound_db"], columns=["ident", "drop_intermittent", "se_k"], values="f1")
    print(piv.to_string())
    print("\n민감도 (② 지속 비율 문턱)")
    for hi in (0.6, 0.7, 0.8, 0.9):
        p = (S.n_hours.fillna(0) >= 3) & (S.weak_hour_frac >= hi)
        print(f"  ≥ {hi:.0%}: {prf(p, truth)}")
    out = {"src": a.src, "results": res, "sensitivity": sens}
    (OUT / f"signal_{a.src}_verify.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장 signal_{a.src}_verify.json")


if __name__ == "__main__":
    main()
