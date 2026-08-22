# 생성 데이터 적재 · 룰베이스 확장 · ML 학습 설계

생성기(`integrity_msg_generator_datagen`)가 만든 데이터를 `ais_integrity` 의 **새 DB** 에
적재하고, 20개 위배 기준을 전부 판정하는 룰베이스를 만든 뒤, 그 판정을 라벨로 ML 을
학습시킨다.

작성: 2026-08-22 (사용자 인터뷰로 §0 확정)
검증 대상: `out/inj_v3` (manifest 1,260,585행 · 549 MMSI · 24시간)

---

## 0. 확정 의도 — ★먼저 읽을 것

| | |
|---|---|
| **목표** | 생성 데이터로 ML 을 학습시키고, 그 모델을 실해역 989,129행 + 미분류 이벤트에 적용해 확인한다 |
| **사용자** | 무결성 판정 파이프라인 (룰베이스 → ML → 위험군 층) |
| **왜 지금** | 실측에는 정답이 없어 ML 이 룰엔진을 흉내 내는 데 그쳤다. 스푸핑·DOS·제어에는 양성 라벨이 0건이었다 |
| **성공** | ① 20개 기준 전부 룰베이스 코드가 있고 각각 검출률 문턱을 넘는다 ② ML 이 룰이 침묵한 자리(미분류)에서 정답지에 있는 위반을 집는다 |
| **제약** | 학습 데이터를 빠르게 대량으로 모아야 한다 → gateway·kafka 경유하지 않고 TXT → DB 직행 |
| **범위 밖** | 실해역 DB 에 쓰기 / 동결본 3개 수정 / gateway·kafka 연동 / 위협 4(무선 간섭) |

### 0-1. 결정된 것 (인터뷰 2026-08-22)

| # | 항목 | 결정 |
|---|---|---|
| 1 | 라벨러 | **룰베이스**. 정답지(`anomaly_types`)는 ML 라벨이 아니라 **룰베이스 채점용 답안지** |
| 2 | 룰베이스 범위 | **20개 기준 전부**. 룰이 100% 는 못 잡으므로 잔차가 남고, 그 잔차가 ML 의 무대 |
| 3 | ML 의 역할 | 룰이 못 붙인 것에 **확률·등급**을 매긴다. 나중에 RSSI·SNR 등 다차원 확장 |
| 4 | 적재 경로 | **TXT → 기존 로더 → 새 DB**. gateway/kafka 우회 (속도) |
| 5 | DB | `ais_integrity` 안에 **새 DB 생성**. 실해역 DB 와 완전 분리 |
| 6 | 테이블 | 생성기가 내는 **모든 메시지 타입 + VDO** 를 저장. `ais_fsr` 는 **만들지 않는다** (생성기에 FSR 없음) |
| 7 | 정답지 | **DB 에 넣지 않는다.** manifest 파일에 두고 채점 때만 조인 |
| 8 | TXT 형식 | 실해역 수집 파일과 **같은 형식** |

### 0-2. 왜 정답지를 DB 에 안 넣는가

룰베이스가 실수로 정답을 feature 로 읽으면 그 순간 전부 무의미해진다. CLAUDE.md 의
feature 금지 규칙(`ri_reason`·`is_violation` 등)과 같은 이유다. **물리적으로 닿을 수 없는
곳에 두는 것이 가장 확실한 격리**다.

채점은 파일에서 읽어 `(mmsi, vsi_time, vsi_slot)` 으로 조인한다.

---

## 1. 전체 그림

```
generator  ──┬─ out/<RUN>.manifest.jsonl.gz   송신 전부 + 정답 (유실 포함)
             └─ out/<RUN>.nmea                수신분 NMEA
                        │
          [A] manifest → TXT 변환기 (신규)
                        │  received:true 만 / KST 타임스탬프 / VDM·VDO·VSI
                        ▼
             data/datagen/<RUN>/<site>/*.txt      실해역 수집 파일과 같은 형식
                        │
          [B] 적재기 (load_ais_raw.py 사본, 경로·DB 인자화)
                        ▼
             새 DB  ais_datagen_db
               rx_sites / ais_messages(+sentence_type) / ais_msg_* (타입별)
                        │
          [C] 룰베이스 20종 (기존 9 + 신규 11)
                        ▼
             events.parquet  ← 라벨
                        │            ┌── manifest 정답지로 채점 (§6-1)
                        ▼            │
          [D] ML 학습 (feature 확장)─┘
                        ▼
             실해역 989,129행 + 미분류 이벤트에 적용 → 확인
```

`[A]`~`[D]` 넷이 이번에 만들 것이다.

---

## 2. DB 설계

### 2-1. 새 DB

접속정보는 `rx_sites.py:20-26` 이 이미 환경변수를 본다. **DB 이름만 바꾸면 끝**이다.

```
AIS_DB_NAME=ais_datagen_db
```

실해역 DB(`ais_analysis_db`)와 이름이 다르므로 물리적으로 섞이지 않는다.

### 2-2. 테이블

| 테이블 | 상태 | 비고 |
|---|---|---|
| `rx_sites` | 그대로 | 생성기 `site_id` (1·2·7) 을 폴더코드로 매핑 |
| `ais_messages` | **컬럼 1개 추가** | `sentence_type TEXT` (`VDM`/`VDO`) |
| `ais_msg_1·3·4·6·7·10·11·12·13·20` | 그대로 | `TYPE_SCHEMAS` 에 이미 있다 |
| `ais_msg_22`·`ais_msg_23` | **신규** | 생성기가 내는데 `TYPE_SCHEMAS` 에 없다 (§7-2) |
| `ais_msg_16` | **신규** | 지금은 안 쓰지만 제어 위협 확장 대비 |
| `ais_fsr` | **만들지 않는다** | 생성기에 FSR 없음. 대신 §7-5 처리 필요 |
| `v_vsi` 뷰 | 그대로 | 새 타입 테이블을 UNION 에 추가 |

### 2-3. `ais_msg_22` / `ais_msg_23` 스키마 (신규)

```
22 (Channel Management):
  repeat, mmsi, channel_a, channel_b, txrx, power,
  ne_lon, ne_lat, sw_lon, sw_lat, dest1, dest2,
  addressed, band_a, band_b, zonesize

23 (Group Assignment):
  repeat, mmsi, ne_lon, ne_lat, sw_lon, sw_lat,
  station_type, ship_type, txrx, interval, quiet
```

