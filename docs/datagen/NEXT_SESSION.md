# 다음 세션 인수인계 — 생성데이터 파이프라인 · ASM

> 작성 2026-08-24 · 갱신 2026-08-26(AIS 라벨 수리 — RESULTS §13).

## ⓪ 2026-08-26 라벨 수리 (최신)

발표 ③의 진단을 처방으로 옮겼다 — **오탐의 몸통은 위반 코드끼리의 오염**
(홍수 선박이 스푸핑·타임아웃·RI 를, 유령 선단이 스푸핑·육지를 헛짚게 함).
`engines/threat/rules.py` 를 수리했고(오염 제거 순서 + RESELECT 재작성 +
신규 `RI_DIST_BAD`, 총 12코드), 라벨 정밀도가 GHOST 100 · STATIC 95 · SYNC 99 ·
RESELECT 87 · RI 94 · ON_LAND 75 · SPOOF 74% 가 됐다. 근거·수치 전부 RESULTS §13.

- `build_ml_table.py`: `LABEL_EXCLUDE` += RI_TOO_FAST · SLOT_NUM_OFFSET_SYNC
  (동결 룰베이스 라벨이 생성 데이터에서 못 씀 — 같은 기준은 threat 코드가 맡는다).
  sync feature 를 time-out {2,4,6} 행으로 한정 + 신규 feature 4개.
- ⚠ feature 를 바꾸면 `output/datagen/ml_features.json` 을 지우고 tune_ml 을
  돌려야 한다 — 있으면 그 목록을 재사용해 새 feature 가 무시된다.
- ⚠ 골든 테스트: **판정 해시는 동일**하나 동결본(`ais_integrity_loop`) kNN 이
  v10(2026-08-21 재학습)이라 model_version 메타만 어긋난다. 동결본이 움직인
  것이므로 확인 필요 — 통합본 잘못이 아니다.
- **재학습 결과(§13-6): 10개 모델 전부 valid F1 0.92~1.00, test 도 이전 확인.**
  SPOOF 에서 룰이 못 본 정답 161건을 ML 이 집었다(오탐 7). 더 컸던 발견은
  §13-5 — **위협용 feature 21열이 위치 정합 결함으로 전부 엉뚱한 행에 붙어
  있었다**(키 조인으로 수리). 발표 ②·③의 수치·진단은 이 수리 전 것이라
  **발표 갱신이 필요하다.**
> **이 문서만 읽으면 바로 이어갈 수 있게** 정리했다.
> 순서: ① 지금 상태 → ② 바로 이어갈 곳 → ③ 명령 지도 → ④ 함정 → ⑤ 결정된 것·미결

배경과 근거는 [`DESIGN.md`](DESIGN.md)(설계 정본) · [`RESULTS.md`](RESULTS.md)(측정값).
ASM 표준 근거는 Obsidian `해양/정리/구현/MITDMA 구현 설계.md` — 조항까지 추적돼 있다.

---

## ① 지금 상태

두 저장소가 각자 브랜치에 있다. **아직 main 에 안 올렸다.**

| 저장소 | 브랜치 | HEAD |
|---|---|---|
| `~/dev/ais_integrity` | `docs/datagen-pipeline` | ASM: 적재기→엔진→ML 완료 |
| `~/dev/integrity_msg_generator_datagen` | `feat/data-gen` | `3ad21b8` (주입 3건 수정) |

### 완료 — AIS 트랙 (RESULTS.md 에 수치 전부)

```
생성기 결함 6건 수정 + verify.py 회귀 검사
manifest → TXT → 새 DB 적재 (DB 전 행이 정답지와 100% 일치)
threat 엔진 11코드 — 7개가 검출 70% · 정밀 50% 기준 통과
ML 학습·채점 — 룰을 넘은 코드는 SLOT_RESELECT_OUT_OF_SI 하나뿐
실해역 989,129행 적용 — 미분류의 64% 를 집어 과검출 (일반화 실패)
Unknown 게이트 → DBSCAN — 룰이 0건 잡은 코드를 군집으로 되찾았다 ★
```

