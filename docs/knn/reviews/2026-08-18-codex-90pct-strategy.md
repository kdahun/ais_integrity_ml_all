## 결론

9개 코드 모두 test F1 ≥ 0.90을 목표로 한다면, 단순 k·임계값 조정만으로는 부족합니다.

가장 현실적인 경로는 다음입니다.

1. `MISMATCH/OFFSET_SYNC`: 독립 이진 kNN 두 개를 버리고, “슬롯 불일치 → 선박 패턴으로 둘 중 하나 분기”하는 계층형 판정으로 전환
2. `INTERVAL_BAD`: A팔을 코드별로 채택
3. `UNDER_REPORT`: A팔이 아니라 B팔을 유지하고 선박 단위 `achieved_ratio_floor` 상태를 추가
4. `INTRUSION`: 메시지 한 행이 아니라 선박 쌍(pair) 관계 테이블에서 먼저 판정한 뒤 메시지·창·선박으로 집계
5. 그 전에 평가를 양성 보강 표본이 아닌 자연분포 full test로 바꾸고 split을 재설계

단, 현재 `test_metrics.json`의 F1은 자연분포 test F1이 아닙니다. `run_test_eval.py`가 60,000행을 뽑은 뒤 코드별 양성을 최대 2,000개씩 추가하기 때문입니다([run_test_eval.py](/Users/user/dev/ais_integrity_loop/scripts/run_test_eval.py:48)). F1은 양성률에 민감하므로 수치가 부풀거나 코드별로 서로 다른 영향을 받습니다.

저장된 모델·valid 임계값으로 전체 usable test를 다시 읽어 평가한 결과는 다음과 같습니다.

| 코드 | 저장된 표본 F1 | 자연분포 full test F1 |
|---|---:|---:|
| OFFSET_SYNC | 0.874 | 0.878 |
| UNDER_REPORT | 0.852 | **0.798** |
| INTERVAL_BAD | 0.821 | **0.812** |
| MISMATCH | 0.753 | 0.745 |
| INTRUSION | 0.549 | **0.270** |

따라서 목표를 “현재 양성 보강 표본 F1”로 할지 “운영 자연분포 F1”로 할지 먼저 고정해야 합니다. 이하 권고는 더 엄격한 자연분포 F1 기준입니다.

---

## 1. MISMATCH·OFFSET_SYNC: valid/test 비대칭 해결

### 원인 진단

현재 두 모델은 동일한 21개 슬롯 특징을 각각 독립적으로 학습합니다([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:31)). 그러나 실제 라벨은 독립 문제가 아닙니다.

규칙엔진의 구조는 다음과 같습니다.

1. `timeout ∈ {2,4,6}`이고 `sub_message != vsi_slot`이면 슬롯번호 불일치 후보
2. 후보 선박의 delta가:
   - 10건 이상
   - 최빈 delta 비율 ≥ 0.7
   - 37.5슬롯 정수배에 ±2슬롯 이내
   이면 `OFFSET_SYNC`
3. 나머지는 `MISMATCH`
4. site 7은 둘 다 hold

근거는 [logic.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:260)와 [rules.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/rules.py:245)입니다.

즉 두 라벨은 사실상 다음 계층입니다.

```text
slot_num_delta == 0 또는 결측 → 둘 다 아님
slot_num_delta != 0
    ├ 선박 전체에 일정한 정수초 오프셋 → OFFSET_SYNC
    └ 그 외                           → MISMATCH
```

실제 `table.parquet`에서 이 구조를 그대로 재계산한 결과:

- `MISMATCH`: F1 1.000, 예측/정답 차이 0행
- `OFFSET_SYNC`: F1 0.99999, 차이 1행
- 두 코드 합집합은 `slot_num_delta != 0`과 train/valid/test 모두 100% 일치

현재 kNN이 어려운 이유는 `slot_num_delta=10`, `100`, `700`처럼 서로 멀리 떨어진 값이 모두 같은 “불일치”인데 Euclidean kNN은 이들을 서로 다른 패턴으로 보기 때문입니다. 반대로 두 코드의 본질적인 구분은 행 값 하나가 아니라 선박 전체 delta의 최빈 패턴입니다.

