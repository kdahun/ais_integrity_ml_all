# 위험도 분석 결과 표출 1단계 — 실해역 ML 예측 · 위험 해역 지도 탭 · ML 결과 표 · 위협 종별 집계 탭 (개발자 A)

- 날짜: 2026-10-08
- 브랜치: `feat/datagen-viewer` 에 이어서 (HEAD 48bedf1)
- 사용자 결정(2026-10-08, 인터뷰로 확정):
  1. 부산 실해역 데이터에도 19코드 모델(XGBoost·kNN, 버전 G·R)을 돌려 결과를 낸다. 지금은 ds_008 에만 돌린다.
  2. 무결성 판정 콘솔(8765)에 **위험 해역 지도 탭**을 추가한다. ds_008 과 부산 실해역을 전환해 본다.
     "어느 해역의 위반이 더 나쁜가"를 **수신 상태(SNR·RSSI) 지도와 위반 지도를 나란히** 놓고 본다.
  3. 지도 아래에 **ML 결과 표**(기준별 필터·지도 연동·맞음/틀림 표시)를 둔다.
  4. **위협 종별 집계 탭**을 따로 둔다.
  5. 위험 등급 승격 규칙(`risk/score.py` §3·§4)으로 "우선 처리 선박"을 올리는 것은 **2단계** — 이번에는 표에 점수 열 자리만 잡는다.
- 산출물의 용도: **사용자가 이 화면으로 분석하며 입력 데이터(라벨링·hold·feature)를 고치고, 그림이 분석 보고서·연차 보고서에 들어간다.**
  그래서 (ㄱ) PNG·CSV 로 내보낼 수 있어야 하고 (ㄴ) 모든 수치의 기준을 화면과 문서에 적을 수 있어야 하며 (ㄷ) 다시 돌려도 같은 그림이 나와야 한다.

## 0. 코디네이터가 확인한 사실 (개발자가 다시 재지 않아도 됨)

- 실해역 DB(`AIS_REAL_DB_NAME`=`ais_analysis_db`, `v_vsi`): 1,051,369행 · 선박 1,173척 · 수신소 site 1 818,047 / 2 192,588 / 7 32,851 / 8 7,883.
  기간은 **2026-06-09 17:56 ~ 06-10** 이틀이 거의 전부(100만 행)이고 07-30~31 에 4만 행이 더 있다. `v_vsi` 에는 위치가 없다 — 메시지 표(`ais_msg_1/2/3/18/…`)에서 붙인다.
- 실해역 site 1 하루치를 시간대별로 세면 배가 많은 시간(23시 211척 · 08시 250척)에 SNR 중앙값 30~31 dB, 적은 시간(16~17시 149~163척)에 35~38 dB 다.
  즉 "선박 수 ↑ → SNR ↓" 가 실해역에 **실제로 있다**. 생성 데이터에는 없는 현상이다(아래).
- 생성기의 RSSI·SNR 은 **수신소 거리 + 가우스 잡음만**으로 만든다(`integrity_msg_generator/.../datagen/rssi/RssiFit.java:130,143`). 시간대·혼잡·해역 환경은 들어 있지 않다.
  그래서 ds_008 의 수신 상태 지도는 평평하게 나오는 것이 정상이며, 화면에 그 사실을 써 둔다.
- `output/datagen/ml_table_ds008.parquet`(204,564행, 114열)에는 lat·lon 이 없다. `vsi_time·mmsi·frame·vsi_slot·channel·site_id` 로 DB 메시지 표와 조인해 위치를 붙여야 한다.
- 기존 실해역 룰 판정은 `output/datagen/threat_df.parquet`(694,420행, 위치·RSSI·SNR·19코드 bool 포함)에 있다. 단 그 표의 `vsi_time` 은 2020-03-11 로 찍혀 있다(옛 적재의 프레임 시각 재구성). **이번 표는 DB 에서 새로 만든다.**
- 타일 지도 서버는 사용자 PC 의 `localhost:8080`(`/styles/dark-matter/{z}/{x}/{y}.png`). 현재 꺼져 있다(코디네이터 확인 시점). 사용자가 켠다. 꺼져 있어도 화면이 동작해야 한다.
- `scripts/datagen/build_ml_table.py --name` 모드는 생성 DB(`dbconf.dsn()`)와 정답지가 **필수**다. `apply_real.py` 는 옛 `output/shared` 를 읽는 9코드용이라 이번 일에 쓰지 않는다.
- `src/aisint/risk/threats.py`: `threat_of(code)` → 위협 1~5(`rank`, `impact` H/M/L), `subthreat_of(code)`. 19코드 매핑은 이미 표에 있다.
- `src/aisint/engines/threat/rssi.py`: 거리 모델 `fit_distance_model`·`residual`, 행당 잡음 σ `NOISE_STD_DB=10`. SPOOF_POSITION_RSSI 룰이 잔차에 쓰는 문턱은 `rules.py` 의 `pos_rssi` 를 따라가 **같은 값**을 쓴다(새로 정하지 말 것).

