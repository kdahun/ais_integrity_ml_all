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


---

## 8. 후속 — 하루치로 다시 (지시서 `2026-10-06-knn-metric-dayrun-spec-A.md`, 개발자 A)

커밋 `a33700b`(RSSI 수정) · `03cdebb`(공정 묶음) · `522c11e`(탭 그래프) · 이 문서 커밋. 하루치 학습·채점은 이번에 개발자가 직접 돌렸다(사용자 위임).
§5 의 "고치지 않음"·§7 의 "하루치 본 실행은 사용자 몫"은 이 절로 대체된다.

### 8-1. RSSI 잔차 +11 dB — 원인

`ml_features.compute` 의 적합 입력(P, `ml_features.py:706~`)을 그대로 잡아 `fit_distance_model` 의 구간표를 2시간 표와 하루치 표로 나란히 찍었다
(P 와 V 의 범위 차이는 아니었다 — 하루치 P 392,125행으로 적합한 기대값 자체가 틀렸다).

| 구간(km) | 2시간 표 n · 중앙값 | 하루치 표 n · 중앙값 → 누적 최솟값 후 |
|---|---|---|
| 0.66~0.85 | (0.70~0.85) 9 · 버림 | 60 · −66.5 → −66.5 |
| **0.85~1.08** | (0.85~1.03) 301 · −70 | **5,895 · −92 → −92** |
| 1.08~1.38 | 274 · −71 | 23,059 · −71 → **−92** |
| 1.38~1.77 | 4,001 · −73 | 58,428 · −74 → **−92** |
| 1.77~2.26 | 7,878 · −77 | 70,213 · −77 → **−92** |
| 2.26~2.89 | 4,682 · −79 | **86,748** · −80 → **−92** |
| 2.89~7.74 | −81~−89 | 82,264 · −81~−90 → **−92** |
| 7.74~9.90 | −90 | 12,100 · −92 → −92 |
| 43~55 · 91~148 | — | 1,440 · −82 · 449 · −83~−85 → −103 (먼 사칭 — 기존 제약이 의도대로 누름) |

- 0.85~1.08 km 구간 5,891행 중 **3,082행이 MMSI 440056090 한 척** — 정답지 `vessel_profile=MULTI`, `SLOT_FLOOD` 홍수 선박. 하루 중
  22~06시에 수신소 1.07 km 앞 고정 좌표로 −92 dBm 를 보낸다(09~11시에는 없음 → 2시간 표는 멀쩡). 이 한 척이 구간 중앙값을 −92 로 만들고,
  **맨 앞 구간부터 거는 누적 최솟값**(`rssi.py` 의 단조 감소 제약)이 그 값으로 1.08~9.9 km 구간 전부(적합 행의 77%)를 눌렀다.
  기대 RSSI 가 최대 20 dB 낮아져 위치 보고 잔차 중앙값이 +10.8 dB 가 됐다.
- ds_007 하루치에는 이런 행이 없어 구간 중앙값이 이미 단조였다(그래서 ds_007 은 잔차 0).

### 8-2. 수정 — `src/aisint/engines/threat/rssi.py:70` · `:78` `_monotone_from_anchor`

단조 제약의 기준을 **표본이 가장 많은 구간**으로 바꿨다. 거기서 바깥쪽은 누적 최솟값(기존 — 먼 사칭 구간을 누른다), 안쪽은 누적
최댓값(가까울수록 약하지 않다). 정직한 통항이 가장 몰린 구간을 믿고 양쪽으로 단조를 맞춘다.

- **이미 단조인 표는 값이 한 비트도 안 바뀐다** — ds_007 하루치·ds_007/008 2시간 적합 모두 수정 전과 같은 구간표(확인함).
- 룰 문턱 변경 없음. `ml_features.py` 는 손대지 않았다(같은 함수를 부른다).
- 남은 한계: 홍수 한 척의 행이 **가장 붐비는 정직한 구간보다 많아지면** 기준이 그쪽으로 넘어간다(실측 6.8% 수준이라 거리가 멀다).
  배 단위 투표 중앙값(MMSI 한 표)도 시험했으나 ds_007 구간표까지 바뀌고(먼 구간 −103 → −105) 가까운 구간이 배 2~3척 값으로 흔들려
  (ds_008 0.5~3 km 가 −77 로 눌림) 버렸다.
