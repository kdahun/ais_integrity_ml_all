"""모델의 실력(PR-AUC) vs 임계의 성적(F1) — output/datagen/ml_test_metrics.json 사용."""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, ORANGE, TEAL, GREY = "#21295C", "#FF6B35", "#1C7293", "#B9C2CE"
KO = {"RI_TOO_FAST":"보고주기 과속","SLOT_NUM_MISMATCH":"슬롯번호 불일치",
      "SLOT_NUM_OFFSET_SYNC":"슬롯 동기 오프셋","SLOT_FLOOD":"슬롯 점거",
      "GHOST_FLEET":"유령 선단","SPOOF_POSITION":"위치 위조",
      "SPOOF_STATIC_TX":"정지선박 송신","ON_LAND":"육상 위치",
      "SLOT_RESELECT_OUT_OF_SI":"슬롯 재선택 이탈","SLOT_SYNC_OFFSET_DIST":"동기 오프셋 이상",
      "TIMEOUT_DIST_BAD":"타임아웃 분포 이상","ASM_INCREMENT_BAD":"증분값 위반",
      "ASM_PREDICT_MISMATCH":"예고 불일치","ASM_CHAIN_OVERSIZE":"체인 과다",
      "ASM_BUDGET_EXCEEDED":"슬롯예산 초과","ASM_SLOT_INTRUSION_AIS":"선택규칙 위반"}
rows = [(r["code"], r["f1"], r["prauc"], r["link"])
        for r in json.load(open("output/datagen/ml_test_metrics.json"))]
rows.sort(key=lambda r: r[2])
ys = np.arange(len(rows)); h = 0.36
fig, ax = plt.subplots(figsize=(10.8, 0.55*len(rows)+2.4))
ax.barh(ys-h/2, [r[1]*100 for r in rows], h, color=GREY, label="F1  (임계 0.85 로 자른 뒤의 성적)")
ax.barh(ys+h/2, [r[2]*100 for r in rows], h,
        color=[ORANGE if r[3]=="ASM" else NAVY for r in rows],
        label="PR-AUC  (임계 없이 본 확률 순위 = 모델의 실력)")
for i, r in enumerate(rows):
    ax.text(r[1]*100+1, i-h/2, f"{r[1]:.3f}", va="center", fontsize=8.6, color="#777")
    ax.text(r[2]*100+1, i+h/2, f"{r[2]:.3f}", va="center", fontsize=8.8, weight="bold",
            color=ORANGE if r[3]=="ASM" else NAVY)
    if r[2] - r[1] > 0.25:
        ax.text(104, i, "확률은 좋음 — 임계·재현 손질 여지", va="center", fontsize=8.6,
                weight="bold", color=TEAL)
ax.set_yticks(ys)
ax.set_yticklabels([f"{KO.get(r[0],r[0])} ({r[3]})" for r in rows], fontsize=9.5)
ax.set_xlim(0, 138); ax.set_xlabel("×100", fontsize=10)
ax.set_title("모델의 실력 vs 임계의 성적 — 둘이 크게 벌어지면 모델이 아니라 임계·운영 문제다",
             fontsize=13.5, weight="bold", color="#0F1E3D", pad=32)
ax.legend(frameon=False, fontsize=10, ncol=1, loc="lower center", bbox_to_anchor=(0.5, 1.0))
for sp in ("top","right","left"): ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
fig.savefig("output/발표/img/21_f1_vs_prauc.png", dpi=200, bbox_inches="tight", facecolor="white")
print("21_f1_vs_prauc.png")
