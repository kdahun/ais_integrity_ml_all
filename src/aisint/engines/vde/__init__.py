"""VDE-TER(지상 링크) 위배 기준 5코드 — ITU-R M.2092-2 Annex 4 · IEC 63514.

AIS 엔진 넷·ASM 엔진과 <b>완전히 갈라 둔다</b>. 읽는 테이블이 다르고(`vde_messages`·
`vde_shore_txlog`), 메시지 번호(#0·#4·#13·#20~22·#74~76·#90·#92·#93)가 AIS·ASM 번호와 값이
겹치기 때문이다 — 한 표에 섞으면 `msg_type == 4` 를 쓰는 기존 규칙이 AIS 기지국 보고와
VDE 자원 할당을 조용히 함께 집는다.

    from aisint.engines import get
    det = get("vde")
    result = det.detect(rows)          # data.load() 가 만든 표

코드 목록은 `rules.CODES`, 종류는 `rules.KINDS`. 판정 문맥(화이트리스트·수신소·해안국 송신 기록)이
필요하면 `VdeDetector(ctx=data.load_context())` 로 직접 만든다.
"""
from .rules import CODES, KINDS, detect_all  # noqa: F401
