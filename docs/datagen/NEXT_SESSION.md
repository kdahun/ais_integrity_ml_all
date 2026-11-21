# 다음 세션 인수인계 — 생성데이터 파이프라인 · ASM

> 작성 2026-08-24 · 갱신 2026-10-29(ds_016~024 재학습 회차, 개발자 A4→A5).

- **⓪-13 2026-11-21 — 규칙 (a)(b) 반영 재학습 · 신호 원인 분석 (A9)**: (a) 수신소 사건 앞뒤 RSSI 기준 분리 · (b) 좌표 기본값 지속 → 위협 5만(스푸핑 ABSENT 아님) — feature 4개 정의·G 정답이 바뀌어 학습표 9벌부터 다시. 배 무리·조정 규칙은 A6 그대로(XGB G spw50 · R d6m3+FAST r400e05 · kNN cos_cg). **ds_033 1회 채점(원장 2026-11-21T16:00)**: 평균 F1 룰 78.6 · G XGB 96.4 · G kNN 90.3 · R XGB 77.3 · R kNN 75.4(A6 대비 ±0.4). 실해역 G XGB SPOOF_POSITION_RSSI 28,915 → 0(빠진 행 99.6 % POS_DEFAULT, 14척 — 목적대로). ⚠ G 모델은 이제 실해역 RSSI 스푸핑 0 — '스푸핑 없음'으로 쓰지 말 것. 신호 원인 표(`build_signal_decomp.py`, 송신 측 식별 완화 · 약함(간헐)) ds_033 배 단위 F1 0.61. coast_ui: ④ 원인 막대 · 배 상세 그림 3개+원인 항적 · 배 카드 % 막대 · 코드 행 판정 근거. A6 결과 보관 `output/datagen/_backup_20261120_preA9/`. `docs/datagen/2026-11-21-retrain-A9-CHANGES.md`·`-RUN.md`·`2026-11-20-signal-decomp-DESIGN.md`.
- **⓪-12 2026-11-18 — ASM 7코드 재학습(ds_025~032 → ds_033) + 「코드별 지표」 AIS·ASM·VDE 통합 표 (A8)**: 9벌 `run_asm.py --runs`(AIS recv_time 창 조회) → 룰 채점 → 증거 feature 17개(침묵 여유·AIS 점유·AIS↔ASM 세기 차, `asm_ais_evidence.py`) 더한 벌별 표 → 가족 4겹 OOF → **ds_033 ASM 층 1회 채점(원장 7행째 `scope=ASM`)**: 평균 F1 룰 86.9 · G XGB 90.6 · G kNN 51.0 · R XGB 84.3 · R kNN 52.6. **사용자 결정으로 룰 `quiet_time_bad` 부하 정의만 수정**(생성기 `MemorySlotSpace.load()` = 프레임 시작 대장 = 기지국 Msg 7 예약) → 학습 8벌 QUIET 룰 54.7→96.7, 다른 6코드 판정 diff 0(`asm_rule_diff.py`). ✗ 남은 것: SLOT_INTRUSION_AIS(관측 한계·생성기 AIS 대장 ≠ 들린 AIS, G XGB 63.2) · MISMATCH 룰/R(감긴 체인 건너뜀, 유지 결정) · SPOOF_ASM_RSSI ML(룰 90.6 이 더 좋음) · kNN 공유 공간. 콘솔 📊 「코드별 지표」 맨 앞 메시지 열(AIS/ASM/VDE)·메시지별 평균·✗+원인 · 📶 ASM 판정 목록 — **8765 는 재시작해야 새 API 가 붙음**. AIS·VDE API 응답 작업 전후 바이트 동일, 산출물 1,288개 중 바뀐 것 원장 1개. `docs/datagen/2026-11-18-asm-retrain-A8-CHANGES.md`·`-RUN.md`. **미커밋**.
- **⓪-11 2026-11-07 — VDE-TER 층 적재 → 룰 → ML → 콘솔 (A7)**: 생성기 B7 이 ds_025~033 에 덧붙인 VDE 층(5코드 `VDE_NO_ALLOC`·`VDE_RR_FLOOD`·`VDE_SLOT_MISUSE`·`VDE_BB_INVALID`·`VDE_SHORE_SPOOF`, 종류 17)을 새 테이블 `vde_messages`·`vde_shore_txlog`·`_gaps` 에 적재(관문 B 9벌 100 %) → 새 엔진 `engines/vde`(디코더 `src/aisint/vde/`, TEMP 문장 파서는 `sentence.py` 한 곳) → 학습 8벌 가족 4겹 OOF(무리 S 는 (벌, 시)로 겹 나눔) → **ds_033 VDE 층 1회 채점(원장 6행째 `scope=VDE`)**: 평균 F1 룰 98.4 · G XGB 98.6 · G kNN 97.5 · R XGB 98.4 · R kNN 97.6, 5코드 × 5열 전부 ≥ 85(최저 BB_INVALID 94.6 — 두 레그 모두 #20 못 들은 판). 처음 보는 사칭 ID 에서 XGB 100 · kNN 90.3(ID 외우기 아님). AIS·ASM 산출물·DB 행수 불변. 콘솔 📊 아래 VDE 블록 · 📡 VDE 판정 목록 · 엑셀 `ml_inputs_review_20261107_vde.xlsx`. ★ 확인할 결정: 가정 30 s 창 둘·안테나 120/40 m·RSSI 문턱(국별 진짜 송신 p99.9)·R 의 룰 보류 행 = 0·S 겹 나누기 — `docs/datagen/2026-11-06-vde-pipeline-CHANGES.md` §2 · 실행 `-RUN.md`. **미커밋**.
- **⓪-10 2026-10-31 — ds_025~032 학습 · ds_033 1회 채점(A6)**: 사용자 결정 4건 — ① `SPOOF_BASE_STATION` 룰 전담(ML 끔, 표 `MF.RULE_ONLY`) · ②③④ 생성기 정답 규칙(TX_WEAK×홍수·과속 금지 · 격자 밖 간격 · 침범 증거) + 침범 룰 2건(`rules.py` VESSEL 늦게 선언한 쪽 · FATDMA 위치 보고 전부). 평균 F1 룰 78.6 · G XGB 96.2(13/14 ≥ 90) · G kNN 90.5 · R XGB 77.5 · R kNN 75.8 (ds_024: 76.5·91.4·84.2·77.3·75.3). G XGB SLOW 51.0→91.7 · OFFGRID 62.5→96.6 · SLOT_MAP 84.1→91.7 · ON_LAND 84.6(육지 홍수 배 1척 라벨 규약). 실해역 SBS ML 경보 3→0. 원장 5행째 — `docs/datagen/2026-10-30-retrain-ds025-033-CHANGES.md`·`-RUN.md`. **미커밋**.
- **⓪-9 2026-10-29 — ds_016~023 학습 · ds_024 1회 채점(A4→A5)**: 룰 ②TX_WEAK 배 단위 ③NAV 홍수 포함·4건(①RSSI 제외는 끔) · 정식 국 무리 S 양쪽 · TX_WEAK 정답 위치 보고 행만. 평균 F1 룰 76.5 · G XGB 91.4(11/14 ≥ 90) · G kNN 84.2 · R XGB 77.3 · R kNN 75.3 (ds_015: 70.5·90.9·83.0·70.8·67.0). 위협 3 룰 +11.7 · 위협 5 G XGB −2.3(SLOW 정답 56 % 가 TX_WEAK+과속+홍수 겹친 배 1척). **열린 결정 9건**(CHANGES §8: 룰 ①②③ · slow-pos-only · 정식 국 S · TX_WEAK×홍수 SLOW 정답 · FAST/OFFGRID 2 s 경계 · OOF 채택 · 실해역 SLOW 437척/STATIC 20척/SBS 3척 경보) — `docs/datagen/2026-10-28-retrain-ds016-024-CHANGES.md`·`-RUN.md`. **미커밋**.
- **⓪-8 2026-10-27 — 🌊 위험 해역 탭 재설계(A3)**: 왼쪽 = 모델 판정(격자 잡음비/위반/없음 하나 · 배 점 정답 대비 4색 TP 빨강·FP 주황·FN 보라·TN 검정/흰), 오른쪽 = 정답 배 점만(격자 없음), 판정기·버전은 왼쪽 전용. 오탐·미탐 단위 = 현재 필터 안 · 배 × 시간 창(📋 행 단위 F1 과 다름, 범례 명시). `risk_ships` 에 `truth`·`cls`. 검사 155항목·교차 검증·캡처 `console_r3_*` — `docs/datagen/2026-10-27-risk-map-4color-CHANGES.md`. **미커밋**(사용자 확인 뒤).

## ⓪-7 2026-10-09 밤 — 코드 재정의 2 (A2) 완료 · ds_012~014 학습 · ds_015 1회 채점 · 콘솔 15코드 (최신)

- **읽을 것**: `docs/datagen/2026-10-09-retrain-CHANGES.md`(§0 결정 · §1 적재·표·12-4/12-5 · §2 feature · §3 OOF 채택 · §4 ds_015 표(코드·kind·가짜 주체 제외) · §5 90 미만 이유 · §6 거리 공식 · §7 실해역·콘솔 · §8 불변) · 실행 `2026-10-09-retrain-RUN.md` · 지시서 `2026-10-09-retrain-spec-A2.md`.
- **무엇이 됐나**: ds_012~015 적재(`-Force`, B 기존 결함 기록) → 동결 룰베이스 4벌(참고 열) → 항적 가족 분할(공유 480 가족 A 198/B 282, 평가 60%) → 15코드 표 4벌(정답 보정: NOT_DEC 앞 행·**POS_DEFAULT 지속 → SPOOF_POSITION_RSSI(ABSENT) 추가**) →
  학습표 798,222행(train 1,511척·valid 490척) · 교차표 → feature 더하기(G 9/15 채택, kNN 67 유지, 상한 80) → 가족 4겹 OOF 로 **XGB depth4·mcw5(CH 예외)** · **kNN 코사인 k7 p99 + 코드별 관문**(Unknown 6.8→3.2%) 채택 → 전 가족 재학습 → **ds_015 1회 채점**(원장 `eval_truth=ds_015`, note "코드 재정의 2026-10-09 리뷰").
- **ds_015 결과(정식 B+F 1,001척)**: 평균 F1 룰 70.5 · **G XGB 90.9(10/14 ≥ 90)** · G kNN 83.0 · R XGB 70.8 · R kNN 67.0. 다섯 열 모두 90: SLOT_FLOOD·INTERROGATION_FLOOD·SPOOF_STATIC_DATA(+SPOOF_BASE_STATION 룰). 90 미만 이유(§5)는 셋으로 갈린다 —
  ① **라벨 입도**(TX_WEAK 가 배 속성·전 메시지 라벨, SLOW 룰·feature 는 위치 보고만 → SLOW 룰 10·G XGB 76) ② **가짜 주체 배의 부수 효과**(가짜 송신기 위치열·통신상태가 SOTDMA 처럼 안 움직여 JUMP 룰 FP 7,754행·TIMEOUT 룰 FP 1만 행 — 생성기 과제, "가짜 주체 제외" 열) ③ **분할·공간**(정식 국 2/3 이 평가쪽이라 UNAUTH G XGB 78 — kNN 100 · kNN 공유 공간 NAV/SLOT_MAP/OFFGRID).
- **룰 변경(코디네이터 허용)**: SLOT_FLOOD 간격 경계 1.6 s(`flood_dt_tol`) · TX_WEAK 배 단위 · 실해역 SPOOF_POSITION_RSSI (A) 절대 잔차 경로 미적용(`pos_rssi_abs_path`, 잠정 — **사용자 확정 항목**: 실해역 418 → 280척, 남은 280척은 B 국소 경로가 집는 시간 변동·배별 기준선 보정 필요 여부).
- **열린 결정(사용자·코디네이터)**: ① TX_WEAK 라벨 입도(위치 보고 행만 / 배 속성 코드 분리) ② 정식 국은 가족 분할에서 빼고 양쪽에(§5 UNAUTH) ③ FAST/OFFGRID 를 한 코드의 kind 로 둘지(OFFGRID 룰 31·XGB 69) ④ NAV "지속" 창을 생성기 정의와 맞추기 ⑤ 룰 수정 후보 §5-3(RSSI 룰 TX_WEAK 선제외 → ON_LAND 룰도 풀림, TX_WEAK 룰 조건 완화) ⑥ hold 정책은 15코드에선 해당 없음(동결 룰베이스 참고 열만).
- **생성기(B) 과제**: 가짜 송신기(SPOOF_STATIC/RSSI 배)의 SOTDMA 통신상태 카운트다운·위치열 연속성 · FROZEN 라벨 연속 조건 · TX_WEAK 라벨 범위 · SOG_NA 배 공칭.
- **콘솔**: 데이터 선택 ds_015·실해역(ds_011·ds_008 은 목록에서 뺌, 옛 결과 `output/datagen/_backup_20261009/`) · 필터에 속성(갈래) `CODE:속성=값` · REPORT_RATE_SLOW 갈래 색 · 실해역 배지(대조 불가 · A 경로 미적용 · UNAUTH 실해역 판정) · 📊 kind 참고 표·"학습 불가(구조적)" · 띠 "코드 15(2026-10-09 재정의)". 검사 4종 통과(CHANGES §7-2).
- **환경 메모**: 백그라운드 남긴 것 없음(임시 :8799 내림). 룰엔진 캐시는 `data/datagen_old/data_cache_backup_20261009/` 로 복원. 거리 공식 비교·OOF 결과 `output/datagen/cv/`, `knn_metric_compare.json`. 입력 검토표 `output/datagen/ml_inputs_review_20261009_r2.xlsx`.

## ⓪-6 2026-10-09 오후 — 코드 재정의 1 (A1) 완료 · 15코드 룰·별칭·feature

- **읽을 것**: `docs/datagen/2026-10-09-code-redesign-CHANGES.md`(결정·정의·F1·실해역·문턱 표 전부) · 실행 `2026-10-09-code-redesign-RUN.md` ·
  결정 문서(최우선) `2026-10-09-feature-review-decisions.md` · 지시서 `2026-10-09-code-redesign-spec-A1.md`.
- **무엇이 됐나**: 위협 엔진(`engines/threat/rules.py`)이 **15코드** + 속성 열 12개(`sender_kind`·`slow_kind`·`jump_kind`·`slot_map_kind` …) + `code_primary` 를 낸다.
  `risk/threats.ml_codes()` = 15코드(동결 룰베이스 EVENT9 는 참고 열로만). 생성기 라벨 → 15코드는 `scripts/datagen/label_alias.py` 한 곳(옛 29코드 이름은 거기에만).
  feature 사전 148(신설 52·제거 9)·코드별 손 목록 15·kNN 67(`ml_features.py`, 계획표 PLAN 그대로). 학습표(`build_ml_table`)는 정답·룰 15코드+속성, ENV_LOSS 정답 창(manifest WEAK 유실),
  GHOST 배 제외. 문턱은 전부 출처 종류 표기, 실해역 분포로 정한 값 0(`audit_thresholds.py`).
- **ds_008·ds_011(옛 벌, 별칭) 룰 F1**: 85 이상 — UNAUTH_CONTROL_MSG·SPOOF_BASE_STATION·SPOOF_STATIC_DATA 100, SLOT_FLOOD 98~99, INTERROGATION_FLOOD 90~93, ON_LAND 94, SLOT_MAP(ds_008) 88, SLOT_TIMEOUT(ds_008) 90.
  낮은 코드는 대부분 **옛 벌 정답지가 새 정의와 어긋나는 것**(CHANGES §4-2): RI_TOO_FAST 주입이 표 밖(FAST↔OFFGRID), CH 구간 라벨 vs 쌍 라벨, 복귀 행 라벨, 단일 수신소(침범·복제), 생성기 예고 이행 65%.
- **코디네이터 결정 10건**(CHANGES §0): A∪B 잔차 창 · 위반 갈래만 플래그 · 가족 안 배타 + code_primary · 문턱 2건 교체(④⑤) · 정지 신고 300 m · ABSENT 60 분 창 · FAST/OFFGRID 창 공유 · NOT_DEC 둘째 행 · REINIT direct/window · UTC 배 단위.
- **A2 에 넘길 것**: ds_012~015 적재 뒤 `build_ml_table --role train` 4벌 → 학습·OOF·ds_011 채점. hold 는 빼지 않는다. 갈래별 채점은 `score_threat.py --table` 방식. 콘솔 예측 parquet 은 29코드 산출 그대로(재예측 필요).
- **B 에 넘길 것(생성기)**: 정상 배 예고 이행 65%(offset 의미) · 주입 배(RI_TOO_FAST·STATIC)가 채널 교대 안 함 · 실해역 항적 재생의 GPS 끊김(2분 4 km) · 과속 주입 2 s 경계 · ENV_LOSS 정답(manifest) — 좋은 M 에서도 WEAK 유실 88%.
- **환경 메모**: 백그라운드 남긴 것 없음. 캐시 `output/datagen/threshold_audit/_threat_df_ds008|ds011.parquet`·`_threat_ctx_*.pkl`(연기 검사용, git 제외).

## ⓪-5 2026-10-09 새벽 — ML 통합 2 (A2) 완료 (개발자 A) · ds_011 채점 2회(1회차 결함 무효) (최신)

- **읽을 것**: `docs/datagen/2026-10-08-retrain-CHANGES.md`(결정·표·근거 전부, §5 가 코드별 이유) · 실행 `2026-10-08-retrain-RUN.md` · 지시서 `2026-10-08-retrain-spec-A2.md`.
- **무엇이 됐나**: ds_009~011 적재(누적, ds_009 는 `-Force`·기존 결함) → 동결 룰베이스 3벌 → **항적 가족**(manifest `track_mmsi`) 단위 배 무리
  (`ship_groups.py`, 평가 가족 60%: A 195 / B 288 가족) → 5벌 표(`build_ml_table --groups`) → 학습표 `ml_table_train`(ds_007~010, A+F) · 벌 교차표 `ml_table_xval` →
  feature 105개 + SHAP **더하기** 모드(배 단위 27개 제외, 교차표 +0.5p 기준) → **가족 4겹 OOF**(`cv_eval.py`·`cv_compare.py`) 로 XGB(G spw cap50 + 세 코드 depth4·mcw5 / R depth4·mcw5)·kNN(k7 **cosine** p99) 채택 →
  `--refit-all`(전 가족 재학습) → **ds_011 채점** → 콘솔(📊 띠 "시험지 채점 2회", 전체배 소칸, 🌊·📋 ds_011) → 실해역 29코드 재예측.
- **ds_011 결과(정식 B+F 911척)**: 평균 F1 룰 66.7 · G XGB 76.6 · G kNN 75.4 · R XGB 70.0 · R kNN 71.5. 다섯 열 모두 90 이상 6코드. 90 미만 원인은 셋으로 갈린다(CHANGES §5):
  ① 라벨 배치(사칭당한 **정식 기지국**은 사칭 행만 라벨인데 학습 벌엔 그런 배가 없음 → SPOOF_BASE_STATION 18.4 · INTERROGATION_FLOOD 응답 국 라벨 · TIMEOUT 쌍 구간 라벨 · 순간이동 복귀 행)
  ② kNN Unknown 관문·29코드 공유 공간(SLOT_FLOOD 홍수 배 2척 99% Unknown · CH_ALTERNATION_FAIL 과속 배 이웃) ③ 단일 수신소·동결 룰 설계(INTRUSION 0 · FATDMA 룰 0.1 · RI_TOO_FAST 룰 3.7 = 홍수 배).
  **정답 라벨이 완전히 같은 코드 쌍 4개**(RI_DIST_SLOW=RI_UNDER_REPORT · TIMEOUT_DIST_BAD=REINIT · SLOT_SYNC_OFFSET_DIST=SLOT_NUM_OFFSET_SYNC · RI_TOO_FAST=RI_DIST_BAD) — 생성기가 한 고장에 두 코드.
- **채점 2회인 이유**: `train_ml.py --refit-all` 이 재학습 라운드를 `best_iteration+1` 로 잡아 쉬운 코드가 1트리 모델(전 행 양성)이 됐다. valid 3회차 표에서 드러났고 코디네이터 승인 뒤
  한 줄 수정(라운드 = 1차 모델 트리 수) → 재채점. 1회차는 `output/datagen/_backup_20261008/ds011_r1_defect/`, 원장 `eval_scoring_log.jsonl` 2행(2행째 `note`). 룰·kNN 행 116개는 두 회차가 완전히 같음.
- **열린 결정(사용자·코디네이터)**: ① 한 고장 두 코드(쌍 4개)를 둘 다 둘지 ② 피해자(응답 국) 라벨·TIMEOUT 구간 라벨·순간이동 복귀 행의 라벨 정의 ③ 학습 벌에 "정식 국 사칭(일부 행)" 시나리오 추가(생성기)
  ④ FATDMA 예약표를 수신 Msg 20 이 아니라 예약 원장에서 ⑤ hold 정책(⓪-4 ① 그대로 미확정) ⑥ kNN 관문을 코드별로 / 투표 높으면 Unknown 무시(조정 — 다음 회차 OOF 로).
- **다음 회차에 OOF 로 볼 것(ds_011 보고 고친 것 아님)**: FOREIGN 손 목록에 `mid_korea`·`callsign_foreign_kr` · 순간이동 복귀 feature · 짧은 유령 feature · kNN k11/p99.5 CV · kNN 코드군별 공간.
- **환경 메모**: 룰엔진 캐시 삭제 → `data/datagen_old/data_cache_backup_20261008/`(24개)로 복원해 둠(사용자 실해역 캐시 8개 그대로). 임시 :8799 내림. 백그라운드 남긴 것 없음.
  브라우저 도구가 localhost 콘솔을 못 열어 **탭 캡처 파일은 없다**(API·node 렌더 검사로 대신, CHANGES §7).

## ⓪-4 2026-10-08 밤 — ML 통합 1 완료 (개발자 A) · 다음은 A2

- **읽을 것**: `docs/datagen/2026-10-08-ml-unify-CHANGES.md`(표·근거 전부) · 실행 `2026-10-08-ml-unify-RUN.md` · feature `2026-10-01-model-features.md` §5.
- **무엇이 됐나**: 위협 엔진 19(+RI_DIST_SLOW 신설 = 20) + 동결 룰베이스 EVENT9 = **29코드**를 XGBoost·kNN(G 정답/R 룰)이 배우고 ds_008 로 채점(`model_compare.json`).
  코드 목록 한 곳 `risk/threats.ml_codes()`. 룰베이스 판정은 `run_rules.py --out-dir rules_<벌>` → `build_ml_table --name` 이 동결 `core/labels` 로 조인(hold 열 포함).
  feature 후보 100개(새 35) · `select_features.py`(전부 넣고 TreeSHAP 거르기) · `audit_thresholds.py`(문턱 출처·분포·sweep) · RI_DIST_BAD 는 Table 1 전체(정박 180 s·변침) ·
  RI_DIST_SLOW(과소 보고, 유실 구분 근거 측정). 콘솔 📊 29코드 + 핵심 feature 표, 🌊·📋 29코드.
- **열린 결정(사용자)**: ① hold 정책 — 룰·버전 R 은 hold 제외, 버전 G 는 포함(제외 수치 나란히). CLAUDE.md 불변 규칙과 닿아 코디네이터 잠정 → **사용자 확정 필요**(CHANGES §6).
  ② "전부 넣고 SHAP" 결과가 손 목록보다 ds_008 에서 나쁘다(G xgb 19코드 평균 84.2→64.8; 배 단위 상수 feature 가 주입 배를 외움). 설정의 selection 은 지시서 산출물로 남겼고
  `train_ml.py --no-selection` 이 손 목록 학습. A2 에서 후보에서 배 단위 상수를 빼거나 벌 교차로 고를 것. ③ RI_DIST_BAD 문턱은 0.5·60·0.5 유지(갈림 구간 안), 비율 0.3 은 A2 후보.
- **A2 로 넘길 것**: `2026-10-08-retrain-spec-A2.md` — ds_009~011 적재 뒤 5벌 표·valid 조정·ds_011 1회 채점·90 미만 이유. 지금 29코드 ds_008 F1 (룰/G xgb/G kNN) 중 85 미만: SLOT_RESELECT(SHAP 0.5·손 73.9),
  SLOT_SYNC_OFFSET_DIST(1.4·손 96.9), RI_DIST_BAD(58·손 89), SPOOF_CLONE 44, SPOOF_TELEPORT 0.7(kNN 78), CH_ALTERNATION_FAIL 1.4(손 53), SPOOF_STATIC_DATA 48, TIMEOUT_DIST_BAD 54, RI_DIST_SLOW 55/룰 29,
  RI_INTERVAL_BAD 12, INTRUSION_OFFENSE 0, FATDMA_INTRUSION 1(룰 0 — 동결 룰은 Msg 20 offset 을 절대 슬롯으로 봄). 원인 후보는 CHANGES §5·§7.
- **환경 메모**: 룰엔진이 `src/aisint/data_cache/*.parquet` 를 실행마다 지운다(git 추적 16개는 백업에서 되돌려 둠). 룰베이스 한 벌 28분·16 GB. ds_007·008 룰 산출은 `output/datagen/rules_ds007|008/`(git 제외).
  실해역 표는 100 feature 로 다시 만들었고(룰베이스 9코드 없음) 예측·위험 해역 표도 갱신. 임시 콘솔 :8799 는 내렸다. 백그라운드에 남긴 것 없음.

## ⓪-3 2026-09-29 저녁 — 내일 검토할 것 (최신)

**사용자 결정 (9/29 오후)**: ASM Msg 7 제거는 보류 · 선박 슬롯 충돌은 고친다 · Msg 16 반응은 기존 보고 주기 그대로 Msg 2 ·
사칭·무허가 주체는 **roster 에 없는 새 선박 MMSI**, (a) 사칭 = 선박처럼 위치 보고 / 무허가 = 기지국 제어 메시지, 복제·순간이동만
진짜 배 MMSI 예외 · GUI 확인·merge·학습은 나중에 · "계속 진행하고 내일 검토".

**진행 중 (오케스트레이션)**
| 과제 | 담당 | 지시서 | 상태 |
|---|---|---|---|
| ③ 선박 슬롯 충돌 결함 (정상 선박이 FATDMA 자리 1,118건/일 · 10 km 안 같은 슬롯 · 같은 순간 양 채널 153쌍 · 유령 선박 heading 76/초 42 상수 · 응답용 Msg 4/11 accuracy/EPFD 0) | 개발자 B | 생성기 `docs/refactor/2026-09-29-vessel-slot-conflicts.md` (b17b4d7) | 원인 규명 완료 → 수정 중. 산출 ds_005c |
| ④ ml_all Msg 2 지원 (적재·룰엔진·엑셀, 골든 테스트 불변) | 개발자 A | `docs/datagen/2026-09-29-msg2-support.md` (da0784e) | 작업 중 (parse_by_type·schema·verify_load 수정 중) |
| ④ 생성기 Msg 16 선박 반응 | 개발자 B (③ 뒤) | 생성기 `docs/refactor/2026-09-29-msg16-assigned-mode.md` (6d21c37) | 사용자가 3번으로 확인. ③ 끝나면 넘김 |
| ⑤ 사칭·무허가 설계 | 사용자 ↔ 코디네이터 | Notion `미결정 사항/사칭·무허가 시나리오 초안` (2차, ❓1~20 에 **임시 권장안** 채움) + 생성기 `docs/refactor/2026-09-29-spoof-unauth-design.md` (a8ff2ca, 초안) | **내일 사용자가 임시 결정 표를 확인·수정** → 지시서로 굳혀 개발자 B |

**③ 완료 (개발자 B, 커밋 a3e742e) — 코디네이터 독립 검증 (ds_005b → ds_005c)**
- (a) 정상 선박이 FATDMA 예약 자리에 송신: 1,200 → **0** · (b) 정상끼리 같은 슬롯 30 km 안 845·밖 673 → **0·0** · (c) 같은 MMSI 같은 시각
  두 채널 153 → **0** · (d) 유령 heading 1종·초 1종 → 272종·60종 · (e) 응답용 Msg 4/11 accuracy/EPFD (0,0) 4,946건 → (1,GPS) 4,908건.
- 원인은 슬롯 대장 규율: 임자 확인 없는 release·덮어쓰기 occupy·빈 후보 폴백·hold 만료 한 프레임 앞섬 + 위반 주입이 정한 자리가 소유
  슬롯으로 굳어 무라벨 침범. 수정 후 **예약 자리·남의 자리에 앉아 있는 모든 프레임에 라벨**(코디네이터 규칙, 물리적 사실 반영) →
  SLOT_INTRUSION_FATDMA 217→2,712, SLOT_INTRUSION_VESSEL 897→5,859 (둘 다 얇은 라벨이었음). 나머지 라벨 전부 ±3.3% 안.
- `mvnw test` 99개 통과, 같은 시드 바이트 재현. 상세: 생성기 `CHANGES.md` "2단계 ③". 엑셀 `output/datagen/xlsx/ds_005c.xlsx` 생성.
- 미결정 사항 B5(같은 순간 양 채널)도 이걸로 해결.

**④ ml_all 완료 (개발자 A, 커밋 dad8657·bb9846f·a6f3e82)** — Msg 2 를 적재기·룰엔진·위협엔진·학습표·verify·엑셀이 Msg 1 과 같은
SOTDMA 로. 실해역 DB 엔 `ais_msg_2` 가 없어 모든 로드 SQL 을 `to_regclass` 존재 분기로(실해역 SQL 문자 그대로 불변). `LOGIC_VERSION`
12→13. 검증: ds_005b 임시 DB 적재 100% 일치, Msg 2 100행 시험, 실해역 재계산이 v12 캐시와 완전 일치. ⚠ **골든 테스트 본체는 mac 에서
1회 실행 필요**(동결본 venv 가 mac 에만 있음). 상세: `docs/datagen/2026-09-29-msg2-CHANGES.md`.
⚠ 코디네이터가 ds_005 창으로 룰엔진 회귀 확인을 하려 했으나 **datagen DB(Rancher Desktop)가 내려가 있어 못 했다** — 내일 Rancher
Desktop 켠 뒤 `run_rules.py --since 2020-03-09 --until 2020-03-11` 로 이벤트 586,329·위반 61,493 과 같은지 확인할 것.

**④ 생성기 진행 중 (개발자 B, dispatch ctx_a4a07a6afc77)** — Msg 16 선박 반응(자리·주기 그대로, 종류만 Msg 2, 4~7프레임 + timeout
동기화, 만료 시 ITDMA 재진입). 산출 ds_006(DB 미적재). 지시서 `docs/refactor/2026-09-29-msg16-assigned-mode.md`.

**④ 생성기 1차 완료 → 코디네이터 검증에서 결함 3건 → 후속 작업 중 (개발자 B, ctx_342dc7bfec26)**
- 1차(커밋 f28908f, ds_006): 통과 — Msg 16 없는 Msg 2 = 0, 만료 시 ITDMA 재진입 537/537, ③ 보장 유지, 첫 Msg 2 전 Msg 1 ≤ 1발(1건 예외).
- 결함: (1) Msg 16 728건 중 166건은 대상 배가 위치 보고를 안 내는 배(154건은 직전 2분에도 0발) — **대상 선별이 '방송 중'을 안 봄**.
  (2) Msg 2 연속 구간 8분 초과 43척(최대 212분, 재수신 없음) — **만료가 안 되는 경로 존재**. (3) 첫 Msg 2 슬롯이 직전 Msg 1 슬롯에
  없는 113/547 — 원인 분류 필요. 후속 지시서는 task_ffcb508b34ca 의 spec(위 세 가지 + check_ds 항목). ds_006 은 재생성 예정.

**④ 생성기 완료 (개발자 B, 커밋 f28908f + 후속 c8d25e3) — 코디네이터 독립 재검증 (ds_006 재생성본, 22:30)**
- Msg 16 655건 / Msg 2 22,820행 / Msg 16 없는 Msg 2 = **0** / Msg 16 뒤 9분 안 Msg 2 시작 641, 미반응 14(직전에 정상 보고하다가 직후 공백에
  들어간 배 — 개발자 분류 7건과 측정 방식 차이) / 첫 Msg 2 전 Msg 1 0~1발(예외 3건은 SLOT_FLOOD 주입 배) / **Msg 2 구간 8분 초과(재수신 없이) 0**,
  최장 11.5분(재수신 연장) / 만료 직전 ITDMA 재진입 606/614 / ③ 보장(FATDMA 자리 0·30 km 안 같은 슬롯 0·같은 시각 양 채널 0) 유지 / 테스트 113개 통과.
- 후속에서 고친 것: 대상 선별을 '직전 프레임에 실제 송신한 배'로, 만료를 벽시계 기준(발효+N, 창 지난 명령 lapse, 재편성 시 새 슬롯 timeout = 남은 지속)으로,
  같은 프레임 두 Msg 16 이 앞 명령을 지우던 결함. '첫 Msg 2 슬롯 ≠ 직전 슬롯' 113건은 전수 분류 결과 결함 아님(CHANGES '2단계 ④ 후속' §3 표).
- 남은 것: ds_006 **DB 미적재**(Rancher Desktop 내려가 있음) → 내일 적재·룰엔진(Msg 2 포함, LOGIC_VERSION 13)·엑셀 확인. 엑셀 `ds_006.xlsx` 는 생성해 둠.

**내일 볼 것 (순서 권장)**
1. Notion 사칭 초안의 "임시 결정" 표 ❓1~❓20 — 고칠 것만 고치기.
2. ③ 결과: 생성기 `CHANGES.md` "2단계 ③" 절 + 코디네이터 독립 검증 수치(아래에 추가 예정).
3. ④ ml_all: `docs/datagen/2026-09-29-msg2-CHANGES.md` + 골든 테스트 결과.
4. 엑셀: `output/datagen/xlsx/ds_005b.xlsx` 맨 앞 `열설명` 시트. ds_005c 엑셀은 ③ 뒤 생성.

**노션 정리 완료**: `미결정 사항`·`B 생성기 — 메시지별 이슈` 에서 해결된 항목 취소선(B1·B2·A5 폐기·1단계 결함 일괄), 미해결로 남긴 것: B5(형태 바뀜, ③ 에 포함), 유령 선박 상수(③), 응답용 Msg 4/11 정확도(③), 선박 ROT/accuracy 고정, ASM Msg 7 인라인.

## ⓪-2 2026-09-29 2단계 진행 (최신)

**결정 (사용자, 2026-09-29).** 선박 TDMA 는 통일하지 않고 결함만 고친다 · Msg 16 선박 반응은 기준을 정한 뒤 구현
(교체·연장, 4~7프레임 + 슬롯 timeout 동기화, 자리 그대로·종류만 Msg 2, 만료 시 ITDMA 재진입, 첫 프레임 단계 거절,
한 배 랜덤, 들린 배만) · 사칭 시나리오는 별도 논의 · GUI 기존 결함은 나중에(Msg 5 이중 스케줄 1건 기록) ·
`FATDMA=observed` 삭제 · 생성 데이터는 부산 해역만(여수 수신소 7·8 제거, site 2 유지, 울산·통영 기지국 유지) ·
ds_006 은 엑셀로 확인 후 재학습 · **완료 전 충분히 시험·검증할 것**(기억에 저장).

**① 완료 — 개발자 B, 커밋 7개** (`4a1328b`~`56ca657`): 여수 비활성화(`RX_SITES` 기본 1,2), observed 모드 삭제,
검증 중 결함 4건 수정(Msg 5 응답 프레임 오프셋·창 +150, **ITDMA 유지 선박의 발화 시각이 선언 슬롯과 어긋나던 것**,
예고 슬롯 예약 채널). ds_005b(SEED 1788767285, EPOCH 2020-03-11) 생성, DB 미적재.
코디네이터 독립 검증: 1,611,402행, site {1: 1,267,276, 2: 344,126}, Msg 20 선언 11슬롯·timeout 순환 정상,
Msg 4/11 UTC = VSI, 정상 행의 슬롯↔시각 어긋남 **0** (ds_004 는 1,790), 같은 (mmsi,frame,ch,slot) 중복 0,
질의 16,761건 전부 같은 채널 응답, `mvnw test` 통과. 엑셀 `output/datagen/xlsx/ds_005b.xlsx` 생성.

**③ 분석 결과 — 선박 슬롯 충돌 (ds_005 기준, 리팩터링 전 ds_004 도 같은 비율)**: 같은 (프레임,채널,슬롯) 2국 이상
25,952건 중 22,665건은 위반 주입(SLOT_FLOOD·RI_TOO_FAST·SLOT_SYNC_OFFSET). **정상 행만 3,287건**, 그중
(a) 정상 선박이 기지국 FATDMA 자리에 송신 1,118건/일 — `reserveInto`·`isFree` 는 예약을 빼는데도 발생. 예:
440018750 이 00:33·00:35 프레임 슬롯 1854 ch A(통영 DLM)와 00:36 슬롯 362(부산 DLM)에 Msg 1. 재선택 경로 어딘가가
예약을 안 보거나 채널 플래그가 뒤집힌 것으로 의심. (b) 정상 선박끼리 2,200건, 거리 중앙값 13 km, 42% 가 10 km 안 —
SOTDMA 후보 선택이 점유 슬롯을 피하지 못함(`ledger.claim` 은 선택 뒤에 실패만 셈). 둘 다 개발자 B 과제 후보.

**④ Msg 16 지시서 초안**: 생성기 `docs/refactor/2026-09-29-msg16-assigned-mode.md` — 사용자 확인 대기.
**⑤ 사칭 시나리오 초안**: Notion `미결정 사항/사칭·무허가 시나리오 초안` — 논의 대기.

## ⓪ 2026-09-28 생성기 로직 통일 1단계 — 내일 검토할 것 (최신)

**무엇을 했나.** 생성기(integrity_msg_generator)의 헤드리스 배치가 GUI 판단 로직을 다시
써서 틀렸던 것(Msg 20 예약 선언 1,272~3,329슬롯, timeout 항상 7, 수신국 수 0, Msg 15 형식,
Msg 10 응답 종류, 벽시계 유입, Msg 16 미송신, 22/23 매 프레임)을 **GUI 로직 하나로 통일**했다.
개발자 B 가 브랜치 `refactor/shared-control-logic` 에 커밋 7개로 작업했고, ds_005 를 만들었다.

| 무엇 | 어디 |
|---|---|
| 지시서 (결정·범위·트리거·응답 규칙·완료 조건) | 생성기 `docs/refactor/2026-09-28-shared-control-logic.md` |
| **변경 정리 (검토자용, 파일:줄)** | 생성기 `docs/refactor/2026-09-28-CHANGES.md` ← 이것부터 읽을 것 |
| 메시지별 이슈 분석 + 결정 기록 | Notion `사내 프로젝트/(무결성)/미결정 사항/B 생성기 — 메시지별 이슈` |
| 사칭 시나리오 재설계 (별도 단계로 미룸) | Notion `미결정 사항` B8 |

**코디네이터가 확인한 것 (2026-09-28 저녁).**
- 생성기 테스트 전부 통과(`mvnw test`), 리팩터링 전 GUI 페이로드 기준값 20건을 공용 클래스가
  바이트 단위로 재현.
- ds_005 를 pyais 로 독립 디코드: Msg 20 국·채널당 선언 슬롯 = **11** (ds_004 는 1,272~3,329),
  timeout 프레임마다 7→6→…→0, Msg 15 는 선박에 3+5 / 기지국에 4 요청, Msg 10 에 기지국은
  Msg 4 로 응답, Msg 4/11 연도 전부 2020, 기지국 같은 자리 중복 0, 트리거 건수 설정 ±20% 안.
- **ml_all 을 고치지 않고** ds_005 → TXT → `ais_datagen_s1` 적재 → `verify_load` 100% 일치
  (AIS 566,642 · ASM 288,618). 엑셀(`manifest_to_xlsx.py`)도 그대로 읽힘.
- 룰엔진 `run_rules.py --since "2020-03-09 09:00" --until "2020-03-10 09:00"` 을 `--no-fatdma`
  **없이** 실행 → 결과는 아래 "룰엔진 메모리" 줄.
- 엑셀에 AIS comm state 열 추가 (`ais_cs_*`: sync·timeout·sub_message 뜻과 값, ITDMA
  increment·slots·keep, 출처 nmea/manifest) 와 Msg 15/16/20/22/23 페이로드 열(`dec_*`).
  `output/datagen/xlsx/ds_004.xlsx` 를 새 열로 다시 만들어 둠 (415 MB). ds_005 는 아직 안 만듦.

**내일 사용자가 볼 것.**
1. 생성기 `CHANGES.md` §3 — GUI 동작이 바뀐 유일한 지점(Msg 15 응답 Msg 3/5 의 채널을 질의
   채널로 강제, 코디네이터 결정)이 괜찮은지.
2. **GUI 를 켜서 버튼별로 한 번씩** (Msg 16/22/23/15/6/10/12) 눌러 보기 — 워커는 Swing 환경이
   없어 이 확인을 못 했다. 특히 Quartz JobDataMap 에 `PlannedTx` 를 싣는 경로.
3. ds_005 엑셀 — `./venv/Scripts/python.exe scripts/datagen/manifest_to_xlsx.py ds_005`
   (전체는 30분·400MB. 먼저 `--mmsi 4403102 4403103 4400103` 로 기지국만 보는 것을 권장).
4. `CHANGES.md` §9 의 남은 문제: 위치 보고 장부 충돌 24,923건(리팩터링 전 26,005건, 선박
   TDMA = 2단계), 사칭 Msg 4/20 timeout 상수 7, GUI 원장의 채널 무시.
5. 브랜치를 `feat/data-gen` 에 합칠지. 합치기 전에는 GUI 확인(2)이 먼저다.

**2단계 후보.** 선박 TDMA(Msg 1/3 슬롯 선택·ITDMA)와 Msg 16 에 대한 선박 할당 모드·Msg 2,
사칭 시나리오 재설계, `FATDMA=observed` 재현.

**환경 메모.** ds_005 는 `ais_datagen_s1` 에 ds_004 와 함께 있다(날짜 겹치지 않음, 03-09 09:00
KST ~). 옛 벌별 TXT 폴더(`data/datagen/ds_003`, `ds_004`)가 적재기의 고아 폴더 검사에 걸려
`data/datagen_old/` 로 옮겨 두었다(삭제 안 함). `src/aisint/data_cache/*.parquet` 24개는
`data/datagen_old/data_cache_backup_20260928/` 에 백업(룰엔진이 캐시를 지우는 버릇 때문).

룰엔진 메모리: **통과.** `--since 2020-03-09 --until 2020-03-11` (ds_005 하루, KST) 을 FATDMA 켠 채 완주 — df 566,642 · events 586,329 · 위반 메시지 61,493 (10.85%), 파이썬 최대 17.8 GB. ds_004 는 같은 조건에서 26 GB 를 넘어 죽었다(Msg 20 선언 펼치기). 17.8 GB 는 enrich 단계의 기존 사용량이라 Msg 20 몫은 사라졌다. ⚠ `--since/--until` 에 공백·콜론이 들어가면 캐시 파일명이 깨져 죽는다 — 날짜만 줄 것. ⚠ 룰엔진이 `src/aisint/data_cache/*.parquet` 를 실행마다 전부 지운다 — 백업에서 되돌려 놓았다.

## ⓪ 2026-08-26 라벨 수리 (최신)

발표 ③의 진단을 처방으로 옮겼다 — **오탐의 몸통은 위반 코드끼리의 오염**
(홍수 선박이 스푸핑·타임아웃·RI 를, 유령 선단이 스푸핑·육지를 헛짚게 함).
`engines/threat/rules.py` 를 수리했고(오염 제거 순서 + RESELECT 재작성 +
신규 `RI_DIST_BAD`, 총 12코드), 라벨 정밀도가 GHOST 100 · STATIC 95 · SYNC 99 ·
RESELECT 87 · RI 94 · ON_LAND 75 · SPOOF 74% 가 됐다. 근거·수치 전부 RESULTS §13.

- `build_ml_table.py`: `LABEL_EXCLUDE` += RI_TOO_FAST · SLOT_NUM_OFFSET_SYNC
  (동결 룰베이스 라벨이 생성 데이터에서 못 씀 — 같은 기준은 threat 코드가 맡는다).
  sync feature 를 time-out {2,4,6} 행으로 한정 + 신규 feature 4개.
- ⚠ feature 를 바꾸면 `output/datagen/ml_features.json` 을 지우고 tune_ml 을
  돌려야 한다 — 있으면 그 목록을 재사용해 새 feature 가 무시된다.
- ⚠ 골든 테스트: **판정 해시는 동일**하나 동결본(`ais_integrity_loop`) kNN 이
  v10(2026-08-21 재학습)이라 model_version 메타만 어긋난다. 동결본이 움직인
  것이므로 확인 필요 — 통합본 잘못이 아니다.
- **재학습 결과(§13-6): 10개 모델 전부 valid F1 0.92~1.00, test 도 이전 확인.**
  SPOOF 에서 룰이 못 본 정답 161건을 ML 이 집었다(오탐 7). 더 컸던 발견은
  §13-5 — **위협용 feature 21열이 위치 정합 결함으로 전부 엉뚱한 행에 붙어
  있었다**(키 조인으로 수리). 발표 ②·③의 수치·진단은 이 수리 전 것이라
  **발표 갱신이 필요하다.**
> **이 문서만 읽으면 바로 이어갈 수 있게** 정리했다.
> 순서: ① 지금 상태 → ② 바로 이어갈 곳 → ③ 명령 지도 → ④ 함정 → ⑤ 결정된 것·미결

배경과 근거는 [`DESIGN.md`](DESIGN.md)(설계 정본) · [`RESULTS.md`](RESULTS.md)(측정값).
ASM 표준 근거는 Obsidian `해양/정리/구현/MITDMA 구현 설계.md` — 조항까지 추적돼 있다.

---

## ① 지금 상태

두 저장소가 각자 브랜치에 있다. **아직 main 에 안 올렸다.**

| 저장소 | 브랜치 | HEAD |
|---|---|---|
| `~/dev/ais_integrity` | `docs/datagen-pipeline` | ASM: 적재기→엔진→ML 완료 |
| `~/dev/integrity_msg_generator_datagen` | `feat/data-gen` | `3ad21b8` (주입 3건 수정) |

### 완료 — AIS 트랙 (RESULTS.md 에 수치 전부)

```
생성기 결함 6건 수정 + verify.py 회귀 검사
manifest → TXT → 새 DB 적재 (DB 전 행이 정답지와 100% 일치)
threat 엔진 11코드 — 7개가 검출 70% · 정밀 50% 기준 통과
ML 학습·채점 — 룰을 넘은 코드는 SLOT_RESELECT_OUT_OF_SI 하나뿐
실해역 989,129행 적용 — 미분류의 64% 를 집어 과검출 (일반화 실패)
Unknown 게이트 → DBSCAN — 룰이 0건 잡은 코드를 군집으로 되찾았다 ★
```

### 완료 — ASM 생성기 (2026-08-24 오전)

`generator/src/main/java/com/all4land/generator/asm/` 6개 + 시험 25개.

```
MitdmaCommState   38비트 코덱 · 누적 참조 · 주기 방송 모드 · 규격 상수
MitdmaChain       체인 · 슬라이딩 윈도우 · 침묵시간 · 50슬롯 예산
AsmMessages       Msg 1·3·5·7 인코더 · !ABADM 문장 (XOR)
AsmSlotSelector   선택 규칙 1~5 · RATDMA p-persistent
AsmViolation      위배 기준 6종과 주입
AsmTraffic        프레임별 체인 계획
```

`ASM=1` 로 돌리면 데이터가 나온다. `verify.py` 전 항목 통과.

```
ASM 10,779행   Msg 1:5,673 · 3:3,060 · 5:606 · 7:1,440 · 체인 1,736개
CHAIN_OVERSIZE 1,380 · QUIET_TIME_BAD 1,145 · SLOT_INTRUSION_AIS 996
PREDICT_MISMATCH 906 · BUDGET_EXCEEDED 488 · INCREMENT_BAD 289
```

---

## ② 지금 상태 — ASM 트랙은 생성기→적재기→엔진→ML 이 다 이어졌다

```
생성기    ASM 코덱·체인·위반 6종 (+ Data count·주입 3건 수정 = 결함 4건 잡음)
적재기    !ABADM 분기 · asm_messages + asm_msg_1·3·5·7 · verify_load 대조
엔진      engines/asm/ 6종 — 다섯이 기준 통과, 정밀도 넷이 100% (RESULTS §11)
ML        asm_ml_table 25 feature — INTRUSION 에서 룰 33.9% → ML 70.7% (§11-5)
```

실행용 DB `ais_datagen_s1` 에는 `fix_v5`(AIS 벤치) + `asm_v6` 이 있다.
**asm_v1~v5 는 결함 벌** — v4 이하는 Data count 과다, v5 는 주입 3건이 관측
불가능한 라벨을 만든다. DB 에서 뺐고 manifest 만 생성기 `out/` 에 남아 있다.

### 다음 후보 (우선순위 논의 필요)

1. **ASM 위반의 로스터 배정을 넓힌다** — QUIET 1척·MISMATCH 3척뿐이라 MMSI
   분할 뒤 valid/test 에 양성이 없어 ML 학습이 안 된다 (§11-5 📌)
2. **AIS 쪽 미결**이 그대로 남아 있다 — 룰이 못 잡는 다섯(§8-1)·Msg 20(§8-2)
3. ASM 을 위험군 층(risk/threats.py)에 잇는다 — 위협 매핑은 AsmViolation.Kind.threat()
   에 이미 있다 (MISMATCH→스푸핑, BUDGET→DOS, 나머지→오작동)
4. 여러 벌 쌓기 — 지금 ASM 은 한 벌(10,170행)이다. 채점 신뢰구간이 좁다

## ③ 명령 지도

```bash
# 생성 (ASM 켜기)
cd ~/dev/integrity_msg_generator_datagen
export JAVA_HOME=~/.sdkman/candidates/java/current      # ← 없으면 mvnw 가 죽는다
ASM=1 RUN_ID=asm_v6 SEED=555002 sh ./run.sh roster        # 이름은 그냥 일련번호다
ASM=1 RUN_ID=asm_v6 SEED=555002 sh ./run.sh generate
./verify.py asm_v6                                       # 통과 못 하면 적재 금지
sh ./mvnw -o -q test -Dtest='Mitdma*,Asm*'               # 단위시험 27개

# ASM 벌 적재 — 2026-08-24 에 실제로 쓴 경로
cd ~/dev/ais_integrity
./venv/bin/python scripts/datagen/to_txt.py asm_v6 --out-dir data/datagen_asm
( cd scripts/datagen && AIS_DB_NAME=ais_datagen_s1 ../../venv/bin/python \
    load_ais_raw.py --data-dir ~/dev/ais_integrity/data/datagen_asm )
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/verify_load.py asm_v6

# ASM 판정·채점·ML
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_asm.py
./venv/bin/python scripts/datagen/score_asm.py --runs asm_v6
./venv/bin/python scripts/datagen/build_asm_ml.py
./venv/bin/python scripts/datagen/train_ml.py --table output/datagen/asm_ml_table.parquet --prefix asm_ --min-pos 50
./venv/bin/python scripts/datagen/eval_ml.py  --table output/datagen/asm_ml_table.parquet --prefix asm_

# 적재·판정 (ais_integrity)
scripts/datagen/collect.sh 1 ds 900000                   # 생성→검증→TXT→적재→대조
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_rules.py
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_threat.py
./venv/bin/python scripts/datagen/score_threat.py --runs fix_v5
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/build_ml_table.py
./venv/bin/python scripts/datagen/train_ml.py
./venv/bin/python scripts/datagen/eval_ml.py
./venv/bin/python scripts/datagen/unknown_cluster.py
```

> ⚠ TXT 를 **`data/datagen_asm/` 에 따로** 쓰는 이유 — `data/datagen/` 에는 예전
> `ds_002_*.txt` 48개가 남아 있는데 s1 에는 그 벌이 없다. 거기를 가리키면 ds_002
> 까지 딸려 들어간다. 적재기는 폴더 안의 txt 를 전부 본다.
>
> ⚠ `dbconf` 의 기본 DB 는 `ais_datagen_db` 다. **s1 에 넣으려면 `AIS_DB_NAME` 을
> 반드시 준다** — 안 주면 다른 DB 로 들어간다.

### DB 둘

| 이름 | 무엇 | 왜 |
|---|---|---|
| `ais_datagen_db` | 3벌 · 2,025,004행 · 972MB | 누적 적재가 되는지 확인한 증거. 건드리지 말 것 |
| `ais_datagen_s1` | **2벌 · 1,307,849행** (`fix_v5` + `asm_v6`) | **실행용.** 룰엔진이 200만 행에서 스왑을 친다 — 아직 여유가 있다 |

`asm_v6` 은 2020-02-28~29, `fix_v5` 는 02-12~13 이라 날짜가 겹치지 않는다. ASM 원문은
`asm_messages`(10,170행) + `asm_msg_1·3·5·7` 에 따로 들어가 있다. **asm_v5 는 결함
라벨이라 DB 에서 뺐다**(§11-2) — 대량 삭제는 자식 테이블의 `source_id` 인덱스가
있어야 분 단위로 끝난다(b8d03a2).

접속정보는 `scripts/datagen/dbconf.py` — 환경변수 없이 동작한다. 원격 공용 서버
`192.168.50.9` 이고 다른 프로젝트 DB 와 같은 디스크를 쓴다.

---

## ④ 함정 — 전부 "조용히 지나가는" 것들

이번 세션에 실제로 당한 것만 적는다.

| 함정 | 증상 | 막는 법 |
|---|---|---|
| 체크섬을 `!` 문장만 검사 | VSI 590,017건이 CRC-16 인 채로 반년 | `verify.py` 가 `$`·`!ABADM` 까지 본다 |
| 시퀀스 불일치 | VDM↔VSI 짝의 95.7% 가 남의 값 | `verify.py` "인접 짝 100%" |
| 선박 단위 집계를 벌 넘어 묶기 | `SLOT_SYNC_OFFSET` 72%/36% → 97%/81% | `groupby(mmsi)` 를 `(run_id, mmsi)` 로 |
| 생성기 split 을 그대로 씀 | test 선박 40척·양성 0~4건 | `build_ml_table.restratify()` |
| feature 가 룰과 같은 축 | ML 이 룰의 그림자만 배운다 | 위협용 feature 17개 (§5-1) |
| Msg 20 이 실제 예약의 10배 선언 | `FATDMA_INTRUSION` 45만 건(86%) | **미해결** — §5-2 |
| 부동소수점 결합 순서 | 같은 슬롯인데 시각이 미세하게 달라 큐 동점 처리가 안 먹음 | `(frame*60 + slotSec) - epochBase` 로 통일 |
| `LIKE '%/RUN_%'` | 인덱스를 못 타 200만 행 full scan (36분) | src_file 목록을 먼저 뽑아 `= ANY()` |
| **ASM 이 AIS 의 VSI 를 밀어낸다** | AIS 짝의 47.8%(279,818행)가 남의 RSSI·슬롯을 물음. 행 수는 맞다 | 시퀀스는 **수신기가 올려 보내는 순서**다 — `!AIVDM` 과 `!ABADM` 을 한 큐로 짝짓는다 |
| **ASM Message ID 를 6비트로 읽음** | AIS 는 6비트지만 ASM 은 **4비트** — 값이 4배로 틀어져 "미지원 msg_type" 으로 버려진다 | `(sixbit >> 2) & 0xF` |
| **Data count 가 문장 길이를 그대로 선언** | Msg 1·3 체인 8,733행 전부 헤더 96~144비트만큼 과다. Msg 20 과 같은 종류 | 문장 길이(`capacity`)와 데이터 비트(`dataBits`)를 나눈다 |
| **주입만 하고 방출은 규격 안** | OVERSIZE·BUDGET 검출 0% — 라벨 1,550건이 원리적으로 안 잡히는 양성 | 라벨은 배정이 아니라 **실제 방출한 행동**에서 계산한다 (3ad21b8) |
| **위반 체인이 이웃 규칙을 오염** | 감긴 Block ID·금지대역 si 가 MISMATCH·INTRUSION 을 헛짚게 함 (정밀 75→6%) | 수신기가 못 쓰는 것은 규칙도 안 쓴다 — 깨진 체인 제외·유효 si 만 예고로 (06f96ab) |
| **부모 원문 DELETE 가 안 끝남** | FK 검사가 행마다 자식 24개를 풀스캔 — 15분+ | 자식에 `source_id` 인덱스 (있으면 139초) |

**`pandas` merge 의 Arrow 문자열**도 한 번 물었다 — parquet 에서 온 문자열은
`ArrowStringArray` 라 같은 값이어도 조용히 일부만 붙는다. `_norm_key()` 로 캐스팅한다.

---

## ⑤ 결정된 것 · 미결

### 결정 (인터뷰로 확정, 뒤집지 말 것)

1. **라벨러는 룰베이스.** 정답지는 ML 라벨이 아니라 룰베이스 채점용 답안지다 —
   실측에 옮겼을 때 학습과 운영이 같은 형태여야 하기 때문
2. 룰베이스는 **20개 기준 전부**. 검출률이 100% 가 아니라 잔차가 남고, 그 잔차가
   ML 이 미분류를 집는지 채점할 무대
3. 적재는 **TXT → 기존 로더 → 새 DB**. gateway/kafka 우회
4. **정답지는 DB 에 넣지 않는다** — 룰베이스가 feature 로 읽으면 그 순간 누설
5. ASM 은 **Msg 1·3·5·7**. 0·2·4·6 은 comm state 가 없어 위반을 못 만든다
6. ASM 에도 **VSI 를 붙인다** (실측 ASM 이 없어 우리가 정한다)
7. ASM 위배 기준 **6종**. 3중 공지·채널 일관성·후보 8개 미만은 뺐다 — 유실과
   구분이 안 되거나 관측자가 원리적으로 알 수 없다
8. **동결본 3개는 읽기만.** 적재기는 사본을 떠서 고친다

### 미결 — 다음 주 논의

| # | 무엇 | 왜 중요한가 |
|---|---|---|
| 1 | **룰베이스가 못 잡는 다섯** (RESULTS §8-1) | 라벨러가 0건이면 그만큼이 잘못된 음성 라벨. Java 채점기는 91~100% 를 보고했다 — 둘 중 하나가 틀렸다 |
| 2 | 생성기 Msg 20 수정 (§8-2) | `FATDMA_INTRUSION` 45만 건의 원인 |
| 3 | 정밀도 낮은 threat 규칙 넷을 라벨로 쓸 것인가 (§8-3) | 그대로 쓰면 잘못된 양성 |
| 4 | MMSI 겹침 89% · DB 규모 (§8-5) | ML 이 특정 배를 외울 여지 / 20벌이면 6GB |
| 5 | ASM `SLOT_INTRUSION_AIS` 의 이름 | ASM1/ASM2 는 AIS 와 다른 주파수라 물리적 "침범" 이 아니다. 규격이 금지한 것은 **선택 규칙 위반** — 문서 서술과 규칙 구현이 이 이름을 따라간다 |
| 6 | ASM 규칙이 `data_count` 를 볼 것인가 | 이제 선언과 실제가 맞으므로 "선언 ≠ 실제" 검사를 규칙으로 넣을 수 있다. 넣으면 위배 기준이 6종 → 7종이 된다 — **명세에 없는 것을 늘리는 것이라 결정이 필요하다** |
| 7 | `asm_v5` 이하를 버릴 것인가 | `out/asm_v1~v5` 는 결함 벌이다(v4 이하 Data count·v5 주입 3건). DB 에서는 뺐지만 manifest 가 남아 있어 실수로 쓸 수 있다 |
| 8 | ASM 위반의 로스터 배정 확대 | QUIET 1척·MISMATCH 3척 → MMSI 분할 뒤 valid/test 에 양성 0. ML 학습이 안 된다 (§11-5 📌) |
| 9 | 예산 위반의 라벨 동봉 방침 | 50슬롯 초과는 체인 상한 43을 물리적으로 함의해 BUDGET 체인에 OVERSIZE 라벨을 동봉했다(3ad21b8). 이 다중 라벨 방침을 유지할지 |

### 정리된 것 (이번 세션)

| 무엇 | 어떻게 |
|---|---|
| 적재기가 ASM 을 버리고 AIS 짝을 밀어냄 | 같은 seq 공간 FIFO 로 고침. verify_load 로 0건 확인 |
| 생성기 Data count 과다 선언 | `capacity` / `dataBits` 분리 + 회귀 시험 2개 |
| OVERSIZE·BUDGET·QUIET 이 관측 불가능한 라벨 | 실제 방출 + 행동 기반 라벨 (3ad21b8) → 검출 0%·0%·17% 가 100%·100%·83% 로 |
| ASM 판정 엔진·채점·ML | `engines/asm/` + run/score_asm + build_asm_ml. RESULTS §11 |

---

## ⑥ 이 프로젝트에서 반복해서 확인된 것

- **라벨 정밀도가 ML F1 을 거의 그대로 결정한다.** GHOST_FLEET 100% → F1 1.000,
  TIMEOUT_DIST_BAD 13% → F1 0.313. 모델을 손보기 전에 라벨을 본다
- **룰이 강한 코드에서 ML 은 따라가기만 한다.** ML 이 이긴 곳은 룰이 50.9% 밖에
  못 잡던 `SLOT_RESELECT_OUT_OF_SI` 하나뿐이었다
- **분류기가 못 하는 일을 게이트+군집화가 했다.** 분류기는 룰 라벨을 배우지만,
  거리 게이트는 라벨 없이 "정상에서 얼마나 먼가" 만 본다
- **결함은 대개 조용하다.** 행 수가 맞고 오류도 안 난다. 그래서 검사기가 먼저다
