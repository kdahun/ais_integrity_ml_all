# AIS 무결성 ML 설계서

> **작성 2026-08-11** · 범위: ML 모델 설계에 한정
> 이 문서만 읽고 학습 코드를 작성할 수 있도록 쓴다. 모든 수치는 실측이며 측정일을 명시한다.

---

## 0. 시작하기 전에

### 0.1 무엇을 만드나

AIS 메시지가 **어떤 프로토콜 규칙을 위배했는지** 판정하는 멀티라벨 분류 모델.

⚠️ 이 저장소(`HEBSCAN`)의 기존 ML 과 **다른 시스템**이다.

| | HEBSCAN (기존) | 이 문서 |
|---|---|---|
| 보는 것 | 신호 세기 (RSSI/SNR vs 거리) | 프로토콜 준수 (슬롯·주기·채널) |
| 산출 | 과강/과약/간섭/열화 | 위반 코드 13개 |

### 0.2 환경

```bash
# 규칙엔진 (라벨 출처) — 검증 완료, 헤드리스 실행 가능
RULES=~/dev/ais_real_analysis/AIS_msg_analysis/dashboard2
PY=~/dev/ais_real_analysis/ais_msg_parsing/venv/bin/python   # Python 3.10

# DB 접속정보 (규칙엔진이 읽는 것과 동일)
SECRETS=~/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml
# [postgres] host=192.168.50.9 port=5432 user=sim_user dbname=ais_analysis_db
```

| 자료 | 위치 |
|---|---|
| 규칙 카탈로그 29개 | `$RULES/lib/registry.py` |
| 판정 로직 | `$RULES/lib/rules.py` (606줄) |
| 데이터 로드·1차 판정 | `AIS_msg_analysis/dashboard/tabs/msg_analysis/{data,logic}.py` |
| 실측 분석 근거 | Notion `app.notion.com/p/3b830ed9fbb0818c9ed0e5739122feb1` |
| 규범 원전 | `~/obsidian/해양/자료/표준·권고/ITU·IALA/` |

> `dashboard/` 는 구버전처럼 보이지만 **`dashboard2/lib/bridge.py` 가 import 해서 쓴다.** 지우거나 수정하지 말 것.

### 0.3 ⚠️ 모르면 조용히 망가지는 것

**① 값 마커를 먼저 걸러라**

| 마커 | 의미 | 실측 (site1) |
|---|---|---|
| `lat=91.0` AND `lon=181.0` | 위치정보 없음 | 23,645건 · 25척 |
| `speed=102.3` | 속도정보 없음 | 23,370건 |

거리·이동속도 feature 를 만들 때 안 걸러내면 **에러 없이 결과만 틀린다.**
단 `speed=102.3` 은 버리지 말 것 — Table 1 에서 "no speed available → 10초"로 유효한 분기다.

**② 학습 모델은 하나로 시작한다**

문서에 모델 A·B 가 나오지만 **처음 만드는 건 A 하나**다. §1.4.

**③ 세그먼트 경계를 넘어 lag 를 만들지 마라**

site 8 은 수신 스트림이 3,567번 끊긴다. 경계를 넘으면 218초짜리 가짜 간격이 생겨 전부 위반으로 찍힌다.

**④ 증강 데이터는 train 전용**

`synthetic=true` 행은 학습에만. valid·test 는 실측 전용.

---

## 1. 만들려는 모델

### 1.1 입출력

```
입력   AIS 메시지 1건 + 시간 문맥(직전 메시지, 최근 창)
출력   위반 코드 9개 각각의 확률  (멀티라벨)
```

```
예시 — 슬롯 체인을 깨면서 예약도 침범한 메시지

  RI_TOO_FAST                 0.02
  RI_INTERVAL_BAD             0.04
  RI_UNDER_REPORT             0.00
  SLOT_NUM_MISMATCH           0.93   ← 임계 초과
  SLOT_NUM_OFFSET_SYNC        0.08
  TIMEOUT_NOT_DECREMENTED     0.11
  TIMEOUT_REINIT_OUT_OF_RANGE 0.00
  INTRUSION_OFFENSE           0.87   ← 임계 초과
  FATDMA_INTRUSION            0.03

  합 = 2.08 — 확률 합이 1이 아니며 그게 정상이다
```

**분류 모델이지 예측(forecasting) 모델이 아니다.** 이미 수신된 메시지를 판정한다.

### 1.2 예측 대상 — 위반 13개가 균질하지 않다

규칙엔진 코드 29개 (`registry.py` 실측):

| 규칙군 | violation | hold | info | 계 |
|---|---|---|---|---|
| R1-1 보고간격 | 3 | 3 | — | 6 |
| R1-2 슬롯체인 | 5 | 7 | — | 12 |
| R1-3 예약침범 | 3 | 4 | 1 | 8 |
| R5 채널교차 | 2 | 1 | — | 3 |
| **합계** | **13** | **15** | **1** | **29** |

**위반 13개는 두 종류다.**

| 종류 | 개수 | 코드 | 판정 단위 |
|---|---|---|---|
| **이벤트형** | **9** | `RI_TOO_FAST` `RI_INTERVAL_BAD` `RI_UNDER_REPORT` `SLOT_NUM_MISMATCH` `SLOT_NUM_OFFSET_SYNC` `TIMEOUT_NOT_DECREMENTED` `TIMEOUT_REINIT_OUT_OF_RANGE` `INTRUSION_OFFENSE` `FATDMA_INTRUSION` | 메시지 1건 |
| **통계형** | **4** | `SLOT_CHAIN_BAD` `INTRUSION_HABITUAL` `CH_NO_ALTERNATION` `CH_SINGLE_CHANNEL` | 선박 비율 |

**통계형 4개는 메시지 단위로 존재하지 않는다.** "이 메시지가 `CH_SINGLE_CHANNEL` 을 위배했다"는 문장이 성립하지 않는다.

→ **모델 A(메시지, 9개)와 모델 B(창, 4개)로 나뉘는 유일한 이유가 이것이다.** 설계 취향이 아니라 라벨 구조가 강제한다.

### 1.3 hold 15개 처리 — 해소는 성과가 아니라 미검증 출력이다

`hold` 는 규칙이 "위반인지 정상인지 모르겠다"고 유보한 것이다.

```
학습 : 해당 출력만 제외 (정답이 없으므로)
추론 : 포함 — 다만 그 출력은 **미검증 참고값**이다
```