### 방법 1-A: 계층형 슬롯 판정

구현:

- 1단계: `is_slot_num_bad = slot_num_delta.notna() & (slot_num_delta != 0)`
- 2단계: 선박별 상태 특징 추가
  - `slot_bad_count`
  - `slot_delta_mode`
  - `slot_delta_mode_frac`
  - `slot_delta_phase_err = |mode - round(mode/37.5)×37.5|`
  - `slot_delta_integer_sec`
- 3단계:
  - 1단계 false → 두 코드 모두 0
  - true이고 sync 상태 → OFFSET_SYNC
  - true이고 비sync → MISMATCH
- kNN을 유지하려면 2단계 상태 벡터에서 MISMATCH/OFFSET 2-class kNN을 실행하되, 1단계 후보 게이트는 결정적으로 적용합니다.

#### (a) 예상 이득과 근거

- 현재 데이터의 retrospective 상한: MISMATCH 1.000, OFFSET 0.99999.
- causal/운영판에서도 “10개 불일치 관측 후 확정하고 앞선 행을 backfill”할 수 있다면 두 코드 모두 0.95 이상이 현실적입니다.
- 특히 MISMATCH는 현재 test 최적 임계로 다시 골라도 최대 F1이 약 0.82뿐이라, 임계 조정만으로 0.90은 불가능합니다.

#### (b) 구현 난이도

중간.

- batch 판정은 쉽습니다.
- 실시간 판정은 MMSI별 delta 히스토리 상태 저장과 “초기 10건 보류 → 확정 후 backfill” 정책이 필요합니다.

#### (c) 부작용·검증 방법

- 초기 9건은 OFFSET인지 MISMATCH인지 확정할 수 없습니다.
- 운영 출력에 `PENDING_SLOT_PATTERN` 상태를 추가해야 합니다.
- 검증은 MMSI GroupKFold에서 다음 두 방식을 별도 평가해야 합니다.
  - retrospective: 선박 관측 종료 후 전체 행 재판정
  - online: 현재 시각 이전 데이터만 사용하는 expanding 상태
- delta 상태를 5/15/30분 창으로 제한할 경우 원 규칙의 “관측기간 전체 선박 통계”와 라벨 의미가 달라집니다.

#### (d) 과적합·누수 위험

- 전체 test 기간의 선박 통계를 미리 계산해 같은 test 행을 판정하면 시간 누수입니다.
- batch 사후감사 시스템이면 허용할 수 있지만, 실시간 성능으로 보고해서는 안 됩니다.
- kNN feature에 MMSI 자체를 넣으면 안 됩니다. MMSI는 상태 집계 키로만 사용해야 합니다.

---

### 방법 1-B: grouped multilabel split 재설계

현재 split은 코드별 양성 선박이 각 버킷에 최소 한 척 있는지만 확인합니다([splits.py](/Users/user/dev/ais_integrity_loop/src/loop/splits.py:29)). 실제 양성률은 크게 다릅니다.

예:

- MISMATCH: train 6.90%, valid 3.18%, test 5.65%
- OFFSET: train 6.90%, valid 4.84%, test 6.59%
- TOO_FAST: train 20.87%, valid 25.29%, test 2.11%

MISMATCH의 site별 표본 평가도 valid site 2 F1 0.455, test site 2 F1 0.811로 크게 달랐습니다.

#### (a) 예상 이득과 근거

- 모델 자체의 test F1을 직접 높이는 조치라기보다 valid에서 고른 feature·임계가 test로 안정적으로 이전되게 합니다.
- MISMATCH의 valid PR-AUC 0.473과 test 0.805 같은 역전을 줄일 수 있습니다.
- 기대치는 평균 F1 상승보다 valid-test 차이 축소가 핵심입니다.

#### (b) 구현 난이도

중간.

MMSI 단위 집계표를 만든 뒤 다음을 동시에 맞추는 greedy optimizer 또는 반복 최적화를 권합니다.

- 전체 행 수
- 코드별 양성 행 수
- 코드별 양성 MMSI 수
- site별 행·양성 비율
- hold 비율
- SLOT 코드의 `delta mode`, sync/non-sync subtype
- INTRUSION의 후보·확정 사건 수