- 단위 확인 `tests/datagen_view/rssi_model_check.py` — 합성 데이터에 0.6 km 약한 1.2만 행(그 구간 다수, 최다 구간보다는 적게):
  **수정 전 정상 잔차 중앙값 +8.00 dB(실패) → 수정 후 +0.08 dB**. 150 km 강한 2천 행(먼 사칭)에서 단조 유지, 이미 단조인 표 값 불변도 함께 본다.

### 8-3. 회귀 측정 — 룰 F1

**ds_007 하루치 위협 11라벨 — 전후 완전 동일**(합격 유지). `run_threat.py --since "2020-03-12 09:00" --until "2020-03-13 09:00"` →
`score_threat.py --runs ds_007` 결과 JSON 이 수정 전과 바이트 단위로 같다. `SPOOF_ASM_RSSI` 는 `run_asm.py` 의 전체 DB 슬롯맵 조회
(ASM_SLOT_INTRUSION_AIS 용 DISTINCT, 20분 넘게 디스크 정렬)가 끝나지 않아 멈추고, **같은 입력으로 SPOOF_ASM_RSSI 만** 거리 모델 전/후로
돌려 `score_asm.py` 와 같은 조인·식으로 채점했다(scratch 스크립트): 전·후 모두 TP 666 · FP 105 · FN 59 · **F1 89.0%**(09-30 §7 과 같음).

| 라벨 (ds_007) | F1 전 | F1 후 |
|---|---:|---:|
| SPOOF_POSITION_RSSI | 85.7 | 85.7 |
| SPOOF_ASM_RSSI | 89.0 | 89.0 |
| SPOOF_TELEPORT | 92.3 | 92.3 |
| 나머지 8라벨 | 100.0 | 100.0 |

**ds_008 하루치(전 수신소, 같은 방법) — 예전 ds_008 의 SPOOF_POSITION_RSSI 0.6 도 같은 원인이었다:**

| 코드 (ds_008) | 정답 | 판정 전 → 후 | F1 전 → 후 |
|---|---:|---:|---:|
| SPOOF_POSITION_RSSI | 789 | 305,498 → 791 | **0.3 → 94.3** |
| ON_LAND (사칭 판정 선박을 빼므로 따라 바뀜) | 8,705 | 7,166 → 8,614 | 89.4 → 98.6 |
| SPOOF_ASM_RSSI | 803 | 901 → 880 | 80.3 → 89.5 |
| 나머지 16코드 | | 같음 | 같음 |

### 8-4. 표 재생성 (DB, `build_ml_table.py`, 명령은 `2026-10-01-model-compare-RUN.md` §2·맛보기)

- `ml_table_ds007` — 278,310행, **이전 표와 완전 동일**(`DataFrame.equals`). 정답지 조인 100%.
- `ml_table_ds008` — 204,564행, 조인 100%. 정답 양성 19코드 전부 이전과 같음. 룰 양성(`y_rule__`)이 바뀐 것은 둘뿐:
  `SPOOF_POSITION_RSSI` **144,220 → 791**(정답 789), `ON_LAND` 4,545 → 5,557(정답 5,614). 나머지 17코드 같음.
- 위치 보고 `rssi_resid` 중앙값 +10.78 → **+0.06 dB**, 정상 선박(정답지에 `anomaly_types`·`vessel_labels` 가 한 번도 없는 MMSI) +6.0 → **+0.12 dB**
  (ds_007 은 0.00 / +0.05). `rssi_resid_mean_24h` 중앙값 12.27 → 0.48, `rssi_resid_z_24h` 58.6 → 2.05.
- `ml_table_smoke007/008`(2시간)은 DB 에서 다시 만들었고 코디네이터가 만든 표와 완전 동일(그 구간 적합은 원래 단조).
- `ml_features_percode.json` 도 다시 쓰였으나 내용 동일.

### 8-5. 모델 성능 탭 재학습 (하루치, 백업 `output/datagen/_backup_20261006/`)

소요(이 PC): XGBoost G 7초 · R 6초, kNN G 38초 · R 35초, compare_models 23초. 학습표가 같으므로 XGBoost 모델은 그대로이고 평가표 feature 만 바뀌었다.