> 🚨 **hold 예측을 "해소"라고 부르지 말 것.**
> hold 행에는 정답이 없다. 모델이 확률 0.9 를 내도 **그게 맞는지 판정할 수단이 없다.**
> "판정률"은 *모델이 얼마나 확신했나*를 잴 뿐 *맞았나*를 재지 못한다.
> 사람이 판정한 라벨(adjudicated label)을 확보하기 전까지 이 출력은 **abstention(유보)로 취급**하고, 선박 집계(§6.4)에 넣지 않는다.
> **확신도·커버리지를 릴리스 기준으로 삼지 말 것.**

#### 마스크는 출력별로 — 행 단위로 빼면 안 된다

hold 코드는 규칙군별로 붙는다. R1-2 코드 하나가 hold 라고 **행 전체를 빼면 같은 행의 멀쩡한 R1-1·R1-3 라벨까지 버린다.**

```python
# ❌ 행 단위 — 유효 라벨 손실
train = X[~X.is_hold]

# ✅ 출력별 마스크
GROUP_OF = {"RI_TOO_FAST": "R1-1", "SLOT_NUM_MISMATCH": "R1-2", ...}
mask[code] = ~X[f"hold_{GROUP_OF[code]}"]      # 그 규칙군이 hold 인 행만 제외
model[code].fit(X[mask[code]], y[code][mask[code]])
```

**보류 전용 모델을 따로 만들지 않는다** — 같은 메시지에 같은 feature 가 있으므로 모델 A 가 그대로 추론하면 된다. 다만 위 유보 원칙이 적용된다.

### 1.4 최소 구성

```
Step 1   모델 A 하나                ← 여기서 시작
Step 2   + 선박 집계 (if 문 4줄)     ← 선박 4분류가 나온다
────────────────────────────────────  여기까지가 동작하는 시스템
Step 3   + 모델 B                   ← 트리거가 걸리면
```

**확장 트리거**

| 추가 | 트리거 |
|---|---|
| 모델 B | 통계형 4개가 필요할 때. **A 는 구조적으로 못 낸다. 튜닝으로는 절대 안 나온다** |
| 보류 전용 분리 | A 의 hold 구간 성능이 non-hold 대비 뚜렷하게 나쁠 때 |

---

## 2. 데이터

> 측정일 2026-08-11 · 규칙엔진 기본 임계 기준

### 2.1 규모

```
메시지    989,129      (Type 1: 907,000 + Type 3: 82,130)
이벤트    619,558
선박      1,042
```

| site | 이름 | 좌표 | Type1 | Type3 | Msg20 | 수집 |
|---|---|---|---|---|---|---|
| 1 | 부산역 호텔 | 35.111937, 129.040026 | 710,932 | 61,483 | 2,844 | 14.5h |
| 2 | KMOU | 35.0805, 129.0886 | 161,418 | 17,894 | 760 | 4.8h |
| 7 | 여수 돌산 | 34.730406, 127.738480 | 27,786 | 2,220 | **0** | 2.0h |
| 8 | 여수 호텔 | 34.757351, 127.663402 | 6,864 | 533 | **0** | 14.3h |

⚠️ **여수 2곳은 `Msg 20`(예약)이 0건**이라 R1-3 관련 라벨이 없다. 교차 장소 평가는 **부산 ↔ KMOU** 로 한다.

### 2.2 클래스 균형 — 위반이 희소하지 않다

```
위반 붙은 메시지    285,998 / 989,129 = 28.9%
보류 붙은 메시지    282,490 / 989,129 = 28.6%
```

선박 판정:

| 판정 | 선박 | 비율 |
|---|---|---|
| 위반 | 441 | 42.3% |
| 표본부족 | 297 | 28.5% |
| 관찰 | 196 | 18.8% |
| **정상** | **108** | **10.4%** |

**소수 클래스는 위반이 아니라 정상이다.** 과적합 대응 방향이 통념과 반대다.

### 2.3 코드별 양성 표본

**이벤트형 9개 — 전부 학습 가능**

| 코드 | 건수 | 선박 | 선박당 | 판정 |
|---|---|---|---|---|
| `RI_TOO_FAST` | 143,267 | 339 | 423 | ✅ |
| `SLOT_NUM_OFFSET_SYNC` | 54,161 | 121 | 448 | ✅ ⚠️ 편중 |
| `SLOT_NUM_MISMATCH` | 50,135 | 188 | 267 | ✅ |
| `RI_INTERVAL_BAD` | 26,582 | 592 | 45 | ✅ |
| `RI_UNDER_REPORT` | 14,161 | 176 | 80 | ✅ |
| `INTRUSION_OFFENSE` | 2,589 | 262 | 10 | ✅ |
| `FATDMA_INTRUSION` | 2,330 | 178 | 13 | ✅ |
| `TIMEOUT_NOT_DECREMENTED` | 1,091 | 157 | 7 | ✅ |
| `TIMEOUT_REINIT_OUT_OF_RANGE` | 399 | 128 | 3 | ⚠️ 최소 |

**→ 모델 A 는 증강 없이 학습 가능하다.**

**통계형 4개 — R5 둘이 불가능**

| 코드 | 선박 | 판정 |
|---|---|---|
| `INTRUSION_HABITUAL` | 93 | ⚠️ 가중으로 시도 |
| `SLOT_CHAIN_BAD` | 74 | ⚠️ 가중으로 시도 |
| `CH_SINGLE_CHANNEL` | **8** | ❌ **증강 필수 또는 스코프 제외** |
| `CH_NO_ALTERNATION` | **4** | ❌ **증강 필수 또는 스코프 제외** |

**보류 15개 (참고)**

`RI_LOST_PENDING` 103,548 · `SLOT_REPEAT_UNVERIFIED` 54,616 · `SLOT_REPEAT_FIRSTLOST` 33,337 · `RI_LOST_NOISE` 21,427 · `SLOT_UNVERIF_PENDING` 20,578 · `SLOT_SWITCH_UNVERIFIED` 20,876 · `RI_TURN_POSSIBLE` 16,917 · `SLOT_UNVERIF_NOISE` 11,127 · `INTRUSION_VICTIM` 10,806 · `SLOT_SWITCH_FIRSTLOST` 9,123 · `SLOT_NUM_HOLD_SITE` 7,553 · `INTRUSION_SUSPECT` 6,437 · `INTRUSION_TIE` 3,198 · `INTRUSION_REUSE_LIKELY` 1,780 · `CH_HOLD_RX_BIAS` 0

### 2.4 학습 단위별 표본