컬럼명은 `pyais` 의 `decode().asdict()` 키와 맞춰야 한다 — `parse_row()` 가
`decoded.get(col)` 로 가져오므로 이름이 다르면 **조용히 NULL 이 들어간다**.

### 2-4. 정답지는 DB 밖

manifest 를 그대로 둔다. 채점기가 필요할 때만 읽는다.

```
채점 키: (mmsi, vsi_time, vsi_slot)
채점 대상: manifest 의 received:true 행만
```

---

### 2-5. 테이블 구조 — 왜 메시지별로 나누나

두 층이다. **원문 층 1개 + 타입별 층 N개.**

```
ais_messages                              원문 층 — 1행 = VDM 1건 (+ 짝지은 VSI)
  id  BIGSERIAL PK  ◄──────────┐
  recv_time  KST naive         │
  msg_type   1,3,4,20,22…      │
  ais_raw    !AIVDM 원문       │   channel 은 여기서 split_part 로 뽑는다
  vsi_raw    $AIVSI 원문       │
  site_id    → rx_sites        │   수신 장소는 원문 층에만 있다
  src_file   출처 파일          │
  sentence_type  VDM|VDO  [신규]│
                               │ source_id (FK)
  ais_msg_1  ais_msg_3  ais_msg_4  ais_msg_20  ais_msg_22 …   타입별 층
    ┌ COMMON_COLS (10개, 전 타입 공통) ────────────────────┐
    │ source_id, recv_time,                                │
    │ vsi_ui, vsi_link, vsi_hour, vsi_minute, vsi_second,  │  ← VSI 파싱 결과
    │ vsi_slot, vsi_rssi, vsi_snr                          │
    └──────────────────────────────────────────────────────┘
    + 타입 고유 컬럼
        msg 1  : status turn speed lon lat course heading radio
                 → sync_state slot_timeout sub_message (radio 를 비트로 푼 것)
        msg 4  : year month day hour minute second lon lat epfd
        msg 20 : offset1 number1 timeout1 increment1 … (4쌍)
        msg 22 : channel_a channel_b txrx power ne_lon ne_lat sw_lon sw_lat
```

**왜 한 테이블에 안 넣나.** 메시지마다 필드가 전혀 다르다. Msg 1은 속도·침로가 있고
Msg 22는 채널·관할구역이 있다. 한 테이블에 합치면 컬럼 150개 이상에 대부분이 NULL 인
표가 되고, 타입별 인덱스도 못 건다.

**대신 조인이 항상 필요하다.** `site_id`·`channel`·`sentence_type` 이 원문 층에만
있기 때문이다. 이건 실해역 DB 가 이미 그렇게 생겼고, 룰베이스가 그 전제로 쓰였다.

---

## 3. `[A]` manifest → TXT 변환기

### 3-1. 실해역 수집 파일 형식

```
20260610 10:33:23.2609	!AIVDM,2,1,0,B,5815QV82Gci...,0*49
20260610 10:33:23.2609	!AIVDM,2,2,0,B,888888888888880,2*27
20260610 10:33:23.2609	$AIVSI,0,0,013323.470135,880,-60,47*76
```

- 구분자는 **탭 1개**. 탭이 없는 줄은 로더가 버린다 (`load_ais_raw.py:113`)
- 타임스탬프는 **KST naive**, `YYYYMMDD HH:MM:SS.ffff`
- `$AIVSI` 필드: `ui, seq, hhmmss.ffffff(UTC), slot, rssi, snr`

### 3-2. 변환 규칙

| 항목 | 규칙 | 이유 |
|---|---|---|
| 대상 행 | `received == true` **만** | 유실분이 DB 에 들어가면 "탐지 실패 vs 관측 한계" 를 못 가른다 |
| 타임스탬프 | `vsi_time(UTC) + 9시간` | 로더·조회 SQL 이 KST naive 전제 (`data.py:31-34`) |
| VDM | `nmea` 그대로 | |
| **VDO** | `nmea` 그대로 (`!AIVDO`) | 해안국 사칭 판정의 직접 증거 |
| VSI | `vsi_nmea`, **단 seq 를 다시 매긴다** | §7-1 — 지금 그대로면 95.7% 가 엉뚱한 메시지에 붙는다 |
| VSI field1 | `0` 으로 정정 | 실해역은 `ui`. 생성기는 MMSI 를 넣는다 |
| 파일 분할 | 장소별 폴더 / 시간별 파일 | `src_file` 단위 멱등성 |
| 파일명 | `<RUN_ID>_<site>_<HH>.txt` | 시드가 달라도 안 겹친다 → 누적 적재 |

### 3-3. seq 재매김 — 반드시 체크섬을 다시 계산할 것

VDM 과 VSI 의 sequential message id 를 **같은 값**으로 다시 쓴다 (메시지마다 0→9 순환).
NMEA 체크섬은 `!`/`$` 와 `*` 사이 전체의 XOR 이므로, seq 를 바꾸면 **체크섬도 바뀐다**.
`pyais` 가 체크섬을 검사하면 디코딩이 통째로 실패한다.

```
def nmea_checksum(body):        # body = '!' 다음부터 '*' 앞까지
    x = 0
    for ch in body: x ^= ord(ch)
    return f"{x:02X}"
```

멀티파트는 파트 전체가 같은 seq 를 공유해야 한다.

### 3-4. 여러 벌 수집 — `scripts/datagen/collect.sh`

생성부터 적재까지 벌 단위로 반복한다. **이 저장소에서 돌린다** (생성기 저장소가 아니라).

```bash
scripts/datagen/collect.sh 20 ds 900000     # ds_001 … ds_020, 시드 900000부터
KEEP=1 scripts/datagen/collect.sh 3         # 적재 후 TXT·manifest 를 남긴다
```

벌마다 일곱 단계다.

| | 하는 일 | 실패하면 |
|---|---|---|
| ① | `next_epoch.py` — **DB** 의 마지막 시각 + 하루를 기점으로 | — |
| ② | 생성기 `roster` → `generate` (`EPOCH_BASE` 를 넘긴다) | 중단 |
| ③ | `verify.py` — 산출물 7항목 검사 | **중단** (적재 후엔 못 잡는 결함들) |
| ④ | `to_txt.py` — 실해역 형식 TXT | 중단 |
| ⑤ | `load_ais_raw.py` — **누적 적재**(`--rebuild` 없음) | 중단 |
| ⑥ | `verify_load.py` — DB 행을 정답지와 대조 | 중단 |
| ⑦ | TXT·산출물 정리 (`KEEP=1` 이면 남긴다) | — |

