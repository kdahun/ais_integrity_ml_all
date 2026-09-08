"""버전별 모델 저장·평가 리포트 (output/vN/) — 요청 2 구현.

output/
└── v3/
    ├── metrics.json      코드별 정확도·정밀도·재현율·F1·PR-AUC·logloss(손실)
    ├── thresholds.json   이 버전의 코드별 임계
    ├── gate.json         게이트 설정
    ├── fig_heatmap.png   코드 × 지표 히트맵
    ├── fig_loss.png      코드별 logloss (kNN 은 학습 손실이 없어 valid 예측
    │                     손실을 '손실'로 보고한다)
    └── fig_versions.png  버전별 F1 비교 (output/ 의 모든 버전 수집)
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import numpy as np

from ...core import config

# 버전 리포트(output/v{N}) — AISINT_KNN_HOME 이 있으면 <home>/versions 아래로.
# 안 그러면 두 벌(실해역·생성데이터)의 같은 번호 리포트가 서로 덮는다 (2026-09-08).
OUTPUT = (Path(os.environ["AISINT_KNN_HOME"]).expanduser() / "versions"
          if os.environ.get("AISINT_KNN_HOME") else config.ROOT / "output")


def _font():
    import matplotlib
    matplotlib.rcParams["font.family"] = "AppleGothic"
    matplotlib.rcParams["axes.unicode_minus"] = False


def save_version(version: int, metrics: dict, note: str = "") -> None:
    vdir = OUTPUT / f"v{version}"
    vdir.mkdir(parents=True, exist_ok=True)
    json.dump({"version": version, "note": note, "metrics": metrics},
              open(vdir / "metrics.json", "w"), ensure_ascii=False, indent=2)
    for f in ("thresholds.json", "gate.json"):
        if (config.ARTIFACTS / f).exists():
            shutil.copy(config.ARTIFACTS / f, vdir / f)
    _fig_heatmap(vdir, metrics)
    _fig_loss(vdir, metrics)
    _fig_versions(vdir)
    print(f"[output] {vdir} — metrics.json + 그림 3종")


def _fig_heatmap(vdir, metrics):
    _font()
    import matplotlib.pyplot as plt

    cols = ["f1", "precision", "recall", "accuracy", "pr_auc"]
    names = ["F1", "정밀도", "재현율", "정확도", "PR-AUC"]
    codes = list(metrics)
    M = np.array([[metrics[c].get(k, np.nan) for k in cols] for c in codes])
    fig, ax = plt.subplots(figsize=(8, 0.5 * len(codes) + 2))
    im = ax.imshow(M, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(cols)), names)
    ax.set_yticks(range(len(codes)), codes, fontsize=8)
    for i in range(len(codes)):
        for j in range(len(cols)):
            v = M[i, j]
            ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=8,
                    color="black" if 0.25 < v < 0.85 else "white")
    ax.set_title(f"모델 v{vdir.name[1:]} — 코드별 valid 지표 (임계 튜닝 후)")
    fig.colorbar(im, ax=ax, shrink=0.7)
    fig.tight_layout()
    fig.savefig(vdir / "fig_heatmap.png", dpi=150)
    plt.close(fig)


def _fig_loss(vdir, metrics):
    _font()
    import matplotlib.pyplot as plt

    codes = list(metrics)
    loss = [metrics[c].get("logloss", np.nan) for c in codes]
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.barh(range(len(codes)), loss, color="#1C7293")
    ax.set_yticks(range(len(codes)), codes, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("valid logloss (낮을수록 좋음)")
    ax.set_title("코드별 예측 손실 — kNN 은 학습 손실이 없어 valid 손실로 보고")
    for i, v in enumerate(loss):
        if np.isfinite(v):
            ax.text(v, i, f" {v:.3f}", va="center", fontsize=8)
    fig.tight_layout()
    fig.savefig(vdir / "fig_loss.png", dpi=150)
    plt.close(fig)


def _fig_versions(vdir):
    """output/ 의 모든 버전 metrics.json 을 모아 F1 비교."""
    _font()
    import matplotlib.pyplot as plt

    versions = sorted([p for p in OUTPUT.glob("v*/metrics.json")],
                      key=lambda p: int(p.parent.name[1:]))
    if len(versions) < 1:
        return
    data = {p.parent.name: json.load(open(p))["metrics"] for p in versions}
    codes = sorted({c for m in data.values() for c in m})
    fig, ax = plt.subplots(figsize=(10, 5))
    W = 0.8 / len(data)
    for vi, (v, m) in enumerate(data.items()):
        xs = np.arange(len(codes)) + vi * W
        ax.bar(xs, [m.get(c, {}).get("f1", 0) for c in codes], W,
               label=f"모델 {v}")
    ax.set_xticks(np.arange(len(codes)) + 0.4 - W / 2, codes,
                  rotation=30, ha="right", fontsize=8)
    ax.set_ylabel("valid F1")
    ax.set_ylim(0, 1.05)
    ax.set_title("모델 버전별 F1 비교")
    ax.legend()
    fig.tight_layout()
    fig.savefig(vdir / "fig_versions.png", dpi=150)
    plt.close(fig)