| 단위 | 표본 | 비고 |
|---|---|---|
| 메시지 | 989,129 | 모델 A |
| 창 (60초) | 206,360 | |
| 창 (15분) | 13,700 | 모델 B |
| 선박×장소 | 935 | 50건 이상 |
| **고유 MMSI** | **742** | **실제 독립 단위** — 193척이 2장소 중복 |

⚠️ MMSI 단위로 분할해야 하므로 **독립 표본 상한은 742**다.

### 2.5 과적합 위험 — 선박 편중

문제는 희소 클래스가 아니라 **소수 선박이 대량 이벤트를 만드는 것**이다.

```
SLOT_NUM_OFFSET_SYNC   54,161건 / 121척  →  선박당 448건
RI_TOO_FAST           143,267건 / 339척  →  선박당 423건
```

MMSI 단위로 분할하면 그 선박이 train/test 한쪽에만 들어가고, 모델이 코드가 아니라 **선박 신원을 외울 수 있다.**

**대응은 증강이 아니라 분할·평가다** — MMSI GroupKFold 로 "처음 보는 배" 성능을 따로 재고, 선박별 성능 분산을 본다. §8.4.

---

## 3. 라벨

### 3.1 규칙엔진 헤드리스 실행

**검증된 레시피** (2026-08-11 동작 확인). 판정 로직은 건드리지 않고 실행 환경만 우회한다.

```python
# get_events.py
import os, re, sys, contextlib, warnings
warnings.filterwarnings("ignore")

RULES = "/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2"
SECRETS = "/Users/user/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml"

# ① 접속정보 → 환경변수 (db.py 의 폴백 경로를 쓴다)
kv = dict(re.findall(r'^\s*(\w+)\s*=\s*"?([^"#\n]+?)"?\s*(?:#.*)?$', open(SECRETS).read(), re.M))
os.environ.update(AIS_DB_HOST=kv["host"], AIS_DB_PORT=str(kv["port"]),
                  AIS_DB_USER=kv["user"], AIS_DB_PASSWORD=kv["password"],
                  AIS_DB_NAME=kv["dbname"])

# ② 스피너 무력화 (streamlit 세션 컨텍스트가 없으므로)
import streamlit as st
@contextlib.contextmanager
def _noop(*a, **k): yield
st.spinner = _noop

sys.path.insert(0, RULES)
from lib import bridge, rules, registry          # bridge 가 dashboard/ 를 sys.path 에 올린다
from lib.registry import DEFAULTS as D

res = rules.get_results(D["grid_tol"], D["fast_factor"], D["decode_margin"],
                        D["r5_min_pairs"], D["r5_same_thr"], D["r5_skew_thr"])
df, ev, ves = res["df"], res["events"], res["vessels"]
df.to_parquet("df.parquet"); ev.to_parquet("events.parquet"); ves.to_parquet("vessels.parquet")
```

```bash
~/dev/ais_real_analysis/ais_msg_parsing/venv/bin/python get_events.py   # 약 2분
```

**반환 구조**

| 키 | 내용 | 주요 컬럼 |
|---|---|---|
| `df` | 행별 판정 (메시지 1건 = 1행) | `mmsi` `time` `status` `speed` `expected_interval` `actual_gap` `ri_reason` |
| `events` | 판정 1건 = 1행. **한 메시지가 여러 행을 만든다** | `mmsi` `time` `code` `site_id` `kind` `group` + 근거값 40여 개 |
| `vessels` | 선박 요약 | `verdict`(위반/관찰/정상/표본부족) |

### 3.2 이벤트형 9개 → 멀티라벨 행렬

> 🚨 **단순 `(mmsi, time)` 조인은 실행되지 않고, 되더라도 침범 2코드를 오라벨한다.**
> 아래 세 사실이 실측으로 확인됐다 (2026-08-11).

| 사실 | 확인 |
|---|---|
| `df` 의 시간 컬럼은 **`vsi_time`** | `time` 컬럼이 없다. 그대로 쓰면 `KeyError` |
| 침범 2코드의 `events.time` 은 **분 단위 `frame`** | 초 성분이 4,919건 전부 `0`. `rules.py:437,472` 가 `intr["frame"]` 을 넣는다 |
| 침범은 **site 범위** 판정 | `_occupancy()` 키 = `["site_id","channel","slot","mmsi","frame"]` |

**`(mmsi, time)` 중복 실측**

```
INTRUSION_OFFENSE   2,589행 → 유일 1,831   (758행 소실)
FATDMA_INTRUSION    2,330행 → 유일 2,295   ( 35행 소실)
나머지 7개          행 = 유일              (중복 없음)
```

같은 분·같은 선박이 **여러 슬롯을 침범**하면 여러 행이 된다. 분 단위 키로 묶으면 그 구분이 사라진다.

#### 두 계열을 나눠 조인한다

`df` 에 `frame` · `channel` · `vsi_slot` · `site_id` 가 모두 있으므로 역추적이 가능하다.

```python
EVENT7 = ["RI_TOO_FAST","RI_INTERVAL_BAD","RI_UNDER_REPORT",
          "SLOT_NUM_MISMATCH","SLOT_NUM_OFFSET_SYNC",
          "TIMEOUT_NOT_DECREMENTED","TIMEOUT_REINIT_OUT_OF_RANGE"]
EVENT_INTR = ["INTRUSION_OFFENSE","FATDMA_INTRUSION"]
EVENT9 = EVENT7 + EVENT_INTR

X = df.copy()
X["_row"] = np.arange(len(X))              # 원행 식별자
for c in EVENT9:
    X[c] = 0

# ── ① 메시지 시각 기반 7개 : (site_id, mmsi, vsi_time)
a = (ev[ev.code.isin(EVENT7)]
     .rename(columns={"time": "vsi_time"})
     .assign(v=1)
     .pivot_table(index=["site_id","mmsi","vsi_time"], columns="code",
                  values="v", aggfunc="max", fill_value=0)
     .reindex(columns=EVENT7, fill_value=0).reset_index())
X = X.merge(a, on=["site_id","mmsi","vsi_time"], how="left",
            suffixes=("", "_y"), validate="one_to_one")   # ← 카디널리티 강제

# ── ② 프레임 기반 침범 2개 : (site_id, mmsi, frame, channel, slot)
b = (ev[ev.code.isin(EVENT_INTR)]
     .rename(columns={"time": "frame", "slot": "vsi_slot"})
     .assign(v=1)
     .pivot_table(index=["site_id","mmsi","frame","channel","vsi_slot"],
                  columns="code", values="v", aggfunc="max", fill_value=0)
     .reindex(columns=EVENT_INTR, fill_value=0).reset_index())
X = X.merge(b, on=["site_id","mmsi","frame","channel","vsi_slot"], how="left",
            suffixes=("", "_y"), validate="one_to_one")

for c in EVENT9:
    X[c] = X[[c, f"{c}_y"]].max(axis=1).fillna(0).astype("int8")
X = X.drop(columns=[f"{c}_y" for c in EVENT9])
```