이미 DB 에 있는 벌은 `loaded.py` 가 걸러 건너뛴다 — 중간에 멈춘 뒤 다시 돌려도
중복 적재가 안 된다.

**한 벌 = 약 126만 행(수신 65만) / manifest 81MB / nmea 44MB / DB 약 300MB.**
20벌이면 수신분 약 1,300만 행, DB 약 6GB.

#### 시각이 겹치지 않게 — DB 가 기준이다

생성기 `VirtualEpoch` 는 자기 `out/` 을 훑어 "직전 산출물보다 하루 뒤"를 기점으로 삼는다.
그런데 적재가 끝나면 용량 때문에 `out/` 을 지우게 되고, 그러면 기준이 사라져 기점이
2020-01-01 로 되돌아간다 — **DB 에 이미 있는 날짜와 겹친다.**

그래서 `VirtualEpoch` 에 `EPOCH_BASE` 환경변수를 받게 하고, `next_epoch.py` 가 DB 의
`max(recv_time)` 을 읽어 그 값을 준다. `out/` 에 남은 것도 함께 보고 늦은 쪽을 쓴다.

```bash
./venv/bin/python scripts/datagen/next_epoch.py -v
#   DB   마지막 송신: 2020-02-12 23:59:59.733
#   out/ 마지막 송신: 2020-02-12 23:59:59.813
#   → 다음 기점: 2020-02-14 00:00
```

#### 시드가 다르면 무엇이 달라지나 — 측정값

| | |
|---|---|
| 항적 구간·회전·평행이동 | 달라진다 |
| 등장 시각·재적 시간 | 달라진다 |
| RSSI 잡음·유실 패턴·슬롯 선택 | 달라진다 |
| 위반 배정(어느 배가 어떤 기준) | 달라진다 |
| **MMSI 풀** | **89% 겹친다** — 시드 항적(`busan_tracks.jsonl`)이 고정이라서 |

프레임당 동시 송신 선박은 중앙 **116척**(최소 84, 최대 200) — 한 프레임에 서로 다른
배가 서로 다른 항적으로 100척 넘게 들어간다.

MMSI 겹침은 날짜가 달라 순간이동으로 보이지는 않지만, ML 이 "특정 배"를 외울 여지를
남긴다(`DATA_GEN_DESIGN §0` 이 지적한 바로 그 문제다). 벌마다 MMSI 를 새로 뽑는 방안은
§9 열린 질문 5.

---

## 4. `[B]` 적재기

### 4-1. 사본을 뜬다 — 동결본은 못 고친다

`ais_real_analysis` 는 CLAUDE.md 가 **수정 금지 동결본**으로 못박았다. 그런데
`rx_sites.py:13-15` 의 `DATA_DIR`·`SITES_YAML` 이 그 저장소 안으로 하드코딩돼 있다.

```
→ ais_integrity/scripts/datagen/ 아래로 사본
  load_ais_raw.py · parse_by_type.py · rx_sites.py · schema.py
```

인자화할 것: `--data-dir` · `--sites-yaml` · `--db-name` · `--no-fsr`

### 4-2. 로더에 필요한 수정 4가지

| # | 위치 | 수정 |
|---|---|---|
| 1 | `load_ais_raw.py:118` | `!AIVDO` 분기 추가 — 지금은 `ignored` 로 버려진다 |
| 2 | `schema.py` CREATE_TABLE | `sentence_type TEXT` 컬럼 추가 |
| 3 | `parse_by_type.py` TYPE_SCHEMAS | 16 · 22 · 23 추가 |
| 4 | `load_ais_raw.py` | `--no-fsr` 일 때 `CREATE_FSR`·`INSERT_FSR`·`SUMMARY_FSR` 건너뛰기 |

VDO 는 짝이 될 VSI 가 없다 (자기 송신 기록이라 수신 품질이 없다). `pair_file()` 의
`vdm_only` 경로로 그대로 저장되면 된다 — `chk_not_both_null` 제약도 통과한다.

### 4-3. 누적 적재

`src_file` 이 이미 적재됐으면 건너뛴다 (`load_ais_raw.py:229`). 시드마다 파일명이
다르므로 **`--rebuild` 없이 계속 붙이면 된다**. 20벌을 순서대로 넣어도 안전하다.

---

## 5. `[C]` 룰베이스 20종

### 5-1. 신규 규칙은 새 엔진에 꽂는다 — 기존 엔진은 안 건드린다

CLAUDE.md 불변 규칙: *"엔진 본체는 건드리지 않는다. 새 탐지기는 `engines.register()`
로 꽂는다."* 그리고 동결본 대비 골든 테스트가 v8 재현을 보장한다.

```
engines/rulebase/     기존 9코드 — 무수정 (골든 테스트 기준선)
engines/threat/       신규 11코드 — 이번에 만드는 것
```

`contract.Detector` 를 구현하고 `register()` 하면 위험군 층과 화면은 손댈 필요가 없다.

### 5-2. 20개 기준 → 판정 방법

