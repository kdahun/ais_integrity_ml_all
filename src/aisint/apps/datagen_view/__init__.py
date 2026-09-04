"""생성 데이터 슬롯 뷰어 — 판정 없이 DB 원문만 읽는 경량 화면.

목적이 "적재된 데이터가 정합한가"를 눈으로 확인하는 것이므로 규칙엔진을 타지 않는다.
자세한 배경은 `data.py` 의 모듈 docstring 참조.

  data.py    SQL 조회 + 프레임 계산 (streamlit 비의존 — 스모크 테스트가 그대로 부른다)
  charts.py  슬롯맵 그림 (plotly 만)
  app.py     streamlit 화면
"""
