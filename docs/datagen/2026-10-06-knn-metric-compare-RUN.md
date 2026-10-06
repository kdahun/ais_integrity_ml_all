# kNN 거리 공식 6종 비교 — 직접 실행하는 순서 (Windows)

- 지시서 `docs/datagen/2026-10-06-knn-metric-compare-spec-A.md` · 변경 정리 `docs/datagen/2026-10-06-knn-metric-compare-CHANGES.md`
- 앞 작업(모델 성능 탭) 실행 안내 `docs/datagen/2026-10-01-model-compare-RUN.md`

## 무엇을 하나 (목적부터)

kNN 은 "가장 가까운 사례 7개"를 보고 판정합니다. **"가깝다"를 어떻게 재느냐(거리 공식)** 만 6가지로 바꿔 가며
같은 시험(ds_008 생성기 정답)을 치르게 해서, 어느 공식이 위협 19코드를 가장 잘 맞히는지 비교합니다.
주간 보고 "KNN 거리 측정 공식 변경 및 비교"의 근거 자료입니다.

- 바꾸는 것: 거리 공식 하나. 공식마다 거리 단위가 달라서 **코드별 투표 임계**와 **Unknown 게이트**만 학습 데이터(ds_007) valid 로 다시 정합니다.
- 그대로인 것: k=7, 1/거리 가중 투표, 참조 표본(같은 행), feature 36개·전처리, 학습 불가 기준(train 양성 30행 미만).
- 버전 G(생성기 정답으로 학습)·R(룰 판정으로 학습) 둘 다. 채점은 둘 다 ds_008 생성기 정답.
- 운영 kNN(`homes/datagen_G·R`·실해역 홈)은 **바뀌지 않습니다** — 이 스크립트는 결과 JSON 하나만 냅니다.

## 0. 준비 — 없음

학습표 `output/datagen/ml_table_ds007.parquet`·평가표 `ml_table_ds008.parquet` 는 모델 성능 탭 때 만든 것을
**그대로 씁니다. 표를 다시 만들 필요가 없고 DB 도 필요 없습니다.**

## 1. 본 실행 — 하루치 6공식 × 두 버전

| # | 명령 | 하는 일 | 시간(이 PC, 추정) | 결과 |
|---|---|---|---|---|
| 1 | `.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py` | 6공식 × G·R 을 ds_007 로 학습·임계·게이트 → ds_008 판정 → gated/ungated 채점 | **약 10~30분** (대부분 NCA) | `output/datagen/knn_metric_compare.json` |

시간 근거(실측): 유클리드 하루치는 버전당 **14초**(기준선 재현 때 잼). 2시간 맛보기에서 맨해튼·체비쇼프·코사인은
유클리드의 약 4~6배, 마할라노비스는 유클리드와 비슷 → 하루치 버전당 각 1~1.5분 안팎. NCA 는 변환 학습이
표본 2만 행 기준 **반복 1번에 약 11초**(하루치 표로 잼), 반복 상한 50 → 버전당 최대 약 10분. 맛보기에서는 5~14번 만에
수렴했으므로 실제로는 더 짧을 수 있습니다.

끝나면 화면에 버전마다 19코드 × 6공식 F1 표(gated·ungated)와 평균 F1·Unknown 비율·소요 시간이 찍힙니다.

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
- 맨 위 요약: 공식별 평균 F1 · Unknown 비율 · 게이트 · 소요 시간 · 비고(학습 불가 코드, 마할라노비스 수축값, NCA 반복 수)
- 아래 표: 행 = 19코드(정답 행 수), 열 = 6공식, 코드마다 가장 높은 칸 강조. 칸에 마우스 → TP·FP·FN

## 3. 결과 읽는 법

**gated 와 ungated 를 같이 보세요.**

- **gated = 운영 판정.** 게이트를 넘은 행(참조 사례와 너무 먼 행)은 Unknown 이 되어 판정 0 입니다. 지금 유클리드는
  ds_008 행의 **약 79% 가 Unknown** 이라 gated 점수는 "공식이 좋은가"보다 "게이트에 얼마나 걸리나"에 크게 좌우됩니다.
- **ungated = 이웃 품질.** 게이트를 끄고 투표만 봅니다. "이 공식이 비슷한 사례를 잘 찾아 주는가"를 공정하게 비교합니다.
- 79% 가 Unknown 인 이유는 CHANGES §5 — 신호 세기 잔차 feature 가 ds_008 에서 통째로 +10 dB 치우쳐 있기 때문입니다(고치지 않음).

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
- 평균 F1 은 **학습된 코드만**(정답·예측이 모두 0 이라 F1 이 없는 코드는 뺌) 평균입니다. 공식마다 빠진 코드 수가 같은지 "코드 수" 열을 보세요.

## 4. 맛보기(2시간) — 이미 했다 (2026-10-06, 개발자 A)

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
지금 `knn_metric_compare.json` 에는 이 맛보기 결과가 들어 있습니다 — 본 실행(§1)을 돌리면 새로 씁니다.