| 기준 | 어디 | 판정 방법 | 문턱 |
|---|---|---|---|
| `CONTROL_SPOOF_STATION` | threat | 같은 `(mmsi,msg_type,vsi_time)` 에 VDM 은 있고 VDO 가 없다 | 결정적 · 1건 즉시 |
| `CONTROL_UNAUTHORIZED_MMSI` | threat | Msg 4/20/22/23 송신 MMSI 가 `00MID****` 형식이 아니다 | 결정적 · 1건 즉시 |
| `SLOT_FLOOD` | threat | MMSI 별 프레임당 슬롯 점유 수 | 캘리브레이션 (규격 Rr 30) |
| `INTERROGATION_FLOOD` | threat | MMSI 별 프레임당 질의(6/10/12/15) 횟수 | 캘리브레이션 (정상 ≈ 망 전체 1회/프레임) |
| `GHOST_FLEET` | threat | 시간창별 신규 MMSI 출현률 | 캘리브레이션 (주입 강도 3~10분에 20~50개) |
| `SPOOF_POSITION` | threat | 순간이동 · 동시출현 · 속도불일치 3갈래 | 세부 라벨 4종 있음 (§7-6) |
| `SPOOF_STATIC_TX` | threat | 좌표 불변 + RSSI-거리 잔차 | 캘리브레이션 |
| `ON_LAND` | threat | `sea_mask` 밖 좌표 | 결정적 |
| `SLOT_RESELECT_OUT_OF_SI` | threat | 재선택 슬롯이 선택구간(SI) 밖 | 결정적 |
| `TIMEOUT_OUT_OF_RANGE` | threat | **분포 기반** — 그 국의 송신 중 time-out ≥ 3 인 비율 | < 10% (재현 69% · 오탐 0%) |
| `SLOT_SYNC_OFFSET` | threat | `SLOT_NUM_MISMATCH` 중 차이가 37.5×N 로 **일정한** 것 | 결정적 |
| `RI_TOO_FAST` | rulebase | 기존 | 검출 100% |
| `RI_UNDER_REPORT` | rulebase | 기존 | 검출 91% |
| `RI_INTERVAL_BAD` | rulebase | 기존 | 검출 100% |
| `TIMEOUT_NOT_DECREMENTED` | rulebase | 기존 | 검출 91% |
| `SLOT_OFFSET_MISMATCH` | rulebase | 기존 `SLOT_NUM_MISMATCH` | 검출 83% |
| `CH_ALTERNATION_FAIL` | rulebase | 기존 `CH_NO_ALTERNATION`·`CH_SINGLE_CHANNEL` | 검출 73% |
| `SLOT_INTRUSION_VESSEL` | rulebase | 기존 `INTRUSION_OFFENSE` | — |
| `SLOT_INTRUSION_FATDMA` | rulebase | 기존 `FATDMA_INTRUSION` | — |

기존 `TIMEOUT_REINIT_OUT_OF_RANGE`(검출 8%)는 **그대로 둔다.** 고치면 골든 테스트가
깨진다. 대신 threat 엔진에 분포 기반 코드를 따로 만들고, 학습 라벨은 새 코드를 쓴다.

### 5-3. 조회 SQL 확장 — 이게 없으면 제어 위협은 판정 자체가 불가능

`engines/rulebase/data.py:28-54` 의 `_LOAD_SQL` 이 `ais_msg_1 UNION ALL ais_msg_3`
만 읽는다. Msg 4/20/22/23 과 VDO 가 판정기에 **도달조차 못 한다**.

threat 엔진은 자기 조회 SQL 을 따로 가진다 (기존 `_LOAD_SQL` 무수정):

```
· 제어 메시지 조회 : ais_msg_4 / 20 / 22 / 23 + ais_messages.sentence_type
· 질의·응답 조회   : ais_msg_6 / 7 / 10 / 11 / 12 / 13
· 슬롯 점유 조회   : 전 타입 UNION (프레임 × 슬롯 × MMSI)
```

### 5-3-1. 조인은 뷰 하나로 통일한다 — `v_msg`

타입별 테이블을 규칙마다 따로 조인하면 같은 UNION 을 열한 번 쓰게 된다. 실해역 DB 에
이미 `v_vsi` 뷰(전 타입 UNION + site_id 조인)가 있으니, 그 확장판을 만들어 **threat
엔진은 이 뷰 하나만 본다.**

```sql
CREATE OR REPLACE VIEW v_msg AS
SELECT u.source_id, u.mmsi, u.msg_type,
       COALESCE(CASE WHEN u.vsi_hour < 24 THEN
           date(u.recv_time - interval '9 hours')
           + make_interval(hours=>u.vsi_hour, mins=>u.vsi_minute, secs=>u.vsi_second)
           + interval '9 hours' END, u.recv_time)            AS vsi_time,
       u.vsi_slot, u.vsi_rssi, u.vsi_snr,
       m.site_id, m.sentence_type,
       split_part(m.ais_raw, ',', 5)                          AS channel
FROM (
  SELECT source_id, mmsi, 1 AS msg_type, recv_time, vsi_hour, vsi_minute,
         vsi_second, vsi_slot, vsi_rssi, vsi_snr FROM ais_msg_1
  UNION ALL SELECT source_id, mmsi, 3,  recv_time, … FROM ais_msg_3
  UNION ALL SELECT source_id, mmsi, 4,  recv_time, … FROM ais_msg_4
  …  6 · 7 · 10 · 11 · 12 · 13 · 20 · 22 · 23
) u
JOIN ais_messages m ON m.id = u.source_id;
```

`frame` 은 뷰에 넣지 않는다 — `date_trunc('minute', vsi_time)` 을 쓰는 쪽에서 만든다
(뷰에 넣으면 인덱스를 못 탄다).

기존 `_LOAD_SQL`(msg 1·3 전용)은 **그대로 둔다.** 뷰는 threat 엔진 전용이다.

### 5-3-2. 규칙별 조인 패턴 네 가지

**① 슬롯 점유 — `SLOT_FLOOD` · `GHOST_FLEET`** (전 타입 집계)

```sql
-- 선박별 프레임당 슬롯 점유 수
SELECT mmsi, date_trunc('minute', vsi_time) AS frame, count(*) AS slots
FROM v_msg WHERE sentence_type = 'VDM'
GROUP BY 1, 2 HAVING count(*) > :slot_threshold;        -- 규격 Rr 30

-- 시간창별 신규 MMSI 출현률
SELECT frame, count(*) FILTER (WHERE first_seen = frame) AS new_mmsi
FROM (SELECT mmsi, date_trunc('minute', vsi_time) AS frame,
             min(date_trunc('minute', vsi_time)) OVER (PARTITION BY mmsi) AS first_seen
      FROM v_msg) x
GROUP BY frame HAVING count(*) FILTER (WHERE first_seen = frame) > :ghost_threshold;
```

**② 제어 메시지 송신자 — `CONTROL_UNAUTHORIZED_MMSI`** (타입 필터만)

기지국 MMSI 는 `00MID****` 라 정수로 저장하면 **7자리 이하**(예: 4403102 → 004403102).
선박은 9자리(예: 440401663). 그래서 크기 비교 한 줄로 끝난다.

```sql
SELECT DISTINCT mmsi, msg_type, vsi_time
FROM v_msg
WHERE msg_type IN (4, 20, 22, 23)      -- 기지국 전용 메시지
  AND mmsi >= 10000000;                -- 선박 대역이 쐈다 → 위반
```

**③ VDM/VDO 대조 — `CONTROL_SPOOF_STATION`** (자기 조인, LEFT JOIN + IS NULL)

