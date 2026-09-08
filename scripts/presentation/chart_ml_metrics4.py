"""ML 모델별 정확도·정밀도·재현율·F1 — test 선박, 정답지 기준 (임계 0.85).

입력: output/datagen/ml_eval.json (eval_ml.py 산출물 — 정답지 대조가 핵심 지표다).
정확도의 분모는 test 전체 행. 낮은 칸 셋은 원인이 확정돼 있다(각주·RESULTS §13-6):
슬롯번호 불일치(룰 라벨이 정답보다 3.4배 넓다 — 동결 룰엔진) ·
타임아웃(정답지 피기백 입도) · 위치 위조(직선 항해형 위조는 라벨 밖).
"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, INK = "#21295C", "#0F1E3D"

KO = {"SLOT_NUM_MISMATCH": "슬롯번호 불일치", "SLOT_FLOOD": "슬롯 점거",
      "GHOST_FLEET": "유령 선단", "SPOOF_POSITION": "위치 위조",
      "SPOOF_STATIC_TX": "정지선박 송신", "ON_LAND": "육상 위치",
      "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈",
      "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상",
      "TIMEOUT_DIST_BAD": "타임아웃 분포 이상", "RI_DIST_BAD": "보고주기 과속"}

N_TEST = 94_998          # eval_ml 이 찍은 test 행 수
rows = []
for r in json.load(open("output/datagen/ml_eval.json")):
    p, rec, tpos = r["ml_precision"] or 0.0, r["ml_recall"] or 0.0, r["truth_pos"]
    tp = rec * tpos
    fp = r["ml_pos"] - tp
    fn = tpos - tp
    rows.append({"code": r["code"], "pos": tpos,
                 "acc": 1 - (fp + fn) / N_TEST, "prec": p, "rec": rec,
                 "f1": 2 * p * rec / (p + rec) if p + rec else 0.0})
rows.sort(key=lambda r: r["f1"])

PANELS = [("정확도", "acc"), ("정밀도", "prec"), ("재현율", "rec"), ("F1", "f1")]
ys = np.arange(len(rows))
fig, axes = plt.subplots(1, 4, figsize=(13.6, 0.5 * len(rows) + 2.0), sharey=True)
for ax, (title, key) in zip(axes, PANELS):
    vals = [r[key] * 100 for r in rows]
    ax.barh(ys, vals, 0.62, color=NAVY)
    for i, v in enumerate(vals):
        inside = v > 55
        ax.text(v - 2 if inside else v + 2, i,
                f"{v/100:.3f}" if key == "f1" else f"{v:.1f}",
                va="center", ha="right" if inside else "left", fontsize=8.6,
                color="white" if inside else INK,
                weight="bold" if key == "f1" else "normal")
    ax.set_title(title, fontsize=11.5, weight="bold", color=INK)
    ax.set_xlim(0, 112)
    for sp in ("top", "right", "left"): ax.spines[sp].set_visible(False)
    ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
    ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
    ax.set_xticks([0, 50, 100])
axes[0].set_yticks(ys)
axes[0].set_yticklabels([f"{KO.get(r['code'], r['code'])} (양성 {r['pos']:,})"
                         for r in rows], fontsize=9.5)
fig.suptitle("ML 모델별 정확도 · 정밀도 · 재현율 · F1 — test 선박, 정답지 기준 (운영 임계 0.85)",
             fontsize=13.5, weight="bold", color=INK, y=1.0)
fig.text(0.09, -0.02,
         "낮은 칸 셋은 원인 확정 — 슬롯번호 불일치: 룰 라벨이 정답보다 3.4배 넓음(동결 룰엔진) · "
         "타임아웃: 정답지가 위반 구간의 ¼에만 라벨(피기백) · 위치 위조: 직선 항해형 위조는 규칙 라벨 밖 (RESULTS §13-6)",
         fontsize=8.6, color="#666")
fig.tight_layout()
fig.savefig("output/발표/img/24_ml_metrics4.png", dpi=200, bbox_inches="tight",
            facecolor="white")
print("24_ml_metrics4.png")
