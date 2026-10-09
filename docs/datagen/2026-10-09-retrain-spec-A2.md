# 코드 재정의 2 — ds_012~014 학습 · ds_015 평가 · 15코드 F1 ≥ 90 · 콘솔 (개발자 A2) — 초안

- 날짜: 2026-10-09. 선행: A1(`2026-10-09-code-redesign-spec-A1.md`)과 B(ds_012~015)가 **둘 다 끝난 뒤** 시작.
- 사용자 지시: "ds_012·13·14 로 학습, ds_015 로 확인. 표출은 이전과 그대로."
- 규약은 `2026-10-08-retrain-spec-A2.md`(어제)와 같다 — 항적 가족 분할·OOF 조정·시험지 1회 채점·원장. 달라지는 것만 적는다.

## 0. 완료 기준

- ds_015 에서 **15코드 × 룰·XGB·kNN × G/R 전부 F1 ≥ 90**. 못 넘는 (코드, 판정기)마다 오답 배·행을 직접 보고 이유 + 필요한 것(어제 §0 둘째 항목 그대로).
- 코드별 F1 이 정식이고, 속성(kind)별 F1 은 참고 표로 같이 낸다.
- ds_015 는 한 번만 채점. 원장 `output/datagen/eval_scoring_log.jsonl` 에 `eval_truth=ds_015` 로 새 계열 시작(`note`: "코드 재정의 2026-10-09 리뷰"). 조정은 ds_012~014 안 가족 4겹 OOF 로만.

## 1. 할 일

### (a) 적재·표
1. `.\load_datagen.ps1 ds_012 ds_013 ds_014 ds_015`(`--rebuild` 금지). 관문 A·B, 벌별 행·기간.
2. `ship_groups.py`: 학습 벌 012~014 ↔ 평가 015, `track_mmsi` 가족, 평가 가족 60%. 벌별·무리별 배 수 표.
3. `build_ml_table.py --groups`(A1 의 15코드·속성·갈래 라벨) → `ml_table_ds012..015`, `merge_ml_tables.py` → `ml_table_train`. 코드별(그리고 kind 별) 양성 배 수 train/valid/eval 표 — 30척 미만은 status.
   **학습은 ds_012~014 만**(옛 ds_007~011 은 라벨 정의가 달라 섞지 않는다 — 회귀 비교용으로만).

### (b) 학습·조정 (OOF 로만)
4. feature: A1 의 손 목록 기본 + SHAP "더하기"(배 상수 제외·벌 교차표, 어제 규약). 이상치 절단 전/후.
5. XGB G/R 15코드, kNN G/R(공통 공간·k7·코사인 — 어제 채택값에서 시작). **kNN 코드별 관문**(Unknown 관문을 코드별 p99 로)을 OOF 로 시험해 채택 여부 결정(어제 SLOT_FLOOD·CH_ALT 원인).
6. 조정 회차 표(바꾼 것·왜·OOF 전후), 세 번 반복해도 안 오르면 원인 분석으로.

### (c) ds_015 채점 (한 번)
7. `compare_models.py --eval-table ds015 --note "..."` → `model_compare.json`(기존은 `_backup_20261009/`). **XGB 전 행 양성/음성 결함 검사**(어제 1회차 결함)를 채점 직후 자동으로: 코드마다 n_pred ∈ {0, 전체} 이면 멈춘다.
8. 90 미만 이유(§0). 거리 공식 비교(`compare_knn_metrics.py --fresh`)도 ds_015 로 한 번.
9. 실해역: A1 룰 결과 위에 `predict_ml.py --real` 로 15코드 ML 예측, `build_risk_map.py`(실해역·ds_015).

### (d) 콘솔 — "표출은 이전과 그대로" (사용자 강조: **기존 기능 전부 그대로 쓸 수 있어야 한다**)
10. 📊 모델 성능 · 📏 거리 공식 비교 · 🌊 위험 해역 · 📋 ML 결과 탭의 **구성·조작·기능은 전부 그대로** 두고 내용만 15코드·속성으로. 없어지는 기능이 있으면 안 된다 —
    📏 거리 공식 6종 비교(ds_015 로 갱신)·macro F1, 🌊 의 층 전부(위반 비율·영향 점수·SNR/RSSI/환경 지수/SNR 잔차/위치 효과·FP/FN)·룰/ML 전환·칸 진하기·배 점·항적·분 단위 창·재생·원인 나누기·PNG/CSV, 📋 의 필터·페이지·CSV, 📊 의 hold 표시·핵심 feature 표.
    끝나면 기존 검사 전부 통과: `tests/datagen_view/risk_render_check.js`·`compare_render_check.js`·`cause_share_check.py`·`minute_vs_hour_check.py`(새 코드 목록으로 갱신해서). 기능별 "전/후 동작 확인" 표를 CHANGES 에. 데이터 선택: **ds_015(평가) · 실해역**. ds_011·ds_008 항목은 코드 체계가 달라 **목록에서 뺀다**(옛 결과 파일은 `_backup_20261009/` 에 보존).
    띠: "학습 ds_012~014 · 평가 ds_015 · 시험지 채점 n회 · 코드 15(2026-10-09 재정의)".
