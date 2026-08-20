# 커밋 2bd62ce의 시선 방향 불일치 진단 독립 검증

## 2. 검증 방법

- `./venv/bin/python`으로 `output/df.parquet`(989,129행), `output/events.parquet`(619,558행), `output/train_table.parquet`(989,129행)을 읽었다. `dt_next`와 `dt_prev`는 ML과 같은 `(mmsi, site_id, segment_id)` 그룹에서 `vsi_time`을 정렬해 각각 `shift(-1)-현재`, `현재-shift(1)`로 다시 계산했다.
- 수치의 기본 일치는 exact equality로 계산했다. 원 진단의 반올림 수치를 대조하기 위해 별도로 `|gap 차이| <= 0.5초`와 `<= 1초`도 계산했다. 원 진단은 허용오차를 기록하지 않았으므로, 아래에서 이 조건을 사용한 값은 “그 조건에서 재현”이라고 명시한다.
- 라벨은 `events.parquet`의 이벤트 근거값과 `train_table.parquet`의 양성 행을 모두 확인했다. `(site_id, mmsi, vsi_time)` 조인으로 규칙엔진 필드를 붙였고, 중복 시각 키는 별도 조사했다.
- 반사실 검증으로 R1-1 이벤트를 같은 `(segment_id, mmsi)`의 실제 다음 메시지에, TIMEOUT 이벤트를 `frame+1`의 규칙상 기대 슬롯 메시지에 옮겨 후방 feature가 회복되는지도 계산했다. 모델 재학습·PR-AUC 재평가는 수행하지 않았다.
- 실제 라벨 생성 경로는 `scripts/get_events.py:26-29`, `scripts/get_events.py:49-55`와 bridge import를 따라 확인했다. 저장소 소스와 데이터는 수정하지 않았다.

## 3. 재현 결과 (실제 수치와 원 진단 비교)

### 3.1 성능 수치의 문맥

현재 보존 run `output/runs/20260812_202406_4a7e2be`의 XGBoost test PR-AUC는 RI_INTERVAL_BAD 0.526708, RI_UNDER_REPORT 0.778432, TIMEOUT_NOT_DECREMENTED 0.041010, TIMEOUT_REINIT_OUT_OF_RANGE 0.005864였다. RI_UNDER_REPORT의 tuned F1은 0.752067이므로, 진단 제목의 `0.75`는 PR-AUC가 아니라 F1을 가리킨 것으로 보인다.

### 3.2 근거 1 — `actual_gap`의 방향

| 비교 | 원 진단 | 독립 재현 | 판정 |
|---|---:|---:|---|
| `dt_next == actual_gap` | 100.0% | 980,865 / 980,865 = **100.000% exact** | 일치 |
| `dt_prev == actual_gap` | 27% | 1,454 / 978,279 = **0.149% exact** | exact 기준 불일치 |
| `|dt_prev-actual_gap| <= 0.5초` | 허용오차 미기재 | 264,556 / 978,279 = **27.042%** | 이 조건에서는 원 진단 재현 |

`actual_gap` 비결측 980,865개는 재계산한 `dt_next`와 모두 exact 일치했다. 따라서 전방 귀속 자체는 수치로 확정된다. 다만 “후방과 27% 일치”는 exact equality가 아니며 0.5초 허용오차를 둬야 재현되므로, 원 진단의 지표 정의는 불완전하다.

세그먼트는 3,547개이고, 두 site가 섞인 세그먼트는 0개였다. 규칙엔진 그룹과 ML 그룹은 모두 8,264개였으며 `actual_gap` 결측도 그룹 말단과 같은 8,264개여서, 위 100% 일치가 세그먼트 경계 우연으로 만들어진 것은 아니다.

### 3.3 근거 2 — RI_INTERVAL_BAD

| 항목 | 원 진단 | 독립 재현 | 판정 |
|---|---:|---:|---|
| 라벨 행에서 `grid_dev_norm > 1` | 52% | 13,888 / 26,583 = **52.244%** | 일치 |
| 라벨 행의 간격 일치 | 17% | `|dt_prev-actual_gap|<=1초`: 4,545 / 26,583 = **17.097%** | 이 조건에서 일치 |
| 간격·주기 일치 시 dev 공식 | 100% | gap `<=1초`, 주기 `<=0.0001초`인 4,321행에서 dev 차이 `<=1초`: **4,321 / 4,321 = 100%** | 이 조건에서 일치 |

