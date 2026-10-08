# ML 통합 1 — 룰베이스 9코드를 ML 파이프라인에 합치기 · feature 전부 넣고 SHAP 으로 거르기 · 문턱 근거 감사 (개발자 A)

- 날짜: 2026-10-08. 브랜치 `feat/datagen-viewer` 에 이어서(HEAD 7c982f7).
- 사용자 지시(2026-10-08 저녁, 퇴근 전 위임) — 원문 요지:
  1. "동결 룰베이스는 초기 버전, 지금 작업이 최신 버전. 초기 버전의 룰은 그대로 따라가야 한다. 두 버전을 비교해 **빠진 룰**이 있는지 보고,
     그 룰도 ML 모델 학습에 넣어라."
  2. "코드별로 넣을 수 있는 입력을 **다 넣고**, SHAP 같은 것으로 가중치를 본 뒤 이상치를 없애거나 결정에 큰 역할을 하지 않는 입력은 빼라."
  3. "**기준을 세웠으면 근거를 말할 수 있어야 한다**" — RI_DIST_BAD 의 '과속 비율 50%' 같은 값이 무슨 근거인지 물었다.
  4. 질문: "RI_DIST_BAD 는 통신상태(예약 슬롯을 썼는지·다음 슬롯을 잘 쓰는지)를 안 본다는 건가?" → 맞다(간격만 본다). 답은 코디네이터가 했고,
     이 지시서 §4 에서 룰 쪽 보완을 다룬다.
- 짝 작업: 개발자 B 가 ds_009·010(학습)·ds_011(평가)을 코드별 양성 배 ≥30척으로 만든다. 이 지시서는 **ds_007·008 로 파이프라인을 완성**하고,
  B 가 끝나면 후속 `2026-10-08-retrain-spec-A2.md` 로 4벌 학습·ds_011 평가·코드별 F1 ≥ 90 을 간다. 여기서는 90 을 요구하지 않는다 —
  파이프라인과 근거가 목표다.

## 0. 코디네이터가 확인한 사실

- 동결 룰베이스 9코드(엔진 본체, 수정 금지) 는 `output/datagen/ml_codes.json` 의 `rule_codes` 13개 이름으로 나온다:
  RI_TOO_FAST·RI_UNDER_REPORT·RI_INTERVAL_BAD·TIMEOUT_NOT_DECREMENTED·TIMEOUT_REINIT_OUT_OF_RANGE·SLOT_NUM_MISMATCH·SLOT_NUM_OFFSET_SYNC·
  SLOT_CHAIN_BAD·CH_NO_ALTERNATION·CH_SINGLE_CHANNEL·INTRUSION_OFFENSE·INTRUSION_HABITUAL·FATDMA_INTRUSION.
- 생성기 정답지에는 그중 라벨이 **9개** 있다(ds_008 기준): RI_TOO_FAST 7척·RI_UNDER_REPORT 8·RI_INTERVAL_BAD 8·TIMEOUT_NOT_DECREMENTED 6·
  TIMEOUT_OUT_OF_RANGE 6·SLOT_SYNC_OFFSET 6·SLOT_OFFSET_MISMATCH 4·SLOT_INTRUSION_FATDMA 14·SLOT_INTRUSION_VESSEL 7. 이름 대응은 `label_alias.py`.
- 위협 19코드 표(`ml_table_ds00x`)에는 이 9개가 **목표(y)로 없다**. 예전 9코드 ML 트랙(`ml_table.parquet`·`models/`·`ml_eval.json`)이 따로 있었다.
- 위협 엔진 RI_DIST_BAD(`engines/threat/rules.py:1066`): 간격 < 공칭(SOG 10/6/2 s)×0.5 를 과속으로, 60건 이동창 과속 비율 > 0.5 → 위반.
  **0.5·60·0.5 의 근거가 문서 어디에도 없다**(THRESHOLDS 주석은 "데이터에서 잰 값"이라고만). 항해 상태(정박 3분 등)도 보지 않는다.
- SHAP: `shap` 패키지는 venv 에 없다. **XGBoost 내장 `pred_contribs=True`(정확한 TreeSHAP)** 를 쓴다 — 새 의존성 없이 같은 값.
- GHOST_FLEET 학습 불가 = ds_007 정답 행 0(시나리오 미포함). ds_009·010 에 들어오면 풀린다. 여기서는 CHANGES 에 이유만 적는다.

## 1. 룰베이스 9코드 합치기 — 목표 28코드(19 + 9)

1. **대응표 먼저**(CHANGES 에): 룰베이스 13코드 ↔ 생성기 라벨 ↔ 위협 19코드 중 같은 뜻의 코드 ↔ 처리. 처리는 셋 중 하나:
   (ㄱ) 라벨 있음 → 학습 목표로 추가 / (ㄴ) 라벨 없음(SLOT_CHAIN_BAD·CH_NO_ALTERNATION·CH_SINGLE_CHANNEL·INTRUSION_HABITUAL 등) →
   "생성기에 시나리오 없음"으로 보고(개발자 B 후속 후보) / (ㄷ) 위협 19코드와 중복(예: CH_NO_ALTERNATION ↔ CH_ALTERNATION_FAIL) → 둘 다 두되 중복임을 표기.