### 완료 — ASM 생성기 (2026-08-24 오전)

`generator/src/main/java/com/all4land/generator/asm/` 6개 + 시험 25개.

```
MitdmaCommState   38비트 코덱 · 누적 참조 · 주기 방송 모드 · 규격 상수
MitdmaChain       체인 · 슬라이딩 윈도우 · 침묵시간 · 50슬롯 예산
AsmMessages       Msg 1·3·5·7 인코더 · !ABADM 문장 (XOR)
AsmSlotSelector   선택 규칙 1~5 · RATDMA p-persistent
AsmViolation      위배 기준 6종과 주입
AsmTraffic        프레임별 체인 계획
```

`ASM=1` 로 돌리면 데이터가 나온다. `verify.py` 전 항목 통과.

```
ASM 10,779행   Msg 1:5,673 · 3:3,060 · 5:606 · 7:1,440 · 체인 1,736개
CHAIN_OVERSIZE 1,380 · QUIET_TIME_BAD 1,145 · SLOT_INTRUSION_AIS 996
PREDICT_MISMATCH 906 · BUDGET_EXCEEDED 488 · INCREMENT_BAD 289
```

---

## ② 지금 상태 — ASM 트랙은 생성기→적재기→엔진→ML 이 다 이어졌다

```
생성기    ASM 코덱·체인·위반 6종 (+ Data count·주입 3건 수정 = 결함 4건 잡음)
적재기    !ABADM 분기 · asm_messages + asm_msg_1·3·5·7 · verify_load 대조
엔진      engines/asm/ 6종 — 다섯이 기준 통과, 정밀도 넷이 100% (RESULTS §11)
ML        asm_ml_table 25 feature — INTRUSION 에서 룰 33.9% → ML 70.7% (§11-5)
```

실행용 DB `ais_datagen_s1` 에는 `fix_v5`(AIS 벤치) + `asm_v6` 이 있다.
**asm_v1~v5 는 결함 벌** — v4 이하는 Data count 과다, v5 는 주입 3건이 관측
불가능한 라벨을 만든다. DB 에서 뺐고 manifest 만 생성기 `out/` 에 남아 있다.

### 다음 후보 (우선순위 논의 필요)

1. **ASM 위반의 로스터 배정을 넓힌다** — QUIET 1척·MISMATCH 3척뿐이라 MMSI
   분할 뒤 valid/test 에 양성이 없어 ML 학습이 안 된다 (§11-5 📌)
2. **AIS 쪽 미결**이 그대로 남아 있다 — 룰이 못 잡는 다섯(§8-1)·Msg 20(§8-2)
3. ASM 을 위험군 층(risk/threats.py)에 잇는다 — 위협 매핑은 AsmViolation.Kind.threat()
   에 이미 있다 (MISMATCH→스푸핑, BUDGET→DOS, 나머지→오작동)
4. 여러 벌 쌓기 — 지금 ASM 은 한 벌(10,170행)이다. 채점 신뢰구간이 좁다

## ③ 명령 지도

