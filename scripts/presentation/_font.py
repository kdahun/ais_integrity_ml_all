"""차트가 쓸 한글 폰트를 고른다.

차트 스크립트들이 `Apple SD Gothic Neo` 를 못 박고 있었다. 개발은 mac 에서 하고
실행은 Windows 에서 하므로(README 의 작업 방식), 그 이름이 없는 쪽에서는 한글이
전부 두부(□)로 나온다. `make_charts.py` 는 이미 후보를 훑어 고르고 있었는데
개별 chart_*.py 는 그러지 않아 산출물이 갈렸다.

같은 후보 순서를 한 곳에 둔다 — 먼저 있는 것을 쓴다.
"""
from matplotlib import font_manager, rcParams

CANDIDATES = ("Apple SD Gothic Neo", "AppleGothic", "NanumGothic", "Malgun Gothic")


def pick() -> str:
    """설치된 한글 폰트 이름. 없으면 matplotlib 기본값을 그대로 둔다."""
    have = {f.name for f in font_manager.fontManager.ttflist}
    for name in CANDIDATES:
        if name in have:
            return name
    return rcParams["font.family"][0]


def apply() -> str:
    """폰트를 rcParams 에 반영하고 이름을 돌려준다. 음수 기호도 함께 고친다."""
    name = pick()
    rcParams["font.family"] = name
    rcParams["axes.unicode_minus"] = False
    return name
