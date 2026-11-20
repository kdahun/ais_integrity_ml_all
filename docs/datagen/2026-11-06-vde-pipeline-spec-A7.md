# 지시서 A7 — VDE-TER 적재 → 룰 → ML → 콘솔 (ds_025~032 학습 · ds_033 평가) (2026-11-06)

작성: 코디네이터. 사용자 결정(2026-11-06): 기존 ds_025~033 에 VDE-TER 층을 **덧붙이고**, AIS·ASM 때처럼 끝까지(적재·룰·ML·
콘솔) 만든다. 사용자는 내일 아침 직접 검사한다. 생성기 쪽은 개발자 B7 이 동시에 진행한다
(`integrity_msg_generator/docs/refactor/2026-11-06-vde-violation-layer-spec-B.md` — **§3 위반 표 · §4 manifest 계약을 먼저 읽을 것**).

## 0. 목적

VDE 위반 5코드(아래)를 룰로 판정하고, AIS 15코드와 같은 규약으로 XGBoost·kNN(G 정답 학습 · R 룰 학습)을 학습해 ds_033 VDE 층으로
한 번 채점한다. 결과를 콘솔에서 볼 수 있게 한다.

코드: `VDE_NO_ALLOC` · `VDE_RR_FLOOD` · `VDE_SLOT_MISUSE` · `VDE_BB_INVALID` · `VDE_SHORE_SPOOF` (종류는 `코드:종류`, 채점은 코드 단위
+ 종류별 보조표).

## 1. 반드시 지킬 것

- **AIS·ASM 쪽 불변**: 기존 테이블 행 삭제·`--rebuild`·TRUNCATE 금지. 기존 ml_table·모델·OOF·pred·채점 원장 기존 행 불변.
  AIS 15코드 결과(ds_033 G XGB 96.2 등)가 그대로인지 끝에 다시 확인해 CHANGES 에.
- 엔진 본체 `engines/knn/*` · `core/*` · `engines/rulebase/*` · `engines/xgb/*` · `contract.py` 수정 금지. VDE 판정은 **새 엔진**
  `src/aisint/engines/vde/`(ASM 엔진 `engines/asm` 과 같은 모양, `engines.register()` 로 꽂음).
- `output/knn/test_eval_log.jsonl` 손대지 말 것 · `run_test_eval.py` 실행 금지.
- 평가 벌은 **한 번만 채점**: `output/datagen/eval_scoring_log.jsonl` 에 `eval_truth=ds_033`, `scope="VDE"` 새 행으로 1회
  (기존 AIS ds_033 행과 구분). 조정은 학습 8벌 가족 4겹 OOF 로만.
- 분할은 MMSI 단위·가족 60%: 기존 `output/datagen/ship_groups.json` 을 **읽기만** 해서 같은 배는 같은 무리. 거기 없는 MMSI
  (해안국·가짜 ID)는 결정적 해시로 배정하고 경고. 같은 MMSI 가 학습·평가에 동시에 있으면 안 됨(평가 벌은 ds_033 이라 시간도 분리됨).
- **feature 금지**: mmsi 자체, 룰 판정값, 정답 전용 열(`station_role`·`tx_lat/lon`·`tx_antenna_m`·`hold_reasons`). 증거
  측정값(예: 이 송신원에게 마지막 #4 이후 TDMA 프레임 수, 최근 7 s #90 수, 거리별 기대 RSSI 대비 잔차, 주장 국까지 거리,
  txlog 의 같은 슬롯 존재 여부)은 합법 — AIS 쪽과 같은 원칙.
- hold 행(`ALLOC_UNHEARD`·`TXLOG_GAP` 등 룰이 보류한 행)은 해당 코드 학습·평가에서 제외(행 전체 제외 금지).
- 문턱은 표준 숫자(지시서 B §3 의 출처). `VDE_SHORE_SPOOF:RSSI` 문턱만 표준 숫자가 없으니 **학습 8벌 잔차 분포 통계**로 정하고
  근거를 문서에(평가 벌 보지 말 것).
- 정답지는 DB 에 넣지 않고 parquet 조인(기존 규약). 비밀값은 `.env.local` 만, DB 비밀번호 출력 금지. 절대경로 금지.
- 콘솔: 기존 기능 전부 유지. CDN 금지 규칙은 coast_ui 쪽이지만 콘솔도 새 외부 의존 추가 금지. coast_ui 는 이번 범위 밖.
- 학습·채점 실행은 위임됨(사용자 "처음부터 끝까지"). 서버는 띄워 둔 채 끝내지 말 것(검사용으로 잠깐 띄웠다면 내릴 것).
  `git commit` 금지(코디네이터가 사용자 확인 후).

## 2. 순서

### 단계 0 — B7 데이터 오기 전에 (바로 시작)

