"""ML 모델별 혼동 행렬 — test 선박, 정답지 기준 (운영 임계 0.85).

24번 차트(정확도·정밀도·재현율·F1)의 네 지표가 <b>어느 칸에서 왔는지</b> 보여준다.
칸 수는 ml_table test 분할에서 모델 확률을 직접 다시 내어 계산한다 — 24번과 같은
기준이므로 수치가 일치해야 한다.
"""
import json
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import rcParams
from matplotlib.colors import LinearSegmentedColormap
import sys as _sys, pathlib as _pl; _sys.path.insert(0, str(_pl.Path(__file__).parent))
from _font import apply as _apply_font; _apply_font()   # mac 폰트를 못 박으면 Windows 에서 한글이 깨진다
NAVY, INK = "#21295C", "#0F1E3D"

KO = {"SLOT_NUM_MISMATCH": "슬롯번호 불일치", "SLOT_FLOOD": "슬롯 점거",
      "GHOST_FLEET": "유령 선단", "SPOOF_POSITION": "위치 위조",
      "SPOOF_STATIC_TX": "정지선박 송신", "ON_LAND": "육상 위치",
      "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈",
      "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상",
      "TIMEOUT_DIST_BAD": "타임아웃 분포 이상", "RI_DIST_BAD": "보고주기 과속"}
# eval_ml.py 와 같은 매핑 — 코드 이름과 정답지 기준 이름이 다른 것만
CRIT = {"SLOT_NUM_MISMATCH": "SLOT_OFFSET_MISMATCH",
        "SLOT_SYNC_OFFSET_DIST": "SLOT_SYNC_OFFSET",
        "TIMEOUT_DIST_BAD": "TIMEOUT_OUT_OF_RANGE",
        "RI_DIST_BAD": "RI_TOO_FAST"}

import xgboost as xgb

OUT = "output/datagen"
X = pd.read_parquet(f"{OUT}/ml_table.parquet")
X = X[X.split == "test"].reset_index(drop=True)
feats = json.loads(open(f"{OUT}/ml_features.json").read())
report = [r for r in json.loads(open(f"{OUT}/ml_report.json").read()) if r.get("trained")]
dm = xgb.DMatrix(X[feats])

cells = []
for meta in report:
    code = meta["code"]
    bst = xgb.Booster(); bst.load_model(f"{OUT}/models/{code}.json")
    pred = bst.predict(dm) >= meta["threshold"]
    crit = CRIT.get(code, code)
    truth = X.truth_msg.str.contains(rf"(?:^|\|){crit}(?::|\||$)", regex=True).to_numpy()
    tp = int((pred & truth).sum()); fp = int((pred & ~truth).sum())
    fn = int((~pred & truth).sum()); tn = int((~pred & ~truth).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    cells.append({"code": code, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
                  "prec": p, "rec": r,
                  "f1": 2 * p * r / (p + r) if p + r else 0.0})
cells.sort(key=lambda c: -c["f1"])

cmap = LinearSegmentedColormap.from_list("navy", ["#FFFFFF", NAVY])
fig, axes = plt.subplots(2, 5, figsize=(15.2, 7.4))
for ax, c in zip(axes.flat, cells):
    # 행 = 정답지(위반/정상) · 열 = 모델 판정(위반/정상). 음영은 행 안 비율.
    m = np.array([[c["tp"], c["fn"]], [c["fp"], c["tn"]]], dtype=float)
    share = m / np.maximum(m.sum(axis=1, keepdims=True), 1)
    ax.imshow(share, cmap=cmap, vmin=0, vmax=1)
    for (i, j), v in np.ndenumerate(m):
        s = share[i, j]
        name = [["TP", "FN"], ["FP", "TN"]][i][j]
        ax.text(j, i - 0.16, f"{int(v):,}", ha="center", va="center", fontsize=11,
                weight="bold", color="white" if s > 0.55 else INK)
        ax.text(j, i + 0.22, f"{name} · {s*100:.1f}%", ha="center", va="center",
                fontsize=7.6, color="white" if s > 0.55 else "#667")
    ax.set_xticks([0, 1]); ax.set_yticks([0, 1])
    ax.set_xticklabels(["위반 판정", "정상 판정"], fontsize=8.6)
    ax.set_yticklabels(["정답지\n위반", "정답지\n정상"], fontsize=8.6)
    ax.tick_params(length=0)
    for sp in ax.spines.values(): sp.set_color("#DDD")
    ax.set_title(f"{KO.get(c['code'], c['code'])}\n"
                 f"정밀 {c['prec']*100:.1f} · 재현 {c['rec']*100:.1f} · F1 {c['f1']:.3f}",
                 fontsize=10.2, color=INK, pad=6,
                 weight="bold")
fig.suptitle("혼동 행렬 — test 선박 94,998행 · 정답지 기준 · 운영 임계 0.85   "
             "(정밀도 = TP/(TP+FP) · 재현율 = TP/(TP+FN) · 음영 = 행 안 비율)",
             fontsize=13, weight="bold", color=INK, y=0.995)
fig.text(0.06, 0.005,
         "정확도가 늘 97%+ 인 이유: TN(정상을 정상으로)이 9만 행이라 분모를 지배한다. 성적은 왼쪽 위 TP 열의 두 칸 — "
         "FP 가 크면 정밀도가, FN 이 크면 재현율이 떨어진다 (타임아웃 FP: 정답지 피기백 입도 · 위치 위조 FN: 직선 항해형 위조 · 슬롯번호 FP: 동결 룰엔진의 넓은 라벨, RESULTS §13-6)",
         fontsize=8.6, color="#666")
fig.tight_layout(rect=(0, 0.02, 1, 0.97))
fig.savefig("output/발표/img/25_confusion.png", dpi=200, bbox_inches="tight",
            facecolor="white")
print("25_confusion.png")