⚠️ `validate="one_to_one"` 을 반드시 넣을 것. 키가 틀리면 조용히 행이 불어나는 대신 **에러가 난다.**

#### 조인 직후 불변식 검증 — 통과 못 하면 진행 금지

```python
assert len(X) == 989_129, f"행 수가 변했다: {len(X)}"
EXPECT = {"RI_TOO_FAST":143_267, "RI_INTERVAL_BAD":26_582, "RI_UNDER_REPORT":14_161,
          "SLOT_NUM_MISMATCH":50_135, "SLOT_NUM_OFFSET_SYNC":54_161,
          "TIMEOUT_NOT_DECREMENTED":1_091, "TIMEOUT_REINIT_OUT_OF_RANGE":399,
          "INTRUSION_OFFENSE":1_831, "FATDMA_INTRUSION":2_295}   # ← 침범은 '유일 키' 기준
for c, n in EXPECT.items():
    assert X[c].sum() == n, f"{c}: {X[c].sum()} != {n}"
```

> ⚠️ 침범 2개의 기대값은 **events 행 수(2,589 / 2,330)가 아니라 유일 키 수(1,831 / 2,295)** 다.
> 한 메시지가 여러 슬롯을 침범한 경우가 라벨에서는 1로 합쳐지기 때문이다. 슬롯별로 구분해야 한다면 라벨을 개수로 두는 설계를 따로 검토할 것.

### 3.3 hold 마스크 — 규칙군별로 만든다

행 단위 마스크는 **같은 행의 무관한 라벨까지 버린다** (§1.3).

```python
HOLD15 = [c for c, r in registry._R.items() if r.kind == "hold"]
GROUPS = ["R1-1", "R1-2", "R1-3", "R5"]

h = ev[ev.code.isin(HOLD15)].copy()
h["grp"] = h.code.map(lambda c: registry._R[c].group)
for g in GROUPS:                                  # 규칙군별 hold 플래그
    hk = h[h.grp == g].rename(columns={"time": "vsi_time"})
    key = ["site_id","mmsi","vsi_time"]           # 침범 hold 는 §3.2 ②와 같은 키로 별도 처리
    X[f"hold_{g}"] = X.set_index(key).index.isin(hk.set_index(key).index)

CODE_GROUP = {c: registry._R[c].group for c in EVENT9}
train_mask = {c: ~X[f"hold_{CODE_GROUP[c]}"] for c in EVENT9}
```

```
학습 : 코드 c 는 X[train_mask[c]] 로만 학습
추론 : X 전체 — 단 hold 구간 출력은 미검증 참고값 (§1.3)
```

### 3.4 `RI_TOO_FAST` 는 두 현상이 섞여 있다

> ⚠️ **모집단 표기 규칙** — 이 문서의 모든 라벨 수치는 셋 중 하나다. 섞어 쓰면 검증이 실패한다.
> · **`df` 행** — 1차 판정. 일부가 이후 보류로 재분류된다
> · **`events` 행** — 최종 판정. 한 메시지가 여러 행을 만들 수 있다
> · **유일 키** — 라벨 행렬에 들어가는 값. §3.2 의 `EXPECT` 는 이 기준

**실측 대사 (2026-08-11)**

```
df.ri_reason == RI_TOO_FAST      160,184행
events RI_TOO_FAST               143,267
차이                              16,917
events RI_TURN_POSSIBLE          16,917   ← 정확히 일치
```

`df` 단계의 `RI_TOO_FAST` 중 **16,917행이 `events` 에서 `RI_TURN_POSSIBLE`(보류)로 옮겨진다.** `rules.py` 주석 — *"과도 보고 중 '변침 주기 격자에 맞는' 것은 보류로 분리"*.

**`expected_interval` 별 분해 (df 행 기준, 합 159,140 ≈ 160,184)**

| `expected_interval` | df 행 | 무엇인가 |
|---|---|---|
| 180s | 71,568 | **정박 중 3분 주기 미준수** — 흔함. 장비 기본 동작에 가까움 |
| 10s | 87,572 | 10초 기대인데 2초대 송신 — 드묾. 진짜 이상 |

`expected=180` 인 96,991행 중 **73.8%가 1차 판정에서 위반**이다. 라벨 오류는 아니다 — 규칙은 `status` 로 정박을 올바로 판정한다(속도 0.5kn 미만 583,498행 중 `expected=180` 은 96,991행뿐).

**한 라벨에 성격이 다른 두 집단이 섞여 있으므로**, 전체 F1 만 보면 흔한 ①이 지표를 지배해 ②를 못 잡아도 높게 나온다. §8.1.

> **불변식** — 배타 슬라이스의 합은 전체와 같아야 한다. 같은 모집단에서 뽑았는지 매번 확인할 것.

### 3.5 통계형 4개 (모델 B) — 창 라벨 미결

이 4개는 **선박 전체 관측 기간**에 대해 계산된다. 15분 창의 정답을 만드는 규칙이 아직 정해지지 않았다.

| 방식 | 판정 |
|---|---|
| **창 안에서 직접 계산** (최소개수 조건 무시) | ⭕ **권장** — 창마다 값이 달라 학습이 된다 |
| 선박 값을 모든 창에 복사 | ❌ **금지** — 모든 창이 같은 값이 되어 모델이 선박 신원만 외운다 |

확정하려면 `rules.py` 의 실제 계산식(`_r5_verdicts`, `_refine_slot_codes`)을 봐야 한다.

---

## 4. 전처리

### 4.1 전체 흐름

```
① DB 로드          ais_msg_aug  (synthetic=false)
② 마커 필터        lat/lon=91/181,  speed=102.3 플래그화
③ 세그먼트 분할    수신 스트림 gap > 5s
④ 정렬             (mmsi, site, time)
⑤ lag feature      직전 메시지와의 차이
⑥ rolling feature  최근 60초 창 통계
⑦ 라벨 결합        §3.2
⑧ 학습 테이블 저장
```

