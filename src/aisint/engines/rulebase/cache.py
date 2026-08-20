"""캐시 어댑터 — 규칙엔진을 Streamlit 에서 떼어내는 유일한 지점.

이관 전 규칙엔진에서 Streamlit 을 실제로 쓰는 곳은 `@st.cache_resource`
데코레이터 8개가 전부였다(`logic.py` 는 streamlit 을 import 조차 하지
않는다). 그래서 "Streamlit 걷어내기" 라는 큰 일이 아니라, 캐시 한 겹만
갈아끼우면 라이브러리가 된다.

동작 원칙 — **Streamlit 이 설치돼 있으면 진짜 st 를 그대로 쓴다.**
통합 venv 에는 streamlit 이 들어 있으므로 실사용 경로에서는 이관 전과
동작이 100% 같다. 이건 의도된 것이다: v8 재현이 최우선 제약이라
캐시 동작이 바뀌면 안 된다.

Streamlit 이 없을 때만 대체 구현이 뜬다(헤드리스 스크립트·테스트·다른
서비스에 라이브러리로 얹을 때). 그때는 **해시 가능한 인자에 한해서만**
메모한다 — DataFrame 같은 인자를 억지로 키로 만들면 잘못된 캐시 적중이
나는데, 느린 것보다 틀린 것이 훨씬 나쁘다.
"""
from __future__ import annotations

import contextlib
import functools
from typing import Any, Callable

try:                                    # pragma: no cover - 환경 의존
    import streamlit as _st
    HAS_STREAMLIT = True
except ImportError:                     # pragma: no cover
    _st = None
    HAS_STREAMLIT = False


class _HeadlessStreamlit:
    """Streamlit 없이도 규칙엔진 모듈이 import 되게 하는 최소 대역.

    규칙엔진 코드가 st 에서 실제로 쓰는 것은 캐시와 스피너뿐이다.
    그 외 속성 접근은 아무것도 하지 않는 호출체를 돌려준다 — 라이브러리로
    쓸 때 UI 호출이 섞여 있어도 조용히 무시되게.
    """

    @staticmethod
    def cache_resource(func: Callable | None = None, **_kw: Any):
        def wrap(f: Callable) -> Callable:
            memo: dict = {}

            @functools.wraps(f)
            def inner(*args: Any, **kwargs: Any):
                try:
                    key = (args, tuple(sorted(kwargs.items())))
                    hash(key)
                except TypeError:
                    return f(*args, **kwargs)   # 해시 불가 → 캐시하지 않는다
                if key not in memo:
                    memo[key] = f(*args, **kwargs)
                return memo[key]

            inner.clear = memo.clear          # st.cache_resource 와 같은 이름
            return inner

        return wrap(func) if callable(func) else wrap

    cache_data = cache_resource

    @staticmethod
    @contextlib.contextmanager
    def spinner(*_a: Any, **_kw: Any):
        yield

    def __getattr__(self, _name: str) -> Callable:
        return lambda *a, **k: None


st = _st if HAS_STREAMLIT else _HeadlessStreamlit()
"""규칙엔진 모듈이 `from .cache import st` 로 받아가는 대상.

이관 스크립트가 원본의 `import streamlit as st` 를 이 한 줄로 바꿨다.
"""
