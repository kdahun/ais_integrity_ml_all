# ML 통합 2 (ds_007~010 학습 · ds_011 평가 · 29코드 F1 ≥ 90) — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-08-retrain-spec-A2.md` · 변경 정리 `docs/datagen/2026-10-08-retrain-CHANGES.md`
- 앞 단계 `2026-10-08-ml-unify-RUN.md`(28→29코드 표·SHAP·문턱 감사) · feature 정의 `2026-10-01-model-features.md`

## 무엇을 하나 (목적부터)

생성 벌 넷(ds_007·008·009·010)으로 XGBoost·kNN 두 버전(G 정답 학습 · R 룰 학습)을 배우고, **한 번도 안 본 벌 ds_011** 로 29코드 × 룰·XGBoost·kNN 을
채점한다. 조정(문턱·k·관문·feature·하이퍼파라미터)은 전부 학습표의 **valid** 로만 하고 ds_011 은 **한 번만** 채점한다 — 횟수는 원장
`output/datagen/eval_scoring_log.jsonl` 에 남고 📊 탭 띠에 "시험지 채점 n회"로 보인다.

"같은 배"는 **항적 가족**이다 — 생성기가 실측 항적 492개를 회전·이동해 합성 배를 만들므로(manifest `track_mmsi`), 같은 항적의
원본·복제본을 학습과 평가에 갈라 두면 외운 것을 맞히는 셈이 된다. `ship_groups.py` 가 가족을 학습쪽(A)·평가쪽(B)으로 결정적으로 나누고
(코디네이터 결정: 평가 가족 60%), 가짜 주체(유령·사칭 송신기 = F)는 벌마다 고유라 그대로 둔다.

모든 명령은 저장소 루트, `PYTHONIOENCODING=utf-8`(`.env.local`). 파이썬은 `.\venv\Scripts\python.exe`.

## 1. 적재 (벌당 약 10분)

```powershell
.\load_datagen.ps1 ds_009 -Force          # 생성기 verify 1건(복귀 점프 뒤 Msg 5 의 묵은 SPOOF_TELEPORT 라벨, ds_008 과 같은 기존 결함·known_bad_labels.json)
.\load_datagen.ps1 ds_010 ds_011          # verify 통과 — 관문 그대로
```

`--rebuild` 는 절대 쓰지 않는다(누적 적재). 정답지 `output/datagen/truth/ds_0xx.parquet` 에 **`track_mmsi`** 가 보존된다(합성 배 행만 값).

## 2. 동결 룰베이스 (벌당 약 28분 · 메모리 18 GB · 순차로만)

```powershell
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-14 09:00" --until "2020-03-15 09:00" --out-dir output\datagen\rules_ds009
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-15 09:00" --until "2020-03-16 09:00" --out-dir output\datagen\rules_ds010
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-16 09:00" --until "2020-03-17 09:00" --out-dir output\datagen\rules_ds011
```

⚠ 룰엔진이 `src/aisint/data_cache/*.parquet` 를 실행마다 지운다 — 돌리기 전에 `data/datagen_old/data_cache_backup_20261008/` 로 복사해 두고 끝나면 되돌린다.

## 3. 배 무리 → 벌별 표 → 학습표 (무리 10초 · 표 벌당 2~3분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\ship_groups.py --unit family --eval-share 0.6        # → output\datagen\ship_groups.json
$G = "output\datagen\ship_groups.json"
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds007 --truth ds_007 --role train --since "2020-03-12 09:00" --until "2020-03-13 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds008 --truth ds_008 --role train --since "2020-03-13 09:00" --until "2020-03-14 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds009 --truth ds_009 --role train --since "2020-03-14 09:00" --until "2020-03-15 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds010 --truth ds_010 --role train --since "2020-03-15 09:00" --until "2020-03-16 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds011 --truth ds_011 --role eval  --since "2020-03-16 09:00" --until "2020-03-17 09:00" --groups $G --keep-groups A,B,F
.\venv\Scripts\python.exe scripts\datagen\merge_ml_tables.py --tables ds007,ds008,ds009,ds010 --name train                          # 학습표 (가족 단위 train/valid)
.\venv\Scripts\python.exe scripts\datagen\merge_ml_tables.py --tables ds007,ds008,ds009,ds010 --name xval --cross-train ds_007,ds_009 --cross-valid ds_008,ds_010   # 벌 교차표
```

- 학습 벌 표는 A+F 만, ds_011 표는 **A·B·F 전부** 넣는다(`--keep-groups A,B,F`) — 정식 채점은 B+F 로 하고, 같은 예측을 전체 배로 집계한 값을
  나란히 둔다(외운 몫 대조, 코디네이터 조건 ③). `compare_models.py` 가 `grp` 열을 보고 자동으로 그렇게 한다.
- 화면에서 볼 것: 정답지 조인 100%, 룰이 본 위치 보고 행 100%, 무리별 배 수, 분할별 배·가족 수, **코드별 양성 배 수(train/valid/eval)**.

## 4. feature 고르기 (약 20분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\select_features.py --table output\datagen\ml_table_train.parquet --xval output\datagen\ml_table_xval.parquet
.\venv\Scripts\python.exe scripts\datagen\select_features.py --table output\datagen\ml_table_train.parquet --xval output\datagen\ml_table_xval.parquet --target rule --no-write
```

