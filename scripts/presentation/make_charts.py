#!/usr/bin/env python3
"""ML·판정 결과를 발표용 PNG 로 전량 출력.

    ./venv/bin/python scripts/presentation/make_charts.py

output/datagen 의 산출물만 읽는다 — DB 도 모델도 건드리지 않으므로 언제 돌려도
안전하고, 파이프라인을 다시 돌린 뒤 이것만 실행하면 그림이 전부 갱신된다.

내보내는 곳: output/발표/img/*.png  (+ manifest.json 에 무엇을 왜 그렸는지)

산출물이 없으면 그 그림만 건너뛰고 이유를 찍는다. 한 장이 없다고 전체가 죽으면
어느 단계가 빠졌는지 알 수 없기 때문이다.
"""
from __future__ import annotations

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import rcParams
from matplotlib.colors import LinearSegmentedColormap

ROOT = pathlib.Path(__file__).resolve().parents[2]
D = ROOT / "output" / "datagen"
OUT = ROOT / "output" / "발표" / "img"
OUT.mkdir(parents=True, exist_ok=True)

# 한글 폰트. macOS 기본. 없으면 네모로 나오므로 먼저 확인한다.
for cand in ("Apple SD Gothic Neo", "AppleGothic", "NanumGothic", "Malgun Gothic"):
    if any(f.name == cand for f in matplotlib.font_manager.fontManager.ttflist):
        rcParams["font.family"] = cand
        break
else:
    print("⚠ 한글 폰트를 못 찾았다 — 라벨이 네모로 나온다")
rcParams["axes.unicode_minus"] = False

NAVY, BLUE, TEAL, ORANGE, GREY = "#21295C", "#065A82", "#1C7293", "#FF6B35", "#8A94A6"
# 낮음(회색) → 높음(청록) 단색 경사. 무지개색은 값의 순서를 왜곡한다.
CMAP = LinearSegmentedColormap.from_list("aisint", ["#F2F5F7", "#9FC3D4", BLUE, NAVY])

KO = {
    "RI_TOO_FAST": "보고주기 과속", "RI_UNDER_REPORT": "보고주기 미달",
    "RI_INTERVAL_BAD": "보고간격 이상", "SLOT_NUM_MISMATCH": "슬롯번호 불일치",
    "SLOT_NUM_OFFSET_SYNC": "슬롯 동기 오프셋", "SLOT_CHAIN_BAD": "슬롯 체인 이상",
    "CH_NO_ALTERNATION": "채널 미교차", "CH_SINGLE_CHANNEL": "단일 채널",
    "INTRUSION_OFFENSE": "예약 침범", "INTRUSION_HABITUAL": "상습 침범",
    "FATDMA_INTRUSION": "FATDMA 침범", "TIMEOUT_NOT_DECREMENTED": "타임아웃 미감소",
    "TIMEOUT_REINIT_OUT_OF_RANGE": "타임아웃 재초기화",
    "CONTROL_UNAUTHORIZED_MMSI": "비인가 제어", "CONTROL_SPOOF_STATION": "해안국 사칭",
    "SLOT_FLOOD": "슬롯 점거", "GHOST_FLEET": "유령 선단",
    "INTERROGATION_FLOOD": "인터로게이션 폭주", "SPOOF_POSITION": "위치 위조",
    "SPOOF_STATIC_TX": "정지선박 송신", "ON_LAND": "육상 위치",
    "SLOT_RESELECT_OUT_OF_SI": "슬롯 재선택 이탈",
    "SLOT_SYNC_OFFSET_DIST": "동기 오프셋 이상", "TIMEOUT_DIST_BAD": "타임아웃 분포 이상",
    "ASM_INCREMENT_BAD": "증분값 위반", "ASM_PREDICT_MISMATCH": "예고 불일치",
    "ASM_CHAIN_OVERSIZE": "체인 과다", "ASM_BUDGET_EXCEEDED": "슬롯예산 초과",
    "ASM_QUIET_TIME_BAD": "침묵시간 위반", "ASM_SLOT_INTRUSION_AIS": "선택규칙 위반",
}
ko = lambda c: KO.get(c, c)
link_of = lambda c: "ASM" if c.startswith("ASM_") else "AIS"

# 메시지 단위 채점 산출물. score_rules.json 은 선박 단위라 뺀다 (scored() 주석 참조).
SCORES = ("score_threat.json", "score_asm.json")

MANIFEST: list[dict] = []


