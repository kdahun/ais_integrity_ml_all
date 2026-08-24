# 생성 데이터 파이프라인 — 진행 결과

2026-08-22 자율 진행분. 설계 정본은 [`DESIGN.md`](DESIGN.md), 실행법은
[`scripts/datagen/README.md`](../../scripts/datagen/README.md).

> 다음 주 논의용. **§7 열린 질문**부터 보면 무엇을 정해야 하는지 바로 보인다.

---

## 0. 한눈에

```
generator ──▶ TXT ──▶ ais_datagen_db ──┬─▶ 룰베이스 9코드 ─┐
 (정답지 보유)                          └─▶ threat  11코드 ─┴─▶ 라벨 20종
                                                                   │
                                              feature 52+  ────────▶ ML 학습
                                                                   │
                          ┌────────────────────────────────────────┤
                          ▼                                        ▼
              생성 데이터로 채점 (정답지 있음)          실해역 989,129행 적용
              "룰이 침묵한 자리를 ML 이 집었나"          "미분류에서 무엇을 집나"
                                                        + Unknown 게이트 → DBSCAN
```

| 단계 | 상태 |
|---|---|
| 1 · 생성기 결함 수정 | ✅ 6건 수정, `verify.py` 로 회귀 방지 |
| 2 · manifest → TXT | ✅ `to_txt.py` |
| 3 · 새 DB 적재 | ✅ `ais_datagen_db` 3벌 · 2,025,004행 · 972MB |
| 4 · 적재 검증 | ✅ DB 행이 정답지와 100% 일치 |
| 5 · 룰베이스 채점 | ✅ **큰 문제 둘 발견** (§4) |
| 6 · threat 엔진 11코드 | ✅ 7/11 기준 통과 (§3) |
| 7 · ML 학습·채점 | ✅ ML 은 아직 룰을 못 넘는다 (§5) |
| 8 · 실해역 적용 | ✅ 일반화 실패 — 과검출 (§6) |
| 9 · Unknown 군집화 | ✅ **룰이 0건 잡은 코드를 되찾았다** (§7) |

---

## 1. 생성기에서 고친 것 — 전부 "적재 후에는 안 보이는" 결함

행 수가 맞고 오류도 안 나서 **조용히 지나가는** 것들이다. 그래서 적재 전에 거는
검사기(`verify.py`)를 만들고 회귀 테스트로 걸었다.

| # | 결함 | 규모 | 왜 치명적인가 |
|---|---|---|---|
| 1 | VDM↔VSI 짝짓기가 어긋난다 | 짝의 **95.7%** | VSI 가 슬롯·RSSI·수신시각을 나른다. 짝이 틀리면 전부 남의 값이 된다 |
| 2 | VSI 첫 필드에 MMSI | 전량 | `vsi_ui SMALLINT` 범위를 넘어 **INSERT 가 죽는다** |
| 3 | 슬롯 점거가 전부 같은 시각 | 점거 전량 | 슬롯 13과 2118이 같은 밀리초일 수 없다. 그 배의 슬롯 체인·주기·채널 판정이 무너진다 |
| 4 | 점거가 같은 슬롯을 두 번 | — | 한 국이 한 프레임의 같은 슬롯에서 두 번 송신할 수 없다 |
| 5 | 점거 행의 채널이 문장과 다름 | 점거의 **31%** | 채점이 엉뚱한 행에 붙는다 |
| 6 | 점거 행의 msg_type 이 항상 1 | 60건 | 되풀이하는 페이로드가 Msg 3 일 수 있다 |

1번의 원인은 기지국 VDM 의 시퀀스 필드가 **빈칸**인데 짝인 VSI 는 `0` 이었던 것이다.
적재기는 그 값으로 FIFO 짝짓기를 하므로, 빈칸 VDM 51,172건이 스트림 전체를 한 칸씩
밀어냈다.

3~6번은 점거 송신을 인라인 방출에서 **프레임 경계 큐 등록**으로 옮기며 드러났다.

### 검증 (`verify.py` · `verify_load.py`)

```
VDM↔VSI 인접 짝     4.3% → 100%      짝 못 찾음  67,752 → 0
정답지 조인 키 중복  41,587 → 0        시간 역행         0 유지
체크섬 전량 유효 · pyais 디코딩 실패 0 · 20개 기준 라벨 전부 정상

적재 후 DB 행 535,630건을 정답지와 대조 → 100% 일치
  정답지에 없음 0 · RSSI 0 · SNR 0 · msg_type 0
```

