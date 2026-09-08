"""라벨·정합 수리 전후 — 코드별 valid F1 (임계 0.85 고정).

수리 후 값은 output/datagen/ml_report.json (2026-08-26 재학습).
수리 전 값은 2026-08-25 재튜닝 시점의 ml_report — 같은 임계·같은 GRID 로 뽑은
값이라 짝이 맞는다. 그 파일은 덮어써졌으므로 여기 상수로 남긴다 (RESULTS §13-6).
"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
GREY, TEAL, INK = "#B9C2CE", "#0E76A4", "#0F1E3D"

KO = {"SLOT_NUM_MISMATCH": "슬롯번호 불일치", "SLOT_FLOOD": "슬롯 점거",
      "GHOST_FLEET": "유령 선단", "SPOOF_POSITION": "위치 위조",
      "SPOOF_STATIC_TX": "정지선박 송신", "ON_LAND": "육상 위치",
      "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈",
      "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상",
      "TIMEOUT_DIST_BAD": "타임아웃 분포 이상", "RI_DIST_BAD": "보고주기 과속"}

# 2026-08-25 (수리 전). RI 는 당시 RI_TOO_FAST 모델의 값 — 라벨원을
# 룰엔진에서 threat 신규 코드로 바꿨으므로 같은 '기준'의 전후로 짝지었다.
BEFORE = {"SLOT_NUM_MISMATCH": 0.8717, "SLOT_FLOOD": 0.9083, "GHOST_FLEET": 1.0,
          "SPOOF_POSITION": 0.1839, "SPOOF_STATIC_TX": 0.3198, "ON_LAND": 0.2004,
          "SLOT_RESELECT_OUT_OF_SI": 0.7765, "SLOT_SYNC_OFFSET_DIST": 0.0,
          "TIMEOUT_DIST_BAD": 0.1955, "RI_DIST_BAD": 0.2113}

after = {r["code"]: r["valid_f1"] for r in
         json.load(open("output/datagen/ml_report.json")) if r.get("trained")}
rows = sorted(((c, BEFORE[c], after[c]) for c in BEFORE), key=lambda r: r[2])

ys = np.arange(len(rows)); h = 0.36
fig, ax = plt.subplots(figsize=(10.6, 0.55 * len(rows) + 2.4))
ax.axvline(80, color="#C0392B", lw=1, ls=(0, (4, 3)), zorder=1)
ax.text(80.8, -0.62, "목표 0.80", fontsize=9, color="#C0392B", va="top")
ax.barh(ys - h/2, [b * 100 for _, b, _ in rows], h, color=GREY, label="수리 전 (08-25)")
ax.barh(ys + h/2, [a * 100 for _, _, a in rows], h, color=TEAL, label="수리 후 (08-26)")
for i, (c, b, a) in enumerate(rows):
    ax.text(b * 100 + 1, i - h/2, f"{b:.3f}", va="center", fontsize=8.4, color="#777")
    ax.text(a * 100 + 1, i + h/2, f"{a:.3f}", va="center", fontsize=8.8,
            weight="bold", color=INK)
    d = (a - b) * 100
    if abs(d) > 2:
        ax.text(118, i, f"+{d:.0f}%p", va="center", fontsize=9, weight="bold", color=TEAL)
ax.set_yticks(ys)
ax.set_yticklabels([KO.get(c, c) + (" (신규 규칙)" if c == "RI_DIST_BAD" else "")
                    for c, _, _ in rows], fontsize=9.5)
ax.set_xlim(0, 134); ax.set_xlabel("valid F1 ×100  (운영 임계 0.85 고정)", fontsize=10)
ax.set_title("라벨·정합 수리 전후 — 10개 모델 전부 F1 0.92+",
             fontsize=13.5, weight="bold", color=INK, pad=32)
ax.legend(frameon=False, fontsize=10, ncol=2, loc="lower center", bbox_to_anchor=(0.5, 1.0))
for sp in ("top", "right", "left"): ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
fig.text(0.12, 0.005,
         "수리 = 라벨 오염 제거(홍수·유령) + feature 행 정합(키 조인) + 분할 재배분 — 모델·하이퍼파라미터 탐색은 동일 (RESULTS §13)",
         fontsize=8.6, color="#666")
fig.savefig("output/발표/img/23_label_repair.png", dpi=200, bbox_inches="tight",
            facecolor="white")
print("23_label_repair.png")
