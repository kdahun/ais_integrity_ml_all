#!/usr/bin/env python3
"""미분류(Unknown) 이벤트 — 게이트로 골라 DBSCAN 으로 묶는다.

    ./venv/bin/python scripts/datagen/unknown_cluster.py --source datagen
    ./venv/bin/python scripts/datagen/unknown_cluster.py --source real

## Unknown 이 무엇인가

룰베이스가 <b>아무 코드도 안 붙인</b> 행이다. "정상"이 아니라 "판정하지 못했다"에
가깝다 — 룰은 자기가 아는 모양만 보고, 모르는 모양은 조용히 지나간다. 실해역에서
이 행이 전체의 대부분이고, 그 안에 아직 이름이 없는 위반이 섞여 있다.

## 어떻게 고르나 — 거리 게이트

정상 행들이 만드는 <b>참조 지도</b>에서 얼마나 떨어져 있는지로 잰다.

  ① 라벨이 하나도 없는 train 행을 표본해 참조 지도를 만든다 (정상의 모양)
  ② 각 행에서 가장 가까운 k개 이웃까지의 평균 거리를 구한다 (= 이상도)
  ③ 정상 valid 행 거리의 p99 를 문턱으로 삼는다 — 정상의 99% 는 이 안에 든다
  ④ 문턱을 넘은 행이 Unknown 이다

문턱을 백분위로 잡는 이유는 절대 거리에 뜻이 없기 때문이다. feature 축척이 바뀌면
거리도 바뀌지만, "정상의 99% 가 드는 범위"는 축척과 무관하다.

## 어떻게 묶나 — DBSCAN

Unknown 행을 그대로 사람에게 주면 수만 건이라 볼 수 없다. 비슷한 것끼리 묶어
<b>서류철</b> 몇 개로 줄인다.

DBSCAN 을 쓰는 이유는 <b>군집 수를 미리 정하지 않아도</b> 되고 <b>잡음을 남겨</b>
두기 때문이다. k-means 는 모든 점을 어딘가에 넣어야 해서, 한 번씩 튀는 행까지 억지로
군집이 된다. Unknown 은 대부분이 잡음이고 그중 일부만 되풀이되는 패턴이라 DBSCAN 이
맞는다.

  eps      이웃으로 칠 거리. 정상 거리 분포의 중앙값에서 시작해, 군집이 너무 잘게
           쪼개지면(또는 하나로 뭉치면) 조정한다
  min_samples  그만큼 모여야 군집으로 친다. 한두 건짜리 우연을 걸러 낸다

군집마다 남기는 것 — 크기·고유 MMSI 수·지속일수·대표 표본·정상 대비 z-프로파일.
z-프로파일은 "이 군집이 정상과 어느 축에서 얼마나 다른가"라 새 기준의 후보 이름을
사람이 붙일 수 있게 해 준다.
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
OUT = ROOT / "output" / "datagen"

K_NEIGHBORS = 7          # 특허 도 4 "Nearest 7 Samples" 와 같은 값
GATE_PCT = 99.0          # 정상 valid 거리의 백분위
REF_CAP = 60_000         # 참조 지도 표본 상한 (거리 계산 비용)
POOL_CAP = 200_000       # Unknown 판정 풀 상한
MIN_SAMPLES = 20         # DBSCAN


def build(table: pd.DataFrame, codes: list[str], feats: list[str], seed: int = 42):
    from sklearn.neighbors import NearestNeighbors
    from sklearn.preprocessing import StandardScaler

    rng = np.random.default_rng(seed)
    n_label = table[codes].sum(axis=1)
    clean = table.index[(table.split == "train") & (n_label == 0)]
    if len(clean) > REF_CAP:
        clean = pd.Index(rng.choice(clean.to_numpy(), REF_CAP, replace=False))
    print(f"[참조] 정상 train {len(clean):,}행")

    scaler = StandardScaler()
    ref = scaler.fit_transform(table.loc[clean, feats].fillna(0.0))
    nn = NearestNeighbors(n_neighbors=K_NEIGHBORS).fit(ref)

    # 게이트 — 정상 valid 행 거리의 p99
    va = table.index[(table.split == "valid") & (n_label == 0)]
    if len(va) > 50_000:
        va = pd.Index(rng.choice(va.to_numpy(), 50_000, replace=False))
    dv, _ = nn.kneighbors(scaler.transform(table.loc[va, feats].fillna(0.0)))
    gate = float(np.percentile(dv.mean(axis=1), GATE_PCT))
    print(f"[게이트] 정상 valid {len(va):,}행의 p{GATE_PCT:.0f} = {gate:.3f}")
    return scaler, nn, gate


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table.parquet")
    ap.add_argument("--eps", type=float, default=None)
    ap.add_argument("--out", type=Path, default=OUT / "unknown_clusters.json")
    a = ap.parse_args()

    from sklearn.cluster import DBSCAN

    table = pd.read_parquet(a.table)
    codes = json.loads((OUT / "ml_codes.json").read_text())["codes"]
    feats = json.loads((OUT / "ml_features.json").read_text())
    scaler, nn, gate = build(table, codes, feats)

    # 판정 풀 — 라벨 없는 비(非)train 행. train 을 빼는 이유는 참조 지도가 그걸로
    # 만들어졌기 때문이다. 자기 자신을 다시 판정하면 거리가 인위적으로 가까워진다.
    n_label = table[codes].sum(axis=1)
    pool = table.index[(table.split != "train") & (n_label == 0)]
    rng = np.random.default_rng(42)
    if len(pool) > POOL_CAP:
        pool = pd.Index(rng.choice(pool.to_numpy(), POOL_CAP, replace=False))
    print(f"[풀] 라벨 없는 비-train {len(pool):,}행")

    Z = scaler.transform(table.loc[pool, feats].fillna(0.0))
    dist, _ = nn.kneighbors(Z)
    score = dist.mean(axis=1)
    unk = score > gate
    print(f"[Unknown] {unk.sum():,}행 ({unk.mean()*100:.2f}%)")

    U = table.loc[pool[unk]].copy()
    U["gate_score"] = score[unk]
    Zu = Z[unk]

    eps = a.eps if a.eps else float(np.percentile(score[unk], 25))
    lab = DBSCAN(eps=eps, min_samples=MIN_SAMPLES, n_jobs=-1).fit_predict(Zu)
    U["cluster"] = lab
    n_clu = len({x for x in lab if x >= 0})
    noise = int((lab < 0).sum())
    print(f"[DBSCAN] eps={eps:.3f} min_samples={MIN_SAMPLES} → 군집 {n_clu}개 · 잡음 {noise:,}행")

    # 정상 기준 z-프로파일 — 이 군집이 정상과 어느 축에서 다른가
    base = table[(table.split == "train") & (n_label == 0)]
    mu, sd = base[feats].mean(), base[feats].std().replace(0, np.nan)

    dossiers = []
    for cid in sorted({x for x in lab if x >= 0}):
        g = U[U.cluster == cid]
        z = ((g[feats].mean() - mu) / sd).abs().sort_values(ascending=False)
        top = [{"feature": k, "z": round(float(v), 2)} for k, v in z.head(6).items()]
        truth = (g.truth_msg.str.split("|").explode().replace("", np.nan)
                 .dropna().value_counts().head(5).to_dict())
        dossiers.append({
            "cluster": int(cid), "rows": len(g),
            "vessels": int(g.mmsi.nunique()),
            "days": int(g.vsi_time.dt.date.nunique()),
            "gate_score_median": round(float(g.gate_score.median()), 3),
            "z_profile": top,
            "truth_labels": truth,       # 생성 데이터라 답을 볼 수 있다
        })
    dossiers.sort(key=lambda d: -d["rows"])

    print(f"\n  {'군집':>4s} {'행':>8s} {'선박':>6s} {'대표 축(z)':38s} 정답지 라벨")
    for d in dossiers[:12]:
        axes = ", ".join(f"{t['feature']}={t['z']}" for t in d["z_profile"][:3])
        print(f"  {d['cluster']:>4d} {d['rows']:>8,} {d['vessels']:>6,} {axes:38.38s} "
              f"{list(d['truth_labels'])[:2]}")

    a.out.write_text(json.dumps({
        "gate": gate, "k": K_NEIGHBORS, "gate_pct": GATE_PCT,
        "eps": eps, "min_samples": MIN_SAMPLES,
        "pool": int(len(pool)), "unknown": int(unk.sum()),
        "clusters": n_clu, "noise": noise, "dossiers": dossiers,
    }, ensure_ascii=False, indent=2))
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
