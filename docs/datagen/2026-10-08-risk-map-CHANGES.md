# 위험도 표출 1단계 — 변경 정리 (개발자 A, 2026-10-08)

- 지시서 `docs/datagen/2026-10-08-risk-map-spec-A.md` · 실행 안내 `docs/datagen/2026-10-08-risk-map-RUN.md`
- 브랜치 `feat/datagen-viewer` — 커밋 `cad2834`(실해역 표) · `75cd7f3`(예측) · `8d5b080`(지도용 표) · `d5e144b`(콘솔 탭 2개) · 이 문서 커밋
- 코디네이터 결정 2건(`ask`): ① SNR 문턱은 비워 두고 `.env.local` 두 변수(값·출처) 세트(§4) ② 19코드 중 위협 배정이 없던 9코드는 `risk/threats.py` 에 **잠정** 배정(§5)

## 1. 무엇을 어떻게 했나 (파일:줄)

| 파일 | 내용 |
|---|---|
| `scripts/datagen/build_ml_table.py:40` `_window` · `:66` `_WIN` · `:75` `_pick_db` | 인자 파싱을 DB 설정 앞으로 올리고 `--real` 추가. 실해역 모드는 `dbenv.db_params(REAL)`, **생성 DB 이름(AIS_DB_NAME 값 또는 ais_datagen*)이면 거부**(생성 모드의 실해역 거부와 반대). 화이트리스트는 `AISINT_BASE_WHITELIST` 가 없으면 `config/base_station_whitelist_real.csv` |
| `:345` `load_window` | `--since/--until` 이 둘 다 없으면 WHERE 없이 DB 전체(둘 중 하나만 주면 멈춤) |
| `:520` `main_real19` + `_db_span`·`_db_site_counts` | 실해역 표 — 생성 표(`main_threat19`)와 같은 행 정의·feature 65개·룰 판정. 정답지 없음(`y_truth__*` 없음, `truth_matched=False`, `truth_msg=""`), `grp`/`split`="real". **`ml_features_percode.json` 은 덮어쓰지 않고** 코드 정의와 같은지만 검사(다르면 멈춤). meta 에 DB 수신소 행 수 ↔ 표 행 수의 차이(엔진이 안 읽는 메시지 종류별 수) |
| `scripts/datagen/predict_ml.py` (신규) | `--table --version G|R [--models] [--homes] [--out] [--verify]`. `compare_models.predict_xgb/predict_knn` 을 **import 로 재사용**. 행마다 `xgb_p__·xgb__·knn_p__·knn__·knn_unknown·knn_gate_score`. `--verify` 는 정답 열이 있는 표에서 `model_compare.json` 의 같은 버전 행과 tp/fp/fn/tn 대조(불일치면 종료 코드 2). 학습 불가 코드는 XGB 확률 NaN·판정 0, kNN 은 투표값은 남고 판정 0 |
| `scripts/datagen/compare_models.py:60` `predict_xgb(…, probs=None)` · `:84` `predict_knn(…, detail=None)` | 선택 인자만 추가(확률 배열·엔진 judge 표를 받아 간다). 반환값·판정식 불변 → 기존 채점 결과 불변 |
| `scripts/datagen/build_risk_map.py` (신규) | ml_table + pred G·R + **DB 위치 조인**(표를 만든 것과 같은 `threat/data._build_sql` 을 감싸 같은 키 site_id·mmsi·msg_type·vsi_time·vsi_slot·channel 로, 같은 행이면 RSSI 가 같아야 한다는 검산) + 룰·정답·세기·잔차·`dist_site_km`(log1p 되돌림) → `risk_map_<x>.parquet` + `.meta.json`(위치 조인율 전체/위치 메시지별). 좌표 91/181·(0,0) 은 "위치 없음". 격자 칸은 넣지 않는다 |
| `src/aisint/risk/threats.py:109` DOS codes · `:121` SPOOFING codes · `:143` EQUIPMENT_FAULT codes · `:159` `PROVISIONAL_CODES` | 9코드 잠정 배정(§5). `threat_of()`·기존 10코드·EVENT9 불변 |
| `src/aisint/apps/console/risk.py` (신규, 데이터 층) | `load`(표 mtime 캐시) · `grid_spec/cell_index`(격자, 원점 `sea_mask.json` 의 lat0/lon0) · `ship_cells → cell_level`(**선박 단위** 집계) · `risk_map`·`risk_scatter`·`risk_cell`·`risk_table`(긴 표 캐시)·`review_latest/append`·`risk_summary`·`risk_state`·`settings`(.env.local)·`tiles_ok`(HEAD 60초 캐시) |
| `src/aisint/apps/console/app.py:105` static 마운트 · `:201~` `/api/risk_state`·`risk_map`·`risk_scatter`·`risk_cell`·`risk_table`(json/csv)·`risk_review`(GET/POST)·`risk_summary` | 기존 라우트 불변 |
| `src/aisint/apps/console/static/risk.js` (신규) | 🌊 탭: 조작(데이터·수신소·날짜·격자·시간 슬라이더+전체 합산·층 2·판정기·버전·필터), 데이터 범위 띠, canvas 지도 2장(같은 보기, 타일/육지 격자, 마우스 올림 동기 강조, 클릭 상세), 칸 상세(시간별 SNR 선+배 수 막대, 잔차 히스토그램, 코드별 위반 배 수, 배 목록→표 필터), 칸×시간대 산점도(영역 드래그→지도 강조+표 필터+CSV), 내보내기(지도 PNG·칸 CSV·산점도 PNG), ML 결과 표(§e)와 확인 표시. 📋 탭: 위협별 막대·위협×등급 표·코드별 표·PNG/CSV |
| `static/index.html:121~` CSS · `:134` 단추 2개 · 끝 `<script src="/static/risk.js">` · 해시 라우팅(`#risk`·`#summary`·`#risk?dataset=real`) | 기존 탭 3개 코드 불변 |
| `.env.example` | `AISINT_TILE_URL`(다크, dark-matter)·`AISINT_TILE_URL_LIGHT`(라이트, positron — 코디네이터 후속 지시, 있고 살아 있으면 라이트 화면에서 자동 선택, `risk.js tileUrl()`)·`AISINT_SNR_THRESHOLD_DB`·`AISINT_SNR_THRESHOLD_SRC` 주석으로 추가 |
| `tests/datagen_view/risk_render_check.js` (신규) | node 가짜 DOM 으로 두 탭 렌더·숫자 대조(서버 필요) |