---

## 2. 적재 — 동결본 적재기의 사본에 다섯 군데를 얹었다

| 무엇 | 왜 |
|---|---|
| `!AIVDO` 분기 | 원본은 버렸다. VDO 유무가 해안국 사칭의 **직접 증거**다 (60,259건) |
| `sentence_type` 컬럼 | VDM/VDO 를 인덱스로 가르기 위해 |
| `ais_msg_16`·`22`·`23` | 원본에 없다. 위협 1 의 근거 메시지가 통째로 버려졌다 |
| `v_vsi` 뷰를 스키마에서 조립 | 타입을 추가하면 뷰가 자동으로 따라온다 |
| 실해역 DB 이름 거부 | 섞이면 되돌릴 수 없다. 두 군데에서 막는다 |

`ais_fsr` 는 **빈 테이블**로 만든다. 생성기에 `$AIFSR` 이 없어 넣을 것은 없지만,
룰베이스의 캐시 지문 SQL 이 `count(*) FROM ais_fsr` 을 불러 테이블 자체는 있어야 한다.

### 시각이 겹치지 않게 — DB 가 기준

`out/` 을 지우면 생성기의 기점이 2020-01-01 로 되돌아가 DB 에 이미 있는 날짜와
겹친다. `VirtualEpoch` 에 `EPOCH_BASE` 를 열고, `next_epoch.py` 가 DB 의
`max(recv_time)` 을 읽어 넘긴다.

---

## 3. threat 엔진 — 룰베이스에 없던 11개 기준

별도 엔진인 이유는 `rulebase` 가 동결본 대비 골든 테스트의 기준선이기 때문이다.
손대면 v8 재현 보장이 사라진다.

문턱은 정답지로 훑어 정했다. **메시지 단위** 검출률/정밀도 (3벌 · 184만 행):

| 코드 | 검출률 | 정밀도 | |
|---|---:|---:|---|
| `CONTROL_UNAUTHORIZED_MMSI` | 100.0% | 100.0% | ✅ |
| `INTERROGATION_FLOOD` | 99.8% | 100.0% | ✅ |
| `GHOST_FLEET` | 98.3% | 100.0% | ✅ |
| `ON_LAND` | 98.8% | 63.1% | ✅ |
| `CONTROL_SPOOF_STATION` | 95.8% | 100.0% | ✅ |
| `SLOT_FLOOD` | 100.0% | 82.2% | ✅ |
| `SPOOF_STATIC_TX` | 98.8% | 32.5% | ✗ |
| `TIMEOUT_DIST_BAD` | 89.2% | 13.3% | ✗ |
| `SLOT_SYNC_OFFSET_DIST` | 97.4% | 81.0% | ✅ |
| `SPOOF_POSITION` | 48.1% | 11.8% | ✗ |
| `SLOT_RESELECT_OUT_OF_SI` | 51.3% | 3.1% | ✗ |

**일곱은 통과, 넷은 못 넘는다.** 그리고 못 넘는 다섯은 **문턱을 어떻게 잡아도 안
넘는다** — 훑어 보면 F1 곡선이 평평하다. 이것들은 "값이 선을 넘었나"가 아니라
"분포가 다른가"라서, 결정적 규칙의 문제가 아니라 **ML 이 맡을 자리**라는 뜻이다.

> ⚠ 정밀도가 낮은 넷은 그대로 **잘못된 양성 라벨**이 된다. ML 학습에서 가중을
> 낮추거나 제외해야 한다 — §8 열린 질문 1.

> 📌 **한 벌로 재면 `SLOT_SYNC_OFFSET_DIST` 가 72%/36% → 97%/81% 로 뛴다.**
> 세 벌을 합쳐 재던 때는 같은 MMSI 가 벌마다 다른 시계 오차를 갖는데 선박 단위로
> 묶어 버려 지문이 희석됐다. **선박 단위 집계는 반드시 벌(또는 날짜) 안에서 해야
> 한다** — 여러 벌을 쌓아 학습할 때 그대로 사고가 난다.

### 규칙을 짜며 확인한 것