### 4.2 소스 — `ais_msg_aug` 를 쓴다

| 이유 | 내용 |
|---|---|
| **채널** | `ais_msg_1/3` 에 없다. `vsi_link` 는 채널이 아니다(0~9 균등분포) |
| `frame_ts` | 프레임 경계 정렬에 필요 |
| `station_id` | site 필터 |
| 결측 적음 | `slot_timeout`·`sub_message` 가 100% 채워짐 (실측 91.7%) |

```sql
SELECT mmsi, recv_time, station_id, channel, frame_ts,
       lat, lon, speed, course, heading, turn, status, maneuver,
       vsi_slot, vsi_rssi, vsi_snr, sync_state, slot_timeout, sub_message, radio
FROM ais_msg_aug
WHERE NOT synthetic AND msg_type IN (1,3)
ORDER BY mmsi, recv_time
```

### 4.3 마커 필터 — 반드시 먼저

```python
NO_POS = (X.lat.round(4) == 91.0) & (X.lon.round(4) == 181.0)
NO_SOG = X.speed.round(1) == 102.3

X["pos_valid"] = ~NO_POS
X["sog_valid"] = ~NO_SOG
X.loc[NO_POS, ["lat","lon"]] = None      # 거리·이동속도 계산에서 자동 제외
# speed 는 지우지 않는다 — Table 1 의 "no speed available → 10초" 분기에 쓰인다
```

### 4.4 세그먼트 분할

**수신국 단위 스트림 연속성** 기준이다. 선박별이 아니다.

```python
X = X.sort_values(["station_id","recv_time"])
gap = X.groupby("station_id")["recv_time"].diff().dt.total_seconds()
X["segment_id"] = (gap > 5.0).groupby(X.station_id).cumsum()
```

실측 — site 1·2·7 은 세그먼트 1개, **site 8 만 3,568개.**

### 4.5 lag feature — 세그먼트 안에서만

```python
KEY = ["mmsi","station_id","segment_id"]
X = X.sort_values(KEY + ["recv_time"])
g = X.groupby(KEY, sort=False)

X["dt_prev"]      = g["recv_time"].diff().dt.total_seconds()
X["slot_prev"]    = g["vsi_slot"].shift()
X["timeout_prev"] = g["slot_timeout"].shift()
X["sub_prev"]     = g["sub_message"].shift()
X["ch_prev"]      = g["channel"].shift()
X["hdg_mean_30s"] = (g["heading"].rolling("30s", on="recv_time").mean()
                       .reset_index(level=KEY, drop=True))
```

⚠️ `groupby` 키에 `segment_id` 가 빠지면 안 된다. §0.3 ③.

### 4.6 기대 보고주기 — M.1371-6 Table 1

**원문 확인 완료** (볼트 PDF p.9). `status` 를 **먼저** 보고 `speed` 를 나중에 본다.

| 선박 동적 조건 | 공칭 주기 |
|---|---|
| **정박·계류** 중이고 3kn 이하, 또는 속도정보 없음 | **3 min** ⁽¹⁾ |
| 정박·계류 중인데 3kn 초과 (또는 정박 중 0.2<SOG≤3kn 이고 ΔCOG ±10° 이내이며 90°<\|COG−HDG\|<270°) | 10 s ⁽¹⁾ |
| **0–14 kn, 또는 속도정보 없음** | **10 s** ⁽¹⁾ |
| 0–14 kn **변침 중** | 3⅓ s ⁽¹⁾ |
| 14–23 kn | 6 s ⁽¹⁾ |
| 14–23 kn 변침 중 | 2 s |
| **>23 kn** | 2 s |

⁽¹⁾ semaphore 판정 시 2초로 단축 (§A2-3.1.3.3.2). **규칙엔진은 이걸 구현하지 않은 것으로 보인다** — `expected=2.0` 이 1,594행뿐.

```python
def expected_interval(status, sog, sog_valid, changing_course):
    anchored = status in (1, 5)                      # at anchor / moored
    if anchored and (not sog_valid or sog <= 3):  return 180.0
    if anchored:                                     return 10.0
    if not sog_valid:                                return 10.0
    if sog < 14:   return 3.3333 if changing_course else 10.0
    if sog < 23:   return 2.0    if changing_course else 6.0
    return 2.0
```

**변침 판정** (§A2-4.3.1.2) — HDG 30초 평균 대비 현재 HDG. HDG 불가 시 SOG>2kn 이면 COG 로 대체, SOG≤2kn 이면 변침 판정 안 함.

### 4.7 적합성 판정 — 허용오차는 k 에 무관한 절대값

```python
k   = np.round(dt_prev / expected)
dev = np.abs(dt_prev - k * expected)
ok  = dev <= 0.2 * expected           # ← ±0.2·NI, k 와 무관
```

**해안국은 선박의 `NS` 를 모르므로 차분만 관측한다.** 지터 두 개가 빼지므로 허용폭이 규범의 SI(±0.1·NI)의 **두 배**가 된다.

실측 근거 (site1, 3–14kn, 65,587 구간):

| 기준 | 포함률 |
|---|---|
| ±0.1·NI [9,11] | 47.48% ← 이걸 쓰면 정상의 절반이 위반 |
| **±0.2·NI [8,12]** | **63.86%** |
| 정수배 격자 ±2s 전체 | 88.82% |

지터는 누적되지 않는다 — 관측간격 = `k·NI + (δ_i+k − δ_i)` 로 차분이 하나뿐이다. k=2 는 19.5~20.5, k=3 은 ~30 에 **같은 폭**으로 선다.

### 4.8 창 구성

| 모델 | 창 | 근거 |
|---|---|---|
| **A** | 60초 | 창당 평균 5건. AIS 프레임(2250슬롯=60초)과 경계 일치 |
| **B** | 15분 | 창당 ~75건, 추정오차 ±5.3%. 30분 배치 2등분. `CH_SINGLE_CHANNEL` 의 95% 임계는 5분 창(~24쌍)에서 분해 불가 |

배치 운용 시 **직전 배치 마지막 15분을 캐리오버**해야 창 앞부분의 rolling 이 끊기지 않는다.

### 4.9 학습 테이블 스키마

```
키       mmsi, station_id, segment_id, recv_time
메타     is_hold, pos_valid, sog_valid, expected_interval   ← 학습 입력 아님. 분할·평가용
feature  §5 목록
라벨     EVENT9 9개 (int8)
```