최종 평가는 단일 split 외에 5-fold GroupKFold 평균·최솟값도 함께 봐야 합니다.

#### (c) 부작용·검증 방법

- 기존 v1~v5와 test 숫자의 직접 비교가 끊깁니다.
- 현재 test는 이미 여러 차례 분석했으므로 더 이상 완전히 봉인된 test가 아닙니다. 새 데이터 기간 또는 새 수신지로 최종 test를 마련해야 합니다.
- 여러 split seed 중 test가 잘 나오는 seed를 고르면 안 됩니다.

#### (d) 과적합·누수 위험

split optimizer에는 feature나 예측 점수를 넣지 말고 라벨 수·site·hold 같은 사전 정의 통계만 사용해야 합니다. test F1을 보고 split을 선택하면 직접적인 test 과적합입니다.

---

### site 7 hold 결론

site 7 hold는 유지해야 합니다.

- site 7에는 usable MISMATCH/OFFSET 양성이 0개입니다.
- R1-2 hold 행은 train 11,137, valid 6,222, test 6,229개입니다.
- 규칙엔진도 site 7을 수신기 동기 의심 장소로 명시적으로 hold 처리합니다([registry.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/registry.py:32)).

따라서 site 7을 음성으로 편입하거나 별도 임계값으로 강제 분류하면 라벨 오염입니다. valid/test 비대칭의 주원인은 site 7이 아니라 usable MMSI·site 1/2의 구성 차이입니다.

---

## 2. INTERVAL_BAD: A팔 코드별 채택

### 현 상태

B팔에는 이미 `dt_next`, `ni_rule`, `grid_dev_next_norm` 등 라벨 생성에 가까운 전방 특징이 있습니다([forward.py](/Users/user/dev/ais_integrity_loop/src/loop/forward.py:36)). 그런데 kNN은 “경계 초과 여부”를 직접 표현하지 않고 연속 거리로 이웃을 찾으므로 날카로운 규칙 경계를 충분히 재현하지 못합니다.

실제로 raw B 특징으로 규칙식을 재구성하면 현재 라벨과:

- INTERVAL_BAD F1 0.99949
- 차이 27행

까지 일치했습니다. 즉 정보가 없는 것이 아니라 kNN 거리 표현이 잘못된 문제입니다.

### 방법 2-A: INTERVAL만 A팔 채택

A팔은 라벨을 나쁜 간격이 실제 관측된 후행 행으로 옮깁니다([run_ab_experiment.py](/Users/user/dev/ais_integrity_loop/scripts/run_ab_experiment.py:42)). 그러면 `dt_prev`와 이동된 라벨의 방향이 일치합니다.

제가 현재 RI 전용 공간으로 A팔을 다시 계산한 read-only 진단 결과:

| 코드 | A팔 full valid F1 | valid 임계 고정 full test F1 |
|---|---:|---:|
| INTERVAL_BAD | 0.963 | **0.936** |
| TOO_FAST | 0.999 | 0.958 |
| UNDER_REPORT | 0.782 | 0.607 |

따라서 A팔은 INTERVAL에만 채택하는 것이 타당합니다. 기존 `ab_knn/results.json`의 UNDER A=0.938은 40k 양성 보강 표본과 기존 40-feature 공간에서 얻은 valid 최적값이라 v5 자연분포 예상치로 사용할 수 없습니다. A/B 실험 코드도 v5 `RI_FEATS` override를 사용하지 않습니다([run_ab_experiment.py](/Users/user/dev/ais_integrity_loop/scripts/run_ab_experiment.py:36)).

#### (a) 예상 이득과 근거

- INTERVAL 자연분포 test: 0.812 → 진단상 0.936.
- 현재 데이터와 split에 한정된 예상치이며, 새 test 보장은 아닙니다.
- 목표 0.90을 넘긴 유일하게 직접 관측된 경로입니다.

#### (b) 구현 난이도

중간.

