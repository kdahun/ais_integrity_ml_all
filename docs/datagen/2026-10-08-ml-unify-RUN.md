# ML 통합 1 (28코드 · SHAP 거르기 · 문턱 감사) — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-08-ml-unify-spec-A.md` · 변경 정리 `docs/datagen/2026-10-08-ml-unify-CHANGES.md`
- feature 정의 `docs/datagen/2026-10-01-model-features.md`(갱신) · 앞 단계 실행 안내 `2026-10-01-model-compare-RUN.md`

## 무엇을 하나 (목적부터)

위협 엔진 19코드에 **동결 룰베이스 9코드**(RI_TOO_FAST·RI_INTERVAL_BAD·RI_UNDER_REPORT·SLOT_NUM_MISMATCH·SLOT_NUM_OFFSET_SYNC·
TIMEOUT_NOT_DECREMENTED·TIMEOUT_REINIT_OUT_OF_RANGE·INTRUSION_OFFENSE·FATDMA_INTRUSION)를 더해 **28코드**를 XGBoost·kNN 이
배우고, 룰(위협 엔진 + 동결 룰베이스)·XGBoost·kNN 을 ds_008 정답으로 같은 시험지에서 채점한다. feature 는 후보 100개를 **전부 넣고
SHAP 으로 거른다**. 룰 문턱은 값마다 출처를 적고, RI_DIST_BAD 의 세 값은 분포와 F1 로 근거를 만든다.

모든 명령은 저장소 루트, `PYTHONIOENCODING=utf-8`(`.env.local` 에 있음). 파이썬은 `.\venv\Scripts\python.exe`.

## 1. 동결 룰베이스를 벌마다 돌린다 (한 벌 약 25분 · 메모리 18 GB)

| # | 명령 | 하는 일 | 결과 |
|---|---|---|---|
| 1-1 | `.\venv\Scripts\python.exe scripts\datagen\run_rules.py --since "2020-03-12 09:00" --until "2020-03-13 09:00" --out-dir output\datagen\rules_ds007` | 동결 룰베이스 29규칙을 ds_007 구간(전 수신소)에. `--out-dir` 로 벌마다 따로 둔다(기본 `output/datagen` 은 그대로) | `output/datagen/rules_ds007/{df,events,vessels}.parquet`·`registry.json` |
| 1-2 | 같은 명령에 `--since "2020-03-13 09:00" --until "2020-03-14 09:00" --out-dir output\datagen\rules_ds008` | ds_008 | `rules_ds008/` |

- 시각까지 준 구간이 이제 된다(캐시 파일 이름의 공백·콜론 제거). 단, 룰엔진은 `src/aisint/data_cache/*.parquet` 를 실행마다 지우고 자기 키로
  다시 쓴다 — 다른 벌 캐시가 필요하면 미리 복사해 둘 것(2026-09-28 메모와 같다).
- 동결 엔진 본체는 수정하지 않았다. 산출은 `.gitignore`(output/) 라 커밋되지 않는다.

## 2. 28코드 표 두 개 (한 벌 약 2분)

| # | 명령 | 하는 일 | 결과 |
|---|---|---|---|
| 2-1 | `.\venv\Scripts\python.exe scripts\datagen\build_ml_table.py --name ds007 --truth ds_007 --role train --since "2020-03-12 09:00" --until "2020-03-13 09:00"` | 위협 엔진 19 판정 + 룰베이스 9 판정(`rules_ds007/`, 동결 core/labels 조인 그대로) + hold 열 + 정답 28 + feature 100 | `output/datagen/ml_table_ds007.parquet`·`.meta.json` |
| 2-2 | `… --name ds008 --truth ds_008 --role eval --since "2020-03-13 09:00" --until "2020-03-14 09:00"` | 평가표(B+F 무리) | `ml_table_ds008.parquet` |

화면에서 볼 것: **정답지 조인 100%**, "룰이 본 위치 보고 행" 비율, hold 행 수, 코드별 정답/룰 양성과 "hold 제외 후 정답". `--rules-dir none` 이면 예전 19코드 표.

## 3. feature 거르기 (약 15분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\select_features.py              # 버전 G 기준 → ml_features_percode.json 의 selection
.\venv\Scripts\python.exe scripts\datagen\select_features.py --target rule --no-write   # 버전 R 비교표만 (feature_selection_R.json)
```

코드마다 전부(100) → SHAP(`pred_contribs`) → cutoff 90/95/99 비교 → 핵심만 → 0.5%p 넘게 떨어지면 되돌림 → 이상치 절단 전/후 → kNN 합집합 vs 36개.
결과 `output/datagen/feature_selection_G.json` 과 설정의 `selection`. 다시 돌리면 덮어쓴다(표를 다시 만들어도 selection 은 보존된다).

## 4. 학습·채점 (XGBoost 2분 × 2 · kNN 10분 × 2 · 채점 3분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target truth
.\venv\Scripts\python.exe scripts\datagen\train_ml.py --target rule
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target truth --eval-table output\datagen\ml_table_ds008.parquet
.\venv\Scripts\python.exe scripts\datagen\train_knn.py --target rule  --eval-table output\datagen\ml_table_ds008.parquet
.\venv\Scripts\python.exe scripts\datagen\compare_models.py
```

- 룰베이스 코드는 그 규칙군의 hold 행을 학습(XGBoost train/valid·kNN 임계)과 채점에서 뺀다. `model_compare.json` 의 `meta.hold_excluded` 에 행 수.
- 학습·예측에 쓴 feature·절단 경계는 `models_G|R/report.json` 에 코드별로 남는다(예측은 그 값을 그대로 쓴다).

## 5. 문턱 감사 (분포 2분 · RI_DIST_BAD sweep 약 30분)

```powershell
.\venv\Scripts\python.exe scripts\datagen\audit_thresholds.py            # 표(stdout 마크다운)·그림 → output\datagen\threshold_audit\
.\venv\Scripts\python.exe scripts\datagen\audit_thresholds.py --no-sweep # 분포·그림만(이전 sweep 결과 보존)
```

## 6. 콘솔 (:8765 는 사용자, 확인용 임시는 :8799)

```powershell
.\run_console.ps1                                   # 📊 모델 성능 탭에 28코드 표 + "핵심 feature 상위 5 + SHAP 몫" 표
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds008.parquet --version G
.\venv\Scripts\python.exe scripts\datagen\predict_ml.py --table output\datagen\ml_table_ds008.parquet --version R
.\venv\Scripts\python.exe scripts\datagen\build_risk_map.py --dataset ds_008     # 🌊·📋 탭이 28코드를 받는다
node tests\datagen_view\compare_render_check.js http://127.0.0.1:8799            # 탭 렌더 검사(서버 필요)
```

실해역 표(`ml_table_real`)에는 룰베이스 9코드 판정이 없다(실해역 DB 에 동결 룰베이스를 돌리지 않았다) — 🌊 실해역은 19코드로 보이고
`meta.absent_codes` 에 9코드가 적힌다. 필요하면 `build_ml_table.py --real --name real --rules-dir <실해역 룰 산출>` 로 붙일 수 있다.