2. `build_ml_table.py`: 28코드 표. 새 열 `y_truth__<룰코드>`(생성기 라벨, 별칭 적용) 와 `y_rule__<룰코드>` = **동결 룰베이스 엔진 판정**(`engines/rulebase` 를
   adapter 로 호출 — `run_rules.py`/`score_rules.py` 가 이미 하는 방식 재사용, 엔진 본체 수정 0). hold 행 규칙(해당 규칙군 코드의 학습·평가에서 제외,
   행 전체 제외 금지)은 CLAUDE.md 불변 규칙대로.
3. `train_ml.py`·`train_knn.py`·`compare_models.py`·`predict_ml.py`·콘솔 📊 모델 성능·🌊·📋 탭이 28코드를 그대로 받게. 코드 목록은 한 곳
   (`ml_codes.json` 또는 `threats.py`)에서만 읽는다. 룰베이스 9코드의 위협 배정은 `threats.py` 에 이미 있다(위협 5 ㉠㉡).
4. ds_007 학습 → ds_008 평가로 28코드 결과를 내고, 룰(동결)·XGB·kNN 코드별 F1 표를 CHANGES 에. 여기서 룰베이스 룰의 생성 데이터 재현율이 낮은
   코드(예전 RI_TOO_FAST 2.7%)가 있으면 **그 값을 그대로 보고**한다 — 동결본은 고치지 않는다. 그 짝으로 분포 기반 코드를 위협 엔진에 새로 둘지는 §4.

## 2. feature "다 넣고 SHAP 으로 거르기" 파이프라인

1. **후보 전부**: 지금 65개 + 새 후보. 새 후보는 코드별로 뜻이 있는 것부터(예시 — 더 찾아도 됨):
   - 보고주기: 항해 상태(`status`)·상태별 공칭 주기 비(`nominal_ratio_status`)·간격의 이동 중앙값/p10/p90·공칭 대비 느린 비율(`ri_slow_rate_60`)·
     최근 10개 간격 p10 비(동결 RI_UNDER_REPORT 와 같은 정의, 단 feature 로).
   - 통신상태: time-out 감소 순서 깨짐 비율·예약 슬롯(sub message 의 슬롯/offset)과 실제 다음 송신 슬롯의 일치 비율·슬롯 번호 불일치 비율·
     NI 대비 재선택 편차 — **"다음 슬롯을 예고대로 썼는가"** 가 사용자 질문 4 의 핵심이다.
   - 위치: 같은 프레임 두 위치의 수신 세기 차·방위 변화율·항적 꺾임각.
   - 세기: SNR 잔차(`build_risk_map` 에 이미 있음)·SNR 잔차 1h/24h 평균.
   - 채널: 채널 교대 실패 연속 길이의 비율형.
   금지: mmsi 자체, 룰 판정값(`ri_reason`·`is_violation`·`chain_kind` 등), 정답지. 전방(`dt_next` 계열)은 "후행 확정"으로 표기(기존 규칙).
2. **1차 학습(전부 넣기)** → 코드별 SHAP: train 행의 `pred_contribs` 평균 절댓값으로 feature 순위, 누적 기여 95% 까지를 "핵심", 나머지를 "기여 미미".
   근거: 95% 는 관례값이므로 90/95/99 세 값을 valid F1 로 비교해 고르고 CHANGES 에 표를 남긴다(값 하나를 임의로 박지 말 것).
3. **2차 학습(거른 뒤)** → valid F1 이 1차 대비 0.5%p 넘게 떨어지면 거르기를 되돌린다(코드별). 0.5%p 의 근거: valid 양성 배 2척 수준의 변동(§0 의 배 수).
4. **이상치**: train 정상 배 기준 각 feature 의 p0.1/p99.9 밖 값을 그 경계로 자른다(winsorize). 자르기 전/후 valid F1 비교로 채택 여부를 코드별로 정하고
   표에 남긴다. 행을 버리지는 않는다(라벨 분포가 바뀐다).
5. **kNN feature**: 코드별 핵심 feature 의 합집합(상한 60개)으로 하고, 지금 36개와 valid F1(gated·ungated) 비교. 거리 공식은 지금 유클리드 그대로
   (바꾸는 것은 A2 에서 근거와 함께).
6. 산출: `ml_features_percode.json` 에 코드별 `candidates`·`kept`·`shap_share`·`winsorize` 기록. 콘솔 📊 모델 성능 탭에 코드별 "핵심 feature 상위 5 + SHAP 몫" 표 한 줄 추가.
   `docs/datagen/2026-10-01-model-features.md` 갱신(새 feature 뜻·출처·금지 검사).

