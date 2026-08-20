"""M5 — 재학습: 승격 판정을 참조 지도에 반영해 신규 카테고리를 배우게 한다.

kNN 이라 재학습 = 참조 지도 재구축 (파라미터 학습 없음, 수 분 내).
승격 라벨 부여 2방식:
  definition — 판정에 적힌 조건식(pandas query)을 전체 테이블에 적용 (권장)
  rows       — 해당 서류철 군집 행에만 직접 라벨
"""
from __future__ import annotations

import json

import pandas as pd

from ...core import config
from . import registry
from .reference import build, calibrate_gate, load_table


def _mask_for(table: pd.DataFrame, store: pd.DataFrame, rec: dict) -> pd.Series:
    if rec.get("label_mode") == "rows":
        # 리뷰 결함 수정(2026-08-18): cluster 번호는 재군집마다 재배정되므로
        # 판정 시점에 스냅샷된 row_ids 를 우선 사용한다. 스냅샷이 없는 옛
        # 판정은 현재 군집 번호로 폴백하되 경고를 남긴다 (오적용 위험).
        if rec.get("row_ids"):
            rows = [i for i in rec["row_ids"] if i in table.index]
        else:
            print(f"[재학습] ⚠ {rec['dossier']}: row_ids 스냅샷 없음 — 현재 "
                  f"군집 번호로 폴백 (재군집했다면 오적용 위험)")
            cluster = int(rec["dossier"][1:]) - 1
            rows = store.loc[store["cluster"] == cluster, "row_id"]
        m = pd.Series(False, index=table.index)
        m.loc[rows] = True
        return m
    # definition: pandas query 문자열 (예: "pos_valid == 0 and speed == 102.3")
    return table.eval(rec["definition"]).fillna(False).astype(bool)


def run() -> dict:
    table, bucket = load_table()
    store = pd.read_parquet(config.DATA / "unknown_store.parquet")

    cats = {}
    extra = {}
    for dossier, rec in registry.latest_decisions().items():
        if rec["decision"] != "promote":
            continue
        code = rec["category"].strip().upper().replace(" ", "_")
        mask = _mask_for(table, store, rec)
        extra[code] = mask
        cats[code] = {"source_dossier": dossier,
                      "label_mode": rec.get("label_mode", "definition"),
                      "definition": rec.get("definition", ""),
                      "n_rows": int(mask.sum()), "promoted_at": rec["at"]}
        print(f"[재학습] 승격 반영: {code} ← {dossier} "
              f"({cats[code]['label_mode']}, {cats[code]['n_rows']:,}행)")

    build(table, bucket, extra_labels=extra or None)
    calibrate_gate(table, bucket)     # 참조가 바뀌면 거리 분포도 바뀐다 (결함 수정)
    registry.save_categories(cats)

    # 신규 카테고리 임계: 기본 0.5 (양성 축적 후 튜닝 과제)
    thr_p = config.ARTIFACTS / "thresholds.json"
    thr = json.load(open(thr_p)) if thr_p.exists() else {}
    for code in extra:
        thr.setdefault(code, {"threshold": 0.5, "note": "신규 — 기본 임계"})
    json.dump(thr, open(thr_p, "w"), ensure_ascii=False, indent=2)

    v = registry.bump_version()
    print(f"[재학습] 완료 — 모델 버전 v{v['version']} · 카테고리 {9 + len(extra)}종")
    return {"version": v["version"], "new_categories": list(extra)}


if __name__ == "__main__":
    run()