손 목록(XGB_PER_CODE)이 기본이고, 후보에서 배 단위 feature(`ml_features.SHIP_LEVEL` 27개 + 학습표에서 잰 상수)를 뺀 나머지를 SHAP 순위로
더해 봐서 **벌 교차표**(train = X 가족 ∩ ds_007+009, valid = Y 가족 ∩ ds_008+010)의 F1 이 +0.5%p 넘게 오를 때만 채택한다.
결과 `output/datagen/feature_selection_G.json`(배 단위 feature 측정표 `ship_level_audit` 포함)과 설정 `ml_features_percode.json` 의 `selection`.
1단계 방식(전부 넣고 거르기)은 `--mode filter` 로 재현.

## 5. 학습 · valid 표 · 조정 (XGB 2분 × 2 · kNN 10분 × 2 · valid 표 5분)

```powershell
$T = "output\datagen\ml_table_train.parquet"
# 최종(4겹 OOF 로 고른 값, CHANGES §3-4): G = spw cap50 + 세 코드 depth4·mcw5(xgb_params_G.json) · R = depth4·mcw5 · 둘 다 --refit-all(전 가족 재학습, 라운드 = 1차 모델 트리 수 — CHANGES §3-5-0)
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target truth --table $T --spw cap:50 --params-json output\datagen\xgb_params_G.json --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target rule  --table $T --max-depth 4 --min-child-weight 5 --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --table $T --metric cosine --refit-all      # §3-4 채택: k7 · cosine · 관문 p99
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --table $T --metric cosine --refit-all
.\venv\Scripts\python.exe scripts\datagen\valid_report.py --round 3 --note "최종"
```

조정 가능 항목(각 근거는 CHANGES §3): `train_ml.py --max-depth/--eta/--min-child-weight/--subsample/--colsample/--spw/--params-json(코드별)`,
`train_knn.py --k/--metric/--gate-pct`, 위협 엔진 문턱(`engines/threat/rules.py THRESHOLDS`, 근거 있을 때만). 회차마다 `valid_report.py --round n` 으로
표를 남긴다 — ds_011 을 보고 고치지 않는다.

**조정의 판단 기준은 단일 valid 가 아니라 항적 가족 4겹 교차검증**(코디네이터 지시 2026-10-09) — valid 양성 배가 5~15척이라 valid F1 은 잡음이다.

```powershell
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what rule --tag rule                                  # 룰 OOF(참고, 1초)
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what xgb --tag base                                   # XGB 기본 (G+R, 겹당 1~2분)
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what knn --tag base                                   # kNN k7 유클리드 p99
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what knn --tag cos --metric cosine
```

가족 824 를 희귀 라벨부터 md5 순서로 4겹에 배정(`output/datagen/cv/folds.json`, 조합끼리 같은 겹), 겹마다 나머지 3겹(그 안의 train/valid 로 조기 종료·문턱·게이트)으로
학습해 그 겹을 채점 → 코드별 **OOF F1**(네 겹 예측을 모아 계산) + 겹별 평균·표준편차 → `output/datagen/cv/<what>_<tag>.json`. 선택 기준은 OOF F1.

## 6. 최종 채점 ds_011 (한 번) · 거리 공식 비교 · 예측·지도 (채점 3분 · 공식 6종 약 30분 · 지도 5분)

```powershell
Copy-Item output\datagen\model_compare.json output\datagen\_backup_20261008\model_compare_ds008.json      # 기존(ds_008) 보존
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --map-only --eval-table output\datagen\ml_table_ds011.parquet
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --map-only --eval-table output\datagen\ml_table_ds011.parquet
.\venv\Scripts\python.exe scripts\datagen\compare_models.py --train-table $T --eval-table output\datagen\ml_table_ds011.parquet
# 재채점이 불가피할 때(결함 수정 등)는 반드시 사유를 원장에 남긴다 — 1회차 결과는 _backup 에 먼저 복사한다
# .\venv\Scripts\python.exe scripts\datagen\compare_models.py --train-table $T --eval-table output\datagen\ml_table_ds011.parquet --note "사유"
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --fresh                                   # 기본이 ml_table_train · ds_011
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds011.parquet --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds011.parquet --version R
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_011
```

## 6-1. 실해역 (동결 룰베이스 → 29코드 표 → 예측 → 위험 해역 표 · 룰 20분 · 표 2분 · 예측 5분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --real --out-dir output\datagen\rules_real      # .env.local 의 실해역 DB · 캐시 백업/복원은 §2 와 같음
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --real --name real --site 1 --rules-dir output\datagen\rules_real
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet --version R
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset real
```

모델을 다시 학습했으면 실해역 예측·위험 해역 표도 다시 만든다(예측 parquet 은 학습 당시 모델의 결과를 담는다).

## 7. 콘솔 (:8765 는 사용자 · 확인용 임시는 :8799)

```powershell
.\run_console.ps1          # 📊 띠 "학습 ds_007·ds_008·ds_009·ds_010 · 평가 ds_011 · 시험지 채점 1회", F1 칸 아래 "전체배" 집계 · 🌊·📋 데이터 선택에 ds_011
```
