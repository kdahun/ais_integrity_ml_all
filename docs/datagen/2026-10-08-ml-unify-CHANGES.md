# ML 통합 1 — 룰베이스 9코드 합치기 · feature 전부+SHAP 거르기 · 문턱 근거 감사 · 룰 보완 — 변경 정리 (개발자 A)

- 날짜: 2026-10-08 · 브랜치 `feat/datagen-viewer`(HEAD 773953c 에 이어서) · 지시서 `docs/datagen/2026-10-08-ml-unify-spec-A.md`
- 실행 안내 `docs/datagen/2026-10-08-ml-unify-RUN.md` · feature 정의 `docs/datagen/2026-10-01-model-features.md` §5(갱신)
- 커밋: (아래 §8 에 단계별)

한 줄 요약 — 위협 엔진 19코드에 **동결 룰베이스 9코드**를 학습 목표로 더해 **28코드**를 XGBoost·kNN 두 버전(G 정답·R 룰)이 배우고 ds_008 정답으로
룰(위협 엔진 + 동결 룰베이스)·XGBoost·kNN 을 같은 시험지에서 채점했다. feature 는 후보 100개를 **전부 넣고 XGBoost TreeSHAP 으로 거른다**
(cutoff 는 90/95/99 를 valid F1 로 비교해 고름). 위협 엔진 문턱 52항목에 출처를 달고, RI_DIST_BAD 의 세 값(0.5·60·0.5)은 분포와 룰 F1 로
근거를 만들었다. 룰은 Table 1 전체(정박 180 s·변침)로 보완했다. 동결본·엔진 본체(knn·core·rulebase·xgb)는 수정 0.

---

## 1. 룰베이스 9코드 합치기 (지시서 §1)

### 1-1. 대응표 — 동결 룰베이스 13코드 ↔ 생성기 라벨 ↔ 위협 19코드 ↔ 처리

출처: `score_rules.CRITERION_TO_CODES`(기준 → 룰 코드), `score_threat.CODE_TO_CRITERION`(위협 코드 → 기준), ds_007·ds_008 정답지 라벨 수.
처리 (ㄱ) 라벨 있음 → 학습 목표 / (ㄴ) 생성기에 시나리오 없음 → 보고만(개발자 B 후속 후보) / (ㄷ) 위협 19코드와 같은 기준 → 둘 다 두되 중복 표기.

| 동결 룰베이스 코드 | 규칙군 | 생성기 라벨(기준) · ds_007 / ds_008 배 수 | 같은 기준의 위협 19코드 | 처리 |
|---|---|---|---|---|
| `RI_TOO_FAST` | R1-1 | RI_TOO_FAST · 16 / 14척 | `RI_DIST_BAD`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) RI_DIST_BAD 와 같은 정답 — 둘 다 채점 |
| `RI_UNDER_REPORT` | R1-1 | RI_UNDER_REPORT · 15 / 16척 | 없음 → §4-2 `RI_DIST_SLOW` 검토 | (ㄱ) 학습 목표 |
| `RI_INTERVAL_BAD` | R1-1 | RI_INTERVAL_BAD · 16 / 15척 | 없음 | (ㄱ) 학습 목표 |
| `TIMEOUT_NOT_DECREMENTED` | R1-2 | TIMEOUT_NOT_DECREMENTED · 13 / 15척 | 없음 | (ㄱ) 학습 목표 |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | R1-2 | TIMEOUT_OUT_OF_RANGE · 13 / 14척 | `TIMEOUT_DIST_BAD`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) 같은 정답 |
| `SLOT_NUM_MISMATCH` | R1-2 | SLOT_OFFSET_MISMATCH · 15 / 12척 (기준은 SLOT_SYNC_OFFSET 에도 대응) | 없음 (사용자 질문 4 의 "예고 슬롯 대조" 축) | (ㄱ) 학습 목표 |
| `SLOT_NUM_OFFSET_SYNC` | R1-2 | SLOT_SYNC_OFFSET · 15 / 16척 | `SLOT_SYNC_OFFSET_DIST`(분포 기반) | (ㄱ) 학습 목표 + (ㄷ) 같은 정답 |
| `SLOT_CHAIN_BAD` | R1-2 (선박 단위 1행) | SLOT_OFFSET_MISMATCH 의 둘째 대응 코드 | 없음 | (ㄴ/참고) 선박 단위 판정이라 행 라벨이 아니다 — `y_rule__SLOT_CHAIN_BAD` 참고 열로만(그 배 위치 보고 행 전개), 학습 목표 아님 |
| `CH_NO_ALTERNATION` | R5 (선박 단위) | CH_ALTERNATION_FAIL · 15 / 15척 | `CH_ALTERNATION_FAIL` | (ㄷ) 위협 코드가 이미 목표 — 참고 열 `y_rule__CH_NO_ALTERNATION` 만(중복) |
| `CH_SINGLE_CHANNEL` | R5 (선박 단위) | CH_ALTERNATION_FAIL | `CH_ALTERNATION_FAIL` | (ㄷ) 위와 같음 |
| `INTRUSION_OFFENSE` | R1-3 (프레임 키) | SLOT_INTRUSION_VESSEL · 16 / 16척 | 없음 | (ㄱ) 학습 목표 |
| `INTRUSION_HABITUAL` | R1-3 (선박 단위) | SLOT_INTRUSION_VESSEL 의 둘째 대응 | 없음 | (ㄴ/참고) 참고 열만 — 상습 판정은 선박 통계 |
| `FATDMA_INTRUSION` | R1-3 (프레임 키) | SLOT_INTRUSION_FATDMA · 36 / 39척 | 없음 | (ㄱ) 학습 목표 (옛 LABEL_EXCLUDE 사유였던 생성기 Msg 20 644슬롯 결함은 ds_005 에서 고쳐짐 — 11슬롯) |

- **빠진 룰(= 생성기에 시나리오가 없는 룰)**: 동결 룰베이스 29규칙 중 위반 13코드 가운데 라벨이 없는 것은 선박 단위 넷(SLOT_CHAIN_BAD·INTRUSION_HABITUAL·
  CH_NO_ALTERNATION·CH_SINGLE_CHANNEL)뿐이고, 앞의 둘은 "행 라벨이 있는 코드의 선박 통계판"이라 별도 시나리오가 필요 없다. CH 둘은 위협 코드
  CH_ALTERNATION_FAIL 과 같은 기준이다. 즉 **생성기에 시나리오가 아예 없는 룰베이스 위반 코드는 없다** — 보류(hold) 코드 12종은 판정이 아니라 보류라 라벨 대상이 아니다.
- 학습 목표 코드 목록의 한 곳: `src/aisint/risk/threats.py` `ml_codes()` = `engines/threat/rules.CODES`(19) + `core/codes.EVENT9`(9). `RULE_ML_CODES = EVENT9`.

### 1-2. 어떻게 (파일:줄)

(채워 넣음 — §8 단계별 커밋 뒤)

## 2. feature 전부 넣고 SHAP 으로 거르기 (지시서 §2)

(채워 넣음)

## 3. 문턱 근거 감사 (지시서 §3)

(채워 넣음)

## 4. 룰 보완 (지시서 §4)

(채워 넣음)

## 5. 검증 (지시서 §5)

(채워 넣음)

## 6. 임의로 정한 값과 근거

(채워 넣음)

## 7. 못 한 것

(채워 넣음)

## 8. 커밋

(채워 넣음)
