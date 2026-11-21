# 재학습 회차 A9 (규칙 (a)(b) 반영 · ds_025~032 학습 · ds_033 평가) — 실행 순서 (Windows)

- 앞 회차 `2026-10-30-retrain-ds025-033-RUN.md`(A6) 와 **같은 벌·같은 순서**. 바뀐 것은 규칙 두 가지뿐이다.
- 결과·판단은 `2026-11-21-retrain-A9-CHANGES.md`. 명령은 저장소 루트, 파이썬 `.\venv\Scripts\python.exe`.

## 왜 다시 학습했나 (목적)

2026-11-20 사용자 승인 규칙 수정 두 건이 **학습 feature 와 생성 정답**까지 바꿨다.

| 수정 | 바뀐 것 | 학습에 미치는 영향 |
|---|---|---|
| (a) 수신소 사건 앞뒤로 RSSI 기준 분리 (`station_segments`) | SPOOF_POSITION_RSSI 판정 | 생성 32벌은 사건 0건 → 판정 같음 |
| (b) 좌표 기본값 지속 → 위협 5(NAV_INPUT_INVALID)만, 스푸핑(ABSENT) 아님 | `interp_positions` 의 위치 미확인 정의 · `build_ml_table._add_absent_for_pos_default` 끔 | feature 4개(`pos_absent_run` · `rssi_resid_interp` · `resid_dist_slope` · `resid_std_24h`) 정의와 G 정답이 바뀜 |

실해역 표는 11-20 에 새 정의로 다시 만들었는데 모델은 옛 정의로 배운 상태라 **학습·추론의 feature 정의가 어긋나** 있었다 → 학습표부터 다시.

## 0. 보관 (지우지 않음)

`output\datagen\_backup_20261120_preA9\` — 모델 G·R · kNN 홈 · cv · 학습표 9벌 · pred·risk_map(ds033·real) · 표 meta · 원장 · params.

## 1. 벌별 표 → 학습표 · 교차표 (3벌씩 나란히, 약 20분)

A6 §2 와 같은 명령(`--groups output\datagen\ship_groups.json --rules-dir none`, ds033 은 `--role eval --keep-groups A,B,F,S`).
배 무리(`ship_groups.json`)는 **다시 만들지 않았다** — 같은 가족 분할을 그대로 써야 A6 과 비교가 된다.

## 2. feature 고르기 · 3. 가족 4겹 OOF

A6 §3·§4 와 같은 명령. 옛 cv 결과는 `output\datagen\cv\_old_ds025_033_A6\`.
⚠ 2026-11-21 00:27 세션 종료로 조정이 끊겨(XGB base 까지 끝) 12:22 에 d4m5 부터 다시 — 독립 프로세스로 띄웠다(`_A9_phase1b.sh`).

## 4. 채택 (A6 와 같은 규칙: 전역 = 평균 OOF F1 최고, 예외 = 그 코드 OOF ≥ 전역 + 1.0)

| 판정기 | 채택 | 근거(평균 OOF F1) |
|---|---|---|
| XGB G | 전역 spw50 (depth 6 · mcw 1 · spw cap:50), 예외 없음 | 96.75 (5조합 96.52~96.75) |
| XGB R | 전역 d6m3 (mcw 3) + REPORT_RATE_FAST r400e05 | 78.90 · FAST 85.8 > 84.2 |
| kNN G·R | cos_cg (코사인 k=7 · 코드별 관문) | G 88.1 · R 75.1 |

## 5. 최종 학습 → valid → ds_033 채점(1회) → 예측 → 지도 표 → 실해역 → 신호 원인 표

`output\datagen\_A9_phase2.sh` 하나로 이어서 돌렸다(로그 `_A9_<단계>.log`, 진행 `_A9_chain.log`).

```powershell
$T = "output\datagen\ml_table_train.parquet"
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target truth --table $T --spw cap:50 --params-json output\datagen\xgb_params_G.json --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target rule  --table $T --min-child-weight 3 --params-json output\datagen\xgb_params_R.json --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --table $T --metric cosine --code-gate --refit-all
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --table $T --metric cosine --code-gate --refit-all
.\venv\Scripts\python.exe scripts\datagen\valid_report.py --round 4 --note "A9 최종 ..."
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --map-only --eval-table output\datagen\ml_table_ds033.parquet
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --map-only --eval-table output\datagen\ml_table_ds033.parquet
.\venv\Scripts\python.exe scripts\datagen\compare_models.py --train-table $T --eval-table output\datagen\ml_table_ds033.parquet --note "A9 재채점 — 사유: 규칙 (b) ..."
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds033.parquet --version G   # R 도
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_033
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_real.parquet --version G    # R 도 (실해역 표는 11-20 새 정의로 이미 만듦)
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset real
.\venv\Scripts\python.exe scripts\datagen\build_signal_decomp.py real ; ...build_signal_decomp.py ds033 --no-db
.\venv\Scripts\python.exe scripts\datagen\real_sanity_check.py
```

ds_033 채점은 원장(`eval_scoring_log.jsonl`)에 사유와 함께 한 줄. 조정은 OOF 로만 했고 ds_033 숫자를 보고 고친 것은 없다.
