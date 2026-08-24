"""ASM(VDE-ASM) 위배 기준 6종 — ITU-R M.2092-2 Annex 3.

AIS 엔진 셋(`rulebase`·`threat`·`knn`·`xgb`)과 <b>완전히 갈라 둔다</b>. 읽는
테이블이 다르고(`asm_messages`·`asm_msg_*`), 메시지 번호 체계가 AIS 와 값만
겹치기 때문이다 — 섞으면 `msg_type == 1` 을 쓰는 기존 규칙이 위치보고와
Scheduled Broadcast 를 조용히 함께 집는다.

    from aisint.engines import get
    det = get("asm")
    result = det.detect(rows)          # data.load() 가 만든 표

선택 규칙 위반(`ASM_SLOT_INTRUSION_AIS`)만 AIS 슬롯맵이 필요하다.

    from aisint.engines.asm.adapter import AsmDetector
    from aisint.engines.asm import data
    det = AsmDetector(ais_slots=data.load_ais_slots())
"""
from .rules import CODES, detect_all  # noqa: F401