- `percode`가 코드별 label series와 hold series를 받도록 변경
- INTERVAL 학습·평가에서 A 라벨 사용
- A용 RI feature 목록을 별도 정의
- 불변식과 라벨 버전 저장 필요

#### (c) 부작용·검증 방법

라벨 의미가 바뀝니다.

- B: “이 메시지 뒤의 다음 간격이 부적합”
- A: “이 메시지가 도착함으로써 직전 간격의 부적합이 확인됨”

A가 운영상 더 자연스럽지만 다음 영향이 있습니다.

- 이벤트 timestamp가 다음 메시지 시각으로 이동
- 세그먼트 말단은 다음 메시지가 없어 이동 불가
- hold도 같은 evidence-time 정책으로 이동해야 함
- 기존 선박별 시간대·발생빈도 리포트와 직접 비교 불가
- 위험 집계 창 경계에서 사건이 다음 창으로 이동할 수 있음

검증은 라벨 수, 유일 키, 이동 실패 수, hold 재귀속 수를 코드별로 고정하고, 구·신 스키마를 병렬 보존해야 합니다.

#### (d) 과적합·누수 위험

- 이번 0.936은 이미 개봉한 test에서 진단한 결과이므로 최종 성능 주장에는 새 test가 필요합니다.
- 현재 A 진단에서 hold 플래그를 후행 행으로 완전히 이동하지 않았습니다. A 라벨 usable 수가 B와 달라 일부 어려운 행이 제외됐을 가능성이 있으므로, hold migration 후 재검증해야 합니다.
- A/B 중 test가 높은 쪽을 코드별로 선택하면 test 과적합입니다. 선택 근거는 valid/GroupKFold로 고정해야 합니다.

---

### 방법 2-B: B팔 유지 시 경계 feature 추가

A팔 운영 의미 변경을 받아들이기 어렵다면 다음 binary/margin feature를 넣습니다.

- `is_off_grid = grid_dev_next > tol_rule`
- `off_grid_margin = grid_dev_next - tol_rule`
- `is_too_fast_rule = dt_next_ratio < 0.5`
- `is_long_on_grid = k_next >= 2 and grid_dev_next <= tol_rule`

#### (a) 예상 이득과 근거

라벨 경계를 사실상 직접 제공하므로 INTERVAL은 0.95 이상 가능성이 높습니다. raw 계산의 retrospective F1은 0.99949였습니다.

#### (b) 구현 난이도

낮음.

#### (c) 부작용·검증 방법

이는 ML이 새로운 패턴을 배우는 것보다 규칙엔진을 feature로 재구현하는 성격이 강합니다. “kNN이 규칙을 발견했다”가 아니라 “규칙 경계 주변 유사 사례를 kNN이 제공한다”로 역할을 정직하게 정의해야 합니다.

#### (d) 과적합·누수 위험

B팔은 다음 메시지 도착 전에는 계산할 수 없습니다. API에 `pending/final` 상태와 최대 판정 지연을 명시해야 합니다.

## 3. UNDER_REPORT: B팔 + 선박 상태 feature

### 원인

UNDER는 단일 간격만으로 결정되지 않습니다. 규칙엔진은 같은 `(mmsi, expected_interval)` 집단의 전체 `actual_gap/expected_interval` p10을 계산하고, 표본 10개 이상이며 p10 ≥ 1.5일 때만 위반으로 봅니다([logic.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:172), [logic.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:519)).

현재 RI 공간에는 `dt_p10_60s`만 있습니다([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:44)). 이것은 60초 지역 창이며 규칙엔진의 선박 전체·NI별 p10과 다른 값입니다.

현재 B 특징에서 규칙엔진과 같은 선박별 p10을 재계산한 retrospective 결과는 UNDER 라벨과 F1 1.000으로 일치했습니다.

### 방법 3: `achieved_ratio_floor` 상태 이식

추가할 특징:

- `ni_sample_count_hist`
- `ratio_p10_hist`
- `under_floor_margin = ratio_p10_hist - 1.5`
- `is_long_on_grid`
- `under_evidence = is_long_on_grid & ratio_p10_hist >= 1.5`

운영에서는 현재 시점 이전 값만 쓰는 expanding 또는 충분히 긴 trailing history를 사용합니다.

