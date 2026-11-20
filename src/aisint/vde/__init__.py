"""VDE-TER(지상 링크) 관측자 도구 — 패킷 디코더 · TEMP 문장 파서 · 슬롯맵.

판정 엔진(`aisint.engines.vde`)과 적재기(`scripts/datagen/load_vde_raw.py`)가 같이 쓴다.
ITU-R M.2092-2 Annex 4 · IEC 63514 를 표 그대로 옮긴 것이고, 생성기 코드를 옮겨 온 것이 아니다
(서로 독립이어야 생성기 결함을 잡는다).
"""
