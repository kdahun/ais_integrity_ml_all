# kNN 거리 공식 6종 비교 — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-06-knn-metric-compare-spec-A.md` · 변경 정리 `docs/datagen/2026-10-06-knn-metric-compare-CHANGES.md`
- 앞 작업(모델 성능 탭) 실행 안내 `docs/datagen/2026-10-01-model-compare-RUN.md`
- 후속(하루치 재실행) 지시서 `docs/datagen/2026-10-06-knn-metric-dayrun-spec-A.md` — 결과·해석은 CHANGES §8

> **하루치 결과가 이미 있습니다 (2026-10-06, 개발자 A 가 직접 실행).** RSSI 잔차 치우침을 고친 뒤(CHANGES §8-1·8-2) 하루치 표를
> DB 에서 다시 만들고, 모델 성능 탭과 이 비교를 하루치로 다시 돌렸습니다. 지금 `knn_metric_compare.json` 은 하루치 결과이고,
> 콘솔에서 `📏 거리 공식 비교` 를 누르면 바로 보입니다. 다시 돌리고 싶을 때만 아래 §1 을 따르세요.

## 무엇을 하나 (목적부터)

kNN 은 "가장 가까운 사례 7개"를 보고 판정합니다. **"가깝다"를 어떻게 재느냐(거리 공식)** 만 6가지로 바꿔 가며
같은 시험(ds_008 생성기 정답)을 치르게 해서, 어느 공식이 위협 19코드를 가장 잘 맞히는지 비교합니다.
주간 보고 "KNN 거리 측정 공식 변경 및 비교"의 근거 자료입니다.

- 바꾸는 것: 거리 공식 하나. 공식마다 거리 단위가 달라서 **코드별 투표 임계**와 **Unknown 게이트**만 학습 데이터(ds_007) valid 로 다시 정합니다.
- 그대로인 것: k=7, 1/거리 가중 투표, 참조 표본(같은 행), feature 36개·전처리, 학습 불가 기준(train 양성 30행 미만).
- 버전 G(생성기 정답으로 학습)·R(룰 판정으로 학습) 둘 다. 채점은 둘 다 ds_008 생성기 정답.
- 운영 kNN(`homes/datagen_G·R`·실해역 홈)은 **바뀌지 않습니다** — 이 스크립트는 결과 JSON 하나만 냅니다.

## 0. 준비 — 없음

학습표 `output/datagen/ml_table_ds007.parquet`·평가표 `ml_table_ds008.parquet` 를 **그대로 씁니다**(2026-10-06 RSSI 수정 뒤
DB 에서 다시 만든 표). 이 비교만 다시 돌릴 때는 DB 가 필요 없습니다.

`src/aisint/engines/threat/rssi.py` 를 또 고쳤거나 표를 처음부터 다시 만들어야 하면, 순서는 **표 → 모델 성능 탭 → 이 비교**입니다
(명령은 `2026-10-01-model-compare-RUN.md` §2~§5, 이 PC 실측: 표 하나 약 1분, XGBoost 버전당 7초, kNN 버전당 약 40초, compare_models 23초).
되돌리고 싶으면 백업 `output/datagen/_backup_20261006/`(이전 표·모델·결과·kNN 홈)을 제자리에 복사하면 됩니다.

## 1. 본 실행 — 하루치 6공식 × 두 버전

| # | 명령 | 하는 일 | 시간(이 PC, 추정) | 결과 |
|---|---|---|---|---|
| 1 | `.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --fresh` | 6공식 × G·R 을 ds_007 로 학습·임계·게이트 → ds_008 판정 → gated/ungated 채점 | **약 17분** (2026-10-06 실측) | `output/datagen/knn_metric_compare.json` |

시간(2026-10-06 실측, 버전 G / R 초): 유클리드 15 / 14 · 맨해튼 95 / 94 · 체비쇼프 125 / 122 · 코사인 128 / 124 ·
마할라노비스 15 / 14 · NCA 176 / 93(반복 11 / 8 번에 수렴). 합계 1,018초.

끝나면 화면에 버전마다 19코드 × 6공식 F1 표(gated·ungated)와 평균 F1(학습된 코드 · **공정 묶음**)·Unknown 비율·소요 시간이 찍힙니다.

### 오래 걸리면 — 공식 하나씩 나눠 돌리기

`--metrics` 로 공식을 고르면 **그 공식만 다시 계산해서 기존 결과 파일에 합칩니다**(같은 학습·평가표일 때만).

```powershell
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --metrics euclidean,manhattan,chebyshev,cosine,mahalanobis
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --metrics nca
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --metrics nca --target truth   # 버전 G 만
```

- 쓸 수 있는 공식 이름: `euclidean, manhattan, chebyshev, cosine, mahalanobis, nca`
- `--target truth|rule|both`(기본 both) · `--fresh` = 합치지 않고 새로 씀 · `--out` = 결과 파일 경로
- 맛보기 결과가 남아 있어도 걱정 없습니다 — 학습·평가표가 다르면 스스로 새로 씁니다(⚠ 메시지가 뜸).

## 2. 화면에서 보기

```powershell
.\run_console.ps1          # 판정 콘솔 http://localhost:8765
```

위쪽 **`📏 거리 공식 비교`** 버튼(🗺 군집 지도 · 📊 모델 성능 옆). 이미 콘솔이 떠 있으면 버튼만 다시 누르면 새 결과를 읽습니다.

