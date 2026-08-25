"""모델의 실력(PR-AUC) vs 임계의 성적(F1) — 임계 없이 본 확률 순위 품질."""
import json, pathlib
import pandas as pd, numpy as np, xgboost as xgb
from sklearn.metrics import average_precision_score
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import rcParams
rcParams["font.family"] = "Apple SD Gothic Neo"; rcParams["axes.unicode_minus"] = False
NAVY, ORANGE, TEAL, GREY = "#21295C", "#FF6B35", "#1C7293", "#B9C2CE"
D = pathlib.Path("output/datagen")
KO = {"RI_TOO_FAST":"보고주기 과속","SLOT_NUM_MISMATCH":"슬롯번호 불일치",
      "SLOT_NUM_OFFSET_SYNC":"슬롯 동기 오프셋","SLOT_FLOOD":"슬롯 점거",
      "GHOST_FLEET":"유령 선단","SPOOF_POSITION":"위치 위조",
      "SPOOF_STATIC_TX":"정지선박 송신","ON_LAND":"육상 위치",
      "SLOT_RESELECT_OUT_OF_SI":"슬롯 재선택 이탈","SLOT_SYNC_OFFSET_DIST":"동기 오프셋 이상",
      "TIMEOUT_DIST_BAD":"타임아웃 분포 이상","ASM_INCREMENT_BAD":"증분값 위반",
      "ASM_PREDICT_MISMATCH":"예고 불일치","ASM_CHAIN_OVERSIZE":"체인 과다",
      "ASM_BUDGET_EXCEEDED":"슬롯예산 초과","ASM_SLOT_INTRUSION_AIS":"선택규칙 위반"}

# 앞서 계산해 둔 모델별 F1 (mlmodels.json) + PR-AUC 를 여기서 다시 낸다
f1s = {r["code"]: r["f1"] for r in json.load(open(
    "/private/tmp/claude-501/-Users-user-dev-ais-integrity/aac75d2b-0422-4055-b3f7-da21bb20477f/scratchpad/mlmodels.json"))}

rows = []
for table, featfile, repfile in (("ml_table.parquet","ml_features.json","ml_report.json"),
                                 ("asm_ml_table.parquet","asm_ml_features.json","asm_ml_report.json")):
    X = pd.read_parquet(D/table); feats = json.loads((D/featfile).read_text())
    test = X[X.split=="test"]
    for r in json.loads((D/repfile).read_text()):
        code = r["code"]
        if not r.get("trained") or code not in f1s: continue
        y = test[code].astype(bool).to_numpy()
        if y.sum()==0: continue
        m = xgb.Booster(); m.load_model(str(D/"models"/f"{code}.json"))
        p = m.predict(xgb.DMatrix(test[feats]))
        rows.append((code, f1s[code], average_precision_score(y,p),
                     "ASM" if code.startswith("ASM_") else "AIS"))
rows.sort(key=lambda r: r[2])

ys = np.arange(len(rows)); h = 0.36
fig, ax = plt.subplots(figsize=(10.8, 0.55*len(rows)+2.4))
ax.barh(ys-h/2, [r[1]*100 for r in rows], h, color=GREY, label="F1  (임계로 자른 뒤의 성적)")
ax.barh(ys+h/2, [r[2]*100 for r in rows], h,
        color=[ORANGE if r[3]=="ASM" else NAVY for r in rows],
        label="PR-AUC  (임계 없이 본 확률 순위 = 모델의 실력)")
for i, r in enumerate(rows):
    ax.text(r[1]*100+1, i-h/2, f"{r[1]:.3f}", va="center", fontsize=8.6, color="#777")
    ax.text(r[2]*100+1, i+h/2, f"{r[2]:.3f}", va="center", fontsize=8.8, weight="bold",
            color=ORANGE if r[3]=="ASM" else NAVY)
    if r[2] - r[1] > 0.25:
        ax.text(104, i, "임계만 다시 잡으면 됨", va="center", fontsize=9,
                weight="bold", color=TEAL)
ax.set_yticks(ys)
ax.set_yticklabels([f"{KO.get(r[0],r[0])} ({r[3]})" for r in rows], fontsize=9.5)
ax.set_xlim(0, 132); ax.set_xlabel("×100", fontsize=10)
ax.set_title("모델의 실력 vs 임계의 성적 — 둘이 크게 벌어지면 모델이 아니라 임계 문제다",
             fontsize=13.5, weight="bold", color="#0F1E3D", pad=32)
ax.legend(frameon=False, fontsize=10, ncol=1, loc="lower center", bbox_to_anchor=(0.5, 1.0))
for sp in ("top","right","left"): ax.spines[sp].set_visible(False)
ax.spines["bottom"].set_color("#DDD"); ax.grid(axis="x", color="#F0F0F0")
ax.set_axisbelow(True); ax.tick_params(axis="y", length=0)
fig.savefig("output/발표/img/21_f1_vs_prauc.png", dpi=200, bbox_inches="tight", facecolor="white")
print("21_f1_vs_prauc.png")
