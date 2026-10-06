# kNN 거리 공식 6종 비교 — 두 버전(G·R) + 콘솔 탭 (개발자 A)

- 날짜: 2026-10-06
- 브랜치: `feat/datagen-viewer` 에 이어서 (HEAD 2255b19)
- 담당: 개발자 A (ais_integrity_ml_all)
- 앞 작업: `docs/datagen/2026-10-01-model-compare-spec-A.md` · `-CHANGES.md` · `-RUN.md` (모델 성능 탭). 먼저 읽을 것.
- 사용자 확인(2026-10-06, interview): §1 이 사용자가 "예" 한 내용이다. 바꿔야 하면 코디네이터에게 먼저 묻는다.

## 0. 한 줄 목표

kNN 의 **거리 공식만** 6가지로 바꿔 가며 ds_007 로 학습하고 ds_008 로 평가해, 판정 콘솔(:8765)에
**"📏 거리 공식 비교" 탭**으로 버전 G/R 각각의 공식 × 19코드 성능을 보여 준다. 사용자의 주간 보고
"KNN 거리 측정 공식 변경 및 비교"의 근거 자료다.

## 1. 사용자가 확정한 것

| 항목 | 값 |
|---|---|
| 학습 | **ds_007** (`ml_table_ds007.parquet`, A+F 무리, MMSI 단위 train/valid — 지금 표 그대로) |
| 평가 | **ds_008** (`ml_table_ds008.parquet`, B+F 무리). 학습·임계 선택에 절대 쓰지 않는다 |
| 버전 | **G**(생성기 정답 `y_truth__`) · **R**(룰 판정 `y_rule__`) 둘 다. 채점은 둘 다 ds_008 생성기 정답 |
| 공식 6종 | ① 유클리드(지금, 기준선) ② 맨해튼 ③ 체비쇼프 ④ 코사인 ⑤ 마할라노비스 ⑥ NCA(학습형 거리) |
| 고정 | k=7, 1/거리 가중 투표, 참조 표본(SEED 42·POS_CAP·NORMAL_CAP 같은 행), kNN 공통 feature 36개·같은 Preprocessor, 학습 불가 기준(`--min-pos` 30) |
| 공식마다 다시 정함 | 코드별 투표 임계(ds_007 valid F1 최대) · Unknown 게이트(ds_007 valid 정상 행 평균 거리 p99) — 거리 단위가 공식마다 달라서 |
| 화면 | 콘솔 위쪽 버튼 `🗺 군집 지도` · `📊 모델 성능` 옆에 **`📏 거리 공식 비교`**. G/R 전환 |
| 실행 | 개발자는 코드·명령·**2시간 스모크**까지. **하루치 본 실행(6공식 × 2버전)은 사용자가 직접** 돌린다 |
| 하지 않음 | 운영 kNN 의 거리 공식 변경(비교만), 실해역 kNN·채점 원장, k·feature 조정, XGBoost·룰 비교 |

## 2. 공식별 구현 (코디네이터가 정한 방법 — 다르게 하려면 먼저 물을 것)

공통: 입력은 지금과 같은 `Preprocessor`(펼침·중앙값·StandardScaler) 출력 `X`. 이웃 찾기는 sklearn `NearestNeighbors`.