이벤트 유일 키는 26,582개지만 학습 테이블 양성 행은 26,583개였다. 동일 `(site_id, mmsi, vsi_time)`이 A/B 채널에 한 번 중복되어 한 RI_INTERVAL_BAD 이벤트가 두 행에 붙은 결과다.

방향만 옮기는 반사실도 단순하지 않았다. 26,582개 원 이벤트를 실제 다음 메시지로 재귀속하면 `dt_prev`는 원 `actual_gap`과 26,582/26,582 exact 일치했지만, **기존** `grid_dev_norm>1` 재현율은 20,178/26,582 = 75.909%였다. 다음 행의 현재 상태로 계산한 `expected_interval`이 원 판정 행의 주기와 같은 비율이 22,199/26,582 = 83.511%뿐이기 때문이다. 원 행의 주기를 함께 lag하고 규칙엔진의 정박 허용오차까지 적용하면 off-grid 판정은 26,582/26,582 = 100%였다.

### 3.4 근거 3 — RI_UNDER_REPORT

| 항목 | 원 진단 | 독립 재현 | 판정 |
|---|---:|---:|---|
| `missed=1` | 39% | 5,530 / 14,161 = **39.051%** | 일치 |
| 간격 일치 | 31.6% | `|dt_prev-actual_gap|<=1초`: 4,469 / 14,161 = **31.559%** | 일치 |

규칙엔진은 `k>=2`인 long gap에서 `missed=k-1`을 기록하므로 `missed=1`이 합법적이다. 반면 ML rule baseline은 `k_multiple>=3`을 요구한다. 이벤트를 다음 행으로 옮긴 뒤에도 기존 `k_multiple>=3` 재현율은 7,161/14,161 = 50.568%였고, 원 행의 주기로 정확히 계산해도 `k>=3`은 8,631/14,161 = 60.949%뿐이었다. `k>=2`는 14,161/14,161이었다. 따라서 이 코드는 **방향 불일치와 별개로 threshold/라벨 정의 불일치가 확정**된다.

또한 RI_UNDER_REPORT는 단일 행의 k만으로 정해지지 않고 선박×기대주기 전체의 p10 floor가 1.5 이상인지도 사용한다. 따라서 라벨을 옮기거나 `dt_next`를 추가하는 것만으로 현재 단일 임계 baseline이 규칙엔진과 동치가 되지는 않는다.

### 3.5 근거 4 — TIMEOUT_NOT_DECREMENTED

| 항목 | 원 진단 | 독립 재현 | 판정 |
|---|---:|---:|---|
| 이벤트 `next_to` 비결측 | 100% | 1,091 / 1,091 = **100%** | 일치 |
| 이벤트 `exp_to` 비결측 | 100% | 1,091 / 1,091 = **100%** | 일치 |
| 라벨 행 `timeout_chain_err`가 0 | 96.9% | NaN을 0으로 보면 1,057 / 1,091 = **96.884%** | 조건부 일치 |

마지막 수치는 해석상 주의가 필요하다. raw zero는 621/1,091 = 56.920%, 비결측 중 zero는 621/655 = 94.809%이며, 436개 NaN을 0으로 간주해야 96.884%가 된다. 즉 “96.9%가 값 0”이라기보다 “96.9%가 baseline에서 비신호(0 또는 결측)”가 정확하다.

1,091개 이벤트를 규칙이 실제 검사한 다음 프레임·같은 슬롯 행으로 옮기자 모두 정확히 한 행에 매핑됐다. 그 행에서 `timeout_chain_err!=0`은 971개(89.001%), `timeout_reinit_chain==1`은 나머지 120개(10.999%)였다. 방향 정렬의 효과는 매우 크지만, NOT_DECREMENTED의 엔진 조건은 timeout 증가도 포함하므로 두 feature를 합쳐야 100%가 된다.

### 3.6 근거 5 — TIMEOUT_REINIT_OUT_OF_RANGE