- `sub_message` 가 슬롯 번호인 것은 **time-out ∈ {2,4,6}** 일 때뿐이다. 섞으면
  정상 국도 차이가 0 이 아니라 `SLOT_SYNC_OFFSET` 판정이 무너진다.
- 슬롯 재선택은 **관측 슬롯 간격으로 못 잡는다.** 송신 시각이 곧 슬롯 시각이라
  슬롯이 밀리면 시각도 같이 밀려 서로를 상쇄한다. comm state 의 예고를 봐야 한다.
- 간헐 주입은 재적 전체 평균으로 보면 **사라진다.** 고정 송신기의 RSSI 표준편차가
  고장 7.9 dB / 정상 10.2 dB 로 겹쳤다 — 이동창으로 봐야 주입 구간이 도드라진다.
- 가짜 선박은 "무리로 등장"만으로 부족하다. 관측 시작 시점에는 정상 배도 한꺼번에
  나타난다 — **재적 길이**(20분 이하)가 갈라 준다.

---

## 4. 룰베이스를 생성 데이터에 돌려 보니 — 두 가지 큰 문제

`fix_v5`(535,630행)에 기존 룰베이스를 그대로 돌렸다. 결과가 실해역과 전혀 달랐다.

```
FATDMA_INTRUSION       459,712 건   ← 전체 행의 86%
SLOT_UNVERIF_PENDING   456,997
RI_TOO_FAST             43,137
SLOT_NUM_MISMATCH       33,324
SLOT_NUM_OFFSET_SYNC     3,947
RI_INTERVAL_BAD             11
CH_SINGLE_CHANNEL           14
…
RI_UNDER_REPORT              0    ← 생성기는 주입했는데 룰은 0건
TIMEOUT_NOT_DECREMENTED      0    ← 〃
TIMEOUT_REINIT_OUT_OF_RANGE  0    ← 〃
CH_NO_ALTERNATION            0    ← 〃
INTRUSION_OFFENSE            0    ← 〃
```

### 4-1. 🔴 생성기 Msg 20 이 실제 예약의 10배를 선언한다

생성기 로그는 **"기지국 3곳 / 슬롯 66개를 선박 탐색에서 제외"** 라고 찍는다. 그런데
그 기지국이 방송하는 Msg 20 을 규격대로 펼쳐 보면 **644슬롯**(프레임의 28.6%)이
예약으로 선언돼 있다.

```
offset1=1399  number1=1  increment1=1     ← "1슬롯을 1슬롯마다 반복" = 프레임 전체
offset4=1125  number4=1  increment4=4
```

선박이 그 자리를 정상적으로 쓰면 룰베이스는 **규격대로** 침범이라고 본다.
**룰이 틀린 게 아니라 생성기가 틀렸다.** 예약 블록의 `increment` 는 그 시리즈의
반복 간격인데, 실제로 쓰지 않는 자리까지 선언하고 있다.

→ 생성기 `Msg20Calculator` 가 `s.slots(chA)` 로 실제 배정한 자리만 선언하도록 고쳐야
한다. 그때까지 `FATDMA_INTRUSION` 은 ML 라벨에서 제외했다.

### 4-2. 🔴 룰베이스가 주입된 위반 다섯을 하나도 못 잡는다

`RI_UNDER_REPORT` · `TIMEOUT_NOT_DECREMENTED` · `TIMEOUT_REINIT_OUT_OF_RANGE` ·
`CH_NO_ALTERNATION` · `INTRUSION_OFFENSE` 가 **0건**이다. 생성기는 이 다섯을 분명히
주입했고(정답지에 라벨이 있다), 생성기 저장소의 Java 채점기(`ScoreManifestMain`)는
같은 데이터에서 91~100% 검출을 보고했다.

**둘 중 하나가 틀렸다.**

- Java 채점기가 `logic.py` 를 옮긴 것인데 실제 Python 룰베이스와 판정이 다르다, 또는
- Python 룰베이스가 실해역 전제(수신 환경·FATDMA 표·보고주기 분포)에 묶여 있어
  생성 데이터에서는 조건이 성립하지 않는다

`TIMEOUT_REINIT_OUT_OF_RANGE` 는 후자가 확실하다 — 설계 §7-1 에서 이미 확인한
"같은 슬롯 연속 두 프레임" 요구 때문에 기회의 99.6% 를 놓친다. 나머지 넷은
**다음 주에 하나씩 확인해야 한다.** 이것이 지금 가장 중요한 미해결 항목이다.

