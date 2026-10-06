# kNN 거리 공식 6종 비교 — 변경 정리 (개발자 A, 2026-10-06)

- 지시서 `docs/datagen/2026-10-06-knn-metric-compare-spec-A.md` · 실행 안내 `docs/datagen/2026-10-06-knn-metric-compare-RUN.md`
- 브랜치 `feat/datagen-viewer` — 커밋 `54553fc`(비교 스크립트) · `8aa250c`(콘솔 탭) · 이 문서 커밋

## 1. 무엇을 어떻게 했나

| 파일 | 내용 |
|---|---|
| `scripts/datagen/train_knn.py:111` `select_reference` · `:133` `pick_thresholds` · `:155` `pick_gate` | `train()` 안에 있던 참조 표본 선택·코드별 임계·게이트 계산을 함수로 꺼냄. **동작 그대로**(같은 SEED·같은 rng 호출 순서) — §3 기준선 재현으로 확인. `train()` 은 이 셋을 부른다 |
| `scripts/datagen/compare_knn_metrics.py` (신규) | 6공식 × G·R → ds_008 채점 gated/ungated → `output/datagen/knn_metric_compare.json`. `train_knn` 의 `select_reference`·`_probs`·`pick_thresholds`·`pick_gate`, `compare_models.metrics` 를 그대로 재사용 |
| `:62` `Space` | Preprocessor 출력 X 에 선형 변환 M 을 곱하는 래퍼 — `_probs(pre, …)` 자리에 그대로 넣어 투표·평균 거리 계산을 재사용 (M 없음 = 유클리드 기준선과 같은 X) |
| `:147` `run_metric` | 공식 하나 × 버전 하나: 변환 학습 → 참조 구축 → ds_007 valid 로 임계·게이트 → ds_008 판정. gated = `투표 ≥ 임계 & 평균거리 ≤ 게이트`(classify.Engine.judge 와 같은 부등호) · ungated = `투표 ≥ 임계` |
| `:258` `main` | `--target truth|rule|both` · `--metrics` · `--table` · `--eval-table` · `--min-pos` · `--out` · `--fresh`. `--metrics` 로 일부만 돌리면 같은 학습·평가표·min_pos 의 기존 결과에 합친다(다르면 새로 씀) |
| `src/aisint/apps/console/app.py:187` `GET /api/knn_metrics?version=G|R` | 결과 JSON 을 버전별로. 없으면 404 + `{message, commands}`(실행할 명령) |
| `static/index.html:126` 버튼, `:582` `showMetrics` · `:610` `metricsSummary` · `:626` `metricsTable` | `📏 거리 공식 비교` 탭 — 모델 성능 탭의 `.vtab`·`table.cmp`·`.sum`·`.hl` 재사용. G/R · gated/ungated · 지표(F1·정밀도·재현율·정확도*) 전환, 요약 줄(평균 F1·Unknown·게이트·소요·비고), 19코드×6공식 표(최고 칸 강조, 학습 불가 표시), 유클리드 "지금 쓰는 방식", 공식별 한 줄 설명 |

결과 JSON 구조: `{meta, rows:[{version, metric, mode, code, trained, n_true, n_pred, tp, fp, fn, tn, accuracy, precision,
recall, f1}], summary:[{version, metric, mode, macro_f1, n_codes_macro, unknown_rate, valid_unknown_rate, gate,
n_calibration, seconds{transform_fit, reference_build, calibrate_valid, judge_eval, total}, untrained, thresholds, detail,
computed, commit, notes}]}`. meta 에 생성 시각·커밋·dirty·학습/평가 표(구간·무리)·고정 조건(k, 투표, seed, pos_cap,
normal_cap, gate_pct, min_pos, feature 목록·차원).

## 2. 공식별 구현과 정한 값

| 공식 | 구현 |
|---|---|
| 유클리드 | `NearestNeighbors(n_neighbors=7, n_jobs=-1)` — `train_knn.train` 과 똑같이 만든다 |
| 맨해튼 · 체비쇼프 | `metric="manhattan"` · `metric="chebyshev"` |
| 코사인 | `metric="cosine", algorithm="brute"`. 1/거리 가중의 하한 1e-6 그대로 |
| 마할라노비스 | 그 버전의 **참조 행 X** 로 `LedoitWolf` 공분산 → 고유분해 → 고유값 하한 = **최대 고유값 × 1e-6** → `W = V·diag(λ^-½)·Vᵀ` → `X·W` 공간에서 유클리드. 수축 계수·하한·하한 적용 개수·최소/최대 고유값을 `summary.detail` 에 남긴다. 맛보기: 수축 0.0037, 하한 1.9e-5, 하한 적용 0개(최소 고유값 0.0035 — 수축만으로 충분). 하루치 G 참조(89,925행·52차원): 수축 0.0012, 최소 고유값 0.0016, 하한 적용 0개 |
| NCA | `NeighborhoodComponentsAnalysis(n_components=입력 차원(52), max_iter=50, random_state=42)` — init 은 auto → 입력 차원 그대로라 identity(유클리드에서 출발). 학습 표본 = **ds_007 train 행만**, 클래스별 층화(물 채우기: 작은 클래스는 전부, 남는 몫을 큰 클래스에 고르게), **상한 20,000행**. 다중 라벨 → 단일 클래스: 양성 코드가 있으면 train 양성 수가 가장 적은 코드, 없으면 NORMAL. 학습 불가 코드(train 양성 < min_pos)는 클래스로 쓰지 않음(그 코드만 있으면 NORMAL). G 는 `y_truth__`, R 은 `y_rule__` 로 따로 학습. 표본 수·클래스 수·클래스별 행 수·반복 수·수렴 여부를 `detail` 에. 맛보기: 표본 13,222행(train 전부 — 상한 미만), 클래스 G 10 · R 11, 반복 G 5 · R 14 → 둘 다 수렴. 하루치 G 표본은 2만 행·클래스 19(NORMAL 1,986행 — 층화라 정상 비중이 낮다), 반복 1번 약 11초 |