#### (a) 예상 이득과 근거

- retrospective ceiling: F1 1.000
- causal 상태에서도 10개 표본 이후 판정으로 제한하면 0.90 이상이 가장 가능성 높은 경로입니다.
- A팔 전환은 자연분포 진단에서 0.607로 악화됐으므로 권하지 않습니다.

#### (b) 구현 난이도

중간.

MMSI×NI별 streaming quantile 상태가 필요합니다. 데이터 규모가 작다면 최근 ratio 목록 또는 t-digest를 유지할 수 있습니다.

#### (c) 부작용·검증 방법

- 최초 10개 표본은 `PENDING_UNDER`.
- 관측 초기에 성능을 따로 보고해야 합니다.
- retrospective와 online을 별도 지표로 평가합니다.
- 선박별로 `10개 도달 전/후`, NI 종류별, site별 F1을 분해합니다.

#### (d) 과적합·누수 위험

전체 test 기간 p10을 모든 test 행에 미리 붙이면 미래 누수입니다. 과거-only expanding으로 검증하거나, batch 사후판정이라고 제품 계약을 명시해야 합니다.

## 4. INTRUSION: 메시지 행 kNN의 구조 한계

### 현재 구조가 실패하는 이유

규칙 라벨은 다음 관계를 사용합니다.

- 피해자와 침범자의 슬롯 run 시작시각 비교
- 침범자가 후발인지
- 피해 송신 유실이 확정됐는지
- 두 선박의 실제 거리 ≤15km인지

근거는 [rules.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/rules.py:52)와 [rules.py](/Users/user/dev/ais_real_analysis/AIS_msg_analysis/dashboard2/lib/rules.py:95)입니다.

반면 현재 행 feature는 “다른 선박이 점유한 슬롯인가”와 거리 일부만 갖습니다([features.py](/Users/user/dev/ais_integrity_loop/src/loop/features.py:269)). 다음이 없습니다.

- 상대 선박 MMSI/상태
- 두 run의 시작시각 차
- 피해자가 먼저 예약했는지
- `victim_proven`
- `res_kind`
- `drssi`
- 유실 레이어 근거

실측상 `slot_owned_by_other==1 & owned_dist_km<15`는 양성 recall 1.000이지만 precision 0.125, F1 0.222입니다. 즉 후보를 하나도 놓치지는 않지만, 유책 침범과 정상·후발예약을 구분할 관계 정보가 없습니다.

또한 train INTRUSION 양성 2,120행 중 MMSI 440800053 한 척이 1,281행, 60.4%를 차지합니다. 현재 참조는 양성 전체를 넣으므로([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:77)) 이 선박 패턴이 거리를 지배합니다.

양성 MMSI당 20/50건 cap도 독립 실험에서는 유의미한 향상을 주지 못했습니다. 따라서 참조 균형만으로는 해결되지 않습니다.

---

### 방법 4-A: 선박 쌍(pair) 관계 kNN — 우선 권장

메시지 테이블 위에 다음 pair table을 만듭니다.

```text
(site_id, channel, slot, frame, intruder_mmsi, victim_mmsi)
```

pair feature:

- `intruder_run_age`
- `victim_run_age`
- `start_delta = intruder_start - victim_start`
- `intruder_is_late`
- `res_kind`
- `victim_proven`
- `ship_dist`
- `distance_margin = 15 - ship_dist`
- `drssi`
- `loss_gap_frames`
- `n_competing_vessels`
- `same_slot_run_length`

1단계 후보 게이트는 현재 feature로 recall 1.0인 `owned_near`를 사용하고, 2단계에서 pair kNN으로 유책성을 구분합니다. 판정된 pair를 침범자 메시지 행에 다시 매핑합니다.

#### (a) 예상 이득과 근거

- 현재 라벨은 위 관계 변수의 결정적 조합으로 만들어졌으므로 필요한 원시 정보가 정확히 재구성되면 이론적 상한은 1에 가깝습니다.
- 다만 loop 저장소에는 FSR·loss layer·pair run table이 없으므로 현재 코드만으로 0.90을 실증할 수는 없습니다.
- 관계 특징 중 `victim_proven`이나 동일 의미의 원시 증거를 만들지 못하면 0.70~0.85에서 멈출 가능성이 큽니다.