---

## 5. ML 학습·채점 — 아직 룰을 못 넘는다

### 5-1. 도중에 고친 것 둘

**① 분할이 쓸 수 없는 상태였다.** 생성기는 위반을 배정할 때 split 을 보지 않는다.
그 결과 test 가 선박 40척, 코드당 양성 0~4건이 되어 아무것도 못 쟀다.

```
             수정 전                     수정 후 (라벨 조합으로 층화, MMSI 단위 6:2:2)
train        384척                       378척
valid         65척                       115척
test          40척  ← 양성 0~4건          116척  ← 양성 670~7,798건
```

kNN 트랙이 로드맵 0번으로 잡아 둔 "양성률 비대칭"과 같은 문제다.

**② feature 가 룰이 보는 것과 같았다.** 기존 52개는 전부 룰베이스가 판정에 쓰는
축이라, ML 은 룰의 결정경계를 근사할 뿐 룰이 침묵한 자리에서 집을 것이 없었다.
설계 §6-4 가 예측한 그대로다. 룰이 안 보는 축 17개를 더했다 — RSSI·SNR 이동통계,
항행수역 격자, 프레임 점유, time-out 분포, 슬롯 오프셋의 37.5 배수 여부, 신규 MMSI
출현률, 재적 길이.

### 5-2. 결과 (test 75,639행 · 116척)

| 코드 | 룰 검출 | ML 검출 | ★ ML만 맞춤 | 오탐 |
|---|---:|---:|---:|---:|
| `SLOT_RESELECT_OUT_OF_SI` | 50.9% | **89.7%** | **258** | 4,168 |
| `SLOT_NUM_MISMATCH` | 100.0% | 99.1% | 0 | 0 |
| `GHOST_FLEET` | 100.0% | 100.0% | 0 | 78 |
| `SLOT_SYNC_OFFSET_DIST` | 100.0% | 94.6% | 0 | 30,741 |
| `SLOT_FLOOD` | 100.0% | 59.2% | 0 | 396 |
| `ON_LAND` | 100.0% | 50.6% | 0 | 2,794 |
| `SPOOF_STATIC_TX` | 95.9% | 16.9% | 0 | 327 |
| `TIMEOUT_DIST_BAD` | 91.5% | 0.0% | 0 | 1,562 |
| `SPOOF_POSITION` | 0.0% | 8.0% | 32 | 9,458 |

```
★ 룰이 침묵한 자리에서 ML 이 집은 정답   329건
  그 자리에서 헛집은 것                50,500건
  정밀도                                 0.6%
```

**ML 이 이긴 곳은 룰이 약한 곳뿐이다.** `SLOT_RESELECT_OUT_OF_SI` 는 룰이 50.9%
밖에 못 잡는데 ML 이 89.7% 를 잡았고, 룰이 침묵한 자리에서 258건을 되찾았다.
반대로 룰이 결정적으로 강한 코드(`SLOT_NUM_MISMATCH`·`GHOST_FLEET`)는 따라가기만 한다.

라벨이 룰에서 오는 한 이건 당연한 결과다. 넘어서려면 **라벨 자체가 더 정확해져야
한다** — 지금 threat 규칙 넷의 정밀도가 3~33% 라 그만큼이 잘못된 양성으로 들어간다.

---

## 6. 실해역 적용 — 일반화 실패

실해역 989,129행에 그대로 적용했다. **읽기만 한다** — 실해역 DB 에 접속하지 않고
`output/shared/{df,events}.parquet` 를 쓴다.

```
룰이 위반으로 본 행         391,936  (39.62%)
룰이 아무 코드도 안 붙인 행  597,193  (60.38%)   ← 미분류
그중 ML 이 집은 행           384,655  (64.41%)
```

**미분류의 64% 를 집는다는 것은 발견이 아니라 과검출이다.** 코드별로 봐도 생성
데이터에 없던 규모가 나온다 — `SLOT_SYNC_OFFSET_DIST` 415,582건(42%),
`ON_LAND` 250,028건(25%). 실해역에서 배 4척 중 1척이 육지 위에 있을 리 없다.

원인은 §5 의 낮은 라벨 정밀도가 그대로 이어진 것이고, 여기에 **분포 이동**이 겹친다.
생성 데이터의 RSSI·슬롯 점유·보고주기 분포가 실해역과 같지 않다.

