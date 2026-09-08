"""ML 모델별 정확도·F1 — test 에서 운영 임계(0.85) 적용 후.

입력: output/datagen/ml_test_metrics.json (tune_ml 뒤 test 채점 산출물)
"""
import json, pathlib
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, ORANGE, GREY = "#21295C", "#FF6B35", "#B9C2CE"
KO = {"RI_TOO_FAST":"보고주기 과속","SLOT_NUM_MISMATCH":"슬롯번호 불일치",
      "SLOT_NUM_OFFSET_SYNC":"슬롯 동기 오프셋","SLOT_FLOOD":"슬롯 점거",
      "GHOST_FLEET":"유령 선단","SPOOF_POSITION":"위치 위조",
      "SPOOF_STATIC_TX":"정지선박 송신","ON_LAND":"육상 위치",
      "SLOT_RESELECT_OUT_OF_SI":"슬롯 재선택 이탈","SLOT_SYNC_OFFSET_DIST":"동기 오프셋 이상",
      "TIMEOUT_DIST_BAD":"타임아웃 분포 이상","ASM_INCREMENT_BAD":"증분값 위반",
      "ASM_PREDICT_MISMATCH":"예고 불일치","ASM_CHAIN_OVERSIZE":"체인 과다",
      "ASM_BUDGET_EXCEEDED":"슬롯예산 초과","ASM_SLOT_INTRUSION_AIS":"선택규칙 위반"}
rows = json.load(open("output/datagen/ml_test_metrics.json"))

ys = np.arange(len(rows)); h = 0.36
fig, ax = plt.subplots(figsize=(10.8, 0.52*len(rows)+2.2))
ax.barh(ys+h/2, [r["acc"]*100 for r in rows], h, color=GREY, label="정확도 (accuracy)")
ax.barh(ys-h/2, [r["f1"]*100 for r in rows], h,
        color=[ORANGE if r["link"]=="ASM" else NAVY for r in rows], label="F1")
for i, r in enumerate(rows):
    ax.text(r["acc"]*100+1, i+h/2, f"{r['acc']*100:.1f}", va="center", fontsize=8.6, color="#777")
    ax.text(r["f1"]*100+1, i-h/2, f"{r['f1']:.3f}", va="center", fontsize=8.8,
            weight="bold", color=ORANGE if r["link"]=="ASM" else NAVY)
ax.set_yticks(ys)
ax.set_yticklabels([f"{KO.get(r['code'],r['code'])} ({r['link']} · 양성 {r['truth']:,})"
                    for r in rows], fontsize=9.5)
ax.set_xlim(0, 118); ax.set_xlabel("%  (F1 은 ×100)", fontsize=10)
ax.set_title("ML 모델별 정확도 · F1 — test 선박, 운영 임계 0.85 적용 후\n"
             "정확도는 거의 다 90%+ 인데 F1 은 0.000~1.000 — 불균형 때문에 갈린다",
             fontsize=13.5, weight="bold", color="#0F1E3D", pad=30)
ax.legend(frameon=False, fontsize=10, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
for sp in ("top","right","left"): ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
fig.savefig("output/발표/img/20_ml_per_model.png", dpi=200, bbox_inches="tight", facecolor="white")
print("20_ml_per_model.png")