| 코드 | 룰 전→후 | G XGB | G kNN | R XGB | R kNN |
|---|---:|---:|---:|---:|---:|
| SPOOF_POSITION_RSSI | 0.6→94.3 | 47.7→58.7 | 84.8→88.1 | 38.5→75.3 | 59.1→85.0 |
| ON_LAND | 88.5→98.5 | 90.6 | 86.0→97.9 | 89.6 | 85.7→97.5 |
| SLOT_FLOOD | 89.1 | 99.2 | 0.0→69.1 | 89.2 | 0.0→62.1 |
| SLOT_RESELECT_OUT_OF_SI | 94.8 | 95.4 | 4.4→16.1 | 96.6 | 4.0→15.5 |
| SLOT_SYNC_OFFSET_DIST | 98.9 | 68.2 | 2.2→44.4 | 99.3 | 2.2→45.4 |
| TIMEOUT_DIST_BAD | 49.1 | 53.8 | 0.0→32.1 | 49.1 | 0.0→34.7 |
| RI_DIST_BAD | 85.0 | 89.5 | 7.3→31.4 | 85.3 | 7.4→46.5 |
| SPOOF_CLONE | 86.1 | 54.1 | 0.0→49.6 | 54.1 | 0.0→50.7 |
| SPOOF_TELEPORT | 64.1 | 72.9 | 0.0→89.4 | 53.9 | 0.0→91.1 |
| CH_ALTERNATION_FAIL | 70.0 | 84.8 | 7.1→22.1 | 69.2 | 9.3→25.1 |
| 나머지 9코드 | 같음 | 같음 | 같음 | 같음 | 같음 |
| **평균 F1(학습된 코드)** | 84.7→**90.2** | 83.6→84.2 | 52.9→**72.3** | 81.8→83.8 | 51.5→**72.9** |
| **kNN Unknown(ds_008)** | | | 78.8%→**9.5%** | | 78.8%→**9.4%** |

(한 값만 적은 칸은 전후 같음.) GHOST_FLEET 은 여전히 학습 불가(수신소 1 표에 train 양성 0 — 정상).

### 8-6. 하루치 거리 공식 비교 (`compare_knn_metrics.py --fresh`, 17분)

**재현 확인**: 유클리드 gated = 새 `model_compare.json` kNN 38행 `trained·n_true·n_pred·tp·fp·fn·tn` **불일치 0**, 게이트(G 3.738039561680385 ·
R 3.7678371899468512)·코드별 임계 19/19·Unknown 비율이 `homes/datagen_G·R` 와 같음.

**공정 묶음**(지시서 §7): 버전마다 6공식 모두 `trained` 이고 평가 정답 `n_true > 0` 인 코드만 — G·R 모두 **18코드**(GHOST_FLEET 제외).
결과 JSON `fair` 와 `summary[].fair_macro`·`n_codes_fair`(`compare_knn_metrics.py:216` `fair_bundle`). 이번 하루치에서는 공식마다 학습된 코드가 같아
옛 평균과 값이 같다(맛보기에서는 공식마다 달랐다).

| 공식 | G gated | G ungated | R gated | R ungated | 1등 횟수 G (g/u) | 1등 횟수 R (g/u) | Unknown G / R | 소요 G / R(초) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 유클리드(지금) | 72.3 | 80.3 | 72.9 | 80.2 | 6 / 8 | 7 / 7 | 9.5 / 9.4 | 15 / 14 |
| 맨해튼 | 70.2 | **81.9** | 70.6 | **81.6** | 6 / **10** | 5 / **9** | 10.7 / 10.7 | 95 / 94 |
| 체비쇼프 | 77.3 | 79.1 | 77.0 | 78.5 | 8 / 9 | 7 / 8 | 4.0 / 3.3 | 125 / 122 |
| 코사인 | **78.1** | 78.9 | **78.4** | 79.4 | **11** / 8 | **11** / **9** | 2.6 / 2.7 | 128 / 124 |
| 마할라노비스 | 69.3 | 78.3 | 70.0 | 80.4 | 4 / 6 | 3 / 5 | 10.6 / 10.7 | 15 / 14 |
| NCA | 69.4 | 68.3 | 73.4 | 78.7 | 5 / 4 | 8 / **9** | 2.4 / 8.2 | 176 / 93 |

(평균 F1 %, 공정 묶음 18코드. 1등 횟수 = 코드마다 F1 최고 공식에 1점, 동점이면 함께 — 100% 동점 코드가 많아 합이 18보다 크다.
NCA: 표본 2만 행·클래스 19, 반복 G 11 · R 8 → 둘 다 수렴. 마할라노비스: 수축 0.0012, 하한 적용 0개. 버전당 30분 넘은 공식 없음.)