#### (b) 구현 난이도

높음.

규칙엔진의 `_occupancy`, `intrusion_verdicts`, loss layer를 loop 쪽에 판정값 없이 원시 상태 계산으로 이식해야 합니다. 현재 ingest SQL은 Type 1/3 메시지만 읽으며([ingest.py](/Users/user/dev/ais_integrity_loop/src/loop/ingest.py:23)), FSR·유실 관계 데이터를 읽지 않습니다.

#### (c) 부작용·검증 방법

- 규칙엔진의 로직을 거의 재현하게 되므로 ML의 추가 가치가 “관계형 근거 이웃·확률·Unknown”으로 좁아집니다.
- pair 단위 PR-AUC/F1과 메시지로 매핑한 F1을 모두 보고해야 합니다.
- negative는 전체 정상 메시지가 아니라 `owned_near` 후보 중 비위반 pair를 주 hard-negative로 사용해야 합니다.
- MMSI별 split은 intruder와 victim 양쪽 모두를 고려해야 합니다. 한 pair의 어느 선박도 train/test에 교차하면 안 됩니다.

#### (d) 과적합·누수 위험

- `events.parquet`의 `proven`, `ship_dist`, `res_kind`를 feature로 직접 조인하면 라벨 누수입니다.
- 반드시 원시 AIS/FSR/유실 데이터에서 독립 계산해야 합니다.
- 상대 선박 MMSI 자체를 feature로 쓰면 안 됩니다.

---

### 방법 4-B: 선박·창 단위 판정

선박 단위 전환은 운영 경보에는 적절하지만 기존 “메시지 F1”과는 다른 과제입니다.

권장 집계:

```text
키: (intruder_mmsi, site_id, 15분 창)
```

15분을 시작점으로 하고 5/15/30/60분을 valid GroupCV에서 비교합니다.

창 feature:

- `n_owned_near`
- `n_distinct_victims`
- `n_late_entries`
- `n_proven_losses`
- `min_ship_dist`
- `median/max drssi`
- `conflict_rate = n_conflict / n_messages`
- `max_pair_probability`
- `sum_pair_probability`
- 연속 활성 프레임 수

창 라벨:

- 해당 창에 `INTRUSION_OFFENSE`가 하나 이상 있으면 1
- 평가용 negative는 두 종류로 분리:
  - 모든 비위반 창
  - 충돌 후보는 있었지만 위반이 아닌 hard-negative 창

판정 규칙:

- 기본은 `max(pair_probability)` 또는 `1-∏(1-pair_probability)`
- 반복성을 요구하려면 `n_high_prob ≥ 2`를 valid에서 검증하되 단일 확정 침범을 놓칠 수 있으므로 고정 규칙으로 먼저 두면 안 됩니다.

#### (a) 예상 이득과 근거

- 메시지별 희소 양성을 창에서 합치므로 class imbalance와 순간 노이즈가 완화됩니다.
- 하지만 현재 관계 정보가 부족한 채 단순 집계만 하면 0.90을 보장할 근거는 없습니다.
- pair classifier를 먼저 개선한 뒤 창 집계를 하면 선박/창 F1 0.90 가능성이 높아집니다.

#### (b) 구현 난이도

pair table 포함 시 높음, 기존 행 확률만 집계하면 중간.

#### (c) 부작용·검증 방법

- 창 F1을 기존 9개 메시지 F1 목표 달성으로 보고하면 안 됩니다.
- 다음을 별도 보고해야 합니다.
  - pair F1
  - 메시지 F1
  - 15분 창 F1
  - 선박-day F1
  - 선박당 일일 오경보 수
  - 최초 사건부터 경보까지 지연시간
- 겹치는 sliding window는 같은 사건을 여러 표본으로 복제하므로 우선 non-overlapping window를 권합니다.

#### (d) 과적합·누수 위험