⚠️ 메타 컬럼을 feature 로 넣지 말 것. `expected_interval` 은 예외 — 이건 정당한 feature 다.

---

## 5. Feature

### 5.1 시계열을 표로 바꾼다

**시퀀스 모델을 쓰지 않는다.** 시간 정보를 lag·rolling 컬럼으로 평탄화한다.

근거 — 규범이 어떤 시간 관계가 중요한지 이미 지정했다. "직전 슬롯 대비", "timeout 이 1 감소", "최근 30초 HDG 평균", "최근 9프레임". **모델이 발견할 필요가 없다.**

추가로 AIS 는 등간격이 아니고(2초~180초) 유실이 많아(방향별 21.8~45.6%), lag feature 가 `k = round(dt/NI)` 로 **몇 개 빠졌는지 명시적으로 셀 수 있다.**

### 5.2 공통

`speed` `status` `course` `heading` `turn` `maneuver` `sync_state` `hour` `distance_km` `sog_valid` `pos_valid`

### 5.3 R1-1 보고간격

| feature | 계산 |
|---|---|
| `dt_prev` | §4.5 |
| `expected_interval` | §4.6 |
| `dt_ratio` | `dt_prev / expected_interval` |
| `k_multiple` | `round(dt_ratio)` |
| `grid_dev` | `abs(dt_prev − k·expected)` |
| `grid_dev_norm` | `grid_dev / (0.2·expected)` — 1 초과면 격자 밖 |
| `hdg_delta_30s` | HDG 30초 평균 대비. COG 폴백은 SOG>2kn 일 때만 |
| `dt_p10_60s` | 최근 60초 창의 간격 p10 |

### 5.4 R1-2 슬롯 체인

| feature | 계산 |
|---|---|
| `slot_timeout` `sub_message` `radio` | 원값 |
| `timeout_dec` | `timeout_prev − slot_timeout == 1` |
| `timeout_reinit` | `slot_timeout > timeout_prev` |
| `timeout_in_range` | `3 <= slot_timeout <= 7` |
| `slot_delta` | `(vsi_slot − slot_prev) mod 2250` |
| `slot_delta_expected` | `sub_prev` 가 예고한 슬롯과의 차 |
| `max_recv_sync_state` | 창 내 수신 국들의 `sync_state` 최댓값 — semaphore 판정에 필요 |

⚠️ `sync_state` 원값만으로는 semaphore 판정이 불가능하다. 자국 값과 **수신한 국들의 최고값** 비교가 필요하다 (M.1371-6 TABLE 10).

### 5.5 R1-3 예약 침범

| feature | 계산 |
|---|---|
| `slot_occupancy_n` | 같은 `(frame_ts, channel, vsi_slot)` 을 쓴 선박 수 |
| `first_come_rank` | 그 슬롯 선착 순위 |
| `is_reserved` | **`Msg20 예약` × `해당 기지국 Msg4 수신` × `120해리 이내`** |
| `dist_to_reserver_km` | 예약 기지국과의 거리 |

⚠️ FATDMA 예약은 **기지국 반경 120해리 내에서만 유효**하고 **Msg 20 단독(Msg 4 없이)은 무시**해야 한다 (M.1371-6 A2-3.3.4.3).

### 5.6 R5 채널 교차

| feature | 계산 |
|---|---|
| `channel` | A/B |
| `ch_switched` | `channel != ch_prev` |
| `ch_alt_rate_15m` | 최근 15분 교대율 |
| `ch_skew_15m` | A:B 편중도 |

⚠️ **유실 보정 없이 교대율을 세면 위반이 폭증한다.** 실측에서 같은 채널 연속이 22.6% 인데 대부분은 수신국이 중간 메시지를 놓친 것이다. **유실 없는 쌍만 증거로 쓴다.**

### 5.7 문맥 feature — hold 해소용, 모델 A 에 함께 준다

G1181 §6.1(무선 인터페이스 상태)이 규정하는 범주다.

| feature | 왜 |
|---|---|
| `rssi_margin_db` | `decode_margin` 이 쓰는 값. **연속값으로. 임계 고정 금지** |
| `site_success_rate_1m` | **그 순간 다른 배들은 잘 받았나** — 규칙이 안 보는 축 |
| `vdl_load_1m` | 그 창의 슬롯 점유율 |
| `neighbor_slot_busy` | 인접 슬롯 혼잡도 |
| `vessel_loss_rate_hist` | 그 선박의 누적 유실률 |

**보류 15개 중 `decode_margin` 에 걸린 것들이 여기서 갈린다.** 규칙은 RSSI 마진만 보고 판단을 포기했는데, "그 순간 다른 배들도 잃었나"를 주면 환경성 유실과 장비 이상이 구분된다.

### 5.8 🚫 금지 목록

| 금지 | 이유 |
|---|---|
| **`bearing_sin/cos` 날것** | 전파 음영 때문에 모델이 "210~239°는 위반 구역"을 학습한다. 실측 — 같은 거리인데 방위별 유실률 21.8~45.6%, RSSI 상관 **−0.977**. 대신 **`site_sector_loss_rate`**(수신국·방위 섹터별 평균 유실률, 사전 계산)로 치환한다. 장소 간 이식이 된다 |
| **`dt_next` 등 미래 정보** | 실시간 추론에서 쓸 수 없다. 오프라인 판정 전용 모델을 따로 만들 때만 |
| **세그먼트 경계 초과 lag** | §0.3 ③ |
| **`mmsi` 자체** | 선박 신원을 외운다 |

---

## 6. 모델

### 6.1 알고리즘

**GBDT (XGBoost) + One-vs-Rest 9개 이진 분류기.**

| 이유 | 내용 |
|---|---|
| 규칙이 임계 구조 | `dt_ratio < 0.5 이면 위반` 은 트리가 표현하는 형태 그 자체 |
| 결측 내성 | `heading` `rssi` 등에 NULL 이 섞인다 |
| 설명 가능성 | feature 중요도·SHAP 로 "왜 위배로 봤나"에 답한다 |
| 운영 일관성 | HEBSCAN 에서 이미 쓰는 도구 |

**OvR 인 이유** — 코드별 양성률이 자릿수 단위로 다르고(`RI_TOO_FAST` 143,267 vs `TIMEOUT_REINIT` 399), 코드마다 운영 임계를 따로 잡아야 한다. 대가는 코드 간 상호작용을 못 배우는 것인데, 필요하면 2단계 feature 로 보완한다.

### 6.2 하이퍼파라미터 출발점