> ⚠ 실해역에는 정답이 없어 이 표만으로는 발견인지 오탐인지 가릴 수 없다. 정량은
> 생성 데이터에서만 난다. **발표·보고에 쓸 때 이 한계를 정확히 써야 한다.**

---

## 7. Unknown 군집화 — 여기서 결과가 나왔다

### 7-1. Unknown 이 무엇인가

룰베이스가 **아무 코드도 안 붙인** 행이다. "정상"이 아니라 "판정하지 못했다"에
가깝다 — 룰은 자기가 아는 모양만 보고, 모르는 모양은 조용히 지나간다.

### 7-2. 어떻게 고르나 — 거리 게이트

```
① 라벨이 하나도 없는 train 행 60,000개로 참조 지도를 만든다   (정상의 모양)
② 각 행에서 가장 가까운 7개 이웃까지의 평균 거리를 구한다      (= 이상도)
③ 정상 valid 행 거리의 p99 를 문턱으로 삼는다 → 6.969
④ 문턱을 넘은 행이 Unknown 이다
```

문턱을 **백분위**로 잡는 이유는 절대 거리에 뜻이 없기 때문이다. feature 축척이
바뀌면 거리도 바뀌지만 "정상의 99% 가 드는 범위"는 축척과 무관하다. 이웃 7개는
특허 도 4 의 `Nearest 7 Samples` 와 같은 값이다.

판정 풀에서 **train 을 뺀다.** 참조 지도가 그걸로 만들어졌으므로 자기 자신을 다시
판정하면 거리가 인위적으로 가까워진다.

### 7-3. 어떻게 묶나 — DBSCAN

Unknown 행을 그대로 사람에게 주면 볼 수 없다. 비슷한 것끼리 묶어 서류철로 줄인다.

**DBSCAN 을 쓰는 이유**는 두 가지다.

- **군집 수를 미리 정하지 않아도 된다.** 몇 종류의 미지 패턴이 있는지 모른다
- **잡음을 남겨 둔다.** k-means 는 모든 점을 어딘가에 넣어야 해서 한 번씩 튀는 행까지
  억지로 군집이 된다. Unknown 은 대부분이 잡음이고 일부만 되풀이되는 패턴이라
  이쪽이 맞는다

```
eps = 7.374          Unknown 거리 분포의 하위 25%
min_samples = 20     그만큼 모여야 군집 — 한두 건짜리 우연을 걸러 낸다
```

군집마다 남기는 것 — 크기 · 고유 MMSI 수 · 지속일수 · 대표 표본 · **정상 대비
z-프로파일**. z-프로파일이 "이 군집이 정상과 어느 축에서 얼마나 다른가"를 보여줘서,
사람이 새 기준의 이름을 붙일 수 있다.

### 7-4. 결과 — 룰이 0건 잡은 코드를 되찾았다

```
판정 풀      133,809행 (라벨 없는 비-train)
Unknown        2,093행 (1.56%)
DBSCAN        군집 15개 · 잡음 857행
```

| 군집 | 행 | 선박 | 대표 축 (정상 대비 z) | **정답지 라벨** |
|---:|---:|---:|---|---|
| 0 | 484 | 3 | `sog_valid` 30.8 · `speed` 21.0 | `RI_TOO_FAST` |
| 4 | 140 | 1 | `expected_interval` 7.3 · `rssi_std_100` 2.5 | `RI_TOO_FAST` |
| 7 | 125 | 1 | `lon` 14.2 · `dist_km` 11.4 | `RI_TOO_FAST` |
| **10** | **76** | **4** | `lon` 7.9 · `dist_km` 7.6 · `lat` 5.3 | **`TIMEOUT_NOT_DECREMENTED` · `CH_ALTERNATION_FAIL`** |
| 9 | 55 | 5 | `slot_owned_by_other` 6.9 · `slots_in_frame` | `RI_TOO_FAST` · `SLOT_RESELECT_OUT_OF_SI` |
| 14 | 34 | 2 | `slots_in_frame` 4.3 · `timeout_hi_all` 3.x | `SLOT_RESELECT_OUT_OF_SI` |
| 2 | 23 | 4 | `new_mmsi_in_frame` 10.5 | `RI_TOO_FAST` |

