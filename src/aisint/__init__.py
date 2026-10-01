"""aisint — AIS/VDES 무결성 통합 저장소.

패키지를 처음 불러올 때 저장소 뿌리의 `.env.local` 을 읽어 환경변수 기본값을 채운다
(`envfile.py`). 파일이 없으면 아무 일도 없다. 이미 설정된 환경변수는 덮어쓰지 않는다.
"""
from .envfile import load_env as _load_env

_load_env()
