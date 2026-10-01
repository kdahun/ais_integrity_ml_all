"""항행수역 마스크 — `ON_LAND` 판정에 쓴다.

실측 항적이 지나간 자리를 0.005°(약 550m) 격자로 채운 것이다. 배가 실제로 다닌
자리만 '바다'로 치므로, 정식 해안선보다 보수적이다 — 항만 안쪽 좁은 수로처럼
실측에 없는 곳은 육지로 잡힐 수 있다. 그래서 판정은 **격자 이웃까지 본다**.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

import numpy as np

# 기본은 저장소 안 config/sea_mask.json — 다른 폴더 절대경로에 기대지 않는다(2026-10-01).
# 다른 격자를 쓰려면 .env.local 의 AISINT_SEA_MASK (aisint.paths).
from ...paths import sea_mask as _sea_mask_path
DEFAULT = _sea_mask_path()


@lru_cache(maxsize=4)
def _mask(path: str) -> tuple[set, float, float, float]:
    d = json.loads(Path(path).read_text())
    cells = {tuple(int(x) for x in c.split(",")) for c in d["cells"]}
    return cells, d["cell_deg"], d["lat0"], d["lon0"]


def on_land(lat, lon, *, path: Path | None = None, neighbors: int = 1) -> np.ndarray:
    """이 좌표가 항행수역 밖인가 (True = 육지 의심).

    `neighbors` 칸까지 이웃을 봐서, 격자 경계에 걸친 정상 좌표를 육지로 몰지 않는다.
    """
    cells, deg, lat0, lon0 = _mask(str(path or DEFAULT))
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    iy = np.floor((lat - lat0) / deg).astype(int)
    ix = np.floor((lon - lon0) / deg).astype(int)

    out = np.ones(len(lat), dtype=bool)
    for dy in range(-neighbors, neighbors + 1):
        for dx in range(-neighbors, neighbors + 1):
            hit = np.fromiter(
                ((y + dy, x + dx) in cells for y, x in zip(iy, ix)),
                dtype=bool, count=len(lat))
            out &= ~hit
    # 좌표가 없는 행(제어 메시지 등)은 판정하지 않는다
    out &= np.isfinite(lat) & np.isfinite(lon)
    return out