def jload(name):
    p = D / name
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def scored(name):
    """메시지 단위 채점 목록. 형태가 다른 산출물은 빈 목록으로 흘린다.

    score_rules.json 은 <b>선박 단위</b> 채점이라 구조가 아예 다르다
    ({"rows":[{"기준","선박","검출률"...}]}) — 정밀도도 tp/fp/fn 도 없다.
    그대로 순회하면 dict 의 키(문자열)를 돌아 조용히 터진다.
    """
    d = jload(name)
    if not isinstance(d, list):
        return []
    return [r for r in d if isinstance(r, dict) and "code" in r]


def save(fig, name, why):
    fig.savefig(OUT / name, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    MANIFEST.append({"file": name, "설명": why})
    print(f"  ✓ {name}")


def skip(name, why):
    print(f"  – {name} 건너뜀 — {why}")


def bare(ax, grid="x"):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#DDD")
    ax.grid(axis=grid, color="#F0F0F0")
    ax.set_axisbelow(True)
    ax.tick_params(axis="y", length=0)


# ══════════════════════════════════════════════════════════════════
# ① 종합 히트맵 — 코드 × 지표
# ══════════════════════════════════════════════════════════════════
def heatmap_overview():
    """한 판에 네 지표. "어느 코드가 어디서 약한가"를 한눈에 본다.

    지표를 나란히 두면 서로 다른 이야기가 보인다 — 라벨 정밀도는 낮은데 룰
    검출률은 100% 인 코드(과검출), 룰이 약한데 ML 이 높은 코드(관측 한계) 등.
    """
    rows = {}
    for f in SCORES:
        for r in scored(f):
            rows.setdefault(r["code"], {})["라벨 정밀도"] = r.get("precision")
            rows.setdefault(r["code"], {})["룰 검출률"] = r.get("recall")
    for f in ("ml_eval.json", "asm_ml_eval.json"):
        for r in scored(f):
            rows.setdefault(r["code"], {})["ML 검출률"] = r.get("ml_recall")
    for f in ("ml_report.json", "asm_ml_report.json"):
        for r in scored(f):
            if r.get("trained"):
                rows.setdefault(r["code"], {})["ML F1 (룰 재현)"] = r.get("valid_f1")

    cols = ["라벨 정밀도", "룰 검출률", "ML 검출률", "ML F1 (룰 재현)"]
    keep = [c for c, v in rows.items() if any(v.get(k) is not None for k in cols)]
    if not keep:
        return skip("10_heatmap_overview.png", "채점·학습 산출물 없음")
    keep.sort(key=lambda c: (link_of(c), -(rows[c].get("룰 검출률") or -1)))

    M = np.array([[rows[c].get(k, np.nan) for k in cols] for c in keep], dtype=float)
    fig, ax = plt.subplots(figsize=(7.6, max(4.5, 0.42 * len(keep) + 1.8)))
    im = ax.imshow(M, cmap=CMAP, vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, fontsize=10.5)
    ax.set_yticks(range(len(keep)))
    ax.set_yticklabels([f"{ko(c)}  ({link_of(c)})" for c in keep], fontsize=9.5)
    for i in range(len(keep)):
        for j in range(len(cols)):
            v = M[i, j]
            if np.isnan(v):
                ax.text(j, i, "—", ha="center", va="center", fontsize=9, color="#BBB")
            else:
                ax.text(j, i, f"{v*100:.0f}", ha="center", va="center", fontsize=9,
                        color="white" if v > 0.55 else "#333")
    ax.set_xticks(np.arange(-.5, len(cols), 1), minor=True)
    ax.set_yticks(np.arange(-.5, len(keep), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.6)
    ax.tick_params(which="minor", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("판정 성능 종합 — 코드 × 지표 (단위 %)",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=14)
    fig.colorbar(im, ax=ax, shrink=0.55, pad=0.02).set_label("0 ~ 100%", fontsize=9)
    save(fig, "10_heatmap_overview.png",
         "코드별 라벨 정밀도·룰 검출률·ML 검출률·ML F1 을 한 판에")


# ══════════════════════════════════════════════════════════════════
# ② 혼동 성분 히트맵 — 코드별 TP / FP / FN 비중
# ══════════════════════════════════════════════════════════════════
def heatmap_confusion():
    """정답 대비 맞춤·헛짚음·놓침의 비중. 검출률 하나로는 안 보이는 것을 본다."""
    rows = []
    for f in SCORES:
        for r in scored(f):
            tp, fp, fn = r.get("tp"), r.get("fp"), r.get("fn")
            if None in (tp, fp, fn) or (tp + fp + fn) == 0:
                continue
            t = tp + fp + fn
            rows.append((r["code"], tp / t, fp / t, fn / t, r.get("actual", 0)))
    if not rows:
        return skip("11_heatmap_confusion.png", "채점 산출물에 tp/fp/fn 없음")
    rows.sort(key=lambda r: (link_of(r[0]), -r[1]))
    M = np.array([[r[1], r[2], r[3]] for r in rows])
    fig, ax = plt.subplots(figsize=(6.6, max(4.2, 0.40 * len(rows) + 1.8)))
    im = ax.imshow(M, cmap=CMAP, vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(3))
    ax.set_xticklabels(["맞춤 (TP)", "헛짚음 (FP)", "놓침 (FN)"], fontsize=10.5)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{ko(r[0])}  ({r[4]:,})" for r in rows], fontsize=9.5)
    for i in range(len(rows)):
        for j in range(3):
            ax.text(j, i, f"{M[i, j]*100:.0f}", ha="center", va="center", fontsize=9,
                    color="white" if M[i, j] > 0.55 else "#333")
    ax.set_xticks(np.arange(-.5, 3, 1), minor=True)
    ax.set_yticks(np.arange(-.5, len(rows), 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=1.6)
    ax.tick_params(which="minor", length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("규칙 판정의 혼동 성분 — 코드별 비중 (%)\n괄호는 정답지 건수",
                 fontsize=13, weight="bold", color="#0F1E3D", pad=14)
    save(fig, "11_heatmap_confusion.png",
         "코드별 TP/FP/FN 비중 — 검출률 하나로는 안 보이는 약점")


# ══════════════════════════════════════════════════════════════════
# ③ F1 스코어 — 채점 기반 (진짜 F1)
# ══════════════════════════════════════════════════════════════════
def f1_scores():
    """정답지 대비 F1. ml_report 의 valid F1(룰 재현도)과 다른 값이다."""
    rows = []
    for f in SCORES:
        for r in scored(f):
            p, q = r.get("precision"), r.get("recall")
            if p is None or q is None or (p + q) == 0:
                continue
            rows.append((r["code"], 2 * p * q / (p + q), p, q))
    if not rows:
        return skip("12_f1_score.png", "채점 산출물 없음")
    rows.sort(key=lambda r: r[1])
    fig, ax = plt.subplots(figsize=(9.8, max(4.2, 0.34 * len(rows) + 2.0)))
    ys = range(len(rows))
    ax.barh(ys, [r[1] for r in rows], height=.62,
            color=[ORANGE if link_of(r[0]) == "ASM" else BLUE for r in rows])
    for i, r in enumerate(rows):
        ax.text(r[1] + .012, i, f"{r[1]:.3f}   (정밀 {r[2]*100:.0f} · 검출 {r[3]*100:.0f})",
                va="center", fontsize=8.8, color="#444")
    ax.axvline(0.7, ls="--", lw=1.2, color=GREY)
    ax.text(0.71, -0.9, "F1 0.7", fontsize=9, color=GREY)
    ax.set_yticks(list(ys))
    ax.set_yticklabels([f"{ko(r[0])}  ({link_of(r[0])})" for r in rows], fontsize=9.5)
    ax.set_xlim(0, 1.45)
    ax.set_xlabel("F1 — 정답지 대비 (정밀도와 검출률의 조화평균)", fontsize=10)
    ax.set_title("규칙 판정 F1 — 파랑 AIS · 주황 ASM",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=14)
    bare(ax)
    save(fig, "12_f1_score.png", "코드별 F1 (정답지 대비). ASM 이 상위를 차지한다")


# ══════════════════════════════════════════════════════════════════
# ③-2 정밀도 · 재현율 · F1 — 셋을 같은 축에 나란히
# ══════════════════════════════════════════════════════════════════
def prf_by_code():
    """세 지표를 같은 길이 축에 둔다.

    F1 만 막대로 두고 정밀·재현을 글씨로 적으면 "어느 쪽이 발목을 잡았나"가 안
    보인다. 나란히 두면 한눈에 갈린다 — 유령 선단은 검출 100%인데 정밀 42%(과검출),
    슬롯 재선택은 정밀 3%(거의 다 헛짚음)라 F1 이 무너진 것이 각각 드러난다.
    """
    rows = []
    for f in SCORES:
        for r in scored(f):
            p_, q = r.get("precision"), r.get("recall")
            if p_ is None or q is None:
                continue
            f1 = 2 * p_ * q / (p_ + q) if (p_ + q) else 0.0
            rows.append((r["code"], p_, q, f1, r.get("actual", 0)))
    if not rows:
        return skip("14_precision_recall_f1.png", "채점 산출물 없음")
    rows.sort(key=lambda r: r[3])                       # F1 오름차순

    ys = np.arange(len(rows)); h = 0.26
    fig, ax = plt.subplots(figsize=(10.4, max(4.5, 0.78 * len(rows) + 1.9)))
    series = [("정밀도", 1, ORANGE), ("재현율 (검출률)", 2, TEAL), ("F1", 3, NAVY)]
    for k, (name, idx, color) in enumerate(series):
        off = (k - 1) * h
        vals = [r[idx] * 100 for r in rows]
        ax.barh(ys + off, vals, h, color=color, label=name)
        for y, v in zip(ys, vals):
            ax.text(v + 1.2, y + off, f"{v:.0f}", va="center", fontsize=8.2,
                    color="#555")
    ax.axvline(50, ls=":", lw=1, color=GREY)
    ax.axvline(70, ls="--", lw=1.1, color=GREY)
    ax.text(70.6, ys[-1] + 0.55, "검출 70%", fontsize=9, color=GREY)
    ax.text(50.6, ys[-1] + 0.55, "정밀 50%", fontsize=9, color=GREY)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{ko(r[0])}  ({link_of(r[0])} · {r[4]:,}건)" for r in rows],
                       fontsize=9.5)
    ax.set_xlim(0, 118)
    ax.set_xlabel("% — 정답지 대비", fontsize=10.5)
    ax.set_title("코드별 정밀도 · 재현율 · F1", fontsize=14.5, weight="bold",
                 color="#0F1E3D", pad=38)
    ax.legend(frameon=False, fontsize=10.5, ncol=3, loc="lower center",
              bbox_to_anchor=(0.5, 1.01))
    bare(ax)
    save(fig, "14_precision_recall_f1.png",
         "코드별 정밀도·재현율·F1 을 같은 축에 — 어느 쪽이 F1 을 깎았는지 보인다")


# ══════════════════════════════════════════════════════════════════
# ③-3 정확도의 함정 — 왜 accuracy 를 주지표로 쓰면 안 되나
# ══════════════════════════════════════════════════════════════════
def accuracy_trap():
    """정확도와 F1 을 나란히 둔다. 불균형 데이터에서 얼마나 갈리는지 보여준다.

    위반이 전체의 1~5% 라 <b>아무것도 안 잡아도 정확도가 95% 를 넘는다.</b>
    실측: SLOT_RESELECT_OUT_OF_SI 는 정밀도 3.1% 인데 정확도 91.4% 다.
    발표에 accuracy 를 넣되 이 그림을 함께 두어야 오해가 없다.
    """
    import pandas as pd
    pops = {}
    for f, name in (("threat_df.parquet", "score_threat.json"),
                    ("asm_df.parquet", "score_asm.json")):
        q = D / f
        if q.exists():
            pops[name] = len(pd.read_parquet(q, columns=["mmsi"]))
    rows = []
    for f in SCORES:
        n = pops.get(f)
        if not n:
            continue
        for r in scored(f):
            tp, fp, fn_ = r.get("tp"), r.get("fp"), r.get("fn")
            if None in (tp, fp, fn_):
                continue
            acc = (tp + (n - tp - fp - fn_)) / n
            p_, q_ = r.get("precision") or 0, r.get("recall") or 0
            f1 = 2 * p_ * q_ / (p_ + q_) if (p_ + q_) else 0.0
            rows.append((r["code"], acc, f1))
    if not rows:
        return skip("15_accuracy_trap.png", "채점 산출물 또는 모집단 없음")
    rows.sort(key=lambda r: r[2])

    ys = np.arange(len(rows)); h = 0.36
    fig, ax = plt.subplots(figsize=(10.2, max(4.4, 0.55 * len(rows) + 2.0)))
    ax.barh(ys - h / 2, [r[1] * 100 for r in rows], h, color=GREY, label="정확도 (accuracy)")
    ax.barh(ys + h / 2, [r[2] * 100 for r in rows], h, color=NAVY, label="F1")
    for i, r in enumerate(rows):
        ax.text(r[1] * 100 + 1, i - h / 2, f"{r[1]*100:.1f}", va="center",
                fontsize=8.6, color="#777")
        ax.text(r[2] * 100 + 1, i + h / 2, f"{r[2]*100:.0f}", va="center",
                fontsize=8.6, color=NAVY)
        gap = (r[1] - r[2]) * 100
        if gap > 40:                       # 정확도만 높고 F1 은 무너진 코드
            ax.text(104, i, f"격차 {gap:.0f}%p", va="center", fontsize=9,
                    weight="bold", color=ORANGE)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{ko(r[0])}  ({link_of(r[0])})" for r in rows], fontsize=9.5)
    ax.set_xlim(0, 122)
    ax.set_xlabel("%", fontsize=10.5)
    ax.set_title("⚠ 정확도는 주지표가 될 수 없다 — 위반이 전체의 1~5% 뿐이라서",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=38)
    ax.legend(frameon=False, fontsize=10.5, ncol=2, loc="lower center",
              bbox_to_anchor=(0.5, 1.01))
    bare(ax)
    save(fig, "15_accuracy_trap.png",
         "정확도 vs F1. 불균형이라 정확도는 아무것도 안 잡아도 95%+ 가 나온다")


# ══════════════════════════════════════════════════════════════════
# ④ 정밀도 × 검출률 산점 — 어느 코드가 쓸 만한가
# ══════════════════════════════════════════════════════════════════
def precision_recall():
    pts = []
    for f in SCORES:
        for r in scored(f):
            if r.get("precision") is None or r.get("recall") is None:
                continue
            pts.append((r["code"], r["recall"], r["precision"], r.get("actual", 0)))
    if not pts:
        return skip("13_precision_recall.png", "채점 산출물 없음")
    fig, ax = plt.subplots(figsize=(8.4, 6.0))
    ax.axhspan(0.5, 1.02, xmin=0.7 / 1.02, color="#EAF4EE", zorder=0)
    ax.text(0.985, 0.985, "기준 통과 구역\n검출 ≥70% · 정밀 ≥50%", ha="right", va="top",
            fontsize=9.5, color="#3E7C5A")
    for code, rc, pr, n in pts:
        c = ORANGE if link_of(code) == "ASM" else BLUE
        ax.scatter(rc, pr, s=max(40, min(np.sqrt(n) * 4, 420)), color=c,
                   alpha=.72, edgecolor="white", linewidth=1.4, zorder=3)
        ax.annotate(ko(code), (rc, pr), textcoords="offset points", xytext=(0, 11),
                    ha="center", fontsize=8.4, color="#333")
    ax.axhline(0.5, ls="--", lw=1, color=GREY)
    ax.axvline(0.7, ls="--", lw=1, color=GREY)
    ax.set_xlim(-0.04, 1.06); ax.set_ylim(-0.04, 1.06)
    ax.set_xlabel("검출률 — 놓치지 않은 비율", fontsize=11)
    ax.set_ylabel("정밀도 — 맞게 집은 비율", fontsize=11)
    ax.set_title("코드별 정밀도 × 검출률   (원 크기 = 정답지 건수)\n"
                 "파랑 AIS · 주황 ASM", fontsize=13.5, weight="bold",
                 color="#0F1E3D", pad=14)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color("#DDD"); ax.spines["bottom"].set_color("#DDD")
    ax.grid(color="#F2F2F2"); ax.set_axisbelow(True)
    save(fig, "13_precision_recall.png",
         "정밀도·검출률 평면. 오른쪽 위가 쓸 만한 코드")


# ══════════════════════════════════════════════════════════════════
# ⑤ 학습 결과 — valid F1
# ══════════════════════════════════════════════════════════════════
def training():
    rep = [r for f in ("ml_report.json", "asm_ml_report.json")
           for r in scored(f) if r.get("trained")]
    if not rep:
        return skip("09_ml_training.png", "학습 보고서 없음")
    rep.sort(key=lambda r: r["valid_f1"])
    fig, ax = plt.subplots(figsize=(9.6, max(4.2, 0.36 * len(rep) + 1.8)))
    ax.barh(range(len(rep)), [r["valid_f1"] for r in rep], height=.62,
            color=[ORANGE if link_of(r["code"]) == "ASM" else BLUE for r in rep])
    for i, r in enumerate(rep):
        ax.text(r["valid_f1"] + .012, i,
                f"{r['valid_f1']:.3f}   (양성 {r.get('train_pos', 0):,})",
                va="center", fontsize=8.8, color="#444")
    ax.set_yticks(range(len(rep)))
    ax.set_yticklabels([f"{ko(r['code'])}  ({link_of(r['code'])})" for r in rep],
                       fontsize=9.5)
    ax.set_xlim(0, 1.38)
    ax.set_xlabel("valid F1 — 룰 재현도 (정확도가 아니다)", fontsize=10)
    ax.set_title(f"코드별 모델 학습 — {len(rep)}개 (양성 200건 미만은 제외)",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=14)
    bare(ax)
    save(fig, "09_ml_training.png", "코드별 valid F1 과 학습 양성 수")


# ══════════════════════════════════════════════════════════════════
# ⑥ 룰 vs ML — 정답지 대비 검출률
# ══════════════════════════════════════════════════════════════════
def rule_vs_ml():
    rows = [r for f in ("ml_eval.json", "asm_ml_eval.json") for r in scored(f)
            if r.get("rule_recall") is not None and r.get("ml_recall") is not None]
    if not rows:
        return skip("02_rule_vs_ml.png", "평가 산출물 없음")
    rows.sort(key=lambda r: r["ml_recall"])
    ys = np.arange(len(rows)); h = 0.38
    fig, ax = plt.subplots(figsize=(9.8, max(4.2, 0.52 * len(rows) + 1.8)))
    ax.barh(ys - h / 2, [r["rule_recall"] * 100 for r in rows], h,
            color=GREY, label="규칙엔진")
    bars = ax.barh(ys + h / 2, [r["ml_recall"] * 100 for r in rows], h,
                   color=BLUE, label="ML")
    for i, r in enumerate(rows):
        gain = (r["ml_recall"] - r["rule_recall"]) * 100
        if gain > 5:
            bars[i].set_color(ORANGE)
            ax.text(r["ml_recall"] * 100 + 2, i + h / 2, f"+{gain:.0f}%p",
                    va="center", fontsize=9.5, weight="bold", color=ORANGE)
    ax.set_yticks(ys)
    ax.set_yticklabels([f"{ko(r['code'])}  ({link_of(r['code'])})" for r in rows],
                       fontsize=9.5)
    ax.set_xlim(0, 122)
    ax.set_xlabel("정답지 대비 검출률 %", fontsize=10)
    ax.set_title("규칙 vs ML — 주황은 ML 이 규칙을 5%p 넘게 앞선 코드",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=36)
    ax.legend(frameon=False, fontsize=10, ncol=2, loc="lower center",
              bbox_to_anchor=(0.5, 1.02))
    bare(ax)
    save(fig, "02_rule_vs_ml.png", "규칙과 ML 의 검출률 비교. ML 이 이기는 곳은 관측 한계 코드")


# ══════════════════════════════════════════════════════════════════
# ⑦ 규칙 라벨 품질
# ══════════════════════════════════════════════════════════════════
def rule_labels():
    rows = [r for f in SCORES for r in scored(f) if r.get("precision") is not None]
    if not rows:
        return skip("05_rule_labels.png", "채점 산출물 없음")
    rows.sort(key=lambda r: (link_of(r["code"]), r["precision"]))
    fig, ax = plt.subplots(figsize=(9.8, max(4.2, 0.36 * len(rows) + 1.8)))
    ax.barh(range(len(rows)), [r["precision"] * 100 for r in rows], height=.62,
            color=[ORANGE if r["precision"] >= .5 else GREY for r in rows])
    for i, r in enumerate(rows):
        ax.text(r["precision"] * 100 + 1.5, i, f"{r['precision']*100:.0f}%",
                va="center", fontsize=9.2, color="#333")
    ax.axvline(50, ls="--", lw=1.2, color=NAVY, alpha=.55)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([f"{ko(r['code'])}  ({r.get('actual', 0):,}건)" for r in rows],
                       fontsize=9.5)
    ax.set_xlim(0, 118)
    ax.set_xlabel("라벨 정밀도 — 규칙이 위반이라 한 것 중 실제로 위반인 비율 (%)",
                  fontsize=10)
    ax.set_title("규칙엔진이 만든 라벨 — 코드마다 품질이 크게 다르다",
                 fontsize=14, weight="bold", color="#0F1E3D", pad=14)
    bare(ax)
    save(fig, "05_rule_labels.png", "라벨 정밀도. ML 의 교사가 얼마나 정확한가")


# ══════════════════════════════════════════════════════════════════
# ⑧ 실해역 적용
# ══════════════════════════════════════════════════════════════════
def real_sea():
    rc = jload("real_compare.json")
    if not rc:
        return skip("07_real_sea.png", "apply_real.py 산출물 없음")
    by = sorted(rc["by_code"], key=lambda r: r["ml_only"] + r["rule_only"] + r["agree"])
    ys = range(len(by))
    ro = [r["rule_only"] for r in by]
    ag = [r["agree"] for r in by]
    mo = [r["ml_only"] for r in by]
    fig, ax = plt.subplots(figsize=(10, max(4.0, 0.42 * len(by) + 1.8)))
    ax.barh(ys, ro, color=NAVY, label="규칙만 잡음", height=.62)
    ax.barh(ys, ag, left=ro, color=TEAL, label="둘 다 일치", height=.62)
    ax.barh(ys, mo, left=[a + b for a, b in zip(ro, ag)], color=ORANGE,
            label="ML만 잡음 (검증 불가)", height=.62)
    ax.set_yticks(list(ys))
    ax.set_yticklabels([ko(r["code"]) for r in by], fontsize=10)
    ax.set_xlabel(f"실해역 {rc['rows']:,}행 중 위반으로 본 행 수", fontsize=10)
    ax.set_title("실해역 적용 — 정답이 없어 발견인지 오탐인지 가릴 수 없다",
                 fontsize=13.5, weight="bold", color="#0F1E3D", pad=34)
    ax.legend(frameon=False, fontsize=10, ncol=3, loc="lower center",
              bbox_to_anchor=(.5, 1.02))
    bare(ax)
    save(fig, "07_real_sea.png", "실해역 989,129행 적용 — 규칙만/일치/ML만")


# ══════════════════════════════════════════════════════════════════
# ⑪ 생성기 — 실측 시드에서 합성까지
# ══════════════════════════════════════════════════════════════════
def generator_flow():
    """무엇을 실측에서 가져오고 무엇을 만드는가.

    이 그림의 요점은 <b>경계</b>다 — 항적·전파세기·예약·수역은 실측에서 뽑고,
    메시지·슬롯·체인·위반은 생성기가 만든다. 실측 시드를 쓰는 이유는
    RssiFit.java 에 적혀 있다: 임의 상수(σ 2.0)로 내면 실측(σ 10.4)과 5배
    달라져 "합성이냐 실측이냐" 를 분류기가 바로 알아본다.
    """
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
    fig, ax = plt.subplots(figsize=(12.4, 5.6))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

    def box(x, y, w, h, t, sub, fc, fs=11.5, sfs=8.8):
        ax.add_patch(FancyBboxPatch((x, y), w, h,
                     boxstyle="round,pad=0.008,rounding_size=0.022",
                     fc=fc, ec="none", zorder=2))
        ax.text(x + w / 2, y + h * (0.63 if sub else 0.5), t, ha="center",
                va="center", fontsize=fs, weight="bold", color="white", zorder=3)
        if sub:
            ax.text(x + w / 2, y + h * 0.27, sub, ha="center", va="center",
                    fontsize=sfs, color="white", alpha=.9, zorder=3)

    def arrow(p1, p2, c=GREY):
        ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=15,
                                     color=c, lw=2, zorder=1, shrinkA=3, shrinkB=3))

    ax.text(0.005, 0.94, "실측에서 뽑은 씨앗", fontsize=12, weight="bold", color=TEAL)
    seeds = [("항적", "770 + 434 + 236척\n1,154,811 waypoint"),
             ("전파 세기", "site별 회귀상수\n감쇠 2.55 · σ 10.4"),
             ("기지국 예약", "FATDMA\n실측 프레임에서"),
             ("항행 수역", "격자 10,120셀\n955,716점")]
    for i, (t, sub) in enumerate(seeds):
        box(0.015 + i * 0.245, 0.70, 0.225, 0.18, t, sub, TEAL, 11.5, 8.4)

    box(0.30, 0.42, 0.40, 0.16, "생성기  (MITDMA 엔진)",
        "가상 시계 · 슬롯 배정 · NMEA 조립 · 위반 주입", BLUE, 13, 9.2)
    for i in range(4):
        arrow((0.128 + i * 0.245, 0.70), (0.42 + i * 0.045, 0.582))

    ax.text(0.005, 0.335, "생성기가 하나하나 만드는 것", fontsize=12,
            weight="bold", color=ORANGE)
    made = [("AIS 메시지", "타입 13종\nNMEA 원문"),
            ("슬롯 점유", "TDMA 선택 규칙\n프레임 2,250칸"),
            ("ASM 체인", "MITDMA comm state\n예고·블록"),
            ("위반 + 정답", "37종 주입\n라벨 100%")]
    for i, (t, sub) in enumerate(made):
        box(0.015 + i * 0.245, 0.09, 0.225, 0.18, t, sub,
            ORANGE if i == 3 else NAVY, 11.5, 8.4)
        arrow((0.42 + i * 0.045, 0.42), (0.128 + i * 0.245, 0.272))

    ax.text(0.5, 0.028, "실측에는 정답이 없다 — 스푸핑·제어 공격 관측 0건. "
            "그래서 정답이 붙은 데이터를 만든다.",
            ha="center", fontsize=10.5, color="#555", style="italic")
    ax.set_title("생성기 — 실측 씨앗에서 정답 있는 학습데이터로",
                 fontsize=15, weight="bold", color="#0F1E3D", pad=10)
    save(fig, "16_generator_flow.png",
         "실측 시드 4종 → 생성기 → 합성 4종. 무엇이 실측이고 무엇이 합성인가")


# ══════════════════════════════════════════════════════════════════
# ⑨ 미분류 군집
# ══════════════════════════════════════════════════════════════════
ZERO = {"TIMEOUT_NOT_DECREMENTED", "CH_ALTERNATION_FAIL", "RI_UNDER_REPORT",
        "TIMEOUT_REINIT_OUT_OF_RANGE", "CH_NO_ALTERNATION", "INTRUSION_OFFENSE"}


def clusters(method: str = "dbscan"):
    """미분류 군집 서류철.

    unknown_cluster.py 가 2026-09-07 부터 <b>여러 군집 방식을 한 번에</b> 돌린다.
    그래서 서류철이 최상위가 아니라 methods[<방식>] 아래로 내려갔다. 여기서는
    기본 방식(dbscan — 선형 기준선)을 그리되, 예전 평면 구조도 그대로 읽는다.
    """
    uc = jload("unknown_clusters.json")
    if not uc:
        return skip("08_unknown_clusters.png", "unknown_cluster.py 산출물 없음")
    if "methods" in uc:                       # 새 구조
        m = uc["methods"].get(method) or next(
            (v for v in uc["methods"].values() if "dossiers" in v), None)
        if not m:
            return skip("08_unknown_clusters.png", "군집 결과가 비어 있음")
        uc = {**uc, "clusters": m["clusters"], "dossiers": m.get("dossiers", [])}
    if not uc.get("dossiers"):
        return skip("08_unknown_clusters.png", "군집이 하나도 없음")
    dos = sorted(uc["dossiers"], key=lambda d: -d["rows"])[:10]
    lab, val, col = [], [], []
    for d in reversed(dos):
        tl = d.get("truth_labels") or {}
        hit = set(tl) & ZERO
        top = ", ".join(list(tl)[:2]) if tl else "라벨 없음"
        lab.append(f"군집 {d['cluster']}  ({d['vessels']}척)\n{top[:34]}")
        val.append(d["rows"])
        col.append(ORANGE if hit else BLUE)
    fig, ax = plt.subplots(figsize=(9.6, max(4.2, 0.62 * len(val) + 1.8)))
    ax.barh(range(len(val)), val, color=col, height=.62)
    for i, v in enumerate(val):
        ax.text(v + max(val) * .01, i, f"{v:,}행", va="center", fontsize=9.5, color="#333")
    ax.set_yticks(range(len(lab)))
    ax.set_yticklabels(lab, fontsize=9)
    ax.set_xlim(0, max(val) * 1.22)
    ax.set_xlabel("군집 크기 (행)", fontsize=10)
    ax.set_title(f"미분류 {uc['unknown']:,}행 → DBSCAN 군집 {uc['clusters']}개\n"
                 "주황 = 규칙엔진이 0건 잡은 위반이 들어 있던 군집",
                 fontsize=13, weight="bold", color="#0F1E3D", pad=16)
    bare(ax)
    save(fig, "08_unknown_clusters.png",
         "미분류 군집 서류철. 규칙이 못 본 위반을 라벨 없이 회수")


# ══════════════════════════════════════════════════════════════════
# ⑩ 미분류 규모
# ══════════════════════════════════════════════════════════════════
def unknown_share():
    rc = jload("real_compare.json")
    if not rc:
        return skip("04_unknown.png", "apply_real.py 산출물 없음")
    total = rc["rows"]
    ruled = sum(r["rule_pos"] for r in rc["by_code"])
    ruled = min(ruled, total)
    rest = total - ruled
    fig, ax = plt.subplots(figsize=(9.6, 4.3))
    ax.barh(["규칙엔진이\n판정한 행", "규칙이 아무 코드도\n못 붙인 행 (미분류)"],
            [ruled, rest], color=[NAVY, "#D6DCE4"], height=0.5)
    ax.text(ruled / 2, 0, f"{ruled:,}행\n{ruled/total*100:.1f}%", ha="center",
            va="center", color="white", fontsize=11, weight="bold")
    ax.text(rest / 2, 1, f"{rest:,}행\n{rest/total*100:.1f}%", ha="center",
            va="center", color="#33415C", fontsize=11, weight="bold")
    ax.set_xlim(0, max(ruled, rest) * 1.15)
    ax.invert_yaxis(); ax.set_xticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=10.5)
    ax.set_title("규칙엔진만 쓰면 — 실해역 메시지의 상당수가 '판정 없음' 으로 남는다",
                 fontsize=13.5, weight="bold", pad=14, color="#0F1E3D")
    ax.text(0, -0.72, f"실해역 {total:,}행 기준 · 규칙은 아는 모양만 본다",
            fontsize=9.5, color=GREY, transform=ax.get_yaxis_transform(), clip_on=False)
    save(fig, "04_unknown.png", "실해역에서 규칙이 판정한 비율 vs 미분류")


def main() -> int:
    print(f"읽는 곳: {D}\n내보낼 곳: {OUT}\n")
    for fn in (heatmap_overview, heatmap_confusion, f1_scores, prf_by_code,
               accuracy_trap, precision_recall,
               training, rule_vs_ml, rule_labels, real_sea, clusters, unknown_share,
               generator_flow):
        try:
            fn()
        except Exception as e:            # 한 장이 죽어도 나머지는 뽑는다
            print(f"  ✗ {fn.__name__} 실패 — {type(e).__name__}: {e}")
    (OUT / "manifest.json").write_text(
        json.dumps(MANIFEST, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(MANIFEST)}장 생성 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
