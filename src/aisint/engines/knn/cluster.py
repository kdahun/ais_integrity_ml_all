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
               judged_label: np.ndarray | None = None) -> dict:
    """군집·참조 구름을 PCA 2차원으로 투영한 조감도 데이터 (웹 지도용).

    화면(투영) 거리 ≠ 원공간 거리 — 육안 확인용이며, 판정 수치는 서류철의
    nearest_categories(원공간 거리)를 쓴다.
    """
    from sklearn.decomposition import PCA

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

    # 축은 참조 지도(정상+기존 카테고리)만으로 정의 — 극단적으로 먼 Unknown
    # 군집이 축을 지배해 기존 구조가 뭉개지는 것을 방지 (Unknown 은 투영만).
    # 3성분: 웹 지도가 회전 가능한 3D 뷰라 세 번째 축까지 내보낸다.
    pca = PCA(n_components=3, random_state=config.SEED).fit(np.vstack(
        [Xref[normal_i], *(Xref[v] for v in cat_is.values())]))

    def p2(a: np.ndarray) -> list:
        return np.round(pca.transform(np.atleast_2d(a)), 2).tolist()

    judged = {}
    if judged_X is not None and len(judged_X):
        for lab_v in np.unique(judged_label):
            li = pick(np.where(judged_label == lab_v)[0], 400)
            judged[str(lab_v)] = p2(judged_X[li])

    return {
        "explained": [round(float(v), 3) for v in pca.explained_variance_ratio_],
        "ref_normal": p2(Xref[normal_i]),
        "ref_cat": {c: p2(Xref[v]) for c, v in cat_is.items()},
        "unknown": {str(c): p2(Xu[v]) for c, v in u_is.items()},
        "judged": judged,
        "centroids": {c: p2(v)[0] for c, v in centroids.items()},
        "normal_centroid": p2(normal_cen)[0] if normal_cen is not None else None,
        "cluster_centroids": {
            f"D{cid + 1:04d}": p2(Xu[g.index.to_numpy()].mean(axis=0))[0]
            for cid, g in store[store["cluster"] >= 0].groupby("cluster")},
    }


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
                           centroids, normal_cen, judged_X, judged_label)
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