| 공식 | 방법 | 주의 |
|---|---|---|
| 유클리드 | `metric="euclidean"` (지금과 같음) | **기존 `homes/datagen_G·R` 결과와 숫자가 같아야 한다** — §4 검증 1 |
| 맨해튼 | `metric="manhattan"` | |
| 체비쇼프 | `metric="chebyshev"` | |
| 코사인 | `metric="cosine"` (brute) | 거리 0 인 행(같은 방향) — 1/거리 가중의 `1e-6` 하한 그대로 |
| 마할라노비스 | **화이트닝 + 유클리드**로 구현: 참조 행 X 로 공분산을 `sklearn.covariance.LedoitWolf` 로 추정 → `W = Σ^(-1/2)`(고유분해, 고유값 하한 둬서 0 나눔 방지) → `X·W` 공간에서 유클리드. `metric="mahalanobis"` 직접 호출은 느려서 쓰지 않는다 | 0/1 펼침 열 때문에 공분산이 특이할 수 있다 — 수축 추정이 그 이유. 고유값 하한·수축 계수를 결과 JSON 에 남길 것 |
| NCA | `sklearn.neighbors.NeighborhoodComponentsAnalysis` 로 변환 행렬 학습 → 변환 공간에서 유클리드. **학습은 ds_007 train 행 표본**(코드별 층화, 상한 2만 행 정도 — 메모리 O(n²)라 전체 불가). 다중 라벨 → 단일 클래스로: 양성 코드가 있으면 **train 에서 가장 드문 코드**, 없으면 NORMAL. `n_components` 는 입력 차원 그대로, `max_iter` 는 개발자가 정하되 시간·수렴 여부 기록 | 버전 G 는 `y_truth__`, R 은 `y_rule__` 로 각각 따로 학습. NCA 학습 시간·표본 수·클래스 수를 결과에 남길 것 |

## 3. 할 일

### (a) 비교 스크립트 — `scripts/datagen/compare_knn_metrics.py` (신규)
1. `--target truth|rule|both`, `--metrics`(기본 6종 전부), `--table`, `--eval-table`, `--min-pos`, `--out`.
2. 참조 표본 선택·`_probs`·`best_threshold`·게이트 계산은 **`train_knn.py` 의 것을 재사용**한다. 공식을 받도록 고쳐야 하면
   기본값이 지금과 같은 동작이 되게만 고친다(유클리드 기본). `homes/datagen_G·R` 은 **덮어쓰지 않는다** — 이 스크립트는
   홈을 만들지 않고 결과 JSON 만 낸다. 엔진 본체(`engines/knn/*`)·`core/*` 는 고치지 않는다.
3. 공식 × 버전마다 ds_008 을 판정해 코드별로 `tp fp fn tn accuracy precision recall f1` 을 **두 벌**:
   - `gated` — 지금 엔진과 같이 Unknown 게이트에 걸린 행은 판정 0 (운영 판정)
   - `ungated` — 게이트 없이 투표 임계만 (거리 공식 자체의 이웃 품질)
   이유: 지금 유클리드 G·R 은 ds_008 행의 **약 79% 가 Unknown**(`model_compare.json` meta `knn_unknown_rate`)이라,
   게이트만 보면 공식 차이가 게이트 차이에 묻힌다. 두 벌을 같이 내야 공정하다.
4. 공식마다 함께 기록: Unknown 비율, 게이트 값, 학습 불가 코드, 참조 구축·판정·(NCA·마할라노비스) 변환 학습 시간,
   **평균 F1(학습된 코드만, macro)** — gated·ungated 각각.
5. 산출: `output/datagen/knn_metric_compare.json` 하나 — 구조 `{meta, rows:[{version, metric, mode: gated|ungated, code,
   trained, n_true, n_pred, tp, fp, fn, tn, accuracy, precision, recall, f1}], summary:[{version, metric, mode,
   macro_f1, unknown_rate, gate, seconds, notes}]}`. meta 에 생성 시각·커밋·학습/평가 표·구간·고정 조건(k, cap, seed).
6. 끝에 화면 출력: 버전마다 19코드 × 6공식 F1 표(gated·ungated), 평균 F1 줄.

### (b) 왜 79% 가 Unknown 인가 — 조사만
7. ds_008 Unknown 이 왜 이렇게 많은지 짧게 조사해 CHANGES 에 적는다(ds_007 valid 는 정의상 1%). 날짜가 바뀌어 달라지는
   feature 가 있는지(시각·누적값 등), 어떤 feature 의 분포 차이가 큰지 상위 몇 개. **고치지 않는다** — 고칠 만한 원인이면
   코디네이터에게 보고만.