**군집 10 이 이 실험의 답이다.** 룰베이스가 `TIMEOUT_NOT_DECREMENTED` 와
`CH_ALTERNATION_FAIL` 을 **0건** 잡았는데(§4-2), 그 위반 선박들이 Unknown 창고에
모여 하나의 군집이 됐다. 사람이 그 서류철을 열면 "룰이 놓친 새 기준"이 보인다.

이것이 설계가 말한 **미분류 이벤트 탐지**의 실증이다. ML 분류기가 못 한 것을
거리 게이트 + 군집화가 해냈다 — 분류기는 룰 라벨을 배우지만, 게이트는 **라벨 없이
"정상에서 얼마나 먼가"만** 보기 때문이다.

> 다만 대부분의 군집이 `RI_TOO_FAST` 다. 이 코드는 룰이 잘 잡는데도 Unknown 에
> 남았다 — 그 선박의 **일부 구간**만 룰이 잡고 나머지는 못 잡았다는 뜻이다.

---

## 8. 다음 주에 정할 것

### 8-1. 🔴 룰베이스가 못 잡는 다섯을 어떻게 할 것인가 (§4-2)

`RI_UNDER_REPORT` · `TIMEOUT_NOT_DECREMENTED` · `TIMEOUT_REINIT_OUT_OF_RANGE` ·
`CH_NO_ALTERNATION` · `INTRUSION_OFFENSE` — 생성기는 주입했는데 룰은 0건이다.
생성기 저장소의 Java 채점기는 같은 데이터에서 91~100% 를 보고했다.

**이게 가장 중요하다.** 라벨러가 못 잡으면 그만큼이 통째로 잘못된 음성 라벨이 된다.
셋 중 하나를 정해야 한다 —

1. Java 채점기와 Python 룰베이스의 판정을 한 건씩 대조해 어느 쪽이 맞는지 확정
2. 룰베이스를 생성 데이터에 맞게 고친다 (골든 테스트가 깨진다 — 새 코드로 분리 필요)
3. 생성기의 주입 강도를 룰이 잡을 수 있는 대역으로 조정한다

### 8-2. 🔴 생성기 Msg 20 수정 (§4-1)

실제 예약한 66슬롯만 선언하도록. 지금은 644슬롯을 선언해 `FATDMA_INTRUSION` 이
45만 건 붙는다. 고치기 전까지 그 코드는 ML 라벨에서 빠져 있다.

### 8-3. 🟠 정밀도 낮은 threat 규칙 넷을 라벨로 쓸 것인가

`SPOOF_POSITION`(11.8%) · `SLOT_RESELECT_OUT_OF_SI`(3.1%) · `TIMEOUT_DIST_BAD`(13.3%) ·
`SPOOF_STATIC_TX`(32.5%). 그대로 쓰면 잘못된 양성 라벨이다. 가중을 낮출지, 빼고
그 코드는 Unknown 경로로만 다룰지.

### 8-4. 🟠 선박 단위 집계는 벌 안에서 (§3 📌)

여러 벌을 쌓아 학습할 때 같은 MMSI 가 벌마다 다른 고장을 갖는다. 지금 threat 규칙의
`groupby("mmsi")` 는 벌을 넘어 묶어 지문을 희석한다. `(run_id, mmsi)` 로 묶어야 한다.

### 8-5. 🟡 MMSI 겹침 · DB 규모

시드가 달라도 MMSI 가 89% 겹친다(시드 항적 풀 고정). 벌마다 새로 뽑으면 ML 이 특정
배를 외울 여지가 사라지고 split 충돌도 함께 해결되지만 로스터 생성 로직을 손대야
한다. 그리고 3벌에 972MB — 20벌이면 약 6GB 이고 **원격 공용 서버**(192.168.50.9)라
디스크 여유 확인이 필요하다.

---

## 9. 이번에 만든 것