진짜 해안국은 무선(VDM)과 유선 사본(VDO)이 1:1로 남고, 사칭은 VDM 만 남는다.
VDO 행은 VSI 가 없어 `vsi_time` 이 `recv_time` 으로 폴백되므로, **TXT 변환기가 VDO
줄의 타임스탬프를 짝인 VDM 과 똑같이 써야** 이 조인이 성립한다 (§3-2).

```sql
SELECT v.mmsi, v.msg_type, v.vsi_time
FROM v_msg v
LEFT JOIN v_msg o
       ON o.sentence_type = 'VDO'
      AND o.mmsi     = v.mmsi
      AND o.msg_type = v.msg_type
      AND o.vsi_time = v.vsi_time
WHERE v.sentence_type = 'VDM'
  AND v.mmsi IN (4403102, 4403103, 4400103)   -- 해안국 화이트리스트
  AND o.source_id IS NULL;                    -- 유선 사본이 없다 → 사칭
```

**④ 질의·응답 — `INTERROGATION_FLOOD`** (peer 조인)

```sql
SELECT mmsi, date_trunc('minute', vsi_time) AS frame, count(*) AS queries
FROM v_msg WHERE msg_type IN (6, 10, 12, 15)
GROUP BY 1, 2 HAVING count(*) > :query_threshold;   -- 정상은 망 전체 1회/프레임 남짓
```

응답(7/11/13)과 짝지으려면 `ais_msg_6.dest_mmsi` 처럼 **타입 고유 컬럼**이 필요하므로
이때만 타입 테이블을 직접 본다. 뷰는 공통 컬럼만 나른다.

### 5-3-3. 정답지 조인 키

정답지는 DB 밖에 있으므로 (§0-1 결정 7) pandas 로 merge 한다. 실측한 결과 **다섯 컬럼이
필요하다.**

```
키 = (mmsi, vsi_time, vsi_slot, channel, sentence_type)
```

`inj_v3`(수정 전) 수신분 671,655행 기준:

| 키 | 중복 |
|---|---:|
| `mmsi + vsi_time + vsi_slot` | 41,587 |
| `+ sentence_type` | 2,583 |
| `+ channel` | **0** (수정 후) |

**`sentence_type`** 을 빼면 VDM/VDO 쌍이 전부 충돌한다 — 같은 송신의 무선본·유선본이라
mmsi·시각·슬롯이 같다.

**`channel`** 이 키에 드는 이유는 A·B 가 별개 주파수라 **같은 슬롯 번호라도 채널이 다르면
다른 슬롯**이기 때문이다(`SlotSpace.java` 주석 — 실측에서도 (분,슬롯)의 5.9%가 A·B 동시
사용이었고 거의 전부 다른 선박이었다). 질의(Msg 6/10/12)와 응답(Msg 7/11/13)이 같은 슬롯
번호를 A·B 로 나눠 쓰는 경우가 실제로 나온다.

`site_id` 는 넣지 않아도 된다 — 위 다섯으로 이미 유일하다.

### 5-4. 검출률 문턱 — "코드가 있다" 가 아니라 "얼마나 잡는가"

라벨러가 못 잡으면 그만큼이 **정답인데 음성인 행**이 되어 ML 에 그대로 이식된다.
잔차가 아니라 오염이다. 기준마다 문턱을 정하고, 못 넘으면 규칙을 고친다.

```
결정적 기준 (제어 2 · ON_LAND · SLOT_SYNC_OFFSET)   ≥ 95%
그 외                                              ≥ 70%
정상 선박 오탐                                      ≤ 5%
```

채점기는 정답지를 읽어 기준별 재현율·오탐률을 낸다. **기준이 하나뿐인 선박만**으로
재는 것에 주의 (여러 기준을 가진 배는 어떤 주입이 어떤 판정을 불렀는지 못 가른다).

---

## 6. `[D]` ML 학습

### 6-1. 라벨과 채점을 분리한다 — 이 설계의 핵심

```
학습 라벨  ←  룰베이스 판정        (실측에서도 똑같이 얻을 수 있는 것)
채점 정답  ←  manifest 정답지      (생성 데이터에서만 얻을 수 있는 것)
```

이렇게 나누면 **"ML 이 룰보다 더 잡은 것"이 발견인지 오탐인지 판정할 수 있다.**

| ML 판정 | 룰 판정 | 정답지 | 해석 |
|---|---|---|---|
| 양성 | 양성 | 양성 | 룰 재현 (기본기) |
| **양성** | **음성** | **양성** | **← ML 의 가치. 미분류 이벤트 탐지** |
| 양성 | 음성 | 음성 | 오탐 |
| 음성 | 양성 | 양성 | ML 퇴보 |

두 번째 줄의 건수와 비율이 이 프로젝트의 핵심 지표다. 실측에서는 이 칸을 영원히
채울 수 없다 — 정답이 없으니까. 생성 데이터의 존재 이유가 여기 있다.

### 6-2. 잔차는 자연히 남는다

룰을 20종으로 다 채워도 검출률이 100% 가 아니므로 (73~91%) 잔차가 남는다. 유실과
간헐(INTERMITTENT) 프로파일이 만드는 잔차다. **그 잔차가 미분류 이벤트의 생성
데이터판**이고, ML 이 그것을 집는지가 채점 대상이다.

### 6-3. 라벨은 붙되 ML 지표에서 빼는 코드

`CONTROL_UNAUTHORIZED_MMSI` 는 "MMSI 앞 두 자리가 0인가" 가 전부인데, CLAUDE.md 가
**mmsi 자체를 feature 로 금지**한다. 룰은 잡지만 ML 은 원리적으로 못 배운다.

```
ML 성능 지표에서 제외:  CONTROL_UNAUTHORIZED_MMSI · CONTROL_SPOOF_STATION
```

빼지 않으면 "ML 이 못 잡는다" 는 숫자가 실제로는 "배울 수 없게 해놨다" 를 뜻하게 된다.
룰베이스가 결정적으로 잡으므로 탐지 자체에는 구멍이 없다.

### 6-4. feature 확장

현재 `core/features.py` 는 52개인데 전부 룰이 보는 것과 같다. 그대로면 ML 은 룰의
그림자만 배운다. 룰이 **안 보는** 축을 넣어야 잔차를 집을 수 있다.

