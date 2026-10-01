"""PC 마다 달라질 수 있는 바깥 경로 — 프로젝트 기준 상대경로로 찾는다 (2026-10-01).

절대경로(`C:\\...`, `~/dev/...`)를 코드에 박지 않는다. 기본값은 전부 이 저장소(ROOT) 또는 그
형제 폴더(ROOT.parent) 기준이고, 다르게 쓰고 싶으면 `.env.local` 에 환경변수로 준다.

    AISINT_SEA_MASK        ON_LAND 룰의 바다·육지 격자. 기본 ROOT/config/sea_mask.json (저장소에 들어 있음)
    AISINT_GENERATOR_OUT   생성기 산출물(manifest·nmea) 폴더. 기본 형제 저장소의 out/
                           (integrity_msg_generator_datagen → integrity_msg_generator 순으로 있는 것)
"""
from __future__ import annotations

import os
from pathlib import Path

from .envfile import ROOT, load_env

GENERATOR_REPO_NAMES = ("integrity_msg_generator_datagen", "integrity_msg_generator")


def _from_env(name: str) -> Path | None:
    load_env()
    v = os.environ.get(name, "").strip()
    if not v:
        return None
    p = Path(v).expanduser()
    return p if p.is_absolute() else (ROOT / p)      # 상대경로는 저장소 뿌리 기준


def sea_mask() -> Path:
    return _from_env("AISINT_SEA_MASK") or (ROOT / "config" / "sea_mask.json")


def generator_out() -> Path:
    p = _from_env("AISINT_GENERATOR_OUT")
    if p:
        return p
    for name in GENERATOR_REPO_NAMES:
        cand = ROOT.parent / name / "out"
        if cand.is_dir():
            return cand
    return ROOT.parent / GENERATOR_REPO_NAMES[-1] / "out"