```
생성기 (integrity_msg_generator_datagen)
  verify.py                       산출물 7항목 회귀 검사

ais_integrity/scripts/datagen/
  to_txt.py       manifest → 실해역 형식 TXT (+ 채점용 정답지 parquet)
  next_epoch.py   DB 의 마지막 시각 + 하루 → 다음 벌의 기점
  load_ais_raw.py 동결본 적재기 사본 (VDO·sentence_type·Msg 16/22/23 추가)
  verify_load.py  적재 후 DB 행을 정답지와 대조
  loaded.py       중복 적재 방지
  dbconf.py       접속정보 한 곳. 실해역 DB 이름 거부
  collect.sh      생성 → 검증 → TXT → 적재 → 대조를 벌 단위로 반복
  run_rules.py    룰베이스를 생성 DB 에 (산출은 output/datagen/)
  run_threat.py   threat 엔진 실행
  score_rules.py  룰베이스 채점
  score_threat.py threat 채점
  build_ml_table.py  feature + 라벨 20종 + 층화 재분할
  train_ml.py     코드별 XGBoost
  eval_ml.py      "룰이 침묵한 자리에서 ML 이 집은 것" 채점
  apply_real.py   실해역 적용 · 룰 대비 비교
  unknown_cluster.py  거리 게이트 → DBSCAN 서류철

ais_integrity/src/aisint/engines/threat/
  data.py · rules.py · geo.py · adapter.py    위협 1~3 탐지기 11코드
```

### 실행 순서

```bash
scripts/datagen/collect.sh 1 ds 900000          # 생성 → 검증 → 적재
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_rules.py
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_threat.py
./venv/bin/python scripts/datagen/score_rules.py  --runs fix_v5
./venv/bin/python scripts/datagen/score_threat.py --runs fix_v5
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/build_ml_table.py
./venv/bin/python scripts/datagen/train_ml.py
./venv/bin/python scripts/datagen/eval_ml.py
./venv/bin/python scripts/datagen/apply_real.py
./venv/bin/python scripts/datagen/unknown_cluster.py
```

> 룰베이스는 100만 행 규모로 검증된 코드다. 200만 행을 넣으면 이 맥에서 스왑을 친다
> (RSS 4.7GB). 그래서 실행용 DB `ais_datagen_s1` 은 **한 벌만** 담는다.
> `ais_datagen_db`(3벌)는 누적 적재가 되는지 확인한 증거로 남겨 뒀다.

---

## 10. ASM 적재 — 적재기가 두 링크를 함께 받는다 (2026-08-24)

### 10-1. 🔴 적재기가 ASM 을 모르면 AIS 짝이 함께 무너진다

`!ABADM` 분기가 없을 때 두 가지가 동시에 깨진다. 하나는 예상한 것이고, 하나는 아니다.

```
① ASM 8,985행이 stats["ignored"] 로 버려진다          ← 예상한 것
② AIS 짝 585,812건 중 47.8%(279,818행)가 남의 VSI 를 문다   ← 예상 못 한 것
```

②가 일어나는 이유는 **시퀀스가 송신자의 것이 아니기 때문**이다. `!AIVDM,1,1,<seq>`
의 seq 는 수신기가 올려 보내는 순서(0~9 순환)고, 수신기 하나가 AIS 와 ASM 을 함께
올리면 **두 링크가 한 벌을 나눠 쓴다**. 생성기의 `nextRxSeq()` 도 그렇게 돼 있다.

그래서 `!ABADM` 을 무시하면 그 뒤의 `$AIVSI` 가 갈 곳을 잃고, AIS 큐가 그것을
집는다. 그 다음 AIS 메시지는 한 칸 밀린 VSI 를 받는다. **행 수는 정확히 맞고
오류도 안 난다** — 슬롯·RSSI·수신시각만 남의 배 것이 된다.

고친 방법은 큐를 하나로 두는 것이다. `pend_tx` 에 링크 표시를 달아 같은 seq
공간에서 FIFO 로 짝짓고, 멀티파트 조립 버퍼만 링크별로 나눈다(조립이 끝나야 큐에
들어가므로 안전하다).

| | 고치기 전 | 고친 뒤 |
|---|---:|---:|
| 짝지은 VSI 가 원래 이웃이던 줄 | 52.2% | **100.0%** |
| 어긋난 짝 | 279,818 | **0** |
| 버려진 ASM 행 | 8,985 | **0** |

### 10-2. 테이블을 나눈 이유 — msg_type 이 겹친다