## 1. 할 일 (순서대로, 단계마다 커밋 + `send --type status`)

### (a) 실해역 19코드 표 — `build_ml_table.py --real`
1. 새 모드 `--real --since --until --site 1 --name real`:
   - DB 는 `aisint.dbenv.connect(dbenv.REAL)`(= `AIS_REAL_DB_NAME`). 생성 DB 거부 검사가 실해역 모드에서는 반대로 **생성 DB 이름을 거부**하게.
   - 화이트리스트 `config/base_station_whitelist_real.csv`.
   - 정답지 없음: `y_truth__*` 열을 **만들지 않는다**. `truth_matched=False`, `truth_msg=""`. 하류(compare·예측)가 `y_truth__*` 없는 표를 받아도 죽지 않게.
   - `grp`/`split` 열: 실해역은 전부 `"real"`.
   - feature 는 ds_007/008 과 **같은 36개·같은 정의**. `ml_features_percode.json` 을 덮어쓰면 기존 models_G/R 과 어긋나니 실행 전 백업하고 실행 후 diff 0 을 확인(지난번 교훈).
   - 구간: DB 전체(`min(recv_time)`~`max(recv_time)`, 07-30~31 꼬리 포함). 수신소 site 1 만 feature 행으로(룰 판정 자체는 기존대로 구간 전체).
2. 산출: `output/datagen/ml_table_real.parquet` + `.meta.json`(구간·행 수·선박 수·코드별 룰 양성·whitelist 경로). 행 수가 DB site 1 행 수와 어떻게 다른지(VDO·필터) meta 와 CHANGES 에.

### (b) 예측 스크립트 — `scripts/datagen/predict_ml.py`
3. `predict_ml.py --table ml_table_<x>.parquet --version G|R [--models] [--homes]`:
   `compare_models.py` 의 `predict_xgb`/`predict_knn` 을 **그대로 재사용**(복붙 금지 — import). 학습은 하지 않는다.
   행마다 코드별 XGBoost 확률·판정, kNN 투표·판정·Unknown 을 낸다.
4. 산출 `output/datagen/pred_<x>_<v>.parquet`(행 키 = ml_table 과 같은 index, 열 `xgb_p__CODE`, `xgb__CODE`, `knn__CODE`, `knn_unknown`).
   ds_008 유클리드·G 로 돌린 결과가 `model_compare.json` kNN 행과 **코드별 tp/fp/fn/tn 완전 일치**해야 한다(재현 확인).

### (c) 지도용 표 — `scripts/datagen/build_risk_map.py`
5. `build_risk_map.py --dataset ds_008|real`:
   ml_table + pred(G·R) + **위치(DB 메시지 표 조인)** + 룰 판정 + RSSI 잔차(`rssi_resid` 는 표에 이미 있음) + SNR → `output/datagen/risk_map_<x>.parquet`.
   열: `mmsi, vsi_time, site_id, lat, lon, msg_type, rssi, snr, rssi_resid, dist_site_km, y_rule__*, y_truth__*(ds_008 만), xgb_{G,R}__*, knn_{G,R}__*, knn_unknown_{G,R}`.
   위치 조인율(행 중 lat·lon 붙은 비율)을 meta 에. 위치 없는 행(정적 메시지 등)은 지도에서 빼되 표(§e)에는 남긴다.
   격자 칸 id(`cell`)는 **서버가 요청 시 계산**(격자 크기가 화면에서 바뀜) — 표에 박지 않는다.

### (d) 지도 탭 `🌊 위험 해역` — 콘솔 `index.html` + `app.py`
6. 상단 조작: 데이터(ds_008 / 실해역) · 수신소(실해역 1·2, ds_008 1) · 날짜 · 격자(0.5 / **1** / 2 km, 위경도 정사각) · 시간 슬라이더(1시간) + "전체 합산" 버튼.
   **데이터 범위 띠**(거리 공식 비교 탭과 같은 양식): 데이터·구간(KST)·행·선박 수·위치 조인율·표 만든 시각·커밋. 실해역은 **"정답 없음 — 룰/ML 판정만"** 을, ds_008 은 **"생성기 RSSI·SNR 은 거리+잡음만 — 수신 상태 지도가 평평한 것이 정상"** 을 띠에 쓴다.