- 버전 G / R 전환, **gated / ungated** 전환, 지표(F1 기본 · 정밀도 · 재현율 · 정확도*)
- 맨 위 **데이터 범위 띠**: 학습표·평가표 이름, 구간(KST), 행 수, 결과 만든 시각·커밋. 학습 구간이 24시간 미만이면 노란 경고(맛보기 — 순위를 읽지 말 것)
- **공식별 평균 막대**: 공정 묶음(6공식 모두 학습했고 정답이 있는 코드) 평균. 유클리드("지금")는 다른 색, 막대 끝에 유클리드 대비 ±%p. 지표 전환을 따른다
- **코드별 1등 횟수 막대**: 공정 묶음 코드마다 가장 높은 공식에 1점(동점이면 함께)
- 그 아래 요약 표: 공식별 평균 F1 · Unknown 비율 · 게이트 · 소요 시간 · 비고(학습 불가 코드, 마할라노비스 수축값, NCA 반복 수)
- 아래 표: 행 = 19코드(정답 행 수), 열 = 6공식, 코드마다 가장 높은 칸 강조. 칸에 마우스 → TP·FP·FN

## 3. 결과 읽는 법

**gated 와 ungated 를 같이 보세요.**

- **gated = 운영 판정.** 게이트를 넘은 행(참조 사례와 너무 먼 행)은 Unknown 이 되어 판정 0 입니다. 유클리드는 ds_008 행의
  **9.5% 가 Unknown**(RSSI 수정 전 79%)이고, 공식에 따라 2.4~10.7% 입니다. 하루치 결과에서 gated 순위 차이의 상당 부분이
  이 Unknown 비율 차이에서 왔습니다(CHANGES §8-6 해석).
- **ungated = 이웃 품질.** 게이트를 끄고 투표만 봅니다. "이 공식이 비슷한 사례를 잘 찾아 주는가"를 공정하게 비교합니다.
- 예전 79% Unknown 의 원인(신호 세기 잔차 +11 dB 치우침)은 CHANGES §5·§8-1, 수정은 §8-2.

공식별 성격(쉬운 말):

| 공식 | 무엇을 재나 | 장점 | 약점 |
|---|---|---|---|
| 유클리드(지금) | 직선 거리 | 표준, 빠름 | 한 feature 가 크게 틀어지면 그 차이가 제곱으로 커져 거리를 독차지 |
| 맨해튼 | 축별 차이의 합 | 큰 차이 하나의 영향이 유클리드보다 덜함 | 유클리드와 결과가 비슷한 경우가 많음 |
| 체비쇼프 | 가장 크게 다른 축 하나 | "어느 하나라도 다르면 다르다" | 나머지 축 정보를 버림 — 노이즈 축 하나에 휘둘림 |
| 코사인 | 방향(비율)만 | 크기가 통째로 밀린 날짜 차이에 강함 | 크기 자체가 중요한 코드(값이 큰지 작은지)를 못 가름 |
| 마할라노비스 | 상관을 지운 거리 | 같이 움직이는 feature 를 두 번 세지 않음 | 분산이 작은 축이 크게 부풀어 그 축의 작은 흔들림에 민감 |
| NCA | 라벨로 배운 거리 | 코드를 가르는 축을 키우고 쓸모없는 축을 줄임 | 학습 시간, 학습 표본(2만 행)·라벨 종류에 좌우 |

- 정확도는 참고용입니다 — 위반 행이 드물어 늘 99% 근처입니다. 비교는 F1(합격선 85%)로 하세요.
- 막대의 평균은 **공정 묶음**(그 버전에서 6공식 모두 학습했고 평가 정답이 있는 코드 — 하루치는 18코드, GHOST_FLEET 제외)입니다. 요약 표의 평균 F1 은 예전처럼 공식마다 학습된 코드 평균이라 맛보기에서는 둘이 다를 수 있습니다.

## 4. 맛보기(2시간) — 이미 했다 (2026-10-06, 개발자 A)

> 갱신: 같은 날 DB 가 다시 켜져 맛보기 표를 **DB 에서 다시 만들었습니다**(`build_ml_table.py --name smoke007/smoke008`, 명령은
> `2026-10-01-model-compare-RUN.md` 맨 끝). 결과 파일은 지금 하루치 결과로 덮여 있습니다 — 맛보기를 다시 보려면 아래 명령을 돌리세요
> (탭 띠에 노란 "맛보기" 경고가 뜹니다). 아래 문단은 처음 맛보기 때의 기록입니다.

DB 가 꺼져 있어(Docker 미기동) `build_ml_table.py` 로 2시간 표를 만들 수 없었습니다. 그래서 코디네이터 지시대로
**하루치 표를 시간으로 잘라** 맛보기 표를 만들었습니다(feature·split·정답 열은 하루치 값 그대로 — 하루 문맥으로 계산된
값이라 DB 로 새로 만든 2시간 표와는 조금 다릅니다).

- `output/datagen/ml_table_smoke007.parquet` = ds007 표의 vsi_time(KST) 2020-03-12 09:00 ≤ t < 11:00 → 21,219행(train 13,222 · valid 7,997)
- `output/datagen/ml_table_smoke008.parquet` = ds008 표의 2020-03-13 09:00 ≤ t < 11:00 → 17,089행
- 각 `.meta.json` 에 `sliced_from`·`slice_note` 를 남겼습니다.

```powershell
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py --table output\datagen\ml_table_smoke007.parquet --eval-table output\datagen\ml_table_smoke008.parquet --min-pos 10 --fresh
```

1분 35초에 끝났습니다(결과는 CHANGES §4). 2시간 조각에는 양성이 없는 코드가 많아 "학습 불가"가 9~10코드 나오는 것이 정상입니다.
(지금 `knn_metric_compare.json` 은 하루치 결과입니다. 맛보기 결과는 백업 `output/datagen/_backup_20261006/knn_metric_compare.json` 에 있습니다.)
