#!/usr/bin/env python3
"""미분류(Unknown) 이벤트 — 게이트로 골라 선형·비선형 방식으로 묶고 견준다.

    ./venv/bin/python scripts/datagen/unknown_cluster.py
    ./venv/bin/python scripts/datagen/unknown_cluster.py --methods all
    ./venv/bin/python scripts/datagen/unknown_cluster.py --methods dbscan,hdbscan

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

## 선형 vs 비선형 — 왜 여러 방식을 함께 돌리나

DBSCAN 은 밀도 기반이라 구(球) 모양을 가정하진 않지만, 거리를 <b>원래 feature 축
그대로의 표준화 유클리드</b>로 잰다. 축이 서로 얽혀 있거나 군집이 휘어 있으면
못 본다. 그래서 이것을 <b>선형 기준선</b>으로 두고, 공간을 비선형으로 바꾸거나
비등방(非等方) 군집을 허용하는 방식들과 나란히 돌려 비교한다.

    dbscan       기준선 — 표준화 유클리드 원공간의 밀도
    hdbscan      밀도가 서로 다른 군집을 동시에. eps 를 안 정해도 된다
    kpca_dbscan  RBF 커널 PCA 로 비선형 임베딩한 뒤 밀도로 묶는다
    spectral     친화도 그래프의 라플라시안 — 경계가 진짜 비선형 (O(n^2))
    gmm          full 공분산 가우시안 혼합 — 축에 안 맞는 길쭉한 군집

<b>생성 데이터라 정답지가 있다.</b> 그래서 눈대중이 아니라 숫자로 줄 세운다 —
군집 수·잡음 비율·실루엣에 더해 정답 라벨 대비 <b>순도(purity)와 ARI</b> 를 낸다.
순도는 "군집 하나가 한 가지 정답으로 얼마나 깨끗한가", ARI 는 "군집 나눔 전체가
정답 나눔과 얼마나 같은가" 다. 둘 다 잡음(-1)은 빼고 잰다.

주의 — 게이트(Unknown 고르기)는 <b>모든 방식이 똑같은 것</b>을 쓴다. 그래야 군집
방식만의 차이를 본다.

군집마다 남기는 것 — 크기·고유 MMSI 수·지속일수·대표 표본·정상 대비 z-프로파일.
z-프로파일은 "이 군집이 정상과 어느 축에서 얼마나 다른가"라 새 기준의 후보 이름을
사람이 붙일 수 있게 해 준다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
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


# ── 군집 방식들 ──────────────────────────────────────────────────────────────
#
# 전부 같은 입력 Zu(표준화된 Unknown 행렬)를 받아 라벨 배열을 돌려준다.
# 잡음은 -1 로 표시한다 (DBSCAN 규약). GMM·스펙트럴은 잡음 개념이 없어 -1 이 안 나온다.

SPECTRAL_CAP = 6_000     # O(n^2) — 친화도 행렬이 이 이상이면 메모리가 터진다
KPCA_FIT_CAP = 5_000     # 커널 PCA 도 fit 이 O(n^2). 부분표본에 맞추고 전체를 변환한다


def clu_dbscan(Z, eps, seed):
    """기준선 — 표준화 유클리드 원공간의 밀도."""
    from sklearn.cluster import DBSCAN
    lab = DBSCAN(eps=eps, min_samples=MIN_SAMPLES, n_jobs=-1).fit_predict(Z)
    return lab, {"eps": round(float(eps), 3), "min_samples": MIN_SAMPLES}


def clu_hdbscan(Z, eps, seed):
    """밀도가 서로 다른 군집을 동시에 — eps 를 안 정해도 된다.

    DBSCAN 은 eps 하나로 온 공간을 재서, 촘촘한 군집에 맞추면 성긴 군집이 잡음이
    되고 성긴 쪽에 맞추면 촘촘한 것들이 하나로 뭉친다. HDBSCAN 은 eps 를 훑으며
    만들어지는 군집 계층에서 <b>오래 버티는</b> 가지만 남겨 그 상충을 피한다.
    """
    from sklearn.cluster import HDBSCAN
    lab = HDBSCAN(min_cluster_size=MIN_SAMPLES, n_jobs=-1).fit_predict(Z)
    return lab, {"min_cluster_size": MIN_SAMPLES}


def clu_kpca_dbscan(Z, eps, seed):
    """RBF 커널 PCA 로 비선형 임베딩한 뒤 밀도로 묶는다.

    커널 PCA 는 원공간에서 휘어 있는 구조를 펴 준다. fit 이 O(n^2) 이라 부분표본에
    맞추고 전체를 변환한다 — 주성분은 데이터가 스스로 정하므로 표본으로도 충분하다.
    감마는 기본값(1/차원) 대신 <b>중앙값 휴리스틱</b>을 쓴다 — 쌍거리 중앙값을
    척도로 삼아야 커널이 전부 0 이나 전부 1 로 뭉개지지 않는다.
    """
    import numpy as np
    from scipy.spatial.distance import pdist
    from sklearn.cluster import DBSCAN
    from sklearn.decomposition import KernelPCA
    from sklearn.neighbors import NearestNeighbors

    rng = np.random.default_rng(seed)
    idx = rng.choice(len(Z), min(KPCA_FIT_CAP, len(Z)), replace=False)
    sub = Z[idx]
    med = float(np.median(pdist(sub[:min(len(sub), 1500)])))
    gamma = 1.0 / (2 * med ** 2) if med > 0 else None
    n_comp = int(min(10, sub.shape[1]))
    kp = KernelPCA(n_components=n_comp, kernel="rbf", gamma=gamma,
                   random_state=seed).fit(sub)
    E = kp.transform(Z)

    # 임베딩은 축척이 달라 eps 를 다시 잡는다 — 같은 규칙(kNN 평균거리의 중앙값)
    d, _ = NearestNeighbors(n_neighbors=K_NEIGHBORS).fit(E).kneighbors(E)
    e2 = float(np.percentile(d.mean(axis=1), 50))
    lab = DBSCAN(eps=e2, min_samples=MIN_SAMPLES, n_jobs=-1).fit_predict(E)
    return lab, {"gamma": round(gamma, 5) if gamma else None,
                 "n_components": n_comp, "eps": round(e2, 3),
                 "fit_rows": int(len(sub))}


def clu_spectral(Z, eps, seed, n_clusters=8):
    """RBF 친화도 그래프의 라플라시안 — 경계가 진짜 비선형.

    점들을 그래프로 보고 <b>연결이 약한 곳을 자른다.</b> 초승달처럼 서로를 감싼
    모양도 가른다. 다만 친화도 행렬이 n^2 라 부분표본에서만 돌리고, 나머지 행은
    가장 가까운 표본의 군집을 물려받는다.
    """
    import numpy as np
    from sklearn.cluster import SpectralClustering
    from sklearn.neighbors import NearestNeighbors

    rng = np.random.default_rng(seed)
    idx = (rng.choice(len(Z), SPECTRAL_CAP, replace=False)
           if len(Z) > SPECTRAL_CAP else np.arange(len(Z)))
    sub = Z[idx]
    sc = SpectralClustering(n_clusters=n_clusters, affinity="nearest_neighbors",
                            n_neighbors=15, assign_labels="kmeans",
                            random_state=seed, n_jobs=-1)
    lab_sub = sc.fit_predict(sub)
    if len(idx) == len(Z):
        return lab_sub, {"n_clusters": n_clusters, "fit_rows": int(len(sub))}
    _, j = NearestNeighbors(n_neighbors=1).fit(sub).kneighbors(Z)
    return lab_sub[j[:, 0]], {"n_clusters": n_clusters,
                              "fit_rows": int(len(sub)),
                              "확장": "최근접 표본의 군집을 물려받음"}


def clu_gmm(Z, eps, seed, k_range=(4, 12)):
    """full 공분산 가우시안 혼합 — 축에 안 맞는 길쭉한 군집.

    DBSCAN 이 등방(等方) 거리로만 재는 것과 달리, 성분마다 공분산을 따로 추정해
    기울어진 타원을 허용한다. 성분 수는 BIC 최소로 고른다.
    """
    from sklearn.mixture import GaussianMixture
    best, best_bic, best_k = None, None, None
    for k in range(k_range[0], k_range[1] + 1):
        g = GaussianMixture(n_components=k, covariance_type="full",
                            random_state=seed, reg_covar=1e-4).fit(Z)
        b = float(g.bic(Z))
        if best_bic is None or b < best_bic:
            best, best_bic, best_k = g, b, k
    return best.predict(Z), {"n_components": best_k, "bic": round(best_bic, 1)}


METHODS = {
    "dbscan":      ("DBSCAN (선형 기준선)",              clu_dbscan),
    "hdbscan":     ("HDBSCAN (비선형·가변밀도)",         clu_hdbscan),
    "kpca_dbscan": ("커널PCA(RBF) → DBSCAN (비선형 임베딩)", clu_kpca_dbscan),
    "spectral":    ("스펙트럴 (비선형 그래프 절단)",      clu_spectral),
    "gmm":         ("가우시안 혼합 full (비등방)",        clu_gmm),
}
LINEAR = {"dbscan"}


# ── 채점 ────────────────────────────────────────────────────────────────────

def truth_key(s):
    """정답지 라벨 문자열 → 대표 라벨 하나. 빈 문자열은 '(없음)'."""
    s = (s or "").strip()
    return s.split("|")[0] if s else "(없음)"


def score(lab, truth, Z):
    """군집 결과를 숫자로. 잡음(-1)은 순도·ARI 에서 뺀다.

    순도  군집마다 가장 흔한 정답이 차지하는 비율의 가중 평균. 1 에 가까울수록
          군집 하나가 한 가지 정답으로 깨끗하다. 군집을 잘게 쪼갤수록 쉽게 오르니
          군집 수와 함께 봐야 한다.
    ARI   군집 나눔 전체가 정답 나눔과 얼마나 같은가. 우연 수준이 0 이라 군집 수가
          달라도 견줄 수 있다 — 방식 비교에는 이쪽이 더 공정하다.
    """
    import numpy as np
    from sklearn.metrics import adjusted_rand_score, silhouette_score

    lab = np.asarray(lab)
    ok = lab >= 0
    n_clu = len({int(x) for x in lab[ok]})
    noise = int((~ok).sum())
    out = {"clusters": n_clu, "noise": noise,
           "noise_pct": round(noise / len(lab) * 100, 1)}
    if n_clu < 1 or int(ok.sum()) < 2:
        out.update(purity=None, ari=None, silhouette=None)
        return out

    t = np.asarray([truth_key(x) for x in truth])[ok]
    l = lab[ok]
    hit = 0
    for c in {int(x) for x in l}:
        m = l == c
        _, cnt = np.unique(t[m], return_counts=True)
        hit += int(cnt.max())
    out["purity"] = round(hit / len(l), 3)
    out["ari"] = round(float(adjusted_rand_score(t, l)), 3)
    out["silhouette"] = None
    try:
        if n_clu >= 2:
            idx = np.arange(len(l))
            if len(idx) > 20_000:
                idx = np.random.default_rng(0).choice(idx, 20_000, replace=False)
            out["silhouette"] = round(
                float(silhouette_score(Z[ok][idx], l[idx])), 3)
    except ValueError:
        pass
    return out


def dossiers_of(U, lab, feats, mu, sd, top=12):
    """군집마다 서류철 — 크기·선박·대표 축(z)·정답지 라벨."""
    import numpy as np
    U = U.copy()
    U["cluster"] = lab
    out = []
    for cid in sorted({int(x) for x in lab if x >= 0}):
        g = U[U.cluster == cid]
        z = ((g[feats].mean() - mu) / sd).abs().sort_values(ascending=False)
        truth = (g.truth_msg.str.split("|").explode().replace("", np.nan)
                 .dropna().value_counts().head(5).to_dict())
        out.append({
            "cluster": int(cid), "rows": int(len(g)),
            "vessels": int(g.mmsi.nunique()),
            "days": int(g.vsi_time.dt.date.nunique()),
            "gate_score_median": round(float(g.gate_score.median()), 3),
            "z_profile": [{"feature": k, "z": round(float(v), 2)}
                          for k, v in z.head(6).items()],
            "truth_labels": truth,
        })
    out.sort(key=lambda d: -d["rows"])
    return out[:top]


def main() -> int:
    import numpy as np

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--table", type=Path, default=OUT / "ml_table.parquet")
    ap.add_argument("--eps", type=float, default=None,
                    help="DBSCAN 이웃 거리. 안 주면 Unknown 거리의 25 백분위")
    ap.add_argument("--methods", default="all",
                    help="쉼표로 나열하거나 all — " + " / ".join(METHODS))
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=OUT / "unknown_clusters.json")
    a = ap.parse_args()

    names = (list(METHODS) if a.methods.strip().lower() == "all"
             else [m.strip() for m in a.methods.split(",") if m.strip()])
    bad = [m for m in names if m not in METHODS]
    if bad:
        raise SystemExit(f"모르는 방식 {bad} — 쓸 수 있는 것: {list(METHODS)}")

    table = pd.read_parquet(a.table)
    codes = json.loads((OUT / "ml_codes.json").read_text(encoding="utf-8"))["codes"]
    feats = json.loads((OUT / "ml_features.json").read_text(encoding="utf-8"))
    if "site_id" in table.columns:
        print(f"[입력] {a.table.name} · 수신소 "
              f"{sorted(table.site_id.dropna().unique().tolist())}")
    scaler, nn, gate = build(table, codes, feats)

    # 판정 풀 — 라벨 없는 비(非)train 행. train 을 빼는 이유는 참조 지도가 그걸로
    # 만들어졌기 때문이다. 자기 자신을 다시 판정하면 거리가 인위적으로 가까워진다.
    n_label = table[codes].sum(axis=1)
    pool = table.index[(table.split != "train") & (n_label == 0)]
    rng = np.random.default_rng(a.seed)
    if len(pool) > POOL_CAP:
        pool = pd.Index(rng.choice(pool.to_numpy(), POOL_CAP, replace=False))
    print(f"[풀] 라벨 없는 비-train {len(pool):,}행")

    Z = scaler.transform(table.loc[pool, feats].fillna(0.0))
    dist, _ = nn.kneighbors(Z)
    gscore = dist.mean(axis=1)
    unk = gscore > gate
    print(f"[Unknown] {unk.sum():,}행 ({unk.mean()*100:.2f}%)")

    U = table.loc[pool[unk]].copy()
    U["gate_score"] = gscore[unk]
    Zu = Z[unk]
    truth = U.truth_msg.fillna("").tolist()
    eps = a.eps if a.eps else float(np.percentile(gscore[unk], 25))

    base = table[(table.split == "train") & (n_label == 0)]
    mu, sd = base[feats].mean(), base[feats].std().replace(0, np.nan)

    results = {}
    for m in names:
        title, fn = METHODS[m]
        print(f"\n[{m}] {title} …", flush=True)
        t0 = time.time()
        try:
            lab, params = fn(Zu, eps, a.seed)
        except Exception as e:            # 한 방식이 죽어도 나머지 결과는 본다
            print(f"  ✗ 실패 — {type(e).__name__}: {e}")
            results[m] = {"title": title, "error": f"{type(e).__name__}: {e}"}
            continue
        sc = score(lab, truth, Zu)
        sc.update(title=title, kind="선형" if m in LINEAR else "비선형",
                  params=params, seconds=round(time.time() - t0, 1),
                  dossiers=dossiers_of(U, lab, feats, mu, sd))
        results[m] = sc
        print(f"  군집 {sc['clusters']}개 · 잡음 {sc['noise']:,}행"
              f"({sc['noise_pct']}%) · 순도 {sc['purity']} · ARI {sc['ari']}"
              f" · {sc['seconds']}초")

    # ── 비교표
    print(f"\n  {'방식':16s} {'종류':6s} {'군집':>5s} {'잡음%':>7s} "
          f"{'순도':>6s} {'ARI':>7s} {'실루엣':>7s} {'초':>7s}")
    print("  " + "─" * 70)
    for m in names:
        r = results.get(m, {})
        if "error" in r:
            print(f"  {m:16s} {'실패':6s} {r['error'][:44]}")
            continue
        g = lambda k: "—" if r.get(k) is None else f"{r[k]}"
        print(f"  {m:16s} {r['kind']:6s} {r['clusters']:>5d} {r['noise_pct']:>7.1f} "
              f"{g('purity'):>6s} {g('ari'):>7s} {g('silhouette'):>7s} "
              f"{r['seconds']:>7.1f}")

    # ── 방식마다 상위 군집
    for m in names:
        r = results.get(m, {})
        if "error" in r or not r.get("dossiers"):
            continue
        print(f"\n── {m} — 상위 군집")
        print(f"  {'군집':>4s} {'행':>8s} {'선박':>6s} {'대표 축(z)':38s} 정답지 라벨")
        for d in r["dossiers"][:8]:
            axes = ", ".join(f"{t['feature']}={t['z']}" for t in d["z_profile"][:3])
            print(f"  {d['cluster']:>4d} {d['rows']:>8,} {d['vessels']:>6,} "
                  f"{axes:38.38s} {list(d['truth_labels'])[:2]}")

    a.out.write_text(json.dumps({
        "table": str(a.table), "gate": gate, "k": K_NEIGHBORS,
        "gate_pct": GATE_PCT, "eps": eps, "min_samples": MIN_SAMPLES,
        "seed": a.seed, "pool": int(len(pool)), "unknown": int(unk.sum()),
        "methods": results,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장 {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
