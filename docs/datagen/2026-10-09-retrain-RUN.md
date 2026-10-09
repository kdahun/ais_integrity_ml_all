# 코드 재정의 2 (ds_012~014 학습 · ds_015 평가 · 15코드 F1 ≥ 90 · 콘솔) — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-09-retrain-spec-A2.md` · 변경 정리 `docs/datagen/2026-10-09-retrain-CHANGES.md`
- 앞 단계 `2026-10-09-code-redesign-RUN.md`(A1 — 15코드 룰·feature·표) · 어제 규약 `2026-10-08-retrain-RUN.md`(가족 분할·OOF·시험지 1회)

## 무엇을 하나 (목적부터)

개발자 B 가 새 라벨 체계(`LABEL_SCHEME=2`, 유실 모델 margin)로 만든 생성 벌 넷(ds_012·013·014·015)을 적재하고, **15코드**(2026-10-09 재정의)
XGBoost·kNN 두 버전(G 정답 학습 · R 룰 학습)을 ds_012~014 로 배워 **안 본 벌 ds_015** 로 한 번 채점한다. 조정은 전부 학습표 안
**항적 가족 4겹 OOF** 로만 하고, ds_015 채점 횟수는 원장(`output/datagen/eval_scoring_log.jsonl`, `eval_truth=ds_015` 새 계열)에 남는다.
옛 ds_007~011 은 라벨 정의가 달라 **섞지 않는다**(회귀 비교용으로만).

모든 명령은 저장소 루트, 파이썬은 `.\venv\Scripts\python.exe`, 설정은 `.env.local`(README "설정").

## 1. 적재 (벌당 약 10분 — verify 1 + TXT 2 + 적재 4 + 대조 2) — 2026-10-09 실측: 4벌 40분

```powershell
.\load_datagen.ps1 ds_012 ds_013 ds_014 ds_015 -Force
```