| 항목 | 원 진단 | 독립 재현 | 판정 |
|---|---:|---:|---|
| 라벨 행 `slot_timeout=0` | 100% | 399 / 399 = **100%** | 일치 |
| 라벨 행 `timeout_reinit_chain==1` | 0% | 0 / 399 = **0%** | 일치 |
| 이벤트 `next_to` 비결측 | 제시 근거에 포함 | 399 / 399 = **100%** | 일치 |

그러나 이 결과를 방향만의 증거로 보는 것은 틀리다. 399개 이벤트를 예고한 다음 프레임·예고 슬롯 행으로 정확히 옮겨도 `timeout_reinit_chain==1`은 여전히 0/399였다. 반면 후행 행의 `had_promise_prev_frame==1`과 `timeout_in_range==0`은 각각 399/399였다. 현재 `timeout_reinit_chain`은 “같은 슬롯의 이전 사용” 체인이고, REINIT 규칙은 “timeout=0이 예고한 **다른 슬롯**의 다음 프레임 timeout” 검사이므로 feature 의미 자체가 다르다.

## 4. 소스 코드 근거 (파일:라인)

### 실제 사용된 규칙엔진 경로

- `scripts/get_events.py:26-29`는 dashboard2와 secrets 경로를 정하고, `scripts/get_events.py:49-55`는 dashboard2의 `bridge`, `rules`를 import해 `get_results`를 실행한다.
- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/bridge.py:14-18`은 실제로 `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/{data,logic}`를 import한다. 따라서 진단이 인용한 lowercase 경로는 직접 실행 경로가 아니다.
- lowercase 복사본 `/Users/user/dev/ais_real_analysis/ais_msg_parsing/dashboard/tabs/msg_analysis/logic.py:153`에도 `shift(-1)`이 있지만, 실제 사용본의 같은 식은 `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:161-165`에 있다. 두 파일의 SHA-256도 서로 달라 실행 근거에는 실제 import 경로를 써야 한다.

### R1-1 전방 판정

- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:291-303`은 `(segment_id, mmsi)`별로 enrich하고 구간 말단을 보류한다.
- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:505-525`는 현재 행의 `actual_gap`, `expected_interval`, p10 floor로 TOO_FAST, INTERVAL_BAD, UNDER_REPORT를 정하고 `missed=k-1`을 기록한다.
- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/rules.py:369-390`은 그 판정을 같은 행의 `vsi_time`으로 이벤트화한다. 즉 다음 간격을 본 뒤에도 이벤트 time은 선행 메시지 시각이다.

### TIMEOUT 전방 판정

- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:258-281`은 현재 프레임에서 `frame+1`의 같은 슬롯 또는 예고 슬롯을 찾아 `chain_next_timeout`을 현재 행에 저장한다.
- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:534-551`은 repeat에서 `next_timeout != expected_timeout`, switch에서 다음 timeout이 `[3,7]` 밖인지를 판정한다.
- `/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/rules.py:392-408`은 `next_to`, `exp_to`를 포함한 TIMEOUT 이벤트를 선행 행 `vsi_time`에 귀속한다.

### ML 후방 feature와 라벨/hold 정렬

- `src/integrity/features.py:17`은 lag 경계를 정의하고, `src/integrity/features.py:328-337`은 `dt_prev`와 모든 interval 파생 feature를 현재 행에서 과거 방향으로 계산한다.
- `src/integrity/features.py:188-210`은 같은 슬롯의 과거 사용과 현재 timeout을 비교한다. `src/integrity/features.py:213-227`은 별도로 이전 프레임의 switch 약속을 현재 행에 매핑한다.
- `scripts/train_model_a.py:66-73`의 baseline은 UNDER를 `k>=3`, NOT_DECREMENTED를 `timeout_chain_err!=0`, REINIT을 `timeout_reinit_chain==1 AND timeout_in_range==0`으로 근사한다. 앞의 재현 결과상 UNDER와 REINIT은 방향 외에도 이 근사식이 맞지 않는다.
- `src/integrity/labels.py:29-40`은 EVENT7을 이벤트 time 그대로 `(site_id,mmsi,vsi_time)`에 붙인다. `src/integrity/labels.py:60-80`은 hold도 이벤트 time 기준으로 같은 규칙군 행에 붙인다.
- `src/integrity/codes.py:16-19`의 `EXPECT`와 `src/integrity/labels.py:47-57`의 불변식은 현재 귀속 의미의 유일 키 양성 수를 강제한다.
- 별도 주기 불일치도 있다. 규칙엔진은 속도 경계에 `<=14`, `<=23`과 3.3333초를 쓴다(`/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:111-121`); ML은 `<14`, `<23`과 `10/3`을 쓴다(`src/integrity/features.py:99-116`). 허용오차도 규칙엔진은 기대주기 60초 초과에서 절대 3초(`/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:505-520`)지만 ML `grid_dev_norm`은 항상 `0.2*expected`다(`src/integrity/features.py:334-337`).