공식마다 다시 정하는 것: 코드별 투표 임계(ds_007 valid F1 최대, 0.05~0.95) · Unknown 게이트(ds_007 valid 정상 행 평균 거리 p99).
고정: k=7 · 1/거리 가중 · 참조 행(`select_reference`, SEED 42 · POS_CAP 5,000 · NORMAL_CAP 60,000) · Preprocessor(train 행 fit) · min_pos.

## 3. 검증 (지시서 §4)

1. **기준선 재현 — 완전 일치.** 하루치 `ml_table_ds007/ds008` 로 유클리드 G·R 만 돌려(버전당 14초) `gated` 결과를
   `output/datagen/model_compare.json` 의 kNN 38행(19코드×2버전)과 대조 → `trained·n_true·n_pred·tp·fp·fn·tn` **38행 전부 같음, 불일치 0**.
   게이트도 `homes/datagen_G·R/artifacts/gate.json` 과 비트 단위로 같음(G 3.738039561680385 · R 3.7678371899468512),
   코드별 임계 19개 전부 `thresholds.json` 과 같음, Unknown 비율 G 0.78834 · R 0.78822 도 같음. (이 결과는 scratch 에만 저장 — 결과 파일은 맛보기)
2. **맛보기**: 6공식 × G·R 끝까지 완주(1분 35초), API `/api/knn_metrics?version=G` 응답 — metrics 6개, rows 228(19×6×2), summary 12.
   탭 렌더는 node 로 페이지 스크립트를 가짜 DOM·fetch 에 물려 확인(표 2개, 강조 칸, 학습 불가, "지금 쓰는 방식", 404 시 명령 표시).
   Chrome 확장은 이 PC 의 localhost 에 닿지 않아 실제 브라우저 화면은 보지 못함(§7).
3. **마할라노비스 단위 확인**: 하루치 G 참조 행에서 10쌍 — `‖(x−y)W‖` 와 `scipy.spatial.distance.mahalanobis(x, y, VI)`(같은 VI=Σ⁻¹, 하한 적용)
   상대 오차 최대 **1.07e-7**. float32 경로(`X·W` 후 차이)도 12.410365 vs 12.410356 로 일치.
4. **NCA**: 참조 행은 `select_reference`(유클리드와 같은 행), 임계·게이트는 같은 `pick_thresholds`·`pick_gate`. NCA 학습 행은
   `np.flatnonzero(tr)[표본]` — train 행에서만 뽑고 ds_008(`E`)은 `run_metric` 에서 판정 `_probs(space, nn, ref_y, E)` 외에 쓰이지 않음(코드로 확인).
5. **회귀 없음**: `/api/compare?version=G|R` · `/api/map?home=datagen_G|R` · `/api/map`(실해역) 응답 해시가 변경 전후 같음(앱 함수 직접 호출로 비교 —
   venv 에 httpx 가 없어 TestClient 를 못 씀). `homes/datagen_G·R` 전 파일·`output/knn/test_eval_log.jsonl`·`output/datagen/*.json`(기존 것) sha256 불변,
   `homes/realsea` 전 파일 mtime 불변. `git diff 39b2102 -- src/aisint/engines src/aisint/core` **0줄**.
6. 새 절대경로·비밀번호 0건(추가 줄에서 드라이브 경로·/Users·password·IP 검색 0건). 임시 콘솔(포트 8799)은 확인 후 내림 — 백그라운드에 남긴 것 없음.

## 4. 맛보기 결과 (2시간 조각, `--min-pos 10`) — 평균 F1(학습된 코드, %)