`-Force` 인 이유: 생성기 `verify.py` 의 "국마다 70% 이상 |잔차| ≥ 4 dB" 1건이 네 벌 모두 실패한다 — B 가 CHANGES 에 기록한 **기존 결함**
(C2 순간이동 **복귀 점프 행**과 그 뒤 Msg 5, 벌당 34~70행, `out/ds_01x.known_bad_labels.json`)이고 ds_008·ds_009 선례(코디네이터 "시드 유지·코드
불변·기록만")와 같다. `--rebuild` 는 절대 쓰지 않는다. 정답지 `output/datagen/truth/ds_01x.parquet` 에 `track_mmsi` 와 새 라벨 7종 문자열이 보존된다.

## 2. 동결 룰베이스 (벌당 28~50분 · 메모리 18 GB · 순차로만, 다른 작업과 겹치면 50분) — 참고 열(`y_rule__<EVENT9>`·`hold_*`)

표를 먼저 만들고(`--rules-dir none`) 룰베이스가 끝난 뒤 참고 열만 붙여도 된다 — `scripts/datagen/attach_rules.py <표이름> <rules 폴더>`(= `build_ml_table.attach_rulebase` 호출). 2026-10-09 는 그렇게 했다(학습·채점은 참고 열과 무관).

```powershell
Copy-Item src\aisint\data_cache\*.parquet data\datagen_old\data_cache_backup_20261009\     # 룰엔진이 캐시를 지운다 — 먼저 백업
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-17 09:00" --until "2020-03-18 09:00" --out-dir output\datagen\rules_ds012
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-18 09:00" --until "2020-03-19 09:00" --out-dir output\datagen\rules_ds013
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-19 09:00" --until "2020-03-20 09:00" --out-dir output\datagen\rules_ds014
.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-20 09:00" --until "2020-03-21 09:00" --out-dir output\datagen\rules_ds015
Copy-Item data\datagen_old\data_cache_backup_20261009\*.parquet src\aisint\data_cache\                      # 끝나면 되돌린다
```

15코드 체계에서 동결 룰베이스 9코드는 **학습 목표가 아니다**(A1). 표에 참고 열로만 붙는다 — 📊 탭의 hold 표시 기능을 그대로 두기 위해 돌린다.
벌 구간(KST): ds_012 03-17 09:00~03-18 09:00 · ds_013 03-18~03-19 · ds_014 03-19~03-20 · ds_015 03-20~03-21 (생성기 EPOCH_BASE 는 UTC 00:00).

## 3. 배 무리 → 벌별 표 → 학습표 · 교차표 (무리 10초 · 표 벌당 5분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\ship_groups.py --train ds_012,ds_013,ds_014 --eval ds_015 --unit family --eval-share 0.6
$G = "output\datagen\ship_groups.json"
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds012 --truth ds_012 --role train --since "2020-03-17 09:00" --until "2020-03-18 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds013 --truth ds_013 --role train --since "2020-03-18 09:00" --until "2020-03-19 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds014 --truth ds_014 --role train --since "2020-03-19 09:00" --until "2020-03-20 09:00" --groups $G
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds015 --truth ds_015 --role eval  --since "2020-03-20 09:00" --until "2020-03-21 09:00" --groups $G --keep-groups A,B,F
.\venv\Scripts\python.exe scripts\datagen\merge_ml_tables.py --tables ds012,ds013,ds014 --name train
.\venv\Scripts\python.exe scripts\datagen\merge_ml_tables.py --tables ds012,ds013,ds014 --name xval --cross-train ds_012,ds_013 --cross-valid ds_014
```

- 학습 벌 표는 A+F, ds_015 표는 A·B·F 전부(`--keep-groups A,B,F`) — 정식 채점은 B+F, 같은 예측을 전체 배로 집계한 값을 나란히(어제 조건 ③).
- 표에 `y_truth__<15코드>` + `truth_<속성>` + ENV_LOSS 정답 창(manifest WEAK 유실) + `y_rule__<15코드>` + `rule_<속성>` + `code_primary` + 동결 룰베이스 참고 열.
- 화면에서 볼 것: 정답지 조인 100%, 무리별 배 수, **코드별 양성 배 수(train/valid/eval)** — 30척 미만은 status.

## 4. (d-2) 12-5 유실 모델 확인 · 12-4 SLOT_FLOOD 경계 전후 (표가 생긴 뒤, DB 없이)

```powershell
.\venv\Scripts\python.exe scripts\datagen\score_threat.py --table ml_table_ds012 --out output\datagen\score_threat_ds012.json
```

CHANGES §1-5: 룰 CONFIRMED 행 중 'WEAK 유실이 낀 간격'(`truth_env_loss_n > 0`) 비율 — A1 의 옛 벌 87.6% 와 대조.
SLOT_FLOOD 2 s → 1.6 s 경계(룰 `flood_dt_tol`)는 표를 만들 때 이미 적용됐다 — 전후는 `tests` 없이 캐시 표로 쟀다(CHANGES §1-6).

## 5. feature 고르기 (약 20분) — 손 목록 기본 + SHAP 더하기(배 단위 제외 · 벌 교차표 판단)

```powershell
.\venv\Scripts\python.exe scripts\datagen\select_features.py --table output\datagen\ml_table_train.parquet --xval output\datagen\ml_table_xval.parquet
.\venv\Scripts\python.exe scripts\datagen\select_features.py --table output\datagen\ml_table_train.parquet --xval output\datagen\ml_table_xval.parquet --target rule --no-write
```

## 6. 조정 — 가족 4겹 OOF (`cv_eval.py` → `cv_compare.py`) · 회차마다 `valid_report.py --round n`

```powershell
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what rule --tag rule
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what xgb --tag base
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what xgb --tag spw50 --spw cap:50
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what knn --tag cos --metric cosine                 # 어제 채택값(k7·코사인·p99)에서 시작
.\venv\Scripts\python.exe scripts\datagen\cv_eval.py --what knn --tag cos_cg --metric cosine --code-gate  # 코드별 관문(지시서 (b)-5)
.\venv\Scripts\python.exe scripts\datagen\cv_compare.py --what xgb --md
.\venv\Scripts\python.exe scripts\datagen\cv_compare.py --what knn --md
```

kNN **코드별 관문**(`--code-gate`): 코드 c 의 양성은 `p_c ≥ 임계 & 평균 거리 ≤ 관문_c`, 관문_c = max(공통 p99, valid 그 코드 양성 행 거리 p99).
엔진 본체는 그대로이고 `train_knn.apply_code_gate` 후처리다(gate.json `per_code`). 채택은 OOF 로만.

## 7. 최종 학습 (전 가족 재학습) · valid 표 · ds_015 채점 (한 번)

```powershell
$T = "output\datagen\ml_table_train.parquet"
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target truth --table $T --max-depth 4 --min-child-weight 5 --params-json output\datagen\xgb_params_G.json --refit-all   # 채택(CHANGES §3-1): d4m5 전역 + CH_ALTERNATION_FAIL 예외
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target rule  --table $T --max-depth 4 --min-child-weight 5 --params-json output\datagen\xgb_params_R.json --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --table $T --metric cosine --code-gate --refit-all   # 채택(§3-2): 코사인 k7 p99 + 코드별 관문
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --table $T --metric cosine --code-gate --refit-all
.\venv\Scripts\python.exe scripts\datagen\valid_report.py --round 2 --note "최종"            # 1회차(--no-knn)는 XGB 결함 확인용
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --map-only --eval-table output\datagen\ml_table_ds015.parquet
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --map-only --eval-table output\datagen\ml_table_ds015.parquet
.\venv\Scripts\python.exe scripts\datagen\compare_models.py --train-table $T --eval-table output\datagen\ml_table_ds015.parquet --note "코드 재정의 2026-10-09 리뷰"
```

`compare_models.py` 는 채점 직후 **XGB·kNN 결함 검사**(어제 1회차 결함: 코드마다 n_pred ∈ {0, 전체})에 걸리면 원장에 적지 않고 멈춘다.
옛 결과(`model_compare.json`·`pred_*`·`risk_map_*`·`knn_metric_compare.json`·모델·홈)는 `output/datagen/_backup_20261009/` 에 있다.

## 8. 거리 공식 비교 · 예측 · 지도용 표 · 실해역

```powershell
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --fresh --eval-table output\datagen\ml_table_ds015.parquet
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds015.parquet --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds015.parquet --version R
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_015
# 실해역 — A1 룰(15코드) + 12-1(SPOOF_POSITION_RSSI 는 B 국소 경로만) 로 표를 다시 만들고 예측·지도
.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --real --name real --site 1 --rules-dir output\datagen\rules_real
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet --version R
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset real
```

## 9. 콘솔 · 검사 (:8765 는 사용자 · 확인용 임시는 :8799)

```powershell
.\run_console.ps1 -Port 8799
node tests\datagen_view\compare_render_check.js http://127.0.0.1:8799
node tests\datagen_view\risk_render_check.js http://127.0.0.1:8799
.\venv\Scripts\python.exe tests\datagen_view\cause_share_check.py
.\venv\Scripts\python.exe tests\datagen_view\minute_vs_hour_check.py --dataset ds_015
```

데이터 선택은 **ds_015(평가) · 실해역** 뿐이다(ds_011·ds_008 은 코드 체계가 달라 뺐다). 필터 목록의 코드 아래 `↳ 속성 = 값` 이 속성(갈래) 필터
(지도·분 모드·표·📋). `REPORT_RATE_SLOW` 의 환경성 유실·미상, `SPOOF_BASE_STATION` 의 대조 불가(VDO 없음)는 위반 색이 아니다.

## 10. 입력 검토표 (12-2)

```powershell
.\venv\Scripts\python.exe scripts\datagen\export_ml_inputs_xlsx.py        # → output\datagen\ml_inputs_review_20261009_r2.xlsx
```