## 5. 반론 검토

### 조인 키 어긋남

체계적 원인으로는 기각한다. EVENT7 조인은 이벤트 time을 그대로 사용하며 네 코드의 유일 키 양성 수가 `EXPECT`와 맞는다. 다만 A/B 동시수신 중복 시각 1건 때문에 RI_INTERVAL_BAD 이벤트 26,582개가 학습 행 26,583개에 붙는 국소 오염은 확인됐다. 이는 52% 수준의 전체 현상을 설명하지 못하지만, 옵션 A/B와 무관하게 라벨 키 설계에서 처리해야 한다.

### 세그먼트 경계 차이

기각한다. 실제 데이터에서 site 혼합 세그먼트는 0개, 규칙엔진과 ML 그룹 수는 모두 8,264개였고, `actual_gap` 결측 8,264개도 정확히 그룹 말단이었다. `dt_next` exact 100%도 같은 결론을 지지한다.

### timestamp 정밀도·주기성

근본 반론으로는 기각한다. timestamp 정밀도가 문제라면 재계산 `dt_next`와 저장 `actual_gap`의 980,865개 exact 일치를 설명할 수 없다. 다만 연속 주기가 비슷해서 후방 gap도 0.5초 이내인 비율이 27.042%였으므로, 후방 feature가 일부 성능을 내는 것은 시계열 주기성에 의한 근사로 설명 가능하다.

### 별도 원인

별도 원인은 확정적으로 존재한다. RI_UNDER_REPORT는 `k>=2 + p10 floor`인데 baseline은 `k>=3`이고, REINIT baseline은 switch 약속 feature가 아니라 same-slot reinit feature를 사용한다. RI_INTERVAL_BAD도 주기 경계와 정박 허용오차 구현이 다르며, 라벨 행에서 규칙엔진 주기와 ML 주기가 0.0001초 이상 다른 행이 507/26,583(1.907%)이었다. 따라서 방향 불일치가 공통 결함인 것은 맞지만 **유일한 통합 근본 원인**이라고 단정할 수 없다.

### 인과 성능 주장

미검증이다. 라벨을 옮기거나 forward feature를 추가한 데이터로 동일 split·동일 하이퍼파라미터 재학습을 하지 않았으므로, PR-AUC/F1이 얼마나 오를지와 “SLOT 전례급 상승”은 이 검증으로 확인할 수 없다.

## 6. 수정 옵션(A vs B) 평가

### 옵션 A — 라벨을 증거가 관측된 후행 메시지로 재귀속

현재 “미래정보 금지”와 메시지 도착 시점 판정 계약을 유지하려면 A가 더 자연스럽다. R1-1은 실제 다음 메시지, NOT_DECREMENTED는 다음 프레임 같은 슬롯 메시지, REINIT은 다음 프레임 예고 슬롯 메시지에 붙여야 하며, 단순히 DataFrame에서 한 행 `shift(1)` 해서는 안 된다. 이번 데이터에서는 이 정확한 매핑으로 네 코드의 유일 양성 수 26,582 / 14,161 / 1,091 / 399가 유지됐다.

함정은 다음과 같다.