### (c) 콘솔 탭 — `📏 거리 공식 비교`
8. `src/aisint/apps/console`: API `GET /api/knn_metrics?version=G|R` (JSON 이 없으면 404 + 실행할 명령).
   화면 `static/index.html`: `📊 모델 성능` 버튼 옆에 버튼 추가, 모델 성능 탭과 같은 모양·스타일 재사용.
   - G/R 전환, **gated / ungated 전환**, 지표 선택(F1 기본 · 정밀도 · 재현율 · 정확도).
   - 표: 행 = 19코드(정답 행 수 같이), 열 = 6공식. 코드마다 가장 높은 칸 강조. 학습 불가는 "학습 불가".
   - 맨 위 요약 줄: 공식별 평균 F1 · Unknown 비율 · 소요 시간. 유클리드 열에 "지금 쓰는 방식" 표시.
   - 각 공식 한 줄 설명(무엇을 재는지)과 "정확도는 참고용", "gated = 운영 판정 / ungated = 이웃 품질" 안내.
9. **기존 탭(군집 지도·모델 성능)·실해역 홈 동작은 바뀌면 안 된다.**

### (d) 실행 안내 — `docs/datagen/2026-10-06-knn-metric-compare-RUN.md`
10. 사용자가 칠 명령(Windows, `.\venv\Scripts\python.exe`), 각 명령이 하는 일 한 줄·예상 시간(스모크 실측 근거로)·결과 파일,
    결과를 읽는 법(공식별 장단점 쉬운 말로, gated/ungated 차이). 이미 있는 학습표·평가표를 그대로 쓰므로 표를 다시 만들 필요가
    없다는 점도 적는다. 시간이 오래 걸리면 공식 하나씩 나눠 돌리는 방법(`--metrics`)도.

## 4. 검증 = 완료 조건 (개발자가 직접 확인)

1. **기준선 재현**: 하루치 표(`ml_table_ds007/ds008`)로 유클리드 G·R 만 돌려(이건 개발자가 돌려도 된다 — 기존 결과 재현 확인용)
   `gated` 결과가 `output/datagen/model_compare.json` 의 kNN 행과 코드별 tp/fp/fn **완전히 같음**. 다르면 원인을 찾을 때까지 진행 금지.
2. **스모크**: `ml_table_smoke007/008`(2시간)로 6공식 × G·R 전체가 끝까지 돌고 탭에 숫자가 뜸(API 응답 일부를 보고에).
   공식별 소요 시간을 재서 하루치 시간을 추정.
3. 마할라노비스: 화이트닝 공간 유클리드 거리 = `scipy.spatial.distance.mahalanobis`(같은 VI) 값과 일치함을 몇 행으로 단위 확인.
4. NCA: 변환 후에도 기준선과 같은 참조 행·같은 임계 선택 절차를 쓰는지, ds_008 이 NCA 학습에 들어가지 않았는지 확인.
5. 회귀 없음: `/api/compare`·`/api/map`(datagen_G·R·realsea) 응답이 변경 전과 같음. `homes/datagen_G·R` 파일 해시 불변.
   `output/knn/test_eval_log.jsonl` 해시 불변, `homes/realsea` mtime 불변. `engines/knn/*`·`core/*` diff 0줄.
6. 절대경로·비밀번호 새로 추가 0건.

## 5. 하지 않는 것

- 6공식 × 2버전 **하루치 본 실행**(사용자 몫 — §4-1 의 유클리드 재현만 예외).
- 운영 엔진·`homes/*` 의 거리 공식 변경. k·feature·참조 표본 조정. 게이트 원인 수정.
- 실해역 kNN 홈·채점 원장·`run_test_eval.py`. 동결본 세 저장소(읽기만). 생성기 저장소.
- `.claude/`·`src/aisint/data_cache/*.parquet` 커밋.

## 6. 보고

단계마다 커밋하고 `send --type status` 한 줄. 판단이 필요하면 임의로 정하지 말고 `send --type question`.
마지막 `worker_done` 은 **사용자가 읽는다 — 한국어로**: (1) 무엇을 어떻게 했는지 파일:줄·커밋 (2) 공식별 구현 방법과 정한 값
(NCA 표본·max_iter, 마할라노비스 수축·하한) (3) 기준선 재현 결과 (4) 스모크 결과 표·하루치 예상 시간 (5) Unknown 79% 조사 결과
(6) 사용자가 칠 명령 요약 (7) 확인하지 못한 것. 같은 내용을 `docs/datagen/2026-10-06-knn-metric-compare-CHANGES.md` 에.