## 3. 문턱 근거 감사 — "값마다 출처"

- `engines/threat/rules.py` THRESHOLDS 전 항목 표: 값 · 출처 종류(규격 조항 / 데이터 측정 / 근거 없음) · 측정이면 어떤 데이터로 어떻게 · 바꿀 필요.
- **RI_DIST_BAD 0.5·60·0.5 는 반드시 측정으로 근거를 만든다**: ds_007·008 정상 배(라벨 없음)와 주입 배의 "과속 비율" 분포(배별), 그리고
  실해역 site 1 정상 추정 배의 분포를 겹쳐 그려 **두 분포가 갈라지는 값**을 보이고, 지금 값이 그 안에 있으면 유지·아니면 바꾼 뒤 룰 F1 전후.
  이동창 60 은 "공칭 10 s × 60 = 10분" 뜻을 적고, 20/60/120 으로 F1·판정 지연을 비교.
- 다른 항목도 근거 없는 것은 같은 방식(분포 그림 + 갈림값). 규격 값(`sync_unit` 37.5 등)은 조항만 적는다.
- 바꾼 문턱은 **CHANGES 에 전후 F1** 과 함께. ds_007 위협 11라벨 F1 ≥85% 는 그대로 유지.

## 4. 룰 보완 (사용자 질문 1·4 의 답)

1. **RI_DIST_BAD 에 항해 상태**: M.1371-6 Table 1 의 상태별 공칭 주기(정박·계류 ≤3 kn 3분, 그 외 SOG 구간)를 쓰도록 공칭 계산을 보완. 생성기가 정상 배의
   주기를 어떻게 뽑는지(`AnomalyInjector.java:52` "Table 1 에서 실제로 쓰이는 보고주기") 먼저 확인해 **생성기와 룰이 같은 Table 1 해석**을 쓰게.
   다르면 `ask`. 전후 F1(ds_008)·실해역 탐지 배 수 전후.
2. **RI_DIST_SLOW**(보고주기 느림, 분포 기반): 동결 RI_UNDER_REPORT 의 ds_008 재현율이 85% 미만이면 RI_DIST_BAD 의 짝으로 위협 엔진에 추가
   (간격 > 공칭×k 비율, 이동창). **수신 손실과 구분**: 같은 창에서 그 배의 slot time-out·수신 세기 잔차가 정상이면 "안 보낸 것", 아니면 "못 받은 것"으로
   보수적으로 판정(어떻게 가를지 근거를 적는다). 재현율이 85% 이상이면 만들지 않고 그 수치만 보고.
3. **통신상태 대조 코드**: "예약(sub message)한 다음 슬롯을 실제로 썼는가"는 동결 룰베이스 SLOT_NUM_MISMATCH·SLOT_CHAIN_BAD 가 보던 것이다. §1 대응표에서
   생성기 라벨이 있으면 학습 목표로 들어간다. 없으면(§1 ㄴ) 보고만 — 룰을 새로 쓰지 않는다.

## 5. 검증 = 완료 조건

- 28코드 표(ds_007 train·ds_008 eval) 생성, 정답지 조인 100%, `y_rule__<룰코드>` 가 `score_rules.py` 결과와 일치(엔진 호출 경로 같음).
- 위협 19코드의 ds_008 결과가 **이전(model_compare.json)과 같은 전처리에서는 동일**(28코드 확장이 기존 19코드를 건드리지 않았음을 재현으로 보임).
  feature 추가·SHAP 거르기 후 값은 바뀌어도 된다 — 전/후 표를 따로.
- SHAP 표·거르기 전후 F1 표·이상치 전후 표·문턱 감사 표·룰 보완 전후 표가 CHANGES 에.
- `engines/knn/*`·`core/*`·`engines/rulebase/*`·`engines/xgb/*` diff 0(위협 엔진 `engines/threat/rules.py` 는 §3·§4 범위에서만 수정),
  `homes/realsea`·`test_eval_log.jsonl` 불변, 호스트·절대경로·비밀번호 0, 콘솔 기존 탭 동작(28코드로 늘어난 것 외) 불변, node 검사 통과.

## 6. 하지 않는 것

- 코드별 F1 90 달성(A2), ds_009~011 적재·학습(A2), 동결본·생성기 수정, 실해역 kNN·`run_test_eval.py`, 승격 규칙.

## 7. 보고

`worker_done` 은 사용자가 읽는다 — 한국어, 쉽게: (1) 대응표와 빠진 룰 (2) 28코드 ds_008 F1 표(룰·XGB·kNN) (3) SHAP 상위 feature 와 거르기 효과
(4) 문턱 감사 표 — 특히 RI_DIST_BAD 0.5·60·0.5 의 근거와 결론 (5) 룰 보완 전후 (6) 임의로 정한 값과 그 근거 (7) 못 한 것.
막히면 `ask`.