## 2. 실해역 표 (`ml_table_real`, 32초)

- DB `ais_analysis_db` 전체 구간 2026-06-09 17:56 ~ 07-31 09:35. 룰 판정 입력 1,036,455행(수신소 1: 808,487 · 2: 188,236 · 7: 32,065 · 8: 7,667, 전부 VDM — 실측엔 VDO 가 없다).
- **표 행 808,487 · 선박 650척 · feature 65개(ds_008 과 같은 목록)**. 실제 시각 범위 06-09 17:56 ~ 06-10 08:30(수신소 1 수집 창 14.5시간, 16시간대).
- DB 수신소 1 행 818,047 = 엔진이 읽는 메시지(1·3·4·5·6·7·12·20) 808,487 + 안 읽는 종류 9,560 (Msg 8: 2,296 · 15: 1,131 · 18: 1,740 · 19: 963 · 21: 2,446 · 24: 984). **차이 0** — VDO·시각 재조립 실패 없음. 위치 보고(1·2·3·4·11) 행 776,616(96.1%).
- `ml_features_percode.json` md5 `14975c7b…` 실행 전후 동일(덮어쓰지 않음).
- 룰 양성 (행 / 척): SPOOF_POSITION_RSSI **458,612 / 344**(행의 57% — `threats.py` 에 적힌 실해역 과검출 그대로) · SLOT_SYNC_OFFSET_DIST 192,896 / 114 · RI_DIST_BAD 132,879 / 79 · ON_LAND 28,788 / 8 · CH_ALTERNATION_FAIL 9,492 / 46 · SLOT_RESELECT_OUT_OF_SI 3,307 / 71 · TIMEOUT_DIST_BAD 557 / 3 · INTERROGATION_FLOOD 364 / 4 · GHOST_FLEET 4 / 1 · 무허가 4종·기지국 사칭 2종·정적·복제·순간이동 0.