ASM 원문은 `ais_messages` 가 아니라 **`asm_messages`** 로 간다. ASM 의 Message ID 는
4비트라 AIS 의 6비트 번호와 **값은 겹치는데 뜻이 다르다** — ASM 1 은 Scheduled
Broadcast, AIS 1 은 위치보고다. 한 테이블에 두면 `WHERE msg_type = 1` 을 쓰는 기존
룰·조회가 두 종류를 조용히 함께 집는다. 채널도 같은 함정이다(ASM1/ASM2 는 AIS1/AIS2
와 다른 주파수라 슬롯 번호가 같아도 다른 자리다).

```
asm_messages                원문 + link + sentence_type('ADM') + site + src_file
asm_msg_1 · _3              comm_state(38비트 날것) + tbc·block_id·si1~3·ns1~3
                            + data_count + asm_id(첫 블록만)
asm_msg_5                   dest_mmsi · ack_mask(1 = 실패) · channel_quality
asm_msg_7                   offset1~4 · number · timeout · increment
```

pyais 는 ASM 을 모른다. 비트를 직접 세는데, **정답은 생성기의 `AsmMessages.java`**
다 — 10,779행을 되읽어 생성기가 인코딩 전에 들고 있던 값과 대조해 전부 일치를
확인했다(comm state 38비트·Block ID·상대 MMSI·첫 블록 ASM Identifier 포함).

**누적 참조 해석(SI2 의 기준은 SI1 이 가리킨 자리)은 적재기가 하지 않는다.** AIS
쪽에서 `slot_timeout`·`sub_message` 를 날것으로만 두는 것과 같은 이유다 — 예고
슬롯을 풀어 넣으면 판정 로직이 적재기로 새고, 규칙이 바뀔 때마다 DB 를 다시
만들어야 한다.

### 10-3. 🔴 생성기 Data count 가 문장 길이를 그대로 선언하고 있었다

적재기를 검증하다 찾았다. `AsmMessages.capacity()` 의 주석은 "슬롯 payload −
메시지 헤더"인데 코드는 헤더를 빼지 않았고, `AsmTraffic` 이 그 값 하나를
**Data count 와 문장 길이 두 곳에** 함께 넘기고 있었다.

```
asm_v4  Msg 1·3 체인 8,733행 전부 과다 선언
  msg 1 · 1슬롯 · 첫블록   선언   352   실제   240      (헤더 112 초과)
  msg 3 · 3슬롯            선언 1,376   실제 1,248      (헤더 128 초과)
```

**§4-1 의 `FATDMA_INTRUSION` 45만 건과 같은 종류**다 — 생성기가 실제로 쓰는 것보다
많이 선언하고, 규격대로 읽는 판정기가 정상 송신을 전부 위반으로 본다. 지금 위배
6종은 `data_count` 를 안 봐서 라벨이 오염되지는 않았지만, ASM 규칙에 "선언 ↔ 실제"
검사를 넣는 순간 100% 가 걸린다.

문장 길이와 데이터 비트를 나눴다. 문장 길이는 슬롯 payload 그대로 두어야 하므로
`capacity()` 에서 빼면 안 된다 — 빼면 문장이 슬롯보다 짧아진다.

```java
capacity(slots, fec)                      전체 payload 비트 (문장 길이)
headerBits(msgType, firstBlock)           96 / 128 (+16 첫 블록)
dataBits(slots, fec, msgType, firstBlock) capacity − headerBits
```

고친 뒤 뽑은 것이 `asm_v5` 다. 같은 8,733행에서 **과다 선언 0건**.

### 10-4. 최종 확인 — DB 전 행이 정답지와 일치

`asm_v5` 를 `ais_datagen_s1` 에 붙였다(누적 적재 — `fix_v5` 는 그대로 둔다).

```
적재    645,612행 + ASM 8,985행 (51.4s) · 파싱 실패 0건
파싱    AIS 645,612 / 원문 645,612  ✓    ASM 8,985 / 원문 8,985  ✓
verify_load
  AIS  537,771행  맞음 537,771  (RSSI·SNR·msg_type 어긋남 0)
  ASM    8,985행  맞음   8,985  (+ comm state 38비트 · 상대 MMSI 어긋남 0)
```

`verify_load` 에 ASM 절을 넣으면서 검사가 하나 늘었다 — **comm state 38비트 날것을
정답지의 `asm_comm_state` 와 그대로 비교**한다. 비트 배치를 한 칸이라도 잘못 짚으면
값이 통째로 달라지므로, 이 한 줄이 헤더 파서 전체를 검사하는 셈이 된다.
