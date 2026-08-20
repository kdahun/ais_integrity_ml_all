"""위반 코드 상수와 규칙 메타 로딩 (설계서 §1.2, §3.2)."""
import json
from pathlib import Path

# 이벤트형 9개 — 모델 A 의 예측 대상 (메시지 1건 단위)
EVENT7 = ["RI_TOO_FAST", "RI_INTERVAL_BAD", "RI_UNDER_REPORT",
          "SLOT_NUM_MISMATCH", "SLOT_NUM_OFFSET_SYNC",
          "TIMEOUT_NOT_DECREMENTED", "TIMEOUT_REINIT_OUT_OF_RANGE"]
EVENT_INTR = ["INTRUSION_OFFENSE", "FATDMA_INTRUSION"]
EVENT9 = EVENT7 + EVENT_INTR

# 조인 직후 불변식 (§3.2) — 유일 키 기준.
# 침범 2개는 설계서 기대값(1,831/2,295 = 선박×분 유일값)이 §3.2 프레임 키 조인과
# 모순되어 사용자 확인 후 '메시지별 라벨' 기준(프레임 키 유일값)으로 확정했다
# (2026-08-11). 한 선박이 같은 분에 여러 슬롯을 침범하면 메시지마다 라벨이 붙는다.
EXPECT = {"RI_TOO_FAST": 143_267, "RI_INTERVAL_BAD": 26_582, "RI_UNDER_REPORT": 14_161,
          "SLOT_NUM_MISMATCH": 50_135, "SLOT_NUM_OFFSET_SYNC": 54_161,
          "TIMEOUT_NOT_DECREMENTED": 1_091, "TIMEOUT_REINIT_OUT_OF_RANGE": 399,
          "INTRUSION_OFFENSE": 2_588, "FATDMA_INTRUSION": 2_330}

N_MESSAGES = 989_129        # 전체 메시지 수 (§2.1)


def load_registry(output_dir: str | Path) -> dict:
    """get_events.py 가 덤프한 규칙 메타. codes: 코드→{kind, group}, defaults: 임계값."""
    return json.loads((Path(output_dir) / "registry.json").read_text())


def code_groups(registry: dict) -> dict[str, str]:
    """EVENT9 각 코드의 규칙군 (R1-1 / R1-2 / R1-3)."""
    return {c: registry["codes"][c]["group"] for c in EVENT9}