## 3. 예측 (`pred_<x>_<v>`) 과 재현 확인

**재현 (지시서 §2 첫 줄) — 완전 일치.** ds_008 표를 G·R 로 돌려 `model_compare.json`(커밋 a33700b) 과 대조: kNN·XGB 19코드×2모델 = 38행 모두 `tp/fp/fn/tn` 불일치 0, F1 까지 같은 행 36(학습 불가 GHOST_FLEET 2행은 판정 0 확인). G·R 둘 다 같은 결과. 예측 meta 의 `verify` 에 남아 있다.

실해역 (XGB 1.6초 · kNN 36초/버전):

| 코드 | XGB G 행/척 | kNN G 행/척 | XGB R 행/척 | kNN R 행/척 | 룰 행/척 |
|---|---:|---:|---:|---:|---:|
| SLOT_SYNC_OFFSET_DIST | 187,346 / 599 | 4,034 / 13 | 167,569 / 114 | 4,261 / 7 | 192,896 / 114 |
| RI_DIST_BAD | 125,863 / 119 | 28,941 / 22 | 133,093 / 80 | 3,800 / 14 | 132,879 / 79 |
| SPOOF_POSITION_RSSI | 38,082 / 427 | 95 / 12 | 7,689 / 199 | 77 / 6 | 458,612 / 344 |
| ON_LAND | 29,074 / 16 | 0 | 30,614 / 51 | 0 | 28,788 / 8 |
| SPOOF_BASE_STATION | 7,045 / 6 | 0 | 7,045 / 6 | 0 | 0 |
| CH_ALTERNATION_FAIL | 6,040 / 21 | 83 / 3 | 9,492 / 46 | 21 / 4 | 9,492 / 46 |
| SLOT_RESELECT_OUT_OF_SI | 3,994 / 92 | 37 / 4 | 3,572 / 74 | 36 / 4 | 3,307 / 71 |
| TIMEOUT_DIST_BAD | 1,086 / 4 | 91 / 6 | 557 / 3 | 4 / 1 | 557 / 3 |
| INTERROGATION_FLOOD | 1,041 / 6 | 0 | 311 / 2 | 0 | 364 / 4 |
| SPOOF_TELEPORT | 581 / 22 | 11 / 3 | 524 / 112 | 90 / 20 | 0 |
| SLOT_FLOOD | 0 | 26 / 2 | 2,753 / 2 | 24 / 1 | 0 |
| 나머지 8코드 | 0 | 0 | 0 | 0 | 0 (GHOST_FLEET 학습 불가) |

- **kNN Unknown: 실해역 G 85.2% · R 84.6%** (ds_008 9.5%). 실해역 행이 ds_007 학습 분포에서 멀다 — kNN 은 실해역에서 사실상 Unknown 이 대부분이고 판정은 1~2% 행에만 난다. 운영 규칙대로 Unknown 은 위반 아님.
- XGB G 의 SPOOF_BASE_STATION 7,045행/6척은 룰이 0 인 곳을 ML 이 집은 것(VDO 가 없는 실측이라 룰이 못 보는 자리). 룰 일치율은 📋 탭(§6).

## 4. 지도용 표와 위치 조인

| | ds_008 | 실해역 |
|---|---:|---:|
| 행 / 선박 | 204,564 / 321 | 808,487 / 650 |
| 키 조인(표 ↔ DB) | 100.00% (RSSI 검산 불일치 0) | 100.00% (검산 불일치 0) |
| lat·lon 붙은 행 — 전체 | 92.21% | 92.29% |
| lat·lon — 위치 메시지(1·2·3·4·11) | **100.00%** (188,622행) | **96.08%** (776,616행: Msg 1 96.7% · 3 89.0% · 4 99.3%) |
| 지도에 오르는 행 / 척 | 188,622 / 297 | 746,177 / 631 |
| 소요 | 11초 | 26초 |