```bash
# 생성 (ASM 켜기)
cd ~/dev/integrity_msg_generator_datagen
export JAVA_HOME=~/.sdkman/candidates/java/current      # ← 없으면 mvnw 가 죽는다
ASM=1 RUN_ID=asm_v6 SEED=555002 sh ./run.sh roster        # 이름은 그냥 일련번호다
ASM=1 RUN_ID=asm_v6 SEED=555002 sh ./run.sh generate
./verify.py asm_v6                                       # 통과 못 하면 적재 금지
sh ./mvnw -o -q test -Dtest='Mitdma*,Asm*'               # 단위시험 27개

# ASM 벌 적재 — 2026-08-24 에 실제로 쓴 경로
cd ~/dev/ais_integrity
./venv/bin/python scripts/datagen/to_txt.py asm_v6 --out-dir data/datagen_asm
( cd scripts/datagen && AIS_DB_NAME=ais_datagen_s1 ../../venv/bin/python \
    load_ais_raw.py --data-dir ~/dev/ais_integrity/data/datagen_asm )
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/verify_load.py asm_v6

# ASM 판정·채점·ML
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_asm.py
./venv/bin/python scripts/datagen/score_asm.py --runs asm_v6
./venv/bin/python scripts/datagen/build_asm_ml.py
./venv/bin/python scripts/datagen/train_ml.py --table output/datagen/asm_ml_table.parquet --prefix asm_ --min-pos 50
./venv/bin/python scripts/datagen/eval_ml.py  --table output/datagen/asm_ml_table.parquet --prefix asm_

# 적재·판정 (ais_integrity)
scripts/datagen/collect.sh 1 ds 900000                   # 생성→검증→TXT→적재→대조
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_rules.py
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/run_threat.py
./venv/bin/python scripts/datagen/score_threat.py --runs fix_v5
AIS_DB_NAME=ais_datagen_s1 ./venv/bin/python scripts/datagen/build_ml_table.py
./venv/bin/python scripts/datagen/train_ml.py
./venv/bin/python scripts/datagen/eval_ml.py
./venv/bin/python scripts/datagen/unknown_cluster.py
```

> ⚠ TXT 를 **`data/datagen_asm/` 에 따로** 쓰는 이유 — `data/datagen/` 에는 예전
> `ds_002_*.txt` 48개가 남아 있는데 s1 에는 그 벌이 없다. 거기를 가리키면 ds_002
> 까지 딸려 들어간다. 적재기는 폴더 안의 txt 를 전부 본다.
>
> ⚠ `dbconf` 의 기본 DB 는 `ais_datagen_db` 다. **s1 에 넣으려면 `AIS_DB_NAME` 을
> 반드시 준다** — 안 주면 다른 DB 로 들어간다.

### DB 둘

| 이름 | 무엇 | 왜 |
|---|---|---|
| `ais_datagen_db` | 3벌 · 2,025,004행 · 972MB | 누적 적재가 되는지 확인한 증거. 건드리지 말 것 |
| `ais_datagen_s1` | **2벌 · 1,307,849행** (`fix_v5` + `asm_v6`) | **실행용.** 룰엔진이 200만 행에서 스왑을 친다 — 아직 여유가 있다 |

`asm_v6` 은 2020-02-28~29, `fix_v5` 는 02-12~13 이라 날짜가 겹치지 않는다. ASM 원문은
`asm_messages`(10,170행) + `asm_msg_1·3·5·7` 에 따로 들어가 있다. **asm_v5 는 결함
라벨이라 DB 에서 뺐다**(§11-2) — 대량 삭제는 자식 테이블의 `source_id` 인덱스가
있어야 분 단위로 끝난다(b8d03a2).

접속정보는 `scripts/datagen/dbconf.py` — 환경변수 없이 동작한다. 원격 공용 서버
`192.168.50.9` 이고 다른 프로젝트 DB 와 같은 디스크를 쓴다.

---

## ④ 함정 — 전부 "조용히 지나가는" 것들

이번 세션에 실제로 당한 것만 적는다.