7. **두 지도 나란히, 같은 격자, 확대·이동·마우스 올림 동기화.** 왼쪽 수신 상태, 오른쪽 위반. 칸에 마우스를 올리면 양쪽 같은 칸이 강조된다.
   배경은 타일(§0 주소, `.env.local` 의 `AISINT_TILE_URL`, 기본값 `http://localhost:8080/styles/dark-matter/{z}/{x}/{y}.png`, `/api/state` 로 페이지에 전달 — **코드에 호스트를 박지 말 것**, 기존 `rules_view/p3_ml.py:196` 처럼 하면 안 된다).
   타일이 안 뜨면(HEAD 실패) 배경 없이 `config/sea_mask.json` 의 육지 칸을 회색으로 깔고 "타일 서버 없음" 표시.
   지도 라이브러리: 외부 CDN 금지(사내망). Leaflet 을 쓰려면 `static/vendor/leaflet/` 에 동봉(라이선스 파일 포함). 아니면 지금 콘솔처럼 canvas 로 직접.
8. **집계는 선박 단위.** 칸×시간대마다 "그 칸에 있었던 서로 다른 배 수"를 분모로. 배 3척 미만 칸은 회색("표본 부족"). 이유: 말 많은 배 한 척이 칸 색을 정하면 안 된다(RSSI 버그 때 440056090 교훈).
9. 왼쪽 **수신 상태 층** 4개(선택):
   | 층 | 칸 값 | 뜻 |
   |---|---|---|
   | SNR 중앙값 | 배별 SNR 중앙값 → 칸 중앙값 | 시간대·혼잡에 따라 나빠지는 해역 |
   | SNR 문턱 미만 비율 | SNR < 문턱인 배 비율 | 보고서에 "○ dB 미만 ○%" 로 적는 값 |
   | RSSI 잔차 중앙값 | 거리 기대값 대비 dB(배별 중앙값 → 칸 중앙값) | 거리 효과를 뺀 환경 영향 |
   | **환경 지수** | 그 칸·시간대 배들 중 잔차 ≤ −X dB 인 배 비율 | **여러 배가 함께 낮으면 환경, 한 배만 낮으면 그 배** |
   - SNR 문턱은 **표준·논문 출처**로 정하고 출처(문서·절)를 범례와 CHANGES 에 쓴다. 실해역 분포로 정하지 않는다(사용자 원칙). 출처를 못 찾으면 값을 비워 두고 `ask` 로 코디네이터에게 묻는다 — 임의로 넣지 말 것.
   - X 는 SPOOF_POSITION_RSSI 룰이 쓰는 잔차 문턱과 같은 값(§0).
10. 오른쪽 **위반 층**:
    - 위반 선박 비율: 위반 1건 이상인 배 ÷ 칸의 배. 필터: 위협 1~5 / 코드 / 전체.
    - 영향등급 가중 점수: 배별 최고 등급 H=3·M=2·L=1 합 ÷ 배 수. 범례에 **"임시 가중치"** 명시.
    - 판정기 전환: 룰 / XGBoost / kNN(각 G·R) / 정답지(ds_008 만). kNN Unknown 은 위반 아님으로(운영 규칙과 동일) 세되 Unknown 비율을 따로 표시.
    - ds_008 만: **오탐 지도**(판정기 위반·정답 정상인 배 비율) / **미탐 지도**(정답 위반·판정기 정상).
11. **칸 클릭 상세**(지도 아래 오른쪽): 시간별 SNR 중앙값 선 + 배 수 막대 겹침, RSSI 잔차 분포, 코드별 위반 배 수, 배 목록(mmsi·행·위반 코드·SNR·잔차). 배를 클릭하면 §e 표가 그 배로 걸러진다.
12. **칸×시간대 산점도**(지도 아래 왼쪽): 점 = 칸×시간대, x = 선택한 수신 상태 층 값, y = 선택한 위반 층 값. 영역 드래그 → 지도에서 그 칸들 강조 + §e 표 필터 + CSV(칸·시간대·배 목록). 이것이 hold/feature 결정의 입력이다.
13. **내보내기**: 지도 두 장·산점도 PNG(캡션에 데이터·구간·수신소·격자·층·판정기·배 수·커밋 자동), 칸 집계 CSV. 라이트/다크 둘 다, 모바일 폭에서 깨지지 않게. 기존 탭 3개 동작 불변.
14. API: `/api/risk_map?dataset&site&date&grid&hour&layer_l&layer_r&judge&version&filter` → 칸 집계 JSON(캐시: 표 mtime + 파라미터). 1M 행 집계가 1초 안에 돌아오게(pandas groupby, 필요하면 사전 집계).