| 추가 feature | 잡으려는 것 |
|---|---|
| `vsi_rssi` · `vsi_snr` (값·이동평균·잔차) | 고정 송신기 · 신호 이상 |
| RSSI − 거리 기대값 잔차 | `SPOOF_STATIC_TX` |
| 프레임당 슬롯 점유량 | `SLOT_FLOOD` |
| 시간창 신규 MMSI 출현률 | `GHOST_FLEET` |
| `sea_mask` 내부 여부 · 해안 거리 | `ON_LAND` |
| time-out ≥3 비율 (재적 누적) | `TIMEOUT_OUT_OF_RANGE` |
| 슬롯 차이가 37.5 배수인가 | `SLOT_SYNC_OFFSET` |

사용자가 말한 "신호 세기와 잡음비" 가 1·2번이다. 다만 `$AIFSR` 이 없으므로
**망 전체 잡음(`noise_dbm`)은 못 쓴다** — VSI 의 메시지별 RSSI/SNR 만 쓸 수 있다.

### 6-5. 분할

manifest 의 `split` 을 그대로 쓴다. **MMSI 단위로 이미 고정**돼 있어 CLAUDE.md 불변
규칙(같은 배가 train/test 에 동시에 있으면 안 된다)을 만족한다.

```
inj_v3 기준:  train 870,669 / valid 145,298 / test 101,111 / n/a 143,507
```

`n/a` 는 기지국(BASE) 행이다. 여러 벌을 합칠 때 **MMSI 가 겹치면 분할이 깨진다** —
시드가 다르면 선박 풀이 재추첨되므로, 벌마다 `split` 이 달라질 수 있다. 합치기 전에
MMSI × split 충돌을 반드시 검사할 것 (§9 열린 질문 1).

### 6-6. 실해역 적용

학습이 끝나면 실측 989,129행에 적용한다. 목적은 두 가지다.

1. **일반화 확인** — 생성 데이터에서 배운 것이 실장비에서도 통하는가
2. **미분류 이벤트 탐지** — 룰이 아무 코드도 안 붙인 행에서 ML 이 무엇을 집는가

2번은 정답이 없으므로 **정량 채점이 안 된다.** 건수·분포·사례 검토로만 본다.
발표·보고에 쓸 때 이 한계를 정확히 쓸 것.

---

## 7. 감사 결과 — 지금 잘못된 곳

심각도순. 번호가 그대로 작업 순서다.

### 7-1. 🔴 [치명] 생성기 NMEA 의 VDM↔VSI 짝짓기가 95.7% 어긋난다

**측정** (`out/inj_v3.nmea`, 로더 `pair_file()` 로직 그대로 재현):

```
VDM 609,544   VSI 609,544
짝지어짐        541,792
  그중 인접(정상)  23,540   (4.3%)
  그중 어긋남     518,252   (95.7%)   ← 10줄 이상 떨어진 메시지에 붙었다
짝 못 찾음       67,752
```

**원인.** 기지국 메시지(Msg 4/20/22/23)의 VDM 은 sequential id 가 **빈칸**인데
(`!AIVDM,1,1,,A,...`), 짝인 VSI 는 `0` 이다 (`$AIVSI,4403103,0,...`). 로더는 seq 로
FIFO 짝짓기를 하므로 빈칸 VDM 은 `pend_vdm['']` 에 갇히고, 그 VSI 는 `seq='0'` 큐로
가서 **뒤에 오는 다른 배의 VDM 과 짝이 된다.** 빈칸 VDM 51,172건이 스트림 전체를
한 칸씩 밀어내 그 뒤로 전부 어긋난다.

**왜 치명적인가.** VSI 가 `vsi_slot` · `vsi_rssi` · `vsi_snr` · 수신 시각을 나른다.
짝이 틀리면 **모든 슬롯 규칙과 신호 feature 가 다른 메시지의 값을 본다.** 적재는
성공하고 행 수도 맞아서 조용히 지나간다.

**✅ 수정 완료 (2026-08-22, 생성기 Phase 1).** 송신 직전에 VDM·VSI 에 같은
시퀀스를 찍는다 — 실측 장비처럼 **수신기 측 순환 카운터(0~9)** 다.

```
AisSentences.withSequence(sentence, seq)   시퀀스 필드 교체 + 체크섬 재계산
NormalDataGenerator.nextRxSeq()            0~9 순환, VDM·VDO·VSI 가 공유
```

선박 경로는 원래 일치했고(둘 다 `getAisMessageSequence()`), 어긋난 곳은 **해안국
경로**였다 — VDM 은 빈칸, VSI 는 `0`. 이제 셋 다 같은 값을 받는다.

**측정 (`fix_v2`, 585,205 문장):** 인접 짝 **100%** · 어긋남 0 · 못 찾음 0 ·
체크섬 전량 유효 · pyais 디코딩 실패 0.

TXT 변환기에서 seq 를 다시 매길 필요는 없어졌다(§3-2·§3-3 은 안전망으로 남긴다).

### 7-2. 🔴 [차단] `TYPE_SCHEMAS` 에 Msg 22 · 23 이 없다

`parse_by_type.py:55` 의 `TYPE_SCHEMAS` 는 `1,3,4,5,6,7,8,9,10,11,12,13,14,15,18,19,20,21,24a,24b`
만 있다. **16 · 22 · 23 이 없다.**

생성기 `inj_v3` 는 Msg 22 를 2,917건, Msg 23 을 2,916건 낸다. `parse_row()` 가
`미지원 msg_type=22` 로 실패하고, 요약이 `⚠ 불일치` 를 찍는다. 제어 위협
(`CONTROL_UNAUTHORIZED_MMSI`)의 근거 메시지 절반이 사라진다.

### 7-3. 🔴 [차단] 로더가 `!AIVDO` 를 버린다

`load_ais_raw.py:118` 이 `head == "!AIVDM"` 만 받는다. VDO 는 `stats["ignored"]` 로
흘러간다. `inj_v3` 기준 **62,111건**이다.

VDO 부재가 해안국 사칭의 **직접 증거**다 (진짜 해안국은 VDM·VDO 가 1:1, 사칭은 VDM 만).
VDO 가 안 들어가면 그 규칙을 만들 수 없다.

### 7-4. 🟠 [필요] `ais_messages` 에 `sentence_type` 컬럼이 없다

VDO 를 넣어도 VDM 과 구분할 방법이 없다. `schema.py` 의 `CREATE_TABLE` 에 컬럼을
추가해야 한다. 컬럼 없이 `ais_raw` 문자열을 `LIKE '!AIVDO%'` 로 가르는 것도 되지만
인덱스가 안 먹어 느리다.

### 7-5. 🟠 [필요] `ais_fsr` 없이는 룰베이스가 못 뜬다