1. **VDE 패킷 디코더** `src/aisint/vde/decode.py`(또는 엔진 안): M.2092-2 Annex 4 표 35~51(#0·#4·#13·#20~22·#74~76·#81·#90·
   #92·#93), CRC-32. TEMP 문장 `!VTVDM,<L/U>,<PC>,<slot>,<LC>,<LinkID>,<hex>*hh` / `$VTESI,<hhmmss.sss>,<slot>,<RSSI>,<SNR>*hh`
   파서는 한 곳에 격리(형식 확정 시 거기만 바뀜). 시험: 생성기 GUI 산출 `integrity_msg_generator/out/vde_gui_*.jsonl` 로
   디코드 결과가 그 파일의 메시지와 일치.
2. **슬롯맵**: 기본 게시판(IEC Annex A / M.2092 그림 27·28)과 수신 게시판으로 (leg, slot) → function·LC 를 계산.
3. **룰 엔진** `engines/vde/` — 지시서 B §3 표를 그대로 룰로. 부장님 예외 셋(연속 전송 #90 없음 · 빈 DC=RAC · 정당한 재시도)은
   정상, #4 미수신·txlog 공백은 **보류**. 출력 규약은 ASM 과 같게(`vde_df.parquet` 행별 판정 · `vde_events.parquet`).
4. 스키마·적재기 설계: 새 테이블 `vde_messages`(원문 문장·디코드 열·site·수신 시각·RSSI/SNR) + `vde_shore_txlog`
   (+ 공백 구간). `scripts/datagen/schema.py` 에 추가, 기존 DDL 불변.

### 단계 1 — 코디네이터의 READY 파일(`output/datagen/_vde_ds025_033_READY.txt`)을 받은 뒤

5. 적재 `load_vde_raw.py`(+ `load_datagen.ps1` 에 VDE 전용 스위치 또는 별도 `load_vde.ps1`) — VDE 층만 적재, 기존 AIS·ASM 손대지 않음.
   관문 B: DB VDE 행 = 정답지 수신 행 100% 일치(조인 키 `mmsi, frame, vsi_slot, leg`).
6. `run_vde.py` → `score_vde.py`(룰 F1 코드·종류별, 9벌 각각) — 학습 8벌에서 룰 F1 이 낮으면 원인 분석(룰 결함이면 고침, 생성기
   결함이면 코디네이터에 question).
7. `build_vde_ml.py`: 행 = VDE 수신 패킷, 배 위치는 **DB 의 AIS 행**에서(정답 tx_lat 금지). 벌별 표 → 학습 병합 · 교차표.
8. feature 고르기 · 가족 4겹 OOF 로 XGB(기존 조합 base·d4m5·spw50·r400e05·d6m3)·kNN(cos·cos_cg) 비교 → 채택.
   기존 스크립트(`train_ml.py --prefix vde_` 등)를 쓰되 AIS 경로의 기본 동작은 바꾸지 말 것.
9. 최종 학습(G·R) → ds_033 VDE 층 1회 채점 → `model_compare_vde.json` · 코드별 F1 표(룰·G XGB·G kNN·R XGB·R kNN).
10. 완료 기준: 코드별 F1 ≥ 85%(사용자 기준). 못 미치는 코드는 원인과 "룰 전담 후보 여부"를 CHANGES 에 — **룰 전담 전환은 하지
    말고 권고만**(사용자 결정 사항). 특히 SPOOF 는 ID 가 적어 ML 이 ID 를 외울 위험 — 이 점 평가.

### 단계 2 — 콘솔

11. 콘솔(8765)에 VDE 5코드 추가: 📊 비교 표에 VDE 블록(룰·G·R 각 F1) · 코드별 판정 목록(패킷 행: 시각·송신원·칸 기능·메시지·
    판정·정답). 기존 탭 동작 불변, `tests/datagen_view/*_render_check.js` 기존 통과 + VDE 검사 추가.
12. `scripts/datagen/export_ml_inputs_xlsx.py` 산출에 VDE 코드를 "코드 한눈에"에 덧붙인 **새 파일**
    `output/datagen/ml_inputs_review_20261107_vde.xlsx`(기존 엑셀 파일 덮어쓰기 금지).

## 3. 산출·보고

- `docs/datagen/2026-11-06-vde-pipeline-CHANGES.md`(바꾼 것·결정·결과 표·AIS 불변 확인·남은 문제)
- `docs/datagen/2026-11-06-vde-pipeline-RUN.md`(사용자가 직접 다시 돌릴 명령 순서, Windows)
- `docs/datagen/NEXT_SESSION.md` 에 VDE 절 추가.
- 단계 0 끝나면 status, 적재·관문 B 끝나면 status, 끝나면 worker_done. 막히면 question.
