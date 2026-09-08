"""M3 — Unknown 창고 적재 + DBSCAN 서류철 생성 (DESIGN.md §3).

Codex 2026-08-18 리뷰 반영:
  · 탐색 풀 = 라벨이 하나도 없는 행만 (기존 위반 재발견 오염 제거)
  · 풀은 train 버킷 제외 → 참조 지도와 MMSI 자체가 분리됨
  · eps 자동 조정 후 반드시 최종 eps 로 재클러스터링 (버그 수정)
  · 지속성 = 고유 활동일 수 (max-min 기간 아님)
  · 유효 MMSI(≥1,000,000)만 선박 수로 집계, 무효는 별도 표기
  · z-프로파일 기준 = 정상 행 전용 중앙값·표준편차
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from sklearn.neighbors import NearestNeighbors

from ...core import config
from .classify import Engine
from ...core.codes import EVENT9

POOL_CAP = 100_000       # 판정 풀 상한 (조회 비용 통제 — 서류철 메타에 기록)
CHUNK = 20_000
SAMPLE_ROWS = 8
VIS_SAMPLE = 6_000       # 지도용 kNN 판정 표본 (분류 결과를 Unknown 과 겹쳐 보기)


def fill_warehouse(table: pd.DataFrame, bucket: pd.Series, eng: Engine) -> pd.DataFrame:
    """라벨 없는 비(非)train 행을 판정해 게이트 초과분을 창고에 적재."""
    n_label = table[EVENT9].sum(axis=1)
    pool = table.index[(bucket != "train") & (n_label == 0)]
    rng = np.random.default_rng(config.SEED)
    if len(pool) > POOL_CAP:
        pool = pd.Index(rng.choice(pool.to_numpy(), POOL_CAP, replace=False))
    print(f"[창고] 판정 풀 {len(pool):,}행 (라벨 없음 · train 제외)")

    parts = []
    for s in range(0, len(pool), CHUNK):
        rows = table.loc[pool[s:s + CHUNK]]
        _, score, _, _ = eng.query(rows)
        m = score > eng.gate["threshold"]
        part = rows.loc[m, ["mmsi", "site_id", "vsi_time", "frame", "channel",
                            "vsi_slot"]].copy()
        part["gate_score"] = score[m]
        part["row_id"] = rows.index[m]
        parts.append(part)
    store = pd.concat(parts, ignore_index=True)
    store["cluster"] = -2      # 스키마 고정: -2 = 미군집 (부분 실패 시 소비자 보호)
    store.to_parquet(config.DATA / "unknown_store.parquet")
    print(f"[창고] Unknown {len(store):,}행 적재 "
          f"({len(store) / len(pool):.1%}) → data/unknown_store.parquet")

    # 지도용 kNN 판정 표본 — 분류된 행(정상·위반)을 Unknown 과 한 화면에 겹쳐
    # 보기 위한 시각화 전용 산출물. Unknown 판정 행은 창고·군집이 담당하므로 제외.
    vis_i = pd.Index(rng.choice(pool.to_numpy(), min(VIS_SAMPLE, len(pool)),
                                replace=False))
    judged = eng.judge(table.loc[vis_i])
    label = pd.Series("NORMAL", index=judged.index)
    for c in reversed(eng.label_cols):     # 코드 우선순위: label_cols 순
        label[judged[c] == 1] = c
    label[judged["is_unknown"].to_numpy()] = "UNKNOWN"
    out = pd.DataFrame({"row_id": vis_i.to_numpy(), "label": label.to_numpy()})
    out = out[out["label"] != "UNKNOWN"].reset_index(drop=True)
    out.to_parquet(config.DATA / "judged_sample.parquet")
    print(f"[지도] kNN 판정 표본 {len(out):,}행 저장 "
          f"(정상 {(out['label'] == 'NORMAL').mean():.1%})")
    return store


def _auto_dbscan(Xu: np.ndarray) -> tuple[np.ndarray, float]:
    kd = NearestNeighbors(n_neighbors=config.DBSCAN_MIN_SAMPLES, n_jobs=-1).fit(Xu)
    eps = float(np.median(kd.kneighbors(Xu)[0][:, -1]))
    for _ in range(4):
        lab = DBSCAN(eps=eps, min_samples=config.DBSCAN_MIN_SAMPLES,
                     n_jobs=-1).fit_predict(Xu)
        sizes = pd.Series(lab[lab >= 0]).value_counts()
        if len(sizes) == 0:
            eps *= 1.5
        elif sizes.iloc[0] > 0.8 * len(lab):
            eps *= 0.67
        else:
            return lab, eps
    # 조정 루프를 다 쓴 경우에도 마지막 eps 로 반드시 재실행 (Codex 버그 수정)
    return DBSCAN(eps=eps, min_samples=config.DBSCAN_MIN_SAMPLES,
                  n_jobs=-1).fit_predict(Xu), eps


def _build_map(Xref: np.ndarray, ref_lab: np.ndarray, label_cols: list[str],
               Xu: np.ndarray, store: pd.DataFrame,
               centroids: dict[str, np.ndarray],
               normal_cen: np.ndarray | None,
               judged_X: np.ndarray | None = None,
               judged_label: np.ndarray | None = None,
               feature_names: list[str] | None = None) -> dict:
    """군집·참조 구름을 3차원으로 투영한 조감도 데이터 (웹 지도용).

    축마다 "무엇으로 이루어졌는가"(axes)를 함께 낸다 — feature_names 는 전처리
    공간의 열 이름(Preprocessor.out_cols_)이다.
      pca      가중치(loading): 축 = 원 feature 의 선형 결합이라 계수 그대로
      그 외    축과 원 feature 의 상관계수: 비선형은 가중치가 없어 근사로 보인다

    화면(투영) 거리 ≠ 원공간 거리 — 육안 확인용이며, 판정 수치는 서류철의
    nearest_categories(원공간 거리)를 쓴다.

    투영 방식은 넷이다. 반환값 자체는 PCA 블록(예전과 같은 키)이고, 나머지는
    "alt" 아래에 같은 키로 들어간다 — 화면은 방식만 바꿔 같은 코드로 그린다.

        pca     선형. 참조 지도(정상+기존 카테고리)로 축을 정의하고 나머지는
                투영만 한다 — 극단적으로 먼 Unknown 군집이 축을 지배해 기존
                구조가 뭉개지는 것을 막는다. 설명분산이 있다.
        kpca    비선형(RBF 커널 PCA). 축 정의·투영 규칙은 PCA 와 같다. 감마는
                참조 점 쌍거리 중앙값의 역제곱(중앙값 휴리스틱).
        isomap  비선형(측지 거리 보존 다양체). 축 정의·투영 규칙은 PCA 와 같다.
        tsne    비선형(국소 이웃 보존). out-of-sample 투영이 없어 참조·Unknown·
                판정·중심점을 <b>한 번에</b> 묻는다 — 그래서 이 방식만은 Unknown
                이 축을 함께 정한다. 군집의 "덩어리"를 보기엔 좋고, 덩어리 사이의
                거리·방향은 뜻이 없다.

    같은 표본(같은 행·같은 순서)을 네 방식에 넣으므로 방식 간에 점이 1:1 로
    대응한다. 비선형 셋은 하나가 죽어도 나머지는 남는다(error 로 기록).
    """
    from sklearn.decomposition import PCA, KernelPCA
    from sklearn.manifold import Isomap, TSNE
    from scipy.spatial.distance import pdist

    rng = np.random.default_rng(config.SEED)

    def pick(idx: np.ndarray, cap: int) -> np.ndarray:
        return rng.choice(idx, cap, replace=False) if len(idx) > cap else idx

    has = ref_lab.sum(axis=1) > 0
    first = ref_lab.argmax(axis=1)          # 다중 라벨 행은 첫 카테고리로 표시
    normal_i = pick(np.where(~has)[0], 800)
    cat_is = {c: pick(np.where(has & (first == j))[0], 150)
              for j, c in enumerate(label_cols)}
    cat_is = {c: v for c, v in cat_is.items() if len(v)}
    u_is = {int(cid): pick(g.index.to_numpy(), 600 if cid == -1 else 400)
            for cid, g in store.groupby("cluster") if cid != -2}
    j_is = {}
    if judged_X is not None and len(judged_X):
        for lab_v in np.unique(judged_label):
            j_is[str(lab_v)] = pick(np.where(judged_label == lab_v)[0], 400)

    # 투영할 점 묶음 — 방식마다 같은 점을 같은 순서로 (1:1 대응)
    groups: list[tuple[str, np.ndarray]] = [("ref_normal", Xref[normal_i])]
    groups += [(f"ref_cat:{c}", Xref[v]) for c, v in cat_is.items()]
    groups += [(f"unknown:{c}", Xu[v]) for c, v in u_is.items()]
    groups += [(f"judged:{k}", judged_X[v]) for k, v in j_is.items()]
    groups += [(f"centroid:{c}", np.atleast_2d(v)) for c, v in centroids.items()]
    if normal_cen is not None:
        groups.append(("normal_centroid", np.atleast_2d(normal_cen)))
    groups += [(f"cluster_centroid:D{cid + 1:04d}",
                np.atleast_2d(Xu[g.index.to_numpy()].mean(axis=0)))
               for cid, g in store[store["cluster"] >= 0].groupby("cluster")]

    # 축은 참조 지도(정상+기존 카테고리)만으로 정의 — Unknown 은 투영만.
    # 3성분: 웹 지도가 회전 가능한 3D 뷰라 세 번째 축까지 내보낸다.
    fit_X = np.vstack([Xref[normal_i], *(Xref[v] for v in cat_is.values())])

    # ── 축 구성 — 축마다 기여가 큰 원 feature 상위 8개 (부호 = 방향) ─────────
    names = list(feature_names) if feature_names else [f"x{j}" for j in range(Xref.shape[1])]

    def top_of(vec: np.ndarray, k: int = 8) -> list[dict]:
        idx = np.argsort(-np.abs(vec))[:k]
        return [{"f": names[j] if j < len(names) else f"x{j}", "w": round(float(vec[j]), 3)}
                for j in idx if abs(vec[j]) > 0]

    def loading_axes(components: np.ndarray, evr: list) -> list[dict]:
        return [{"axis": i + 1, "explained": evr[i], "top": top_of(components[i])}
                for i in range(len(components))]

    def corr_axes(proj: dict[str, np.ndarray]) -> list[dict]:
        # 축을 정의한 참조 점(fit_X 와 같은 행·같은 순서)에서 축 좌표와 원 feature 의 상관
        E = np.vstack([proj["ref_normal"], *(proj[f"ref_cat:{c}"] for c in cat_is)])
        Fz = (fit_X - fit_X.mean(0)) / (fit_X.std(0) + 1e-9)
        Ez = (E - E.mean(0)) / (E.std(0) + 1e-9)
        C = (Fz.T @ Ez) / len(fit_X)                      # (feature, 축)
        return [{"axis": i + 1, "explained": None, "top": top_of(C[:, i])}
                for i in range(E.shape[1])]

    def assemble(proj: dict[str, np.ndarray], explained,
                 axes: list | None = None, axes_kind: str | None = None) -> dict:
        r = lambda a: np.round(a, 2).tolist()
        out = {"explained": explained, "axes": axes, "axes_kind": axes_kind,
               "ref_normal": r(proj["ref_normal"]),
               "ref_cat": {}, "unknown": {}, "judged": {}, "centroids": {},
               "normal_centroid": None, "cluster_centroids": {}}
        for name, a in proj.items():
            kind, _, key = name.partition(":")
            if kind == "ref_cat":            out["ref_cat"][key] = r(a)
            elif kind == "unknown":          out["unknown"][key] = r(a)
            elif kind == "judged":           out["judged"][key] = r(a)
            elif kind == "centroid":         out["centroids"][key] = r(a)[0]
            elif kind == "normal_centroid":  out["normal_centroid"] = r(a)[0]
            elif kind == "cluster_centroid": out["cluster_centroids"][key] = r(a)[0]
        return out

    def fit_then_transform(model):
        model.fit(fit_X)
        return {name: model.transform(a) for name, a in groups}

    # ── pca — 예전과 같은 표본·같은 시드·같은 결과 ────────────────────────────
    pca = PCA(n_components=3, random_state=config.SEED)
    proj_pca = fit_then_transform(pca)
    evr = [round(float(v), 3) for v in pca.explained_variance_ratio_]
    base = assemble(proj_pca, evr,
                    axes=loading_axes(pca.components_, evr), axes_kind="loading")

    # ── 비선형 셋 — 하나가 죽어도 나머지는 남긴다 ────────────────────────────
    alt: dict[str, dict] = {}

    def add(key, fn):
        try:
            alt[key] = fn()
        except Exception as e:                       # 표본이 너무 작거나 특이할 때
            alt[key] = {"error": f"{type(e).__name__}: {e}"}

    def _kpca():
        sub = fit_X[rng.choice(len(fit_X), min(1500, len(fit_X)), replace=False)]
        med = float(np.median(pdist(sub)))
        gamma = 1.0 / (2 * med ** 2) if med > 0 else None
        m = KernelPCA(n_components=3, kernel="rbf", gamma=gamma,
                      random_state=config.SEED)
        p = fit_then_transform(m)
        return assemble(p, None, axes=corr_axes(p), axes_kind="corr")

    def _isomap():
        k = max(5, min(15, len(fit_X) - 1))
        p = fit_then_transform(Isomap(n_neighbors=k, n_components=3))
        return assemble(p, None, axes=corr_axes(p), axes_kind="corr")

    def _tsne():
        allX = np.vstack([a for _, a in groups])
        perp = max(5.0, min(30.0, (len(allX) - 1) / 3.0))
        emb = TSNE(n_components=3, perplexity=perp, init="pca",
                   random_state=config.SEED).fit_transform(allX)
        proj, at = {}, 0
        for name, a in groups:
            proj[name] = emb[at:at + len(a)]; at += len(a)
        return assemble(proj, None, axes=corr_axes(proj), axes_kind="corr")

    add("kpca", _kpca)
    add("isomap", _isomap)
    add("tsne", _tsne)

    base["methods"] = [
        {"key": "pca",    "label": "PCA",         "kind": "선형",
         "note": "참조 지도로 축 정의 · 설명분산 있음"},
        {"key": "kpca",   "label": "커널 PCA (RBF)", "kind": "비선형",
         "note": "참조 지도로 축 정의 · 휜 구조를 편다"},
        {"key": "isomap", "label": "Isomap",      "kind": "비선형",
         "note": "참조 지도로 축 정의 · 측지 거리 보존"},
        {"key": "tsne",   "label": "t-SNE",       "kind": "비선형",
         "note": "전체를 한 번에 · 덩어리는 보이나 덩어리 간 거리는 무의미"},
    ]
    base["alt"] = alt
    return base


def build_dossiers(table: pd.DataFrame, store: pd.DataFrame, eng: Engine) -> list[dict]:
    rows = table.loc[store["row_id"]]
    Xu = eng.pre.transform(rows)
    lab, eps = _auto_dbscan(Xu)
    store = store.assign(cluster=lab)
    store.to_parquet(config.DATA / "unknown_store.parquet")
    print(f"[군집] eps={eps:.2f} · 군집 {lab.max() + 1}개 · 노이즈 {(lab == -1).mean():.1%}")

    feats = json.load(open(config.ML_OUTPUT / "train_meta.json"))["feature_cols"]
    n_label = table[EVENT9].sum(axis=1)
    any_hold = table[[c for c in table.columns if c.startswith("hold_")]].any(axis=1)
    # 표본 크기는 실제로 뽑는 모집단(라벨 없음 ∧ hold 없음)으로 제한한다. 전에는
    # 라벨 없는 행 수(hold 포함)로 정해서, hold 가 모집단을 6만 아래로 깎으면
    # "population 보다 큰 sample" 로 죽었다 — 생성데이터(ds_003 · site 1)에서
    # hold_R1-2 가 90% 라 22,000행만 남아 실제로 죽었다. 모집단이 6만 이상이면
    # 이전과 같은 6만 표본·같은 시드라 실해역 결과는 그대로다.
    pool = table[(n_label == 0) & ~any_hold]
    normal = pool.sample(min(60_000, len(pool)), random_state=config.SEED)
    nmed, nstd = normal[feats].median(), normal[feats].std()

    # 기존 카테고리·정상 중심 (전처리 공간) — "가장 가까운 아는 위반" 계산용.
    # NearestNeighbors 가 보관한 참조 행렬(_fit_X)을 그대로 쓴다 (별도 저장 없음).
    Xref = getattr(eng.nn, "_fit_X", None)
    ref_lab = eng.ref_labels
    centroids: dict[str, np.ndarray] = {}
    normal_cen = None
    if Xref is not None:
        Xref = np.asarray(Xref)
        for j, c in enumerate(eng.label_cols):
            m = ref_lab[:, j] == 1
            if m.sum():
                centroids[c] = Xref[m].mean(axis=0)
        m0 = ref_lab.sum(axis=1) == 0
        if m0.sum():
            normal_cen = Xref[m0].mean(axis=0)

    dossiers = []
    hold_cols = [c for c in table.columns if c.startswith("hold_")]
    for cid, g in store[store["cluster"] >= 0].groupby("cluster"):
        r = table.loc[g["row_id"]]
        z = ((r[feats].median() - nmed) / nstd.replace(0, np.nan)).dropna()
        z = z.reindex(z.abs().sort_values(ascending=False).index)
        valid_mmsi = r.loc[r["mmsi"] >= config.MIN_VALID_MMSI, "mmsi"]
        active_days = r["vsi_time"].dt.date.nunique()
        samples = r[["mmsi", "site_id", "vsi_time", "vsi_slot", "dt_prev",
                     "slot_timeout", "slot_occupancy_n", "speed", "pos_valid",
                     "sog_valid", "hdg_delta_30s", "timeout_chain_err"]].head(SAMPLE_ROWS)
        samples = json.loads(samples.to_json(orient="records", date_format="iso"))
        # 최근접 기존 카테고리 — 군집 중심에서 각 카테고리 중심까지 원공간 거리
        c_cen = Xu[g.index.to_numpy()].mean(axis=0)
        near = sorted(((c, float(np.linalg.norm(c_cen - v)))
                       for c, v in centroids.items()), key=lambda t: t[1])
        checklist = {
            "반복 규모 (행 ≥ 20)": bool(len(g) >= config.DBSCAN_MIN_SAMPLES),
            "복수 선박 (유효 MMSI ≥ 2척)": bool(valid_mmsi.nunique() >= 2),
            "복수 수신지 (≥ 2곳)": bool(r["site_id"].nunique() >= 2),
            "복수 활동일 (≥ 2일)": bool(active_days >= 2),
            "기존 라벨 없음 (오염 0%)": True,   # 풀 조건상 보장
        }
        dossiers.append({
            "id": f"D{cid + 1:04d}",
            "cluster": int(cid),
            "size": int(len(g)),
            "n_valid_mmsi": int(valid_mmsi.nunique()),
            "n_invalid_mmsi_rows": int((r["mmsi"] < config.MIN_VALID_MMSI).sum()),
            "top_mmsi": {str(k): int(v)
                         for k, v in valid_mmsi.value_counts().head(3).items()},
            "n_sites": int(r["site_id"].nunique()),
            "active_days": int(active_days),
            "t0": str(r["vsi_time"].min())[:16], "t1": str(r["vsi_time"].max())[:16],
            "gate_score_med": round(float(g["gate_score"].median()), 2),
            "nearest_categories": [{"category": c, "dist": round(d, 2)}
                                   for c, d in near[:3]],
            "dist_normal": (round(float(np.linalg.norm(c_cen - normal_cen)), 2)
                            if normal_cen is not None else None),
            "hold_mix": {c.replace("hold_", ""): int(r[c].sum()) for c in hold_cols},
            "profile": [{"f": f, "z": round(float(v), 1)}
                        for f, v in z.head(8).items()],
            "samples": samples,
            "checklist": checklist,
            "status": "pending",
        })
    dossiers.sort(key=lambda d: -d["size"])
    js_path = config.DATA / "judged_sample.parquet"
    judged_X = judged_label = None
    if js_path.exists():
        js = pd.read_parquet(js_path)
        judged_X = eng.pre.transform(table.loc[js["row_id"]])
        judged_label = js["label"].to_numpy()
    map_data = (_build_map(Xref, ref_lab, eng.label_cols, Xu, store,
                           centroids, normal_cen, judged_X, judged_label,
                           feature_names=list(getattr(eng.pre, "out_cols_", [])))
                if Xref is not None and len(store) else None)
    (config.DATA / "dossiers").mkdir(exist_ok=True)
    json.dump({"eps": eps, "noise_rate": round(float((lab == -1).mean()), 3),
               "pool_cap": POOL_CAP, "map": map_data, "dossiers": dossiers},
              open(config.DATA / "dossiers" / "dossiers.json", "w"),
              ensure_ascii=False, indent=1)
    print(f"[서류철] {len(dossiers)}건 → data/dossiers/dossiers.json")
    for d in dossiers[:8]:
        print(f"  {d['id']}: {d['size']:,}행 · 유효 {d['n_valid_mmsi']}척 · "
              f"수신지 {d['n_sites']} · 활동 {d['active_days']}일 · "
              f"top z {d['profile'][0]['f']} {d['profile'][0]['z']:+}")
    return dossiers
