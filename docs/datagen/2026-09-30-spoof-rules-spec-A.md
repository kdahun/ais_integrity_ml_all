# 사칭·무허가 판정 룰·라벨·화이트리스트 — 작업 지시서 (2단계 ⑤, 개발자 A)

- 날짜: 2026-09-30
- 브랜치: `feat/datagen-viewer` 에 이어서
- 담당: 개발자 A (ais_integrity_ml_all)
- 짝 작업: 개발자 B 가 생성기에서 같은 이름의 시나리오를 주입해 ds_007 을 만든다
  (`integrity_msg_generator/docs/refactor/2026-09-30-spoof-unauth-spec-B.md`). **§1 의 계약은 두 지시서가 같다. 바꾸려면 코디네이터.**
- 위배 기준 원본: Notion `(무결성) / ML 분석2 / 위배 기준` §2.1·§2.3·§2.4. 구현 현황 목록: `미결정 사항 / 위배 기준 구현 현황 — TODO`.

## 0. 한 줄 목표

위협 엔진(`src/aisint/engines/threat/rules.py`)이 사칭·무허가 11개 라벨을 잡을 룰을 갖추고, 생성기와 같은 라벨 이름·화이트리스트를
쓰게 한다. **실해역 데이터의 룰베이스 판정은 바뀌면 안 된다**(골든 테스트).

## 1. 개발자 B 와 공유하는 계약 (고정)

| 항목 | 값 |
|---|---|
| 라벨 이름 | `SPOOF_POSITION_RSSI` `SPOOF_STATIC_DATA` `SPOOF_ASM_RSSI` `SPOOF_CLONE` `SPOOF_TELEPORT` `SPOOF_BASE_STATION` `SPOOF_BASE_STATION:FOREIGN` `UNAUTH_BASE_STATION` `UNAUTH_ASSIGNMENT` `UNAUTH_CHANNEL_MGMT` `UNAUTH_RESERVATION` |
| 옛 → 새 | `SPOOF_POSITION`(+`:FABRICATED`·`:KINEMATIC`)→`SPOOF_POSITION_RSSI`, `:TELEPORT`→`SPOOF_TELEPORT`, `:CLONE`→`SPOOF_CLONE`, `SPOOF_STATIC_TX`→`SPOOF_STATIC_DATA`, `CONTROL_SPOOF_STATION`→`SPOOF_BASE_STATION`, `CONTROL_UNAUTHORIZED_MMSI`→`UNAUTH_BASE_STATION` |
| manifest 새 열 | `lost_reason` ∈ {`""`, `WEAK`, `CAPTURED`, `DESTROYED`} (received=false 행에만 값), `vessel_profile=FAKE` |
| 화이트리스트 | `config/base_station_whitelist.csv` (생성기 `src/main/resources/datagen/base_station_whitelist.csv` 와 **같은 파일**), 헤더 `mmsi,name,lat,lon,radius_km,adjacent,note`, `#` 주석 |

## 2. 할 일 (커밋 단위)

### (a) 라벨 이름 교체 + 적재·verify
1. `rules.py` `CODES`·`LABEL_EXCLUDE`·`score_threat.py`·`build_ml_table.py`·`verify_load.py`·`manifest_to_xlsx.py` `COLUMN_DOCS` 등 옛 라벨을
   §1 매핑대로. 옛 벌(ds_005c·ds_006) 정답지도 읽히도록 **읽을 때 매핑**(별칭 표 하나).
2. `verify_load.py`: `received=false` 행은 지금처럼 DB 에 없는 것이 정답이고, `lost_reason` 분포를 보고에 찍는다.
   `manifest_to_xlsx.py` `COLUMN_DOCS` 에 `lost_reason`·`vessel_profile=FAKE` 설명.

### (b) 화이트리스트 룰 (B)
3. `config/base_station_whitelist.csv` 를 코드에 박지 않고 읽는 로더(`engines/threat/whitelist.py`). 헤더 검증, 잘못된 행 경고.
4. 룰 `SPOOF_BASE_STATION:FOREIGN`: 기지국 형식 MMSI(`< SHIP_MMSI_MIN`)의 메시지인데 화이트리스트에 없거나 `adjacent=0` → 위반.
   화이트리스트 파일이 없으면 룰을 끄고 경고(실해역 회귀 방지).

### (c) 기지국 사칭 룰 정비 (A)
5. `control_spoof_station` → `spoof_base_station`: VDO 대조(지금 로직 유지) **+ 국 위치 대비 RSSI 잔차**(화이트리스트 좌표, site 1 거리 모델,
   `spoof_position` 의 잔차 계산 재사용, 임계 4 dB) **+ 재원 불일치**(Msg 4 좌표가 화이트리스트 좌표에서 ≥ 2 km, 또는 Msg 20 예약 블록이
   해당 국의 다른 Msg 20 과 다름). 셋 중 하나면 위반. 지금의 "예약 밖 슬롯" 근거는 뺀다(사용자 9/30: 사칭자는 아무 빈 슬롯).