| 함정 | 증상 | 막는 법 |
|---|---|---|
| 체크섬을 `!` 문장만 검사 | VSI 590,017건이 CRC-16 인 채로 반년 | `verify.py` 가 `$`·`!ABADM` 까지 본다 |
| 시퀀스 불일치 | VDM↔VSI 짝의 95.7% 가 남의 값 | `verify.py` "인접 짝 100%" |
| 선박 단위 집계를 벌 넘어 묶기 | `SLOT_SYNC_OFFSET` 72%/36% → 97%/81% | `groupby(mmsi)` 를 `(run_id, mmsi)` 로 |
| 생성기 split 을 그대로 씀 | test 선박 40척·양성 0~4건 | `build_ml_table.restratify()` |
| feature 가 룰과 같은 축 | ML 이 룰의 그림자만 배운다 | 위협용 feature 17개 (§5-1) |
| Msg 20 이 실제 예약의 10배 선언 | `FATDMA_INTRUSION` 45만 건(86%) | **미해결** — §5-2 |
| 부동소수점 결합 순서 | 같은 슬롯인데 시각이 미세하게 달라 큐 동점 처리가 안 먹음 | `(frame*60 + slotSec) - epochBase` 로 통일 |
| `LIKE '%/RUN_%'` | 인덱스를 못 타 200만 행 full scan (36분) | src_file 목록을 먼저 뽑아 `= ANY()` |
| **ASM 이 AIS 의 VSI 를 밀어낸다** | AIS 짝의 47.8%(279,818행)가 남의 RSSI·슬롯을 물음. 행 수는 맞다 | 시퀀스는 **수신기가 올려 보내는 순서**다 — `!AIVDM` 과 `!ABADM` 을 한 큐로 짝짓는다 |
| **ASM Message ID 를 6비트로 읽음** | AIS 는 6비트지만 ASM 은 **4비트** — 값이 4배로 틀어져 "미지원 msg_type" 으로 버려진다 | `(sixbit >> 2) & 0xF` |
| **Data count 가 문장 길이를 그대로 선언** | Msg 1·3 체인 8,733행 전부 헤더 96~144비트만큼 과다. Msg 20 과 같은 종류 | 문장 길이(`capacity`)와 데이터 비트(`dataBits`)를 나눈다 |
| **주입만 하고 방출은 규격 안** | OVERSIZE·BUDGET 검출 0% — 라벨 1,550건이 원리적으로 안 잡히는 양성 | 라벨은 배정이 아니라 **실제 방출한 행동**에서 계산한다 (3ad21b8) |
| **위반 체인이 이웃 규칙을 오염** | 감긴 Block ID·금지대역 si 가 MISMATCH·INTRUSION 을 헛짚게 함 (정밀 75→6%) | 수신기가 못 쓰는 것은 규칙도 안 쓴다 — 깨진 체인 제외·유효 si 만 예고로 (06f96ab) |
| **부모 원문 DELETE 가 안 끝남** | FK 검사가 행마다 자식 24개를 풀스캔 — 15분+ | 자식에 `source_id` 인덱스 (있으면 139초) |

**`pandas` merge 의 Arrow 문자열**도 한 번 물었다 — parquet 에서 온 문자열은
`ArrowStringArray` 라 같은 값이어도 조용히 일부만 붙는다. `_norm_key()` 로 캐스팅한다.

---

## ⑤ 결정된 것 · 미결

### 결정 (인터뷰로 확정, 뒤집지 말 것)

1. **라벨러는 룰베이스.** 정답지는 ML 라벨이 아니라 룰베이스 채점용 답안지다 —
   실측에 옮겼을 때 학습과 운영이 같은 형태여야 하기 때문
2. 룰베이스는 **20개 기준 전부**. 검출률이 100% 가 아니라 잔차가 남고, 그 잔차가
   ML 이 미분류를 집는지 채점할 무대
3. 적재는 **TXT → 기존 로더 → 새 DB**. gateway/kafka 우회
4. **정답지는 DB 에 넣지 않는다** — 룰베이스가 feature 로 읽으면 그 순간 누설
5. ASM 은 **Msg 1·3·5·7**. 0·2·4·6 은 comm state 가 없어 위반을 못 만든다
6. ASM 에도 **VSI 를 붙인다** (실측 ASM 이 없어 우리가 정한다)
7. ASM 위배 기준 **6종**. 3중 공지·채널 일관성·후보 8개 미만은 뺐다 — 유실과
   구분이 안 되거나 관측자가 원리적으로 알 수 없다
8. **동결본 3개는 읽기만.** 적재기는 사본을 떠서 고친다