- 같은 선박의 인접 창이 train/test로 갈라지면 심각한 누수입니다.
- split은 MMSI 전체 단위로 유지하고, pair의 상대 선박까지 격리해야 합니다.
- 창 길이는 test가 아니라 nested valid GroupCV에서 선택해야 합니다.

## 5. A팔 하이브리드의 정확한 영향

권장 하이브리드:

| 코드 | 권장 팔 | 이유 |
|---|---|---|
| TOO_FAST | B 유지 | 현재 0.960, A 이득 없음 |
| INTERVAL_BAD | **A 후보** | RI 전용 재실험 test 0.936 |
| UNDER_REPORT | **B 유지** | A 자연분포 test 0.607; B+선박 p10이 근본 해법 |
| NOT_DECREMENTED | B 유지 가능 | 이미 0.916; A가 더 높아도 의미 변경 비용 대비 이득 작음 |
| REINIT | **B 고정** | A 0.293, B 1.000 |

운영 영향:

- 코드마다 사건 timestamp의 의미가 달라집니다.
- 따라서 단일 `label_time` 대신 다음을 저장하는 것이 안전합니다.
  - `source_time`: 규칙이 원래 귀속한 메시지
  - `evidence_time`: 증거가 실제 관측된 시각
  - `decision_time`: 모델 판정 확정 시각
  - `label_schema`: `A_EVIDENCE_ROW` 또는 `B_SOURCE_ROW_DELAYED`
- 과거 지표·선박 위험 창·웹 타임라인은 schema별로 분리해야 합니다.
- 특허·운영 문구도 “실시간 즉시 판정”이 아니라 “후행 증거 도착 후 확정” 또는 “증거 행에 판정 귀속”으로 정확히 써야 합니다.

## 6. 그 밖의 개선 여지

### 6.1 자연분포 평가와 calibration

현재 valid/test 모두 양성 top-up 표본입니다([run_train.py](/Users/user/dev/ais_integrity_loop/scripts/run_train.py:86), [run_test_eval.py](/Users/user/dev/ais_integrity_loop/scripts/run_test_eval.py:48)).

#### (a) 예상 이득

직접적인 모델 이득보다는 운영 임계 안정화입니다. 특히 INTRUSION full test F1이 0.270인데 표본 지표는 0.549이므로 필수입니다.

#### (b) 난이도

낮음.

#### (c) 검증

- 임계 튜닝: 전체 usable valid 또는 표본가중치를 적용한 valid
- 성능 보고: 전체 usable test
- 메모리 문제는 5천~2만 행 batch 예측으로 해결
- 양성 보강 표본은 오류 분석용으로만 별도 보존

#### (d) 누수 위험

현재 test는 이미 모델 선택에 사용됐습니다. 다음 최종 평가는 새 시간대 데이터로 해야 합니다.

---

### 6.2 case-control prior 보정과 투표 calibration

참조는 양성:음성을 대략 1:3으로 인위적으로 구성합니다([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:77)). 따라서 투표값은 실제 확률이 아닙니다.

권장:

- full valid에서 isotonic 또는 Platt calibration
- prior-shift 보정
- inverse-distance 외에:
  - `1/(d+ε)^p`, p 튜닝
  - softmax `exp(-d/T)`
  - radius neighbor
  - class별 거리 비율
- threshold는 GroupKFold의 fold별 최적값 중앙값 또는 보수적 분위수 사용

#### (a) 예상 이득

- OFFSET처럼 목표에 가까운 코드에서 0.01~0.03 가능
- MISMATCH/INTRUSION은 ranking 자체가 부족해 0.90 해결책은 아님

#### (b) 난이도

낮음~중간.

#### (c) 부작용·검증

calibration은 PR-AUC 순위를 개선하지 않습니다. 임계 이전 문제와 이후 문제를 분리해 평가해야 합니다.

#### (d) 누수 위험

calibrator와 threshold를 같은 valid 행에서 모두 과도하게 튜닝하지 말고 cross-fitting을 사용해야 합니다.

---

### 6.3 hard-negative 참조 구성

현재 음성은 전체 음성에서 무작위 추출합니다([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:79)). 희소 코드에서는 너무 쉬운 정상 행이 대부분입니다.

권장:

- MISMATCH/OFFSET: `slot_num_delta != 0` 후보 안에서 서로를 hard negative로 사용
- INTRUSION: `owned_near==1`이지만 확정 침범이 아닌 행을 주 negative로 사용
- INTERVAL: `grid_dev_next_norm`이 1 근처인 경계 음성을 더 뽑기
- UNDER: long-on-grid이지만 선박 p10<1.5인 유실 행을 negative로 사용
- 쉬운 일반 음성도 10~30% 유지

#### (a) 예상 이득

- OFFSET은 +0.02 수준 가능
- 관계 feature 추가 후 INTRUSION에서 큰 이득 가능
- 현재 feature 그대로인 INTRUSION에서는 제한적

#### (b) 난이도

중간.

#### (c) 부작용·검증

hard-negative만 쓰면 전체 정상에서 false positive가 늘 수 있으므로 일반 음성을 함께 유지하고 자연분포 FPR을 확인해야 합니다.

#### (d) 누수 위험

negative mining은 train 또는 out-of-fold train prediction에서만 해야 합니다. valid/test 오류를 보고 특정 행을 참조에 넣으면 안 됩니다.

---

### 6.4 feature 가중 거리·metric learning

현재 모든 표준화 차원의 Euclidean 비중이 동일합니다([percode.py](/Users/user/dev/ais_integrity_loop/src/loop/percode.py:100)).

가능한 방법:

- 규칙 구조 기반 고정 가중
- diagonal Mahalanobis
- NCA/LMNN
- feature group별 거리 합성:
  - RI 거리
  - slot 상태 거리
  - 관계 거리
  - 환경 거리

#### (a) 예상 이득

0.01~0.05 가능성이 있지만 구조 feature 추가보다 우선순위는 낮습니다.

#### (b) 난이도

중간~높음.

#### (c) 부작용·검증

해석 가능성이 낮아지고 희소 라벨에서 불안정합니다. MMSI GroupCV의 최저 fold 성능으로 채택해야 합니다.

#### (d) 누수 위험

거리 가중치를 test 성능으로 고르면 직접 과적합입니다.

## 7. 우선순위 로드맵

| 순위 | 작업 | 예상 효과 | 노력 | 목표 코드 |
|---:|---|---|---|---|
| 0 | full 자연분포 평가 + 새 Group split/CV | 수치 신뢰성 확보 | 낮음~중간 | 전체 |
| 1 | 슬롯 계층형 판정 + 선박 delta 상태 | **0.95~1.00 가능** | 중간 | MISMATCH, OFFSET |
| 2 | INTERVAL만 A팔 + hold/evidence-time 완전 이동 | 진단상 **0.936** | 중간 | INTERVAL |
| 3 | UNDER B팔에 MMSI×NI 과거 p10 상태 추가 | retrospective 1.00, causal 0.90+ 기대 | 중간 | UNDER |
| 4 | 후보별 hard-negative + 자연분포 calibration | +0.01~0.05 | 낮음~중간 | OFFSET 및 전 코드 |
| 5 | INTRUSION pair 관계 테이블·특징 | 0.90 달성에 사실상 필수 | 높음 | INTRUSION |
| 6 | pair→15분 창→선박 집계 및 별도 KPI | 운영 경보 안정화 | 중간 | INTRUSION |
| 7 | metric learning·거리/투표 세부 튜닝 | +0.01~0.05 | 중간 | 잔여 코드 |

가장 중요한 판단은 다음 두 가지입니다.

- MISMATCH·OFFSET·UNDER는 본질적으로 선박 상태형 라벨입니다. 행 단위 kNN만 고집하면 0.90이 불안정합니다.
- INTRUSION은 선박 쌍 관계형 라벨입니다. 단일 행 feature와 임계 조정만으로 자연분포 F1 0.90을 달성할 근거는 없습니다. pair 관계를 복원하지 않은 선박 창 집계는 문제를 숨길 뿐 해결하지 못합니다.

Codex session ID: 01a01299-7f9b-7963-aaa5-89340fc194d8
Resume in Codex: codex resume 01a01299-7f9b-7963-aaa5-89340fc194d8
