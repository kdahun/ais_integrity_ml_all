"""하이퍼파라미터 재튜닝 전후 — test F1 (임계 0.85 고정).

입력: output/datagen/ml_test_metrics.json (f1 = 튜닝 후, f1_old = 튜닝 전)
"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, ORANGE, TEAL, GREY, RED = "#21295C", "#FF6B35", "#1C7293", "#B9C2CE", "#C0392B"
KO = {"RI_TOO_FAST":"보고주기 과속","SLOT_NUM_MISMATCH":"슬롯번호 불일치",
      "SLOT_NUM_OFFSET_SYNC":"슬롯 동기 오프셋","SLOT_FLOOD":"슬롯 점거",
      "GHOST_FLEET":"유령 선단","SPOOF_POSITION":"위치 위조",
      "SPOOF_STATIC_TX":"정지선박 송신","ON_LAND":"육상 위치",
      "SLOT_RESELECT_OUT_OF_SI":"슬롯 재선택 이탈","SLOT_SYNC_OFFSET_DIST":"동기 오프셋 이상",
      "TIMEOUT_DIST_BAD":"타임아웃 분포 이상","ASM_INCREMENT_BAD":"증분값 위반",
      "ASM_PREDICT_MISMATCH":"예고 불일치","ASM_CHAIN_OVERSIZE":"체인 과다",
      "ASM_BUDGET_EXCEEDED":"슬롯예산 초과","ASM_SLOT_INTRUSION_AIS":"선택규칙 위반"}
rows = [r for r in json.load(open("output/datagen/ml_test_metrics.json"))
        if r.get("f1_old") is not None]
rows.sort(key=lambda r: r["f1"])
ys = np.arange(len(rows)); h = 0.36
fig, ax = plt.subplots(figsize=(10.6, 0.55*len(rows)+2.2))
ax.barh(ys-h/2, [r["f1_old"]*100 for r in rows], h, color=GREY, label="재튜닝 전")
ax.barh(ys+h/2, [r["f1"]*100 for r in rows], h,
        color=[TEAL if r["f1"] > r["f1_old"]+.02 else
               (RED if r["f1"] < r["f1_old"]-.02 else NAVY) for r in rows],
        label="재튜닝 후")
for i, r in enumerate(rows):
    ax.text(r["f1_old"]*100+1, i-h/2, f"{r['f1_old']:.3f}", va="center", fontsize=8.4, color="#888")
    ax.text(r["f1"]*100+1, i+h/2, f"{r['f1']:.3f}", va="center", fontsize=8.8, weight="bold",
            color="#0F1E3D")
    d = (r["f1"]-r["f1_old"])*100
    if abs(d) > 2:
        ax.text(116, i, f"{'+' if d>0 else ''}{d:.1f}%p", va="center", fontsize=9,
                weight="bold", color=TEAL if d>0 else RED)
ax.set_yticks(ys)
ax.set_yticklabels([f"{KO.get(r['code'],r['code'])} ({r['link']})" for r in rows], fontsize=9.5)
ax.set_xlim(0, 132); ax.set_xlabel("test F1 ×100  (임계 0.85 고정)", fontsize=10)
ax.set_title("하이퍼파라미터 재튜닝 전후 — 코드별 후보 6벌 경쟁, valid 로 선정",
             fontsize=13.5, weight="bold", color="#0F1E3D", pad=32)
ax.legend(frameon=False, fontsize=10, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
for sp in ("top","right","left"): ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
fig.savefig("output/발표/img/22_tuning_gain.png", dpi=200, bbox_inches="tight", facecolor="white")
print("22_tuning_gain.png")