FSR 을 안 만들기로 했는데, `engines/rulebase/data.py` 가 두 곳에서 그 테이블을 참조한다.

```
_FINGERPRINT_SQL : (SELECT count(*) FROM ais_fsr)   ← 캐시 지문
_FSR_SQL         : 잡음층 전체
```

테이블이 없으면 **캐시 지문 조회에서 즉시 죽는다.** 엔진 본체는 못 고치므로
(골든 테스트) — **빈 `ais_fsr` 테이블을 만들어 두는 것이 가장 싸다.** 4-2 의
`--no-fsr` 는 "INSERT 를 건너뛴다" 로 하고 DDL 은 실행한다. 잡음층 값은 전부 NULL 이
되므로, 그 값을 쓰는 feature 가 있으면 결측 처리를 확인할 것.

> 0-1 표의 결정 6("만들지 않는다")을 여기서 **"빈 테이블은 만든다"** 로 좁힌다.
> 데이터는 안 넣으므로 의도는 그대로다.

### 7-6. 🟠 [필요] `SPOOF_POSITION` 세부 라벨 4종이 기준표에 없다

manifest 에 `SPOOF_POSITION` 외에 세부 라벨이 따로 붙는다.

```
SPOOF_POSITION:FABRICATED  15,395
SPOOF_POSITION:KINEMATIC    8,955
SPOOF_POSITION:CLONE        8,151
SPOOF_POSITION:TELEPORT     4,706
```

20개 기준표에는 `SPOOF_POSITION` 하나뿐이다. 채점을 상위 라벨로 접을지 세부까지
가를지 정해야 한다. **권장: 룰·ML 은 상위 라벨로, 세부는 오류 분석용으로만.**

### 7-7. 🔴 [차단] 생성기 `$AIVSI` 의 첫 필드에 MMSI 가 들어가 적재가 실패한다

```
실해역   $AIVSI,0,0,013323.470135,880,-60,47*76      ← 첫 필드 = ui
생성기   $AIVSI,4403103,0,000000.03,1,-97,-3*BB      ← 첫 필드 = MMSI
```

이 필드는 수신기의 unique identifier 이지 송신자 MMSI 가 아니다. `parse_vsi_fields()` 가
`vsi_ui = int(parts[1])` 로 읽고 **`vsi_ui SMALLINT`**(최대 32,767)에 넣는데, MMSI 는
7~9자리다 — `smallint out of range` 로 **INSERT 가 통째로 실패한다.** 처음에 권장으로
분류했으나 적재 자체를 막는 결함이다.

**✅ 수정 완료.** `NormalDataGenerator.VSI_UNIQUE_ID = "0"` — 실측 장비와 같은 값.

### 7-8. ℹ️ 여러 벌 수집은 `collect.sh` 가 이미 한다

§3-4 를 쓰기 전에 확인한 결과 **`collect.sh` 가 이미 있다.** 시드 증가·가상 날짜 밀기·
`datasets.jsonl` 기록까지 한다.

```bash
./collect.sh 20 ds 900000     # ds_001 … ds_020, 시드 900000부터 1씩
```

`BASE_SEED` 를 주면 시드가 결정적이라 재현된다. 생략하면 벌마다 `date +%s` 를 쓰는데
(`run.sh:106`), 한 벌이 20초쯤 걸려 같은 초에 겹칠 일은 없다. **재현성을 위해 시드는
명시하는 편이 낫다.**

### 7-9. 🟡 [권장] 룰베이스 캐시 경로가 어긋나 매번 전량 재계산한다

`engines/rulebase/data.py:22` 의 `CACHE_DIR` 이 `src/aisint/data_cache` 를 가리키는데
실제 캐시는 `output/rules/data_cache/` 에 있다. 통합 저장소로 옮기며 패키지 깊이가
바뀐 회귀로 보인다. 우리에겐 stale 캐시를 안 물어 오히려 안전하지만, 실행할 때마다
DB 를 통째로 다시 읽어 느리다.

### 7-10. ℹ️ 생성기 문서의 전제 하나가 이번 결정과 반대다

`integrity_msg_generator_datagen/docs/INTEGRATION.md` 가 *"라벨을 룰엔진 판정에서만
가져온다"* 를 **[차단]** 으로 분류하고 `manifest.anomaly_types` 를 ML 라벨로 쓰라고
한다. 이번 결정은 **의도적으로 그 반대**다 (§0-1 결정 1 · §6-1). 실측에 옮겼을 때
학습과 운영이 같은 형태여야 하기 때문이다. 생성기 문서에 이 결정을 반영할 것.

### 7-11. 🟠 [필요] `SLOT_FLOOD` 주입 메시지의 시각·슬롯이 물리적으로 불가능하다

조인 키 유일성을 재다가 나왔다. `SLOT_FLOOD` 로 주입된 메시지들이 **한 프레임 안에서
전부 같은 `vsi_time` 을 갖는다.**

```
mmsi 440155220 · vsi_time 2020-01-27T01:10:22.506Z 에 60건
  slot 563, 752, 2093, 1255, 169, 1050, 941, 112, …   ← 슬롯은 다른데 시각이 같다
  그중 slot 1668 은 두 번 나온다 (seq 52024 · 52061)
```

**셋 다 규격상 있을 수 없다** (세 번째는 수정 중에 드러났다).

1. **시각.** VSI 의 ToA 는 슬롯 위치에서 나온다 — 슬롯 n 의 시각은 프레임 시작 +
   n × 26.67ms 다. 슬롯 13과 슬롯 2118이 같은 밀리초일 수 없다.
2. **슬롯 중복.** 한 국이 같은 프레임의 같은 슬롯에서 두 번 송신할 수 없다.
3. **자기 자리 밟기.** 점거가 그 배 자신의 정상 송신 슬롯을 골라, 같은 (슬롯,채널)에서
   두 번 송신하는 행이 나왔다.

**영향.** `SLOT_FLOOD` 자체는 잡히겠지만, 그 배의 **다른 판정이 전부 망가진다** —
슬롯 체인·보고주기·채널 교번이 모두 `vsi_time` 순서에 기댄다. 그리고 정답지 조인 키가
성립하지 않는다 (671,655행 중 2,387건 충돌).

**✅ 수정 완료 (2026-08-22).** 점거 송신을 인라인 방출에서 **프레임 경계 큐 등록**으로
옮겼다 — 질의 폭주(`enqueueInterrogationFlood`)가 이미 쓰던 방식과 같다.