전체 비율이 92% 인 것은 Msg 5·20·질의·응답(좌표 없는 메시지)이 7.8% 라서다. 실해역 위치 메시지의 3.9% 는 좌표 미제공(91°/181°·(0,0))이라 뺐다 — 지시서 §2 의 "≥ 95%" 는 위치 메시지 기준으로 만족.

## 5. 임의로 정한 값 · 미정 값 (지시서 §2 마지막 줄)

| 값 | 어디 | 왜 |
|---|---|---|
| 영향등급 가중치 H=3 · M=2 · L=1 | `risk.py IMPACT_W` — 범례 "임시 가중치" | 지시서 §1-10 |
| 최소 배 수 3 (미만은 "표본 부족" 회색) | `risk.py MIN_SHIPS` | 지시서 §1-8 |
| 격자 0.5 / **1** / 2 km, 위경도 정사각(위도 1°=111.32 km, 경도는 cos(lat0) 보정), 원점 `sea_mask.json` (33.35855, 127.40741) | `grid_spec` | 벌이 달라도 같은 칸이 같은 자리 |
| 시간대 = 1시간(KST, `vsi_time` floor). "시간대 N시" 는 날짜 전체에서 그 시각(날짜를 고르면 그 날만) | `load`·`_subset` | 슬라이더 1시간 |
| 환경 지수 문턱 X = 4 dB = `rules.THRESHOLDS["rssi_resid_db"]` (SPOOF_POSITION_RSSI 와 같은 값, 새로 정하지 않음) | `RESID_X_DB` | 지시서 §0·§1-9 |
| 색 구간: dB 층은 표본 충분 칸의 5~95 백분위, 비율 층은 0~최댓값(최소 5%), 영향 점수 0~3. 왼쪽 SNR·잔차는 낮을수록 진하게 | `layerDomain`·`cellColor` | 보고서에서 "진할수록 나쁨" 한 가지 규칙 |
| 처음 보기 = 표본 충분 칸의 2~98 백분위 범위에 맞춤(더블클릭도 같다) | `denseBounds` | 먼 바다 사칭 좌표 한두 칸이 전국 보기로 만들지 않게 |
| §e 표 행 = 룰·XGB(G,R)·kNN(G,R)·정답 중 하나라도 양성인 (배, 코드, 시간대). 칸 = 그 배·시간대 평균 좌표의 칸 | `_table_frame` | 전부 넣으면 실해역 15M 행 |
| 칸 상세 배 목록 최대 60척(위반 코드 많은 순) · 잔차 히스토그램 2 dB 칸, ±30 절단 | `risk_cell`·`openCell` | 화면 크기 |
| 타일 HEAD 검사 부산 z=10 타일 1개, 1.5초 timeout, 60초 캐시 | `tiles_ok` | |
| **SNR 문턱 — 미정(비움)**. 조사: ITU-R M.1371-5 Table 7(=M.1371-6 동일) 은 수신 감도 −107 dBm @ PER 20%, 동일채널 보호비 D/U 10 dB @ PER 20% 로 적고 SNR·Eb/N0 값이 없다. Report ITU-R M.2169 §3 도 같은 값. 논문은 USU 소형위성 AIS 논문이 "GMSK AIS 최소 SNR 10 dB" 를 가정값으로 쓴다(단일 연구·가정). DB 의 `vsi_snr` 은 수신기 자체 값(기준 대역폭·잡음지수 불명)이라 dBm 감도를 SNR 로 환산할 수 없다 | `.env.local AISINT_SNR_THRESHOLD_DB`(값)·`_SRC`(출처) 세트. 비면 범례 "문턱 미정 — …", 값만 있고 출처가 비면 "출처 미기재" 경고 | 사용자 원칙(임의로 넣지 말 것), 코디네이터 결정 (1). 그동안 수신 상태 그림은 SNR 중앙값·환경 지수 층 |
| **위협 잠정 배정 9코드**: 위협 2 DOS = SLOT_FLOOD·INTERROGATION_FLOOD·GHOST_FLEET / 위협 3 스푸핑 = ON_LAND·CH_ALTERNATION_FAIL(09-30 사칭 룰 지시서 (d) "한 채널만 쓰는 사칭 송신기의 지문") / 위협 5 = SLOT_RESELECT_OUT_OF_SI·SLOT_SYNC_OFFSET_DIST·TIMEOUT_DIST_BAD·RI_DIST_BAD | `risk/threats.py PROVISIONAL_CODES` — 화면에 "잠정" 배지 | 지시서 §0 "매핑은 표에 있다" 는 코디네이터 착오로 확인. `rules.py` 절 머리글을 따름. **사용자 확정·수정 필요** |
| 수신소 선택지는 표에 있는 수신소뿐(둘 다 1) | `risk_state` | 지시서 (a) 가 feature 행을 site 1 로 못 박았다. 실해역 수신소 2 를 보려면 `--site 2 --name real2` 로 표를 따로 만들어야 한다(이번 범위 밖) |
| ds_008 확인 표시는 **보고서 검증용이며 라벨 수정 근거가 아니다** (화면에도 적음) | §e 안내문 | 지시서 §3 |

