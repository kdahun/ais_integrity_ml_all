"""확률 → 임계 → 판정 → 지표. 예제 5건으로 F1 이 만들어지는 전 과정."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, BLUE, TEAL, ORANGE, RED, GREY = "#21295C","#065A82","#1C7293","#FF6B35","#C0392B","#8A94A6"

fig, ax = plt.subplots(figsize=(12.6, 5.6))
ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

def box(x, y, w, h, fc, t, sub=None, tc="white", fs=12, sfs=9):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.018",
                                fc=fc, ec="none", zorder=2))
    ax.text(x+w/2, y+h*(0.64 if sub else 0.5), t, ha="center", va="center",
            fontsize=fs, weight="bold", color=tc, zorder=3)
    if sub: ax.text(x+w/2, y+h*0.28, sub, ha="center", va="center",
                    fontsize=sfs, color=tc, alpha=.92, zorder=3)

def arr(p1, p2):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=15,
                                 color=GREY, lw=2, shrinkA=3, shrinkB=3, zorder=1))

# ── 1열: 확률 5건 ──
ax.text(0.10, 0.955, "① 모델 출력 = 확률", ha="center", fontsize=12.5, weight="bold", color=NAVY)
msgs = [("A", 0.95, True), ("B", 0.60, False), ("C", 0.40, True),
        ("D", 0.10, False), ("E", 0.80, True)]
for i, (m, p, _) in enumerate(msgs):
    y = 0.76 - i*0.155
    box(0.015, y, 0.17, 0.115, "#EDF1F5", f"메시지 {m}", f"위배 확률 {p:.0%}", tc="#1A2332", fs=11, sfs=9.5)

# ── 2열: 임계 ──
box(0.245, 0.38, 0.15, 0.24, NAVY, "임계값\n0.5", None, fs=14)
ax.text(0.32, 0.33, "≥ 0.5 → 위반\n< 0.5 → 정상", ha="center", va="top", fontsize=9.5, color=GREY)
for i in range(5):
    arr((0.185, 0.818 - i*0.155), (0.245, 0.52))

# ── 3열: 판정 + 정답 → 칸 ──
ax.text(0.565, 0.955, "② 임계로 자른 판정 vs 정답", ha="center", fontsize=12.5, weight="bold", color=NAVY)
cells = [("위반", "위반", "TP", TEAL), ("위반", "정상", "FP", RED),
         ("정상", "위반", "FN", NAVY), ("정상", "정상", "TN", "#9FB3C8"),
         ("위반", "위반", "TP", TEAL)]
for i, ((m, p, _), (pred, act, cell, c)) in enumerate(zip(msgs, cells)):
    y = 0.76 - i*0.155
    arr((0.395, 0.5), (0.455, y+0.057))
    box(0.455, y, 0.135, 0.115, "#F4F7F9", f"판정 {pred}", f"정답 {act}", tc="#1A2332", fs=10.5, sfs=9)
    arr((0.59, y+0.057), (0.625, y+0.057))
    box(0.625, y, 0.075, 0.115, c, cell, None, fs=13)

# ── 4열: 합산 → 지표 ──
ax.text(0.85, 0.955, "③ 전부 합산해야 지표가 된다", ha="center", fontsize=12.5, weight="bold", color=NAVY)
box(0.745, 0.56, 0.21, 0.30, "#EDF1F5", "TP 2 · FP 1\nFN 1 · TN 1", None, tc="#1A2332", fs=13)
for i in range(5):
    arr((0.70, 0.818 - i*0.155), (0.745, 0.71))
box(0.745, 0.10, 0.21, 0.38, ORANGE,
    "정밀도  2/3 = 67%\n재현율  2/3 = 67%\nF1          0.667\n정확도  3/5 = 60%", None, fs=12.5)
arr((0.85, 0.56), (0.85, 0.48))

ax.text(0.5, 0.015, "확률 95% 는 임계를 넘는 순간 그냥 \"위반 1건\" 이 된다 — 확신도는 점수에 들어가지 않는다.  "
        "임계는 코드마다 valid 에서 F1 최대점으로 잡는다 (실제 0.10 ~ 0.95).",
        ha="center", fontsize=10.5, color="#555", style="italic")
ax.set_title("확률이 정확도·F1 이 되기까지 — 예제 5건", fontsize=15, weight="bold",
             color="#0F1E3D", pad=10)
fig.savefig("output/발표/img/19_prob_to_f1.png", dpi=200, bbox_inches="tight", facecolor="white")
print("19_prob_to_f1.png")