**쉬운 해석 (이 결과에서 보이는 것만)**

- **gated(운영 판정) 순위는 대부분 Unknown 게이트 효과다.** 코사인·체비쇼프가 유클리드보다 5~6%p 높은데, 같은 공식의 ungated 는 오히려 유클리드보다
  1~2%p 낮다. 차이는 Unknown 비율(9.5% → 2.6~4.0%)에서 온다. 가장 큰 예: `SLOT_SYNC_OFFSET_DIST` 유클리드 gated 44.4 · ungated 99.1 —
  이웃은 잘 찾는데 게이트가 양성 행을 Unknown 으로 돌린다. 코사인(98.2)·체비쇼프(94.3)는 이 행들이 게이트 안에 든다.
- **ungated(이웃 품질)는 다섯 공식이 78~82% 안에 몰려 있다.** 맨해튼이 +1.4~1.6%p 로 가장 높고 1등 횟수도 가장 많지만(10·9회), 차이가 작아
  "유클리드보다 확실히 낫다"고 할 공식은 없다.
- **코사인** — 크기를 버리고 방향만 본다. 정적 정보·기지국 사칭(`SPOOF_STATIC_DATA` 99.9, `SPOOF_BASE_STATION` 100)은 가장 잘 잡지만,
  속도 크기가 핵심인 `SPOOF_TELEPORT` 는 48.9(유클리드 89.4)로 무너진다.
- **체비쇼프** — 가장 크게 다른 축 하나만 본다. `CH_ALTERNATION_FAIL` 57.2(유클리드 22.1)처럼 한 축이 결정적인 코드에 강하다.
- **마할라노비스** — gated 가 가장 낮고(69~70) ungated 는 유클리드와 비슷하다. 상관을 지워도 이 feature 들에서는 이웃이 더 좋아지지 않았다.
- **NCA** — 버전에 따라 흔들린다. G 는 `SLOT_RESELECT_OUT_OF_SI` 를 86.0 으로 크게 올렸지만(다른 공식 9~28) `ON_LAND` 41.2·`SLOT_FLOOD` 26.4 로 무너져
  평균이 가장 낮고, R 은 gated 73.4 로 유클리드보다 조금 높다. 층화 표본 2만 행(정상 비중이 낮음)으로 배운 축이 코드마다 득실이 갈린다.
- 정리: **운영 판정 점수만 보면 코사인·체비쇼프가 좋지만, 그 이득은 공식 자체보다 게이트에 덜 걸리는 데서 온다.** 공식을 바꾸기 전에
  게이트(정상 행 p99)부터 다시 보는 것도 방법이다(결정은 사용자).

### 8-7. 탭 `📏 거리 공식 비교` 에 덧붙인 것 (`static/index.html:611`·`:622~`, API `app.py:201`)

표는 그대로 두고 위에 셋을 붙였다. 인라인 SVG(외부 라이브러리 없음), 색은 기존 테마 변수(라이트/다크 자동), `viewBox` + `width:100%` 라
모바일 폭에서 줄어든다. 가로 막대라 좁은 폭에서도 공식 이름이 겹치지 않는다.

1. **데이터 범위 띠** `metricsBand` — 학습표·평가표 이름, 구간(KST)·시간 길이, 행 수, 결과 만든 시각·커밋. 학습 구간 < 24시간이면 노란 띠
   "⚠ 맛보기(○시간) 결과 — 코드 대부분이 학습되지 않아 순위를 읽으면 안 됩니다".
2. **공식별 평균 막대** `metricsBars` — 6막대, 유클리드("지금")는 다른 색, 막대 끝에 값(%)과 유클리드 대비 ±%p. G/R·gated/ungated·지표 전환을 따른다
   (지표가 정밀도/재현율/정확도면 그 평균). 제목 옆에 공정 묶음 코드 수. `fair` 가 없는 옛 결과 파일이면 F1 만 옛 평균으로.
3. **코드별 1등 횟수 막대** `metricsWins` — 공정 묶음 코드마다 최고 공식에 1점(동점 함께), 모든 공식이 0 인 코드는 세지 않음.

`/api/knn_metrics` 는 결과 JSON 의 `fair` 를 함께 돌려준다. 모델 성능 탭·군집 지도 탭 코드는 바꾸지 않았다(`/api/compare` 200).

