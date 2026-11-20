# 지시서 A8 — ASM 7코드 재학습(ds_025~032 → ds_033) + 콘솔 「코드별 지표」 표에 AIS·ASM·VDE 통합 (2026-11-18)

작성: 코디네이터. 사용자 결정(2026-11-18, "이대로 진행을 해줘"):

1. ASM 7코드를 AIS·VDE 와 **같은 회차**(학습 ds_025~032 · 평가 ds_033 1회)로 룰 + XGBoost·kNN(G·R) 다시 학습·채점한다.
2. 콘솔의 「코드별 지표 (버전 G, %)」 표(📊 비교 화면, 코드 × 룰/XGBoost/kNN × 정확도*·정밀도·재현율·F1) 에
   **맨 앞 「메시지」 열**(AIS / ASM / VDE)을 더하고 ASM 7줄 · VDE 5줄을 같은 표에 넣는다. 버전 R 표도 같은 모양.

사용자는 ML 초심자 — 문서·화면 문구는 쉽게. 학습·채점 실행은 위임됨.

## 0. 현재 상태 (코디네이터가 확인함)

- ASM: 룰은 2026-09-30 ds_007 채점(`output/datagen/score_asm_ds007.json`)이 마지막. ML 은 초기 asm_v6 모델
  (`scripts/datagen/build_asm_ml.py` 의 `asm_ml_table` 25 feature, 라벨 = ASM 엔진 판정). ds_025~033 에 대해 아무것도 안 돌림.
- ds_033 정답지(`integrity_msg_generator/out/ds_033.manifest.jsonl.gz`, sentence_type ABADM 행 386,892)에 ASM 7코드 라벨이
  모두 있다: CHAIN_OVERSIZE 219k · BUDGET_EXCEEDED 139k · QUIET_TIME_BAD 54k · PREDICT_MISMATCH 36k · INCREMENT_BAD 22k ·
  SLOT_INTRUSION_AIS 18.6k · SPOOF_ASM_RSSI 5.2k (이름 접두 `ASM_` 유무 섞임 — 엔진 `engines/asm/rules.py` CODES 와 맞출 것).
  DB `ais_datagen_s1.asm_messages` 에 적재돼 있는지는 벌별 시간창으로 먼저 확인(없으면 코디네이터에 question, 임의 재적재 금지).
- VDE: `output/datagen/vde/model_compare_vde.json` 에 5코드 × (룰·G XGB·G kNN·R XGB·R kNN) precision·recall·f1·tp·fp·fn 이 있다.
  정확도는 없음 → `eval_rows`·코드별 hold 행을 빼고 tn 을 계산해 정확도 산출(근거를 CHANGES 에).
- AIS 표: 콘솔 `src/aisint/apps/console/app.py` · `static/index.html` 의 「코드별 지표」 렌더(compare 쪽). AIS 15코드 숫자는
  **바뀌면 안 된다**.

## 1. 반드시 지킬 것

- AIS·VDE 산출물·모델·OOF·pred·DB 행 불변. 기존 ASM 산출물(`asm_df.parquet`·`asm_events.parquet`·`score_asm_ds00*.json`·
  `asm_ml_table*`)은 **덮어쓰지 말고** 새 이름/새 폴더(`output/datagen/asm/`)로 산출.
- 엔진 본체(`engines/asm/rules.py` 포함 `engines/*` 본체) · `core/*` · `contract.py` 수정 금지. 룰 결함을 발견하면 고치지 말고
  근거와 함께 코디네이터에 `ask`.
- `output/knn/test_eval_log.jsonl` 손대지 말 것 · `run_test_eval.py` 실행 금지.
- 평가 벌은 **한 번만**: `output/datagen/eval_scoring_log.jsonl` 에 `eval_truth=ds_033`, `scope="ASM"` 새 행 1회. 조정(feature·
  조합 선택)은 학습 8벌 가족 4겹 OOF 로만.