- R1-1의 `dt_prev`만 맞추면 부족하다. interval 판정은 선행 행의 speed/status/changing_course에 따른 **선행 expected_interval**을 써야 하므로 해당 상태 또는 기대주기도 lag해야 한다.
- NOT_DECREMENTED는 후행 행에서 `timeout_chain_err!=0 OR timeout_reinit_chain==1`로 의미를 맞춰야 한다. REINIT은 `had_promise_prev_frame==1 AND timeout_in_range==0`가 대응 신호이며 현재 baseline 식은 교체해야 한다.
- `EXPECT` 숫자는 이번 네 코드 반사실에서는 유지됐지만 `src/integrity/codes.py:16-19`의 의미가 바뀐다. 전 코드·중복·충돌을 다시 세어 invariant를 재생성해야 하며, 숫자가 우연히 같다는 이유로 검증을 생략하면 안 된다.
- hold는 `src/integrity/labels.py:60-80`에서 현재 이벤트 time에 붙는다. R1-1 hold는 같은 귀속 정책으로 옮겨야 하지만, R1-2의 “다음 프레임 미수신” hold는 정확한 후행 메시지 자체가 없을 수 있다. violation만 이동하고 hold를 그대로 두면 등급 강등 행이 어긋난다. hold별 evidence-time 정책을 따로 정의해야 한다.
- target timestamp가 바뀌므로 기존 PR-AUC/F1과 행 단위 비교는 연속성이 끊긴다. 새 label schema/version과 새 baseline을 만들고 구·신 성적을 별도 계열로 보존해야 한다.

### 옵션 B — 선행 메시지를 한 메시지/한 프레임 뒤에 판정

B는 규칙엔진의 현재 이벤트 time, `EXPECT`, hold 귀속과 기존 성적의 target 의미를 그대로 보존하므로 **규칙엔진 충실도와 과거 비교 연속성 면에서는 더 안전**하다. 단, “행 i 판정은 i+1 증거 도착 뒤에만 확정”이라는 지연 계약을 제품·문서·API에 명시하고, R1-1에는 `dt_next`와 선행 행 expected interval을, TIMEOUT에는 규칙과 같은 forward slot lookup 결과를 feature로 제공해야 한다.

함정은 메시지 단위 `shift(-1)` 하나로 TIMEOUT을 처리할 수 없다는 점이다. TIMEOUT은 다음 **프레임의 특정 채널·특정 슬롯**을 찾으며, 다음 chronological message가 아니다. 또한 `src/integrity/judge.py:47-83`의 현재 API는 완성된 현재행 feature를 즉시 판정하는 형태이므로 buffering, pending/final 상태, 말단 행 보류, 최대 지연을 계약에 추가해야 한다. B 이후 성적은 target이 같아 과거와 비교할 수 있지만, 가용 정보 시점이 달라진 모델이라는 주석은 반드시 남겨야 한다.

### 선택

권고는 제품 계약에 따라 갈린다. **현재의 미래정보 금지·도착 행 즉시 판정을 불변으로 볼 경우 옵션 A를 선택**하되 위의 주기 lag, TIMEOUT 식, hold migration을 한 묶음으로 수행해야 한다. 반대로 한 주기 지연을 공식 허용할 수 있고 규칙엔진 이벤트 time 및 성적 연속성을 최우선으로 하면 **옵션 B가 더 작은 label migration 위험으로 원 판정을 정확히 재현**한다. “라벨만 한 행 이동” 또는 “dt_next만 추가”는 둘 다 불충분하다.

## 7. 최종 결론 — **불확실**

진단의 핵심 관찰, 즉 **규칙엔진이 선행 행에 전방 증거를 귀속하고 ML의 핵심 interval/chain feature는 후행 행에서 과거를 본다**는 사실은 소스와 데이터로 확정된다. `actual_gap`과 `dt_next`의 100% exact 일치, TIMEOUT 이벤트의 forward evidence 100%, 정확한 후행 행으로 옮겼을 때 NOT_DECREMENTED 신호가 회복되는 결과가 이를 뒷받침한다.

그러나 검증 대상 문장 전체인 “네 저성능 코드의 통합 근본 원인은 시선 방향 불일치”는 **불확실**로 판정한다. UNDER_REPORT의 k threshold/p10 정의와 REINIT의 feature 의미가 별도로 어긋나며, REINIT은 후행 행으로 이동한 뒤에도 기존 `timeout_reinit_chain` 재현율이 0%였다. 또한 정렬 수정 후 재학습 성능 향상은 미검증이다. 따라서 방향 불일치는 확정된 공통 결함이자 유력한 주요 원인이지만, 단일·충분 원인으로 확정할 증거는 없다.