11. 코드 옆에 속성(kind) 필터. `REPORT_RATE_SLOW` 는 갈래별 색(환경성 유실·미상은 위반 색이 아님). 실해역 `SPOOF_BASE_STATION` 은 "대조 불가" 배지. `UNAUTH_CONTROL_MSG` 는 실해역에서도 표시.
12. 캡처 4장 `output/datagen/screenshots/console_r2_*.png`.

### (d-2) A1 이 남긴 열린 것 (A1 CHANGES §5·§8)
12-1. **실해역 `SPOOF_POSITION_RSSI` 418척 문제**: 절대 잔차(A 경로)가 배별 세기 편차(24 h 잔차 중앙값 p5 −13.5 / p95 +11.9 dB, 61% 의 배가 |m| ≥ 4)를 집는다. 실해역에는 **B 경로(자기 중앙값 뺀 1 h 국소)만** 적용하고 A 경로는 생성 벌에만 — 잠정(코디네이터), 콘솔 실해역 표시에 "A 경로 미적용" 배지. 적용 전후 배 수를 CHANGES 에. 사용자 확정 항목으로 NEXT_SESSION 에.
12-2. `export_ml_inputs_xlsx.py`·`export_ml_inputs_plan_xlsx.py` 를 15코드·속성 체계로 고쳐 **최종 모델의 입력 검토표**(`output/datagen/ml_inputs_review_<날짜>.xlsx`: 코드별 설명·룰 판정 방식·코드별 입력 상세(SHAP·gain)·매트릭스)를 다시 뽑는다 — 사용자가 코드별 입력을 다시 리뷰할 자료.
12-4. **SLOT_FLOOD 2 s 경계(개발자 B 발견)**: 공칭 2 s 인 정상 배(SOG > 23 kn)도 SOTDMA 재선택 지터(SI ±10%·NI)로 간격이 1.6~2.4 s 를 오가 "간격 < 2 s 비율 ≥ 0.5" 에 걸린다.
      룰의 간격 경계를 2 s 의 −20%(1.6 s)로 두거나 "공칭 2 s 배는 ±20% 안이면 정상" 으로 — A1 룰(`engines/threat/rules.py` SLOT_FLOOD)을 고치고 ds_012~015 정상 고속 배 오탐 전후를 CHANGES 에. 프레임당 > Rr 30 조건은 그대로.
12-5. ds_012~015 는 **v2 유실 모델**(수신 확률 = 신호 여유 로지스틱, 음영은 RSSI 를 깎는 그늘)로 만들어졌다 — ENV_LOSS 정답 창·REPORT_RATE_SLOW 의 M ≥ 10 dB 관문과 맞는지 ds_012 로 먼저 확인(룰 CONFIRMED 행 중 'WEAK 유실이 낀 간격' 비율이 A1 의 87.6% 에서 얼마로 내려가나).
12-3. 콘솔·지도 예측 parquet 을 15코드로 재예측(`predict_ml.py` ds_015·실해역) — A1 은 29코드 산출을 0 채움으로 두었다.

### (e) 문서
13. `2026-10-09-retrain-CHANGES.md`·`RUN.md`(배 수·회차·최종 ds_015 표·kind 표·90 미만 이유·거리 공식·콘솔·불변). `docs/datagen/NEXT_SESSION.md` 갱신. 어제 결과와의 대조(평균·90 이상 수)는 참고 표로.

## 2. 불변·금지

어제 §2 그대로. ds_015 재채점은 §0 규칙.

## 3. 보고

`worker_done` 은 사용자가 읽는다 — 한국어: (1) 배 수 표 (2) ds_015 15코드 표(90 미만 굵게) + kind 표 (3) 90 미만 이유·필요한 것 (4) 조정 값·근거 (5) 채점 횟수 (6) 캡처 경로 (7) 못 한 것.