```python
PARAMS = dict(
    n_estimators=1000,          # 상한. 조기 종료가 실제 개수를 결정
    learning_rate=0.1,
    max_depth=6,
    min_child_weight=1.0,
    reg_lambda=1.0,
    subsample=0.8,
    colsample_bytree=0.8,
    tree_method="hist",
    eval_metric="aucpr",        # ← logloss 아님. 불균형 때문
    n_jobs=-1,
    random_state=42,
)
EARLY_STOPPING_ROUNDS = 50
```

### 6.3 모델 B (Step 3) — 분류가 아니라 회귀

통계형 4개는 전부 "비율 + 최소개수" 구조인데 15분 창으로는 최소개수(100/20/20)를 못 채운다. **이진화하면 규범 근거 없는 새 임의 임계가 생긴다.**

```
출력   4차원 연속값
  chain_fail_rate      체인 검사 중 실패 비율        → SLOT_CHAIN_BAD      (≥30%, 최소 100회)
  intrusion_rate       송신 중 예약 슬롯 침범 비율    → INTRUSION_HABITUAL  (≥0.5%, 최소 20건)
  same_channel_rate    연속 쌍 중 같은 채널 비율      → CH_NO_ALTERNATION   (≥30%, 최소 20쌍)
  channel_skew         A·B 편중도                    → CH_SINGLE_CHANNEL   (≥95%)
```

임계 적용은 선박 집계에서 한다. **모델 B 는 비율만 낸다.**

가중 학습 필수 — `sample_weight = n_msgs`. 3건짜리 창의 비율은 믿을 수 없지만 버리지는 않는다(버리면 여수·site 8 이 학습에서 빠진다).

### 6.4 선박 집계 (Step 2) — 모델이 아니다

`registry.py` 의 `DEFAULTS` 를 그대로 쓴다.

```python
def vessel_verdict(n_msgs, viol_rate, n_events, has_stat_code,
                   v_min_msgs=50, v_viol_rate=0.05, v_min_events=20, v_obs_rate=0.01):
    if n_msgs < v_min_msgs:                                   return "표본부족"
    if has_stat_code or (viol_rate >= v_viol_rate and n_events >= v_min_events):
                                                              return "위반"
    if viol_rate >= v_obs_rate or n_events >= 5:              return "관찰"
    return "정상"

# viol_rate = 위반 붙은 (mmsi,time) 유일값 수 / 수신 건수
# ※ 이벤트 건수로 나누면 한 메시지에 여러 코드가 겹칠 때 100%를 넘는다
```

학습하는 건 **임계 4개뿐**이다. 파라미터 4개면 표본 742로 충분하다(185:1). 그리드 탐색으로 족하다.

🚫 **선박 단위에 feature 20개 + GBDT 를 얹지 말 것.** 유효 파라미터가 수백~수천이라 742로는 과적합하고, 트리 모델은 MMSI 를 외운다.

### 6.5 왜 RNN·LSTM 이 아닌가

§5.1 참조. 나중에 위치 합리성(항적 예측)으로 확장하면 그건 시퀀스 문제이고 Bi-LSTM 이 문서화된 접근이다. **두 스코프를 섞지 말 것.**

---

## 7. 학습

### 7.1 분할 — MMSI 단위 층화

```python
from sklearn.model_selection import GroupKFold
groups = X["mmsi"]        # ← station_id 가 아니라 mmsi
```

**같은 배가 train/test 를 넘나들면 배를 외운다.** 보고간격은 선박 고유 특성이라 누수가 특히 심하다.

⚠️ **2장소에 걸친 193척은 같은 폴드로 강제**한다. MMSI 로 그룹핑하면 자동으로 된다.

권장 비율 — train 60% / valid 15% / test 25%. 코드별 양성이 test 에 최소 1척은 들어가도록 층화한다.

### 7.2 불균형 — 코드별 가중

```python
for code in EVENT9:
    pos = y_train[code].sum(); neg = len(y_train) - pos
    spw = neg / max(pos, 1)
    model[code] = XGBClassifier(**PARAMS, scale_pos_weight=spw)
```

양성률이 `RI_TOO_FAST` 14.5% 에서 `TIMEOUT_REINIT_OUT_OF_RANGE` 0.04% 까지 벌어진다. **공통 가중을 쓰면 희소 코드가 죽는다.**

### 7.3 증강 사용 (Step 3 이후)

Step 1~2 에서는 **증강이 필요 없다** (§2.3).

R5 두 코드(`CH_NO_ALTERNATION` 4척 · `CH_SINGLE_CHANNEL` 8척)만 증강 대상이다. `augment.py` 가 이미 `channel` 을 생성하므로 "교대 없이 한 채널만 쓰는 선박" 시나리오 추가로 충분하다.

```
철칙 — 증강은 train 에만. valid·test 는 실측 전용
      (내가 만든 패턴을 내가 맞히는 평가가 되면 성능이 부풀려진다)
```

---

## 8. 평가

### 8.1 지표

| 지표 | 무엇을 재나 |
|---|---|
| **코드별 PR-AUC / F1** | 9개 각각. **매크로 평균만 보면 안 된다** — 양성률이 자릿수 단위로 다르다 |
| **`RI_TOO_FAST` 를 `expected_interval` 별로 쪼갠 성능** | 180s(정박 미준수, 흔함)와 10s(진짜 이상, 드묾)를 분리 (§3.4) |
| ~~hold 구간 판정률~~ | 🚨 **지표로 쓰지 말 것.** 정답이 없어 *확신했나*만 재고 *맞았나*는 못 잰다. 사람 라벨 확보 전까지 hold 출력은 유보 취급 (§1.3) |
| **조기 판정률** | 표본부족 선박(297척)에 50건 이전에 낸 신호가 맞았나 |
| 규칙 재현율 | 참고용 |

> ⚠️ **규칙 재현율 해석 주의** — 100% 재현은 "규칙과 똑같다"는 뜻이지 좋다는 뜻이 아니다. 불일치 구간에서 누가 옳은지는 **사람 라벨 없이 판정할 수 없다.**

### 8.2 베이스라인 — 반드시 4단계 비교

```
1. 항상 "정상"                    ← 최소 기준선
2. 단일 임계 규칙 재구현            ← 규칙 로직 그대로
3. 결정 트리 (깊이 5)              ← 해석 가능
4. GBDT                          ← 3번 대비 크게 좋아져야 쓸 이유가 있다
```