6. `BASE_ONLY_MSG` 에 **16** 추가 → `control_unauthorized_mmsi` 가 `UNAUTH_BASE_STATION`(4/20/22/23)·`UNAUTH_ASSIGNMENT`(16)·
   `UNAUTH_CHANNEL_MGMT`(22/23) 로 갈라 라벨을 낸다. 라벨 세분은 msg_type 로.
7. 룰 `UNAUTH_RESERVATION`: 선박 형식 MMSI 의 Msg 20 이 같은 MMSI 의 Msg 4 없이 ≥ 3프레임 반복.

### (d) 선박 사칭 룰 (C 포함)
8. `spoof_static_tx` → `spoof_static_data`: (i) 호출부호 국적 접두 vs MMSI MID 불일치 (ii) 같은 MMSI 의 Msg 5 선명·목적지·치수가
   하루 안에 바뀜. 실해역 오탐 여부를 실해역 3일치로 재고 문턱을 정한다.
9. **`SPOOF_ASM_RSSI`** 신설 — 행 하나로는 못 가른다(관측 잡음 σ≈10 dB). **평균 잔차의 차**로 판정한다.
   - 잔차 = 관측 RSSI − 거리 모델 기대 RSSI(신고 위치·site 1 회귀). AIS 행(Msg 1/2/3)과 ASM 행을 같은 MMSI·같은 창(1시간, 슬라이딩)으로 모아
     각각 평균 r_AIS·r_ASM 을 낸다. 표준오차 SE = 10·√(1/n_AIS + 1/n_ASM).
   - 위반: |r_ASM − r_AIS| ≥ 4 dB **이고** ≥ 2.5·SE, n_ASM ≥ 25. 그 창의 ASM 행에 라벨.
   - 생성기는 잡음 없는 기대 차이 ≥ 8 dB(거리비 ≥ 2)를 보장하므로 n=25 에서 SE≈2.8 dB, 놓칠 확률 ≈ 3%. 문턱(4 dB·2.5 SE·25건)은
     실해역 3일치 오탐과 ds_007 로 F1 ≥ 85% 가 되게 조정하고 값을 CHANGES 에 적는다.
   - ASM 테이블·RSSI 열 이름은 `score_asm` 쪽을 따른다.
10. `SPOOF_CLONE`: 같은 MMSI 가 같은 프레임에 두 슬롯 계열(서로 다른 NSS 열)로 보고, 두 계열의 위치 거리 ≥ 20 km.
    `SPOOF_TELEPORT`: `ri_dist_bad` 의 경계를 정리해 속도 대비 불가능한 점프(≥ 30 km/5분)를 별도 라벨로.
11. `CH_ALTERNATION_FAIL` 탐지기(라벨만 있고 탐지기 없음): 연속 운용 배가 4프레임 연속 한 채널만 → 위반.

### (e) 할당 구간 오탐 확인 (D)
12. ds_006 을 적재해 룰베이스 TIMEOUT 규칙이 Msg 16 수신 직후(랜덤 3~7 → N)와 만료(N → ITDMA 재진입)에서 위반을 내는지 센다.
    낸다면 `ais_msg_16` 의 dest_mmsi·수신 시각으로 창을 잡아 그 안의 Msg 2 구간을 면제한다(엔진 본체가 아니라 adapter 층에서).
    **골든 테스트 해시 불변.**

### (f) 매핑·측정
13. `risk/threats.py`: S1·S2·S4·C1·C2·U0 → 위협 3(스푸핑), U1~U3 → 위협 1(제어), U4 → 위협 2(DOS). 표만 갱신(점수 구현은 별도).
14. ds_007 이 오면 `score_threat.py` 로 라벨별 정밀도·재현율 표를 `docs/datagen/RESULTS.md` 에 추가. 그 전에는 ds_006 으로 (e) 만.

## 3. 검증 = 완료 조건
- 골든 테스트 통과(`tests/golden/golden_check.py` 해시 불변). 실해역 3일치에서 새 룰 위반 건수를 표로(오탐 기준).
- 옛 벌(ds_006) verify_load 100% 유지, 라벨 별칭으로 census 일치.
- ds_007: verify_load 100%, `lost_reason` 분포 보고, **11개 라벨 각각 F1 ≥ 85%**(생성기 정답지 기준, 수신 행만). 재현율·정밀도는
  표로 같이 적되 합격선은 F1 하나(사용자 결정 9/30). 문턱을 조정해도 못 넘는 라벨은 이유(생성기 신호가 약한지, 룰 한계인지)를 적는다.
- 커밋: (a) (b)+(c) (d) (e) (f) 로 나누고 `docs/datagen/2026-09-30-spoof-rules-CHANGES.md` 에 파일:줄로.

## 4. 하지 않는 것
- `output/knn/test_eval_log.jsonl` 불변, `run_test_eval.py` 실행 금지. kNN 트랙 불변. 동결본 읽기만.
- `core/`·엔진 본체 수정은 골든 테스트 없이는 금지. `risk/score.py` 점수 구현은 별도 일감.
- 생성기 저장소는 건드리지 않는다(개발자 B 몫).