## 6. 검증 (지시서 §2)

1. **재현**: ds_008 G·R 예측 = `model_compare.json` kNN·XGB 38행 tp/fp/fn/tn 완전 일치 (§3).
2. **실해역 표**: 행·선박이 DB 수신소 1 과 차이 0 으로 설명됨(§2), 위치 조인 위치 메시지 96.1%(§4).
3. **불변**: `output/knn/homes/realsea` 전 파일 22개 + `test_eval_log.jsonl` + `ml_features_percode.json` + `model_compare.json` md5 작업 전후 동일. `git diff 9b689d7 -- src/aisint/engines/knn src/aisint/core src/aisint/engines/rulebase src/aisint/engines/xgb src/aisint/engines/threat` **0줄**(엔진 본체 전부). `run_test_eval.py`·재학습 안 돌림. 유일한 `src/aisint` 엔진 밖 수정은 `risk/threats.py`(코디네이터 결정)와 콘솔.
4. **호스트·절대경로·비밀번호**: 추가 줄에서 `192.168`·드라이브 경로·`/Users`·password 검색 0건. 타일 주소는 `.env.local`(기본값만 `localhost`, 지시서 §1-7 대로).
5. **탭 2개 — API + node 가짜 DOM**(`tests/datagen_view/risk_render_check.js`, 임시 콘솔 :8799): ds_008·실해역 각각 탭 뼈대, 칸 집계(ds_008 1,480칸·297척 / 실해역 2,438칸·631척), 띠 문구(정답 없음 / 생성기 RSSI), 범례, SNR 문턱 미정 문구, 환경 지수 X, 산점도(점 323 / 7,258), 칸 상세(배 수가 집계와 같음), 표(3,652행 / 8,838행)와 필터(룰≠ML·XGB → 2,405 / 4,013행), 판정기 xgb·knn 전환, ds_008 오탐 지도, 📋 탭 3조합(띠·막대·표·F1 열·룰 일치율·수동 확인·잠정 배지) — **전부 통과**.
6. **실제 브라우저**: Chrome 확장은 이 PC 의 localhost 를 여전히 못 열어(오류 페이지), 설치된 chrome.exe 를 헤드리스로 돌려 찍었다(타일 서버가 켜져 있어 배경 지도 포함). `output/datagen/screenshots/console_risk_light.png`(ds_008, 라이트) · `console_risk_dark.png` · `console_risk_mobile.png`(420px 폭) · `console_risk_real_light.png`(실해역) · `console_summary_light.png`(📋 ds_008 XGB) · `console_summary_real_knn.png` · `console_risk_real_light_positron.png`(라이트 타일 positron, `AISINT_TILE_URL_LIGHT`). 마우스 올림·드래그·클릭·PNG 저장 단추는 헤드리스로 못 눌렀다 — node 검사와 함수 호출로만 확인.
7. **집계 1초 이내**: 실해역 1 km 전체 합산 첫 요청 0.10~0.15초(룰·XGB·kNN), 0.5 km 0.12초, 산점도 0.11초, 칸 상세 0.08초, 📋 집계 0.04~0.07초, §e 표 첫 요청 0.5초(캐시 후 0.05) — curl 실측 `/api/risk_map` 0.15초·365 KB.
8. 기존 탭 3개: `/api/compare`·`/api/knn_metrics`·`/api/map` 200, 코드 불변.
9. 임시 콘솔(:8799)은 확인 후 내렸다. 백그라운드에 남긴 것 없음.

