# 0019 — 암기 feature ablation 채택: RI_UNDER_REPORT +0.161

날짜: 2026-08-12 · 커밋: 887e136

## 무엇을

- `src/integrity/features.py`: `FEATURE_EXCLUDE` + `feature_cols_for()` —
  RI_INTERVAL_BAD·RI_UNDER_REPORT 에서 heading·dist_km·sub_message 제거
- 코드별 feature 목록 사용으로 전환: train_model_a(+metrics 에
  feature_cols 기록), build_judge_config(+config 에 코드별 목록 저장),
  judge.py(런타임 코드별 선택), eval_cross_site, tune_model_a,
  sensitivity_judge, analyze_hold, shap_analysis, diagnose_model_a
- 2코드 재학습 + judge_config 재생성

## 왜

모델 A 실사용화(PROGRESS 진행 중 항목). shap_report 의 암기 의심 진단을
실험으로 확정: 과적합형 코드가 규칙과 무관한 feature 로 선박을 암기하는
의존을 끊으면 일반화가 오른다.

## 리뷰 포인트 — 결정 프로토콜과 근거

valid 단독 판단 금지(RI_UNDER_REPORT 38척 사고 전례) — 3단 검증:
1. **MMSI 그룹 5겹 CV** (StratifiedGroupKFold, train+valid, test 봉인):
   INTERVAL 5/5승 평균 +0.008, UNDER 4/5승 평균 +0.049
2. **교차 장소 양방향**: UNDER +0.078/+0.066, INTERVAL +0.015/+0.000
3. **test 1회 확인**: UNDER PR-AUC 0.617→**0.778** (F1 0.622→0.752),
   INTERVAL 0.529→0.527 (잡음 수준 — CV·교차장소 근거로 유지)
판정 층 효과: UNDER recall 0.198→0.522 (precision 0.878).

같이 실험하고 **기각한 것** (기록):
- RI 창 feature(15분 격자 이탈 비율): valid −0.005
- 시드 앙상블(5개 평균): UNDER valid −0.183 (1라운드 수렴 특성상 시드
  편차 큼), INTRUSION −0.021
- INTRUSION_OFFENSE 에 같은 3개 제거: valid −0.061 역효과 → 40개 유지

## 검증

- test_judge 8종 + test_chain_features 27 assert 통과
- train(2코드) → build_judge_config → eval_judge 전체 재실행 성공
- 실험 스크립트는 scratchpad (exp_model_a.py, exp_groupcv.py,
  exp_crosssite_ablation.py) — 채택 로직은 파이프라인에 반영됨