### (e) ML 결과 표 (지도 탭 아래)
15. 행 = 배 × 코드 × 시간대. 열: 시간대·mmsi·코드·위협(1~5)·영향등급·룰·XGB(확률)·kNN(투표·Unknown)·정답(ds_008)·수신소·칸·SNR 중앙값·잔차 중앙값·**우선 처리 점수(비움, "2단계")**·**확인(맞음/틀림/보류)**.
16. 필터: 위협·코드·판정기·확률 범위·시간대·칸·"룰과 ML 이 다른 것만"·"확인 안 한 것만". 정렬·페이지. CSV 내보내기(필터 적용분).
17. **확인 표시**는 서버에 저장: `POST /api/risk_review` → `output/datagen/risk_review.jsonl` **append-only**(dataset·mmsi·code·hour·verdict·memo·시각). 같은 키의 마지막 줄이 현재 값. 표·집계(§f)가 이것을 읽는다. output 은 git 밖.

### (f) 집계 탭 `📋 ML 결과`
18. 데이터(ds_008/실해역) · 버전 G/R · 모델(XGB/kNN/룰) 전환. 위협 1~5 × 영향등급 H/M/L: 탐지 건수·배 수·비율 막대 + 표.
    - ds_008: 위협별 정밀도·재현율·F1(정답지).
    - 실해역: **룰 일치율**(코드별 ML∧룰 / ML∨룰, ML 만 / 룰 만 건수) + **수동 확인 대비**(확인한 n건 중 맞음 비율). "정답 없음" 띠.
19. 지도 탭과 같은 내보내기(PNG·CSV).

### (g) 문서
20. `2026-10-08-risk-map-RUN.md`(실해역 표 → 예측 → 지도용 표 → 콘솔, 다시 돌리는 법, 소요 시간), `2026-10-08-risk-map-CHANGES.md`(파일:줄 · 실해역 표 수치 · 재현 확인 · SNR 문턱 출처 · 임의로 정한 값 목록 · 못 한 것).
    콘솔 README(있으면)에 탭 2개 추가.

## 2. 검증 = 완료 조건

- ds_008 유클리드·G 예측 = `model_compare.json` kNN 행과 tp/fp/fn/tn 완전 일치, XGBoost 도 코드별 F1 일치.
- 실해역 표: 행 수·선박 수가 DB site 1 과 설명 가능하게 맞고, 위치 조인율 ≥ 95%(아니면 이유).
- `ml_features_percode.json` diff 0, `output/knn/homes/realsea`·`output/knn/test_eval_log.jsonl` 불변(md5), `engines/knn/*`·`core/*` diff 0, 엔진 본체 9코드 rulebase/xgb/knn 불변.
- 코드에 호스트·절대경로·비밀번호 0건(타일 주소는 `.env.local`).
- 탭 2개: API 응답 + 페이지 스크립트(node 가짜 DOM)로 지도 둘·산점도·표·집계가 그려지는지. 타일 서버가 켜져 있으면 실제 브라우저 스크린샷(`.\run_console.ps1` → http://localhost:8765). 기존 탭 3개 불변.
- 집계 응답 1초 이내(실해역 전체, 1 km, 전체 합산).
- CHANGES 에 "임의로 정한 값" 목록(H/M/L 가중치, 최소 배 수 3, 격자 기본 1 km, 색 구간 …).

## 3. 하지 않는 것

- 모델 재학습, 룰 문턱 변경, 운영 kNN 거리 공식 변경, 실해역 kNN(`homes/realsea`)·`run_test_eval.py`, 동결본·생성기 저장소.
- 승격 규칙(`risk/score.py` §3·§4) 구현 — 2단계. 점수 열 자리만.
- ds_008 을 입력 수정 근거로 쓰는 기능(예: ds_008 확인 표시로 라벨 바꾸기) — 표시는 가능하되 CHANGES 에 "보고서 검증용, 수정 근거 아님" 명시.
- `.claude/`·`src/aisint/data_cache/*.parquet`·`output/` 커밋.

## 4. 보고

마지막 `worker_done` 은 사용자가 읽는다 — **한국어로, ML 초심자 기준으로 쉽게**: (1) 실해역 표·예측 수치(행·배·코드별 탐지·룰 일치율·Unknown) (2) 재현 확인 (3) 탭 2개에 무엇이 있고 어떻게 읽는지(스크린샷 경로) (4) SNR 문턱 출처 (5) 임의로 정한 값 (6) 확인 못 한 것. 막히면 `ask` 로 코디네이터에게 묻는다 — 특히 SNR 문턱 출처, 위치 조인 방법이 애매할 때.