확인: 임시 콘솔(포트 8799)의 실제 `/api/knn_metrics?version=G|R` 응답(공식 6 · 행 228 · summary 12 · fair 18코드)을 페이지 스크립트(node, 가짜 DOM)에
물려 그렸다 — SVG 2개·막대 12개·범위 띠·표 2개, 숫자가 §8-6 표와 일치(1등 횟수 포함). 맛보기 JSON 으로는 노란 경고가 뜨는 것도 확인.
실제 브라우저 화면은 Chrome 확장이 이 PC 의 localhost 를 열지 못해(오류 페이지) 보지 못했다. 임시 콘솔은 내렸다.

### 8-8. 불변 확인

- `git diff 7c966f0 -- src/aisint/engines/knn src/aisint/core` **0줄**. `homes/realsea` 전 파일·`output/knn/test_eval_log.jsonl` sha256 전후 같음. `run_test_eval.py` 안 돌림.
- `output/datagen/threat_df.parquet`·`threat_events.parquet` 는 측정 중 덮어써져 백업본으로 되돌렸다(`asm_df` 는 안 바뀜).
- 새 절대경로·비밀번호 0건. 백그라운드에 남긴 프로세스 없음.

### 8-9. 확인하지 못한 것 · 임의로 정한 값

- 실제 브라우저 화면(위). 첫 화면 확인을 부탁드린다.
- `run_asm.py` 전체(ASM 7코드) 재측정 — 슬롯맵 조회가 끝나지 않아 SPOOF_ASM_RSSI 만 같은 식으로 쟀다. 나머지 ASM 6코드는 RSSI 를 쓰지 않는다.
- 임의로 정한 것: 기준 구간 = 표본 최다 구간(동수면 가까운 쪽), 정상 선박 = 정답지에 이상·피해 표시가 한 번도 없는 MMSI, 공정 묶음 평균에서 예측 0 인
  코드의 정밀도 = 0, 1등 횟수에서 모든 공식이 0 인 코드 제외.
- 남은 Unknown 9.5% 의 구성은 조사하지 않았다(한 자릿수라 지시서 조건은 만족).

## 9. macro F1 추가 (코디네이터, 2026-10-06 사용자 요청 "F1 에 더해 macro F1 로도 비교")

- **정의**: 코드마다 macro F1 = (위반 F1 + 정상 F1) ÷ 2 — sklearn `f1_score(average="macro")` 와 같다. 정상 F1 = 2·TN / (2·TN + FN + FP).
  정상 행이 압도적으로 많아 정상 F1 은 거의 1 이므로 값은 대개 50~100%. (기존 "평균 F1" 은 코드들의 위반 F1 평균 그대로.)
- `scripts/datagen/compare_knn_metrics.py`: `binary_macro_f1`·`add_macro_f1`, `STATS` 에 `macro_f1` → rows 에 `macro_f1`, summary `fair_macro.macro_f1`.
  `--add-stats-only` = 학습·판정 없이 기존 결과 파일에 파생 지표만 덧붙인다(이번 하루치 결과에 이 방법으로 추가 — 기존 값 변경 0, 백업
  `output/datagen/_backup_20261006/knn_metric_compare.dayrun_before_macro.json`). 새로 돌리면 자동으로 들어간다.
- 탭: 지표 선택에 `macro F1` (막대·1등 횟수·코드별 표가 모두 그 기준), 공식별 요약 표에 "평균 macro F1" 열.
- 검증: 19개 행을 혼동표로 되살려 sklearn macro F1 과 대조 불일치 0, API 응답·페이지 스크립트 렌더(node)로 막대 값 확인.

| 평균 macro F1 (%, 공정 묶음 18코드) | 유클리드 | 맨해튼 | 체비쇼프 | 코사인 | 마할라노비스 | NCA |
|---|---:|---:|---:|---:|---:|---:|
| G gated | 85.8 | 84.8 | 88.4 | **88.8** | 84.3 | 84.2 |
| G ungated | 89.9 | **90.7** | 89.2 | 89.2 | 88.8 | 83.6 |
| R gated | 86.2 | 85.0 | 88.2 | **89.0** | 84.7 | 86.4 |
| R ungated | 89.9 | **90.6** | 89.0 | 89.5 | 90.0 | 89.1 |
