"""메시지 1건 단위 — 판정이 정답과 완전히 일치한 비율."""
import json, pathlib
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, TEAL, ORANGE, RED, GREY = "#21295C", "#1C7293", "#FF6B35", "#C0392B", "#B9C2CE"
res = json.load(open("/private/tmp/claude-501/-Users-user-dev-ais-integrity/aac75d2b-0422-4055-b3f7-da21bb20477f/scratchpad/permsg.json"))

fig, axes = plt.subplots(2, 1, figsize=(10.6, 4.6))
parts = [("정상 → 정상", "tn", "#D6DCE4"), ("위반 → 코드까지 일치", "tpx", TEAL),
         ("위반 잡았지만 코드 다름", "part", ORANGE),
         ("정상인데 위반 판정 (오탐)", "fp", RED), ("위반인데 놓침", "miss", NAVY)]
for ax, r in zip(axes, res):
    left = 0
    for lab, k, c in parts:
        v = r[k] / r["n"] * 100
        ax.barh([0], [v], left=left, color=c, height=.62,
                label=lab if r is res[0] else None)
        if v > 4:
            ax.text(left + v/2, 0, f"{v:.1f}%", ha="center", va="center",
                    fontsize=10, weight="bold",
                    color="#33415C" if c == "#D6DCE4" else "white")
        left += v
    ok = (r["tn"] + r["tpx"]) / r["n"] * 100
    ax.set_yticks([0]); ax.set_yticklabels([r["name"].split(" ")[0]], fontsize=13, weight="bold")
    ax.text(101, 0, f"일치 {ok:.1f}%\n({r['n']:,}건)", va="center", fontsize=11,
            weight="bold", color="#0F1E3D")
    ax.set_xlim(0, 100); ax.set_xticks([])
    for sp in ax.spines.values(): sp.set_visible(False)
    ax.tick_params(length=0)
fig.legend(loc="lower center", ncol=5, frameon=False, fontsize=9.6,
           bbox_to_anchor=(0.5, -0.04))
fig.suptitle("메시지 1건 단위 — 판정이 정답지와 완전히 일치한 비율 (룰베이스)",
             fontsize=14, weight="bold", color="#0F1E3D", y=1.0)
fig.savefig("output/발표/img/18_per_message.png", dpi=200,
            bbox_inches="tight", facecolor="white")
print("18_per_message.png")