```
enqueueSlotFlood()   프레임당 예산만큼 슬롯을 중복 없이 뽑아 Event 로 등록
                     시각 = 프레임시작 + CoastalTraffic.slotSec(slot)
pickDistinctSlots()  중복 제거 + 이 배가 쓸 슬롯(ownedSlots·pendingSlot) 제외
Live.claimSlot()     발사 직전 마지막 확인 — 재선택으로 그 사이 잡았으면 버린다
```

큐를 거치므로 **manifest 의 시간 단조도 유지된다** (역행 0건). 점거 채널은 등록 시점에
고정한다 — 배가 송신마다 채널을 번갈아 써서, 발사 시점에 읽으면 자리를 뺄 때 본 채널과
달라진다.

**측정 (`fix_v2`, 수신 645,426행):** 슬롯 중복 0 · 같은 시각 0 · 조인 키 중복 **0**
(수정 전 2,387).

---

## 7-A. 회귀 검증 — `verify.py`

위 결함들은 전부 **적재 후에는 조용히 지나가는** 종류다(행 수가 맞는다). 그래서 생성기
저장소에 검사기를 두고 적재 전에 돌린다.

```bash
./verify.py fix_v5                                    # 생성기 저장소 — 산출물 검사
./venv/bin/python scripts/datagen/verify_load.py fix_v5   # 이 저장소 — DB ↔ 정답지 대조
```

```
── NMEA
  ✓ VDM 체크섬                    583,872건 전부 유효
  ✓ VSI unique identifier = 0
  ✓ VDM↔VSI 짝짓기                짝 583,872건 중 인접 100.0% · 어긋남 0 · 못 찾음 0
── manifest
  ✓ 시간 단조                      1,218,539행 · 역행 0건
  ✓ 정답지 조인 키 유일성            수신 644,131행 · 중복 0건
  ✓ 슬롯 점거 — 슬롯 중복            중복 0건
  ✓ 슬롯 점거 — 슬롯마다 다른 도달 시각
  ✓ 채널 일치 (manifest ↔ NMEA)     전부 일치
  ✓ msg_type 일치 (manifest ↔ NMEA) 전부 일치
```

`verify_load.py` 는 적재 뒤에 **DB 행 하나하나를 정답지와 맞춰 본다.**

```
DB 행               535,630  (100.000%)
맞음                 535,630  (100.000%)
정답지에 없음 / RSSI / SNR / msg_type 어긋남   전부 0
```

조인 키는 `(mmsi, frame, vsi_slot, channel, sentence_type)` 이다 — 시각이 아니라
**프레임+슬롯**으로 맞춘다. 생성기 VSI 의 시각 필드가 1/100초까지만 실려(실측 장비는
1/1,000,000초) 밀리초로는 정답지와 정확히 같지 않기 때문이다. 여러 벌이 쌓인 DB 에서는
`src_file` 로 그 벌만 골라 낸다.

둘 다 실패하면 종료 코드 1 이다. `collect.sh` 가 벌마다 자동으로 건다.

---

## 8. 실행 순서

| Phase | 할 일 | 끝났다고 보는 조건 |
|---|---|---|
| ~~**1**~~ | ~~생성기 seq (§7-1) · VSI ui (§7-7) · `SLOT_FLOOD` 시각·슬롯 (§7-11)~~ | **✅ 완료 2026-08-22** — `verify.py` 전항목 통과 |
| ~~**2**~~ | ~~TXT 변환기 `[A]`~~ | **✅ 완료** — `scripts/datagen/to_txt.py` |
| ~~**3**~~ | ~~적재기 사본 + 수정 `[B]`~~ | **✅ 완료** — `ais_datagen_db` 생성·적재, 파싱 실패 0 |
| ~~**4**~~ | ~~적재 검증~~ | **✅ 완료** — VDO 60,259건 저장 · Msg 22/23 파싱 · DB↔정답지 100% 일치 |
| **5** | 기존 9코드 채점 | 정답지 대비 기준별 재현율 표 |
| **6** | threat 엔진 신규 11코드 `[C]` | 전 기준 §5-4 문턱 통과 |
| **7** | 20벌 대량 생성 + 누적 적재 (§3-4) | 약 1,300만 행 · MMSI×split 충돌 0 |
| **8** | feature 확장 + ML 학습 `[D]` | §6-1 표의 2행(ML만 양성 ∧ 정답 양성) 건수 산출 |
| **9** | 실해역 989,129행 적용 | 일반화 지표 + 미분류 이벤트 사례 검토 |

Phase 1~4 가 안 끝나면 그 위는 전부 무의미하다 — §7-1 때문에 슬롯·신호 값이
통째로 틀린 데이터를 학습하게 된다.

---

## 9. 열린 질문

1. **여러 벌을 합칠 때 split 을 어떻게 유지하나.** 시드가 다르면 선박 풀이 재추첨되어
   같은 MMSI 가 벌마다 다른 split 에 들어갈 수 있다. → 전역 MMSI→split 표를 만들어
   생성기에 고정 입력으로 넣거나, 적재 후 재배정할 것.
2. ~~**`site_id` 매핑.**~~ 해결 — `to_txt.py` 의 `SITES` 표가 생성기 `ReceiverSite`
   enum 과 1:1 로 대응하고, 실해역 `sites.yaml` 과 같은 코드명을 쓴다(site 1·2 는
   실제로 같은 지점이다). `rx_sites.id` 는 그 코드로 정해지고 원 번호는 버린다.
3. **DOS 3종 문턱값.** 생성기 주입 강도는 알지만 정상 상한이 실측 기준인지 규격
   기준인지 정해야 한다.
4. **20벌 규모.** 수신분 1,300만 행이면 실측(989,129행)의 13배다. 이 비율이 의도한
   것인지, 실측과 섞을 때 가중을 둘 것인지. DB 는 약 6GB — **원격 공용 서버**
   (192.168.50.9)에 있으므로 디스크 여유를 확인할 것.
5. **MMSI 를 벌마다 새로 뽑을 것인가.** 지금은 시드가 달라도 MMSI 가 89% 겹친다.
   새로 뽑으면 ML 이 특정 배를 외울 여지가 사라지고 §9-1 의 split 충돌도 함께
   해결되지만, 로스터 생성 로직을 손대야 한다. 선박 대역(9자리)을 유지해야
   `CONTROL_UNAUTHORIZED_MMSI` 판정이 깨지지 않는다.
