"""기지국 화이트리스트 로더 — `config/base_station_whitelist.csv`.

개발자 B(생성기)와 공유하는 계약 파일이다(2026-09-30 지시서 §1). 형식:

    mmsi,name,lat,lon,radius_km,adjacent,note      (`#` 주석 허용, UTF-8)

MMSI 를 코드에 박지 않는다 — 관할 국이 바뀌면 파일만 고친다. 파일이 없으면
None 을 돌려주고, 호출자(rules.detect_all)는 화이트리스트 기반 룰을 끄고
경고만 낸다 — 실해역 회귀 방지(파일 없다고 판정이 죽으면 안 된다).

`AISINT_BASE_WHITELIST` 환경변수로 다른 파일을 지정할 수 있다. 실해역 오탐
측정은 실측 국 목록(`config/base_station_whitelist_real.csv`)을 이걸로 쓴다 —
실해역의 실존 국(일본 431 계열 포함)은 계약 파일에 없기 때문이다.
"""
from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

import pandas as pd

HEADER = ["mmsi", "name", "lat", "lon", "radius_km", "adjacent", "note"]

# src/aisint/engines/threat/whitelist.py → 저장소 루트/config/
DEFAULT = Path(__file__).resolve().parents[4] / "config" / "base_station_whitelist.csv"


def _path() -> Path:
    return Path(os.environ.get("AISINT_BASE_WHITELIST", str(DEFAULT)))


@lru_cache(maxsize=4)
def _load(path_str: str) -> pd.DataFrame | None:
    path = Path(path_str)
    if not path.exists():
        print(f"⚠ 기지국 화이트리스트가 없다: {path} — "
              f"화이트리스트 기반 룰(SPOOF_BASE_STATION:FOREIGN 등)을 끈다",
              file=sys.stderr)
        return None
    df = pd.read_csv(path, comment="#", encoding="utf-8",
                     dtype={"name": str, "note": str})
    if list(df.columns) != HEADER:
        raise ValueError(
            f"화이트리스트 헤더가 계약과 다르다: {list(df.columns)} ≠ {HEADER} ({path})")
    n0 = len(df)
    # 잘못된 행은 경고 후 무시 — mmsi 는 필수, 좌표는 비울 수 있다(위치 검사만 제외)
    df["mmsi"] = pd.to_numeric(df["mmsi"], errors="coerce")
    df["lat"] = pd.to_numeric(df["lat"], errors="coerce")
    df["lon"] = pd.to_numeric(df["lon"], errors="coerce")
    df["adjacent"] = pd.to_numeric(df["adjacent"], errors="coerce")
    bad = df["mmsi"].isna() | df["adjacent"].isna() | df["mmsi"].duplicated()
    if bad.any():
        for _, r in df[bad].iterrows():
            print(f"⚠ 화이트리스트 행 무시(mmsi/adjacent 결측 또는 중복): {dict(r)}",
                  file=sys.stderr)
        df = df[~bad]
    df = df.astype({"mmsi": "int64", "adjacent": "int8"}).reset_index(drop=True)
    print(f"기지국 화이트리스트 {len(df)}/{n0}행 ({path.name}, "
          f"adjacent=1 {int((df.adjacent == 1).sum())}국)")
    return df


def load_whitelist() -> pd.DataFrame | None:
    """화이트리스트 표. 파일이 없으면 None (호출자가 룰을 끈다)."""
    return _load(str(_path()))