| 공식 | G gated | G ungated | R gated | R ungated | Unknown G/R | 게이트 G/R | 소요 G/R(초) |
|---|---:|---:|---:|---:|---:|---:|---:|
| 유클리드 | 53.8 | 71.4 | 43.2 | 55.7 | 84.1 / 84.0 | 6.64 / 6.8 | 0.4 / 0.3 |
| 맨해튼 | 50.0 | 71.4 | 40.6 | 56.8 | 84.4 / 84.2 | 10.7 / 11.4 | 1.2 / 1.2 |
| 체비쇼프 | 57.1 | 50.7 | 49.9 | 45.0 | 83.8 / 83.8 | 5.47 / 5.69 | 1.7 / 1.5 |
| 코사인 | 67.6 | 67.6 | 60.0 | 60.0 | 0.1 / 0.1 | 0.314 / 0.314 | 1.5 / 1.4 |
| 마할라노비스 | 38.3 | 71.4 | 31.3 | 54.5 | 84.9 / 84.8 | 6.81 / 7.1 | 0.3 / 0.2 |
| NCA | 66.7 | 57.7 | 39.4 | 27.2 | 83.7 / 83.7 | 12.5 / 31.1 | 17.2 / 66.9 |

2시간 조각이라 학습된 코드가 9~10개뿐이고 정답 행도 적어(코드당 0~361행) **순위를 읽으면 안 된다** — 끝까지 도는지·숫자가
뜨는지 확인용. 눈에 띄는 것 하나: 코사인만 Unknown 이 0.1% — §5 의 크기 치우침을 방향만 보는 코사인은 피해 간다.

**하루치 예상 시간**: 유클리드 실측 14초/버전 → 맨해튼·체비쇼프·코사인 각 약 1~1.5분, 마할라노비스 약 15초, NCA 최대 약 10분(반복 50 × 11초,
맛보기처럼 일찍 수렴하면 더 짧음) → 6공식 × 2버전 **약 10~30분**.

## 5. 왜 ds_008 의 79% 가 Unknown 인가 — 조사만 (고치지 않음)

방법: 하루치 G 유클리드 공간에서 ds_007 valid 정상 행과 ds_008 Unknown 행의 **첫 이웃까지 제곱거리를 차원별로** 나눠 비교 + 차원별 KS 통계.

- 제곱거리 평균: valid 정상 **1.9** vs ds_008 Unknown **795**. 그중 `rssi_resid_z_24h` **614** + `rssi_resid_mean_24h` **138** = **95%**.
  그다음 `sync_mult_rate` 20, `nominal_ratio` 6.8, 나머지는 각 2 이하.
- 원값: `rssi_resid`(관측 − 기대 RSSI) 중앙값 ds007 **0.0 dB** → ds008 **+10.2 dB**. `rssi_resid_mean_24h` 중앙값 0.37 → **12.3 dB**,
  `rssi_resid_z_24h` 1.4 → **58**. `rssi_resid_mean_1h` 도 0.19 → 12.3. 즉 ds_008 표 전체의 신호 세기 잔차가 통째로 +10 dB 밀려 있다.
- 메시지 종류별 Unknown: 위치 보고(Msg 1·2·3) **85.7%**, Msg 5 0.3%, Msg 20 1.2%, 질의 0.1%, Msg 4 15% — RSSI 잔차가 붙는 위치 보고 행에 몰려 있다.
- 시각·누적값 계열(`residency_min`·`birth_crowd`·`mmsi_n_msg4` 등)은 날짜가 바뀌어도 분포 차이가 작다(KS ≤ 0.16, 거리 기여 ≤ 1.6).
- 추정 원인(확인 안 함): `ml_features.compute` 가 RSSI 거리 모델을 **표마다 그 구간 위치 보고로 따로 적합**하는데(`ml_features.py:706~`),
  ds008 표에서는 잔차 중앙값이 0 이 아니다. 적합에 쓰는 행(P)과 잔차를 매기는 행(V)이 다르거나, ds_008 생성 RSSI(송신 출력·경로 손실)가
  ds_007 과 달라진 것으로 보인다. **고칠 만한 원인이라 코디네이터에게 보고만 했다**(status msg_e93b352725b6).

## 6. 사용자가 칠 명령 (요약)

```powershell
.\venv\Scripts\python.exe scripts\datagen\compare_knn_metrics.py           # 6공식 × G·R, 약 10~30분
.\run_console.ps1                                                           # → 📏 거리 공식 비교 탭
# 나눠 돌리기:  --metrics euclidean,manhattan,chebyshev,cosine,mahalanobis  그다음  --metrics nca
```

## 7. 확인하지 못한 것

- **하루치 6공식 본 실행**(사용자 몫) — 하루치로는 유클리드만 돌렸다. 나머지 공식의 하루치 시간은 추정.
- **실제 브라우저 화면** — Chrome 확장이 이 PC 의 localhost 에 닿지 않았다. API 응답과 페이지 스크립트(node, 가짜 DOM)로만 확인.
  첫 화면 확인을 부탁드린다.
- **DB 로 만든 2시간 스모크 표** — DB(Docker) 가 꺼져 있어 하루치 표를 시간으로 잘라 대신했다(RUN §4).
- NCA 하루치 수렴 여부·실제 반복 수, 마할라노비스 하루치 R 버전 수축값 — 본 실행 결과 JSON `summary.detail` 에 남는다.
- §5 의 RSSI 잔차 치우침 원인 확정(P/V 행 차이인지 생성기 RSSI 차이인지).