### 미결 — 다음 주 논의

| # | 무엇 | 왜 중요한가 |
|---|---|---|
| 1 | **룰베이스가 못 잡는 다섯** (RESULTS §8-1) | 라벨러가 0건이면 그만큼이 잘못된 음성 라벨. Java 채점기는 91~100% 를 보고했다 — 둘 중 하나가 틀렸다 |
| 2 | 생성기 Msg 20 수정 (§8-2) | `FATDMA_INTRUSION` 45만 건의 원인 |
| 3 | 정밀도 낮은 threat 규칙 넷을 라벨로 쓸 것인가 (§8-3) | 그대로 쓰면 잘못된 양성 |
| 4 | MMSI 겹침 89% · DB 규모 (§8-5) | ML 이 특정 배를 외울 여지 / 20벌이면 6GB |
| 5 | ASM `SLOT_INTRUSION_AIS` 의 이름 | ASM1/ASM2 는 AIS 와 다른 주파수라 물리적 "침범" 이 아니다. 규격이 금지한 것은 **선택 규칙 위반** — 문서 서술과 규칙 구현이 이 이름을 따라간다 |
| 6 | ASM 규칙이 `data_count` 를 볼 것인가 | 이제 선언과 실제가 맞으므로 "선언 ≠ 실제" 검사를 규칙으로 넣을 수 있다. 넣으면 위배 기준이 6종 → 7종이 된다 — **명세에 없는 것을 늘리는 것이라 결정이 필요하다** |
| 7 | `asm_v5` 이하를 버릴 것인가 | `out/asm_v1~v5` 는 결함 벌이다(v4 이하 Data count·v5 주입 3건). DB 에서는 뺐지만 manifest 가 남아 있어 실수로 쓸 수 있다 |
| 8 | ASM 위반의 로스터 배정 확대 | QUIET 1척·MISMATCH 3척 → MMSI 분할 뒤 valid/test 에 양성 0. ML 학습이 안 된다 (§11-5 📌) |
| 9 | 예산 위반의 라벨 동봉 방침 | 50슬롯 초과는 체인 상한 43을 물리적으로 함의해 BUDGET 체인에 OVERSIZE 라벨을 동봉했다(3ad21b8). 이 다중 라벨 방침을 유지할지 |

### 정리된 것 (이번 세션)

| 무엇 | 어떻게 |
|---|---|
| 적재기가 ASM 을 버리고 AIS 짝을 밀어냄 | 같은 seq 공간 FIFO 로 고침. verify_load 로 0건 확인 |
| 생성기 Data count 과다 선언 | `capacity` / `dataBits` 분리 + 회귀 시험 2개 |
| OVERSIZE·BUDGET·QUIET 이 관측 불가능한 라벨 | 실제 방출 + 행동 기반 라벨 (3ad21b8) → 검출 0%·0%·17% 가 100%·100%·83% 로 |
| ASM 판정 엔진·채점·ML | `engines/asm/` + run/score_asm + build_asm_ml. RESULTS §11 |

---

## ⑥ 이 프로젝트에서 반복해서 확인된 것

- **라벨 정밀도가 ML F1 을 거의 그대로 결정한다.** GHOST_FLEET 100% → F1 1.000,
  TIMEOUT_DIST_BAD 13% → F1 0.313. 모델을 손보기 전에 라벨을 본다
- **룰이 강한 코드에서 ML 은 따라가기만 한다.** ML 이 이긴 곳은 룰이 50.9% 밖에
  못 잡던 `SLOT_RESELECT_OUT_OF_SI` 하나뿐이었다
- **분류기가 못 하는 일을 게이트+군집화가 했다.** 분류기는 룰 라벨을 배우지만,
  거리 게이트는 라벨 없이 "정상에서 얼마나 먼가" 만 본다
- **결함은 대개 조용하다.** 행 수가 맞고 오류도 안 난다. 그래서 검사기가 먼저다
