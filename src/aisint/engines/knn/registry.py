"""판정 기록·카테고리 레지스트리·모델 버전 (DESIGN.md §4).

judgments.jsonl 은 append-only — 판정 이력은 지우지 않는다 (감사 가능성).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from ...core import config

JUDGMENTS = config.DATA / "judgments.jsonl"
CATEGORIES = config.ARTIFACTS / "categories.json"
VERSION = config.ARTIFACTS / "model_version.json"


def append_judgment(rec: dict) -> dict:
    rec = {**rec, "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")}
    with open(JUDGMENTS, "a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def load_judgments() -> list[dict]:
    if not JUDGMENTS.exists():
        return []
    return [json.loads(line) for line in open(JUDGMENTS) if line.strip()]


def latest_decisions() -> dict[str, dict]:
    """서류철별 최종 판정 (같은 서류철에 여러 판정이 있으면 마지막이 이김)."""
    out = {}
    for r in load_judgments():
        out[r["dossier"]] = r
    return out


def load_categories() -> dict:
    return json.load(open(CATEGORIES)) if CATEGORIES.exists() else {}


def save_categories(cats: dict) -> None:
    json.dump(cats, open(CATEGORIES, "w"), ensure_ascii=False, indent=2)


def model_version() -> dict:
    if VERSION.exists():
        return json.load(open(VERSION))
    return {"version": 1, "retrained_at": None}


def bump_version() -> dict:
    v = model_version()
    v = {"version": v["version"] + 1,
         "retrained_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")}
    json.dump(v, open(VERSION, "w"))
    return v