## 7. 화면 읽는 법 (ML 초심자용, 짧게)

- **🌊 위험 해역**: 왼쪽 지도는 "이 해역에서 신호가 얼마나 잘 들리나"(SNR 중앙값: 밝을수록 좋음, 진할수록 나쁨), 오른쪽은 "이 해역의 배 중 몇 %가 위반인가". 둘 다 **배 수로 나눈 비율**이라 말 많은 배 한 척이 색을 정하지 않는다. 회색 칸은 배가 3척 미만이라 믿을 수 없는 칸. 두 지도가 같은 자리에서 같이 진하면 "환경이 나쁜 곳에서 위반이 많이 잡힌다"(판정기가 환경을 위반으로 오해할 수 있다는 신호).
- **산점도**: 점 하나 = 칸 하나의 한 시간. 오른쪽 아래(신호 좋고 위반 적음)가 정상, 왼쪽 위(신호 나쁘고 위반 많음)가 의심. 영역을 드래그하면 그 칸들이 지도에 표시되고 아래 표가 그 배들로 걸러진다 — hold/feature 를 고칠 입력.
- **ML 결과 표**: 배·코드·시간대마다 룰/XGB(확률)/kNN(투표)/정답(ds_008)이 뭐라 했는지. "룰과 ML 이 다른 것만" 을 켜면 둘이 갈린 행만 남는다. 맞음/틀림/보류를 누르면 파일에 쌓이고 📋 탭의 "수동 확인 대비"에 반영된다. "우선 처리 점수"는 2단계 자리.
- **📋 ML 결과**: 위협 1~5 별로 몇 척·몇 행을 잡았나. ds_008 은 정답지가 있어 정밀도·재현율·F1, 실해역은 정답이 없어 "룰과 얼마나 겹치나"(일치율)와 "사람이 확인한 것 중 맞음 비율"로 본다.

## 8. 확인하지 못한 것 · 남은 것

- 실제 마우스 조작(올림 동기 강조·드래그 선택·클릭 상세·PNG 저장)은 브라우저에서 사용자가 한 번 눌러 봐야 한다. PNG 저장은 타일 서버가 다른 출처(포트)라 **CORS 를 허용하지 않으면 canvas 가 오염돼 저장이 막힐 수 있다** — 그때는 화면에 안내가 뜨고, 타일 서버를 끄면(육지 격자 배경) 저장된다.
- SNR 문턱 값(§5) — 사용자가 출처 있는 값을 정하면 `.env.local` 두 줄로 바로 반영.
- 위협 잠정 배정 9코드(§5) — 사용자 확정.
- 실해역 수신소 2 표(`--site 2`)는 만들지 않았다(지시서 (a) 는 site 1).
- 실해역에서 kNN 이 85% Unknown 인 원인(어느 feature 가 먼가)은 조사하지 않았다 — 10-06 §5 와 같은 방법으로 볼 수 있다.
- 승격 규칙(`risk/score.py` §3·§4)은 2단계 — 표에 열 자리만.
