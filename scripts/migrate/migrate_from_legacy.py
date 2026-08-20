#!/usr/bin/env python3
"""동결된 세 저장소 → 통합 저장소 이관 (읽기 전용 복사 + import 재작성).

원본은 **절대 수정하지 않는다.** 동결본은 골든 테스트의 기준선이기 때문이다.

  ./venv/bin/python scripts/migrate/migrate_from_legacy.py            # 코드만
  ./venv/bin/python scripts/migrate/migrate_from_legacy.py --with-data # 산출물까지

재실행 가능하다(idempotent) — 같은 파일을 덮어쓴다. 단 통합본에서 손으로
고친 내용은 날아가므로, 이관 이후의 수정은 통합본에서만 하고 이 스크립트는
다시 돌리지 않는 것이 원칙이다.

이관 근거는 docs/ideas/2026-08-20-통합저장소-라이브러리화.md (방향 C).
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

HOME = Path.home()
LOOP = HOME / "dev/ais_integrity_loop"          # kNN 트랙 (최종)
ML = HOME / "dev/ais_integrity_ml"              # XGBoost 트랙
RA = HOME / "dev/ais_real_analysis/AIS_msg_analysis"   # 규칙엔진
NEW = Path(__file__).resolve().parents[2]       # 통합 저장소 루트
PKG = NEW / "src/aisint"

# ── 이관표 ────────────────────────────────────────────────────────
# (목적지 상대경로, 원본 절대경로, [(정규식, 치환)]) — 치환은 순서대로 적용.
#
# 복사본 4종(features·codes·splits·labels)은 ml↔loop 코드가 100% 동일함을
# 토큰 단위 비교로 확인했다(차이는 주석·docstring 뿐). 주석이 풍부한
# **ml 원본**을 채택한다.

# 판정 계약이 요구하는 등급 표는 ml 의 build_judge_config.POLICY 에 있었다.
# 그건 모델 성능이 아니라 **정책**이므로 core/policy.py 로 올려 세 엔진이 공유한다.

CORE: list[tuple[str, Path, list]] = [
    ("core/codes.py",      ML / "src/integrity/codes.py", []),
    ("core/features.py",   ML / "src/integrity/features.py", []),
    ("core/splits.py",     ML / "src/integrity/splits.py", []),
    ("core/labels.py",     ML / "src/integrity/labels.py", []),
    # 아래 넷은 loop 에만 있는 데이터 계층 — 내부 import 가 모두 core 안이라 재작성 불필요
    ("core/forward.py",    LOOP / "src/loop/forward.py", []),
    ("core/preprocess.py", LOOP / "src/loop/preprocess.py", []),
    ("core/enrich.py",     LOOP / "src/loop/enrich.py", []),
    ("core/ingest.py",     LOOP / "src/loop/ingest.py", []),
]

# kNN 엔진 — core 로 올라간 모듈 참조만 `...core` 로 바꾼다.
_KNN_FIX = [
    (r"^from \. import config, registry$",
     "from ...core import config\nfrom . import registry"),
    (r"^from \. import config$",          "from ...core import config"),
    (r"^from \.codes import",             "from ...core.codes import"),
    (r"^from \.forward import",           "from ...core.forward import"),
    (r"^from \.preprocess import",        "from ...core.preprocess import"),
    (r"^from \.splits import",            "from ...core.splits import"),
]
KNN = [(f"engines/knn/{m}.py", LOOP / f"src/loop/{m}.py", _KNN_FIX)
       for m in ("classify", "cluster", "percode", "reference",
                 "registry", "report", "retrain")]

# XGBoost 엔진 — 내부 import 가 없어 재작성 불필요.
XGB = [(f"engines/xgb/{m}.py", ML / f"src/integrity/{m}.py", [])
       for m in ("judge", "verdict", "runs")]

# 규칙엔진 — 라이브러리 부분만. 뷰(charts·controls·page_*)는 apps/ 로 간다.
#   · dashboard/core/*        → 절대 import(`from core.x`) 를 상대 import 로
#   · dashboard/tabs/msg_analysis/{data,logic} → 규칙 판정의 진짜 코어
#   · dashboard2/lib/{registry,rules} → 규칙 29개 정의와 판정
#   · bridge.py 는 sys.path 해킹이었으므로 **이관하지 않는다** (패키지가 대체)
_RB_FIX = [
    (r"^from core\.db import",        "from .db import"),
    (r"^from core\.constants import", "from .constants import"),
    (r"^from core import queries",    "from . import queries"),
    (r"^from core\.signal_model import", "from .signal_model import"),
    # bridge 경유 import 를 패키지 내부 참조로
    (r"^from \.bridge import data as d1, logic as lg, get_engine$",
     "from . import data as d1, logic as lg\nfrom .db import get_engine"),
    # Streamlit 캐시 데코레이터 → 주입 가능한 캐시 어댑터 (동작은 동일)
    (r"^import streamlit as st$",     "from .cache import st"),
]
RULEBASE = [
    ("engines/rulebase/db.py",           RA / "dashboard/core/db.py", _RB_FIX),
    ("engines/rulebase/constants.py",    RA / "dashboard/core/constants.py", _RB_FIX),
    ("engines/rulebase/queries.py",      RA / "dashboard/core/queries.py", _RB_FIX),
    ("engines/rulebase/signal_model.py", RA / "dashboard/core/signal_model.py", _RB_FIX),
    ("engines/rulebase/logic.py",        RA / "dashboard/tabs/msg_analysis/logic.py", _RB_FIX),
    ("engines/rulebase/data.py",         RA / "dashboard/tabs/msg_analysis/data.py", _RB_FIX),
    ("engines/rulebase/registry.py",     RA / "dashboard2/lib/registry.py", _RB_FIX),
    ("engines/rulebase/rules.py",        RA / "dashboard2/lib/rules.py", _RB_FIX),
]

# ── 뷰(apps) ──────────────────────────────────────────────────────
# 라이브러리로 올라간 것은 `aisint.engines.rulebase` 를 가리키게 하고,
# 뷰끼리의 참조(charts·controls·components)는 앱 안에 그대로 남긴다.
_VIEW_FIX = [
    (r"^from core import queries",
     "from aisint.engines.rulebase import queries"),
    (r"^from core\.constants import",
     "from aisint.engines.rulebase.constants import"),
    (r"^from core\.signal_model import",
     "from aisint.engines.rulebase.signal_model import"),
    (r"^from core\.db import",
     "from aisint.engines.rulebase.db import"),
    # msg_analysis 뷰: data·logic 은 라이브러리, charts·controls 는 앱 내부
    (r"^from \. import charts, controls, data, logic$",
     "from . import charts, controls\nfrom aisint.engines.rulebase import data, logic"),
    (r"^from \. import charts, controls, data$",
     "from . import charts, controls\nfrom aisint.engines.rulebase import data"),
    (r"^from \. import charts, controls, logic$",
     "from . import charts, controls\nfrom aisint.engines.rulebase import logic"),
    (r"^from \. import data$",   "from aisint.engines.rulebase import data"),
    (r"^from \. import logic$",  "from aisint.engines.rulebase import logic"),
    (r"^from \.logic import",    "from aisint.engines.rulebase.logic import"),
    # dashboard2 pages: bridge 부트스트랩 제거
    (r"^from lib import bridge.*$",
     "# (이관) bridge sys.path 해킹 제거 — 패키지 import 로 대체"),
    (r"^from lib\.bridge import data as d1$",
     "from aisint.engines.rulebase import data as d1"),
    (r"^from lib import registry, rules$",
     "from aisint.engines.rulebase import registry, rules"),
    # Streamlit 은 페이지를 패키지 모듈이 아니라 스크립트로 실행한다.
    # 상대 import 는 거기서 깨지므로 절대 경로로 바꾼다.
    (r"^from lib import ml_artifacts as ma$",
     "from aisint.apps.rules_view import ml_artifacts as ma"),
]

APPS = [
    # ① FastAPI 무결성 판정 콘솔 (kNN)
    ("apps/console/app.py", LOOP / "src/loop/webapp/app.py", [
        (r"^from \.\. import config, registry$",
         "from aisint.core import config\nfrom aisint.engines.knn import registry"),
        (r"^from \.\.classify import Engine$",
         "from aisint.engines.knn.classify import Engine"),
        (r"^from \.\.codes import EVENT9$", "from aisint.core.codes import EVENT9"),
        (r"^from \.\. import retrain as retrain_mod$",
         "from aisint.engines.knn import retrain as retrain_mod"),
    ]),
    ("apps/console/static/index.html",
     LOOP / "src/loop/webapp/static/index.html", []),
    # ② Streamlit 규칙 판정 대시보드 (dashboard2)
    ("apps/rules_view/app.py",           RA / "dashboard2/app.py", _VIEW_FIX),
    ("apps/rules_view/ml_artifacts.py",  RA / "dashboard2/lib/ml_artifacts.py", _VIEW_FIX),
] + [
    (f"apps/rules_view/pages/{p}", RA / f"dashboard2/pages/{p}", _VIEW_FIX)
    for p in ("p1_reporting.py", "p2_rssi_snr.py", "p3_ml.py", "p4_summary.py")
] + [
    # ③ Streamlit 신호·메시지 분석 대시보드 (dashboard)
    ("apps/signal_view/app.py", RA / "dashboard/app.py", _VIEW_FIX),
] + [
    (f"apps/signal_view/components/{p}", RA / f"dashboard/components/{p}", _VIEW_FIX)
    for p in ("__init__.py", "charts.py", "filters.py")
] + [
    (f"apps/signal_view/tabs/{p}", RA / f"dashboard/tabs/{p}", _VIEW_FIX)
    for p in ("__init__.py", "rssi_snr_by_mmsi.py", "rssi_snr_by_time.py",
              "rssi_snr_by_message.py", "signal_validity.py")
] + [
    (f"apps/signal_view/tabs/msg_analysis/{p}",
     RA / f"dashboard/tabs/msg_analysis/{p}", _VIEW_FIX)
    for p in ("__init__.py", "charts.py", "controls.py", "page_reporting.py",
              "page_slotmap.py", "page_intrusion.py", "page_loss.py",
              "page_quality.py")
]

# ── 실행 스크립트 ────────────────────────────────────────────────
# `sys.path` 부트스트랩은 그대로 두되(설치 없이 돌아가야 하므로) 가리키는
# 곳을 통합본 src 로 바꾸고, 패키지 이름 loop/integrity → aisint 로 재작성.
_SCRIPT_FIX = [
    (r"^from loop import config, registry$",
     "from aisint.core import config\nfrom aisint.engines.knn import registry"),
    (r"^from loop import config",        "from aisint.core import config"),
    (r"^from loop\.(codes|features|splits|labels|forward|preprocess|enrich|ingest) import",
     r"from aisint.core.\1 import"),
    (r"^from loop\.(classify|cluster|percode|reference|registry|report|retrain) import",
     r"from aisint.engines.knn.\1 import"),
    (r"^from integrity\.(codes|features|splits|labels) import",
     r"from aisint.core.\1 import"),
    (r"^from integrity\.(judge|verdict|runs) import",
     r"from aisint.engines.xgb.\1 import"),
    # 스크립트가 scripts/ 아래 한 단계 더 들어갔으므로 루트 계산을 한 칸 올린다.
    # (순서 주의: 더 구체적인 build_seeds 규칙이 먼저 와야 한다)
    (r'parents\[1\] / "output" / "seeds"', 'parents[2] / "output" / "knn" / "seeds"'),
    (r'parents\[1\] / "output"',           'parents[2] / "output" / "shared"'),
    (r'parents\[1\] / "src"',              'parents[2] / "src"'),
    (r"^ROOT = Path\(__file__\)\.resolve\(\)\.parents\[1\]$",
     "ROOT = Path(__file__).resolve().parents[2]"),
    (r'^OUT = ROOT / "output"$', 'OUT = ROOT / "output" / "shared"'),
    # build_seeds.py 의 자매 저장소 하드코딩 절대경로
    (r'Path\("/Users/[^"]*ais_integrity_ml/output/df\.parquet"\)',
     'Path(__file__).resolve().parents[2] / "output" / "shared" / "df.parquet"'),
]

# 규칙엔진 헤드리스 실행기 — sys.path 해킹을 패키지 import 로 대체한다.
_GET_EVENTS_FIX = _SCRIPT_FIX + [
    (r'^RULES = os\.path\.expanduser\(.*\)$',
     'sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))'),
    (r"^sys\.path\.insert\(0, RULES\)$", ""),
    (r"^from lib import bridge, rules, registry.*$",
     "from aisint.engines.rulebase import rules, registry  # noqa: E402"),
    (r"^from lib\.registry import DEFAULTS as D.*$",
     "from aisint.engines.rulebase.registry import DEFAULTS as D  # noqa: E402"),
]

SCRIPTS = [
    (f"../../scripts/knn/{s}", LOOP / f"scripts/{s}", _SCRIPT_FIX)
    for s in ("check_db.py", "run_ingest.py", "run_train.py", "run_test_eval.py",
              "run_cluster.py", "run_ab_experiment.py", "build_seeds.py")
] + [
    (f"../../scripts/xgb/{s}", ML / f"scripts/{s}", _SCRIPT_FIX)
    for s in ("build_dataset.py", "build_judge_config.py", "train_model_a.py",
              "tune_model_a.py", "eval_judge.py",
              "build_reservations.py", "show_history.py", "summarize_model_a.py")
] + [
    ("../../scripts/rules/get_events.py", ML / "scripts/get_events.py",
     _GET_EVENTS_FIX),
]


# ── 산출물 (--with-data) ──────────────────────────────────────────
# v8 모델·채점 원장·판정 이력을 그대로 이어받는다. 이게 없으면 콘솔도
# 골든 테스트도 돌지 않는다.
#   output/shared/ 는 기존 ais_integrity_ml/output/ 의 1:1 사본이다.
#   경로 의미가 드리프트하지 않도록 일부러 쪼개지 않았다 — 세 엔진이
#   공통으로 먹는 라벨·데이터셋 원천이 전부 여기 모인다.
DATA_DIRS = [
    (LOOP / "artifacts", NEW / "artifacts"),      # 모델 v8 (reference·percode·임계)
    (LOOP / "data",      NEW / "data"),           # 창고·서류철·판정 이력·table
    (LOOP / "output",    NEW / "output/knn"),     # kNN 채점 원장·버전별 성적
    (ML / "output/model_a", NEW / "output/shared/model_a"),   # XGBoost 모델 9종
    (RA / "dashboard/data_cache", NEW / "output/rules/data_cache"),  # 규칙엔진 캐시
]
DATA_FILES = [
    (ML / f"output/{f}", NEW / f"output/shared/{f}") for f in (
        "events.parquet", "registry.json", "df.parquet", "train_table.parquet",
        "train_meta.json", "vessels.parquet", "reservations.parquet")
]


def rewrite(text: str, rules: list) -> tuple[str, int]:
    n = 0
    for pat, repl in rules:
        text, k = re.subn(pat, repl, text, flags=re.MULTILINE)
        n += k
    return text, n


def copy_one(dest_rel: str, src: Path, rules: list, root: Path) -> str:
    dest = root / dest_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not src.exists():
        return f"  ✗ 원본 없음: {src}"
    if src.suffix != ".py":
        shutil.copy2(src, dest)
        return f"  · {dest_rel}  (그대로 복사)"
    text = src.read_text(encoding="utf-8")
    text, n = rewrite(text, rules)
    dest.write_text(text, encoding="utf-8")
    return f"  · {dest_rel}  (import {n}건 재작성)" if n else f"  · {dest_rel}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-data", action="store_true",
                    help="모델·원장·parquet 까지 복사 (약 500MB)")
    args = ap.parse_args()

    for src_root, name in ((LOOP, "ais_integrity_loop"), (ML, "ais_integrity_ml"),
                           (RA, "ais_real_analysis")):
        if not src_root.exists():
            sys.exit(f"동결본을 찾을 수 없다: {src_root} ({name})")

    groups = [("공통 코어", CORE), ("kNN 엔진", KNN), ("XGBoost 엔진", XGB),
              ("규칙엔진 라이브러리", RULEBASE), ("뷰(apps)", APPS),
              ("실행 스크립트", SCRIPTS)]
    for title, table in groups:
        print(f"\n▶ {title}  ({len(table)}개)")
        for dest_rel, src, rules in table:
            print(copy_one(dest_rel, src, rules, PKG))

    # 패키지 초기화 파일
    for d in ("", "core", "engines", "engines/knn", "engines/xgb",
              "engines/rulebase", "risk", "apps", "apps/console",
              "apps/rules_view", "apps/rules_view/pages", "apps/signal_view",
              "apps/signal_view/components", "apps/signal_view/tabs",
              "apps/signal_view/tabs/msg_analysis"):
        p = PKG / d / "__init__.py"
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            p.write_text("", encoding="utf-8")

    if args.with_data:
        print("\n▶ 산출물 (v8 모델·채점 원장·parquet)")
        for src, dest in DATA_DIRS:
            if src.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dest, dirs_exist_ok=True)
                print(f"  · {dest.relative_to(NEW)}/  ← {src}")
            else:
                print(f"  ✗ 없음: {src}")
        for src, dest in DATA_FILES:
            if src.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
                print(f"  · {dest.relative_to(NEW)}  ← {src}")
            else:
                print(f"  ✗ 없음: {src}")
    else:
        print("\n(산출물은 복사하지 않았다 — 필요하면 --with-data)")

    print("\n완료. 원본 세 저장소는 수정하지 않았다.")


if __name__ == "__main__":
    main()
