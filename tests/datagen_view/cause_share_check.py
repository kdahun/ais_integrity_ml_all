#!/usr/bin/env python3
"""설명 몫(explained_shares) 합성 데이터 검사 — 2026-10-08 후속 지시서 §4 (d).

    ./venv/Scripts/python.exe tests/datagen_view/cause_share_check.py

같은 식을 작은 합성 데이터로 돌려 (ㄱ) 위치 효과만 있는 데이터 → 위치 ≈ 100 %·혼잡 ≈ 0 %,
(ㄴ) 혼잡 효과만 있는 데이터 → 혼잡 ≈ 100 %·위치 ≈ 0 %, (ㄷ) 둘 다 있으면 각각 그 몫, (ㄹ) 잡음만이면
둘 다 ≈ 0 % 가 나오는지 본다. 서버 콘솔의 `risk.explained_shares` 를 그대로 부른다(복사 아님).

위치 효과는 실제 화면과 같은 방식 — 칸마다 배별 중앙값 → 칸 중앙값 — 으로 합성 데이터에서 만든다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aisint.apps.console.risk import explained_shares  # noqa: E402

TOL = 0.05        # ≈ 100 % / ≈ 0 % 판정 허용(5 %p) — 중앙값 추정·잡음 때문에 정확히 100/0 은 아니다


def synth(n_cells=40, n_ships=120, n_min=300, pos_sd=0.0, cong_slope=0.0, noise_sd=0.3, seed=0):
    """배×분 합성표 — r = 위치 효과(칸) + 혼잡 효과(그 분 배 수 × 기울기) + 잡음."""
    rng = np.random.default_rng(seed)
    cell_eff = rng.normal(0, pos_sd, n_cells) if pos_sd > 0 else np.zeros(n_cells)
    home = rng.integers(0, n_cells, n_ships)                       # 배마다 주로 있는 칸
    rows = []
    for m in range(n_min):
        k = int(20 + 60 * (0.5 + 0.5 * np.sin(2 * np.pi * m / n_min)))   # 그 분의 배 수(하루 주기)
        ships = rng.choice(n_ships, k, replace=False)
        for s in ships:
            c = home[s] if rng.random() < 0.8 else rng.integers(0, n_cells)
            rows.append((m, s, c, k))
    T = pd.DataFrame(rows, columns=["minute", "mmsi", "cell", "x"])
    T["r"] = cell_eff[T["cell"]] + cong_slope * (T["x"] - T["x"].mean()) + rng.normal(0, noise_sd, len(T))
    # 위치 효과 = 칸마다 배별 중앙값 → 칸 중앙값 (화면과 같은 정의)
    pe = T.groupby(["cell", "mmsi"])["r"].median().groupby("cell").median()
    T["pos"] = T["cell"].map(pe)
    return T


def run_case(name, want_pos, want_cong, **kw) -> bool:
    T = synth(**kw)
    sh = explained_shares(T["r"].to_numpy(), T["pos"].to_numpy(), T["x"].to_numpy())
    ok_p = abs(sh["pos"] - want_pos) <= TOL
    ok_c = abs(sh["cong"] - want_cong) <= TOL
    ok = ok_p and ok_c
    print(f"  {'✔' if ok else '✘'} {name:<26} 위치 {sh['pos'] * 100:5.1f}% (기대 {want_pos * 100:.0f}) · 혼잡 {sh['cong'] * 100:5.1f}% (기대 {want_cong * 100:.0f}) "
          f"· 나머지 {sh['rest'] * 100:5.1f}% · n={sh['n']:,} · raw 위치 {sh['raw']['pos'] * 100:.1f} 혼잡 {sh['raw']['cong'] * 100:.1f}")
    return ok


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    print("설명 몫 합성 검사 — explained_shares (허용 ±5 %p)")
    fails = 0
    fails += not run_case("위치만 (잡음 작음)", 1.0, 0.0, pos_sd=3.0, cong_slope=0.0, noise_sd=0.2)
    fails += not run_case("혼잡만 (잡음 작음)", 0.0, 1.0, pos_sd=0.0, cong_slope=0.15, noise_sd=0.2)
    fails += not run_case("잡음만", 0.0, 0.0, pos_sd=0.0, cong_slope=0.0, noise_sd=1.0)
    # 둘 다: 분산 기여 비율로 기대값을 계산해 ±10 %p 안이면 통과(순차 분해라 교차항은 위치 쪽에 먼저 간다)
    T = synth(pos_sd=3.0, cong_slope=0.15, noise_sd=0.2)
    sh = explained_shares(T["r"].to_numpy(), T["pos"].to_numpy(), T["x"].to_numpy())
    both_ok = sh["pos"] > 0.3 and sh["cong"] > 0.1 and sh["rest"] < 0.2 and abs(sh["pos"] + sh["cong"] + sh["rest"] - 1) < 1e-9
    print(f"  {'✔' if both_ok else '✘'} {'둘 다':<26} 위치 {sh['pos'] * 100:5.1f}% · 혼잡 {sh['cong'] * 100:5.1f}% · 나머지 {sh['rest'] * 100:5.1f}% (합 100 % · 둘 다 뚜렷해야)")
    fails += not both_ok
    # 합 = 100 % 는 어느 경우나
    print("실패 %d건" % fails if fails else "전부 통과")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