- 분할은 MMSI 단위·가족 60% — 기존 `output/datagen/ship_groups.json` 을 읽기만. 같은 MMSI 가 학습·평가에 동시에 있으면 안 됨.
- feature 금지: mmsi 자체, 룰 판정값, 정답 전용 열. hold 행은 해당 코드 학습·평가에서만 제외.
- 학습은 부산 수신소 site 1 행만(여수 site 7·8 제외) — AIS·VDE 와 같은 규약.
- 완료 기준: 코드별 F1 ≥ 85 (합격선). 못 미치는 코드는 숨기지 말고 표에 ✗ 와 원인 한 줄.
- 정답지는 DB 에 넣지 않고 parquet 조인. 비밀값은 `.env.local` 만, DB 비밀번호 출력 금지. 절대경로·호스트 하드코딩 금지.
- 콘솔 기존 기능 전부 유지, 새 외부 의존(CDN 등) 추가 금지. coast_ui 는 범위 밖.
- 검사용으로 서버를 띄웠으면 끝에 내릴 것(사용자가 띄워 둔 8765 콘솔·8800 coast_ui 는 건드리지 말 것 — 검사는 다른 포트).
- `git commit` 금지(코디네이터가 사용자 확인 후).

## 2. 순서

### 단계 1 — ASM 룰 채점 (9벌)
1. ds_025~033 각각 시간창으로 `run_asm.py` 를 돌려 `output/datagen/asm/asm_df_<ds>.parquet` 로 저장(기존 파일 불변 — 출력 경로
   인자가 없으면 스크립트에 `--out` 옵션을 추가하되 기본 동작은 그대로).
2. 정답 조인 → 룰 F1 코드별(9벌 각각) `output/datagen/asm/score_asm_rule.json`. 학습 8벌에서 F1 < 85 인 코드는 원인 분석.

### 단계 2 — ASM ML (G·R)
3. `build_asm_ml.py` 를 벌 단위로(`--dataset`/`--out` 추가, 기본 동작 불변) → 학습 병합 표 · 평가 표(ds_033).
4. 가족 4겹 OOF 로 XGB 조합(base·d4m5·spw50·r400e05·d6m3) · kNN(cos·cos_cg) 비교 → 채택(VDE `scripts/datagen/vde_ml.py` 와
   같은 모양으로 `scripts/datagen/asm_ml.py` 를 만드는 것을 권장).
5. 최종 학습 G(정답 학습)·R(룰 학습) → ds_033 1회 채점 → `output/datagen/asm/model_compare_asm.json`
   (VDE 와 같은 스키마 + 코드별 accuracy·tn).

### 단계 3 — 콘솔 통합 표
6. 「코드별 지표 (버전 G, %)」 표에 맨 앞 **메시지** 열(AIS/ASM/VDE, 같은 메시지끼리 세로 병합) 추가, AIS 15 → ASM 7 → VDE 5 순.
   칸 = 정확도*·정밀도·재현율·F1 (룰 / XGBoost / kNN). F1 칸 색·툴팁(TP·FP·FN) 규칙은 AIS 와 동일.
   "전체배" 보조값이 없는 ASM·VDE 는 "–". 평균 줄은 메시지별로 따로(섞지 않음). 버전 R 표도 동일.
7. 표 위 설명 문구에 "ASM·VDE 는 AIS 와 따로 학습·채점한 모델(평가 ds_033 각 층 1회)" 한 줄.
8. 기존 📡 VDE 블록·목록은 유지. ASM 판정 목록 버튼(📶 ASM 판정, VDE 목록과 같은 모양)도 추가.

## 3. 완료 증거 (CHANGES 문서 `docs/datagen/2026-11-18-asm-retrain-A8-CHANGES.md`)

- ASM 7코드 × (룰·G XGB·G kNN·R XGB·R kNN) 정확도·정밀도·재현율·F1 표, 학습/평가 행 수, 채택 조합.
- 원장 `eval_scoring_log.jsonl` 에 scope=ASM 1행 추가 확인(기존 행 불변 diff).
- AIS 15코드·VDE 5코드 숫자가 전/후 동일함을 보여 주는 대조(API 응답 비교).
- 콘솔 스크린샷(다른 포트로 띄워 찍고 내림): 통합 표 G·R, ASM 목록. 단위 시험 통과 로그.
- 실행 명령 문서 `docs/datagen/2026-11-18-asm-retrain-A8-RUN.md`(사용자가 직접 다시 돌릴 수 있게).
- `docs/datagen/NEXT_SESSION.md` 맨 위에 ⓪-12 한 줄.