**3번과 4번 차이가 작으면 3번을 쓴다.** 규칙이 본래 임계 구조라 깊이 5 트리로 충분할 가능성이 있고, 트리는 그대로 규칙으로 뽑아 쓸 수 있다.

### 8.3 교차 장소 평가

**부산 ↔ KMOU** 로 한다. 여수는 `Msg 20` 이 없어 R1-3 평가가 불가능하고 site 8 은 표본 29척이다.

### 8.4 선박 편중 점검

```python
# 코드별 성능을 선박 단위로 분해
for code in EVENT9:
    per_ship = test.groupby("mmsi").apply(lambda g: f1(g[code], pred[code]))
    print(code, "중앙", per_ship.median(), "분산", per_ship.std(),
          "상위1척 기여", top1_share)
```

**상위 몇 척이 성능을 지배하면 선박 신원을 학습한 것이다.** `SLOT_NUM_OFFSET_SYNC`(121척/54,161건)와 `RI_TOO_FAST`(339척/143,267건)를 특히 볼 것.

### 8.5 누수 점검 체크리스트

- [ ] lag feature 가 세그먼트 경계를 넘지 않는가
- [ ] `mmsi` 가 feature 에 없는가
- [ ] `bearing` 날것이 없는가
- [ ] `dt_next` 등 미래 정보가 없는가
- [ ] 같은 MMSI 가 train 과 test 에 동시에 없는가
- [ ] 증강 행이 valid·test 에 없는가
- [ ] `is_hold` 행이 학습에 안 들어갔는가

---

## 9. 구현 단계

### Phase 0 — 라벨 확보 (반나절)

```bash
$PY get_events.py          # §3.1, 약 2분
```

산출 — `df.parquet` `events.parquet` `vessels.parquet`

**완료 판정** — 이벤트 619,558건, 선박 1,042척, 위반 메시지 285,998건이 나오면 정상.

### Phase 1 — 전처리 파이프라인 (1~2일)

§4 순서대로. **완료 판정** — 학습 테이블 989,129행, 라벨 9개 컬럼의 양성 수가 §2.3 표와 일치.

### Phase 2 — 모델 A 베이스라인 (2~3일)

§8.2 의 4단계를 전부 돌린다. **완료 판정** — 4단계 성능표와 코드별 PR-AUC 확보.

### Phase 3 — feature 조절 (반복)

§8.4·8.5 를 매번 돌린다. **선박 편중이 확인되면 feature 를 빼는 것이 우선**이고 모델을 바꾸지 않는다.

### Phase 4 — 확장 판단

| 확인 | 조치 |
|---|---|
| 통계형 4개가 필요한가 | 모델 B 착수 (§6.3). R5 둘은 증강 선행 |
| hold 구간 성능이 나쁜가 | 보류 전용 모델 분리 검토 |
| 선박 4분류 임계가 맞는가 | 그리드 탐색 (§6.4) |

---

## 10. 리스크와 미결

| # | 항목 | 영향 |
|---|---|---|
| 1 | **모델 B 창 라벨 규칙 미결** (§3.5) | 모델 B 착수 전 확정 필요. `rules.py` 계산식 확인 |
| 2 | **R5 두 코드 4척·8척** | 증강 없이는 학습 불가 |
| 3 | 규칙군 내 상호배타 여부 미확인 | `RI_TOO_FAST` 와 `RI_UNDER_REPORT` 가 같은 `(site_id,mmsi,vsi_time)` 에 동시에 붙는지 세면 즉시 판정 |
| 7 | **hold 정답 부재** | 사람이 판정한 라벨이 없으면 보류 해소를 성과로 주장할 수 없다. 능동학습으로 확보 전까지 유보 출력 (§1.3) |
| 8 | 침범 라벨의 슬롯 다중성 | 한 메시지가 여러 슬롯을 침범한 경우 0/1 로 합쳐진다 (2,589→1,831 / 2,330→2,295). 슬롯별 구분이 필요하면 라벨을 개수로 두는 설계를 검토 |
| 4 | semaphore 미구현 추정 | `expected=2.0` 이 1,594행뿐. 규칙과 규범의 차이일 수 있음 |
| 5 | 정상 클래스 108척 | 선박 4분류 평가의 신뢰구간이 넓다 |
| 6 | 여수 R1-3 불가 | `Msg 20` 0건 |

---

## 부록 A. 규칙 임계값 (registry.DEFAULTS)

```python
grid_tol=0.2          fast_factor=0.5        decode_margin=10.0
r5_min_pairs=20       r5_same_thr=0.30       r5_skew_thr=0.95
v_min_msgs=50         v_viol_rate=0.05       v_min_events=20      v_obs_rate=0.01
chain_min_checks=100  chain_fail_thr=0.30
SYNC_MIN_EVENTS=10    SYNC_DOM_FRAC=0.7      SYNC_SLOT_TOL=2      HOLD_SITES=(7,)
INTR_NEAR_KM=15.0     INTR_HAB_RATE=0.005    INTR_HAB_MIN=20
```

## 부록 B. DB 스키마

`ais_msg_aug` — `id` `source_id` `recv_time` `vsi_ui` `vsi_link` `vsi_hour` `vsi_minute` `vsi_second` `vsi_slot` `vsi_rssi` `vsi_snr` `repeat` `mmsi` `status` `turn` `speed` `accuracy` `lon` `lat` `course` `heading` `second` `maneuver` `raim` `radio` `sync_state` `slot_timeout` `sub_message` `msg_type` `channel` `station_id` `frame_ts` `synthetic` `scenario` `src_mmsi` `aug_run`

`v_vsi` (뷰) — `source_id` `recv_time` `mmsi` `msg_type` `vsi_rssi` `vsi_snr` `vsi_hour` `vsi_minute` `vsi_second` `vsi_slot` `site_id` · **`source_id` 로 조인**

## 부록 C. 실측 수치 요약 (2026-08-11)

| 항목 | 값 |
|---|---|
| 보고간격 (site1) | p10 2.11s · p50 9.92s · p90 20.24s · p99 182.7s |
| 슬롯 충돌 (분×슬롯 2척 이상) | 725,188 중 47,004 = 6.48% |
| 채널 전환 / 같은 채널 연속 | 77.4% / 22.6% |
| 방위 섹터별 유실률 (5~15km) | 21.8% ~ 45.6% · RSSI 상관 −0.977 |
| SOG vs 좌표미분 속도 차 | p50 0.11kn · p99 1.33kn |
| 수신 스트림 끊김 | site 1·2·7 은 1~4회 · **site 8 은 3,567회** |
