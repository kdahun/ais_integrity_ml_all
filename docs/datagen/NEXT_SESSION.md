# 다음 세션 인수인계 — 생성데이터 파이프라인 · ASM

> 작성 2026-08-24 · 갱신 2026-08-24(적재기 ASM 분기 완료).
> **이 문서만 읽으면 바로 이어갈 수 있게** 정리했다.
> 순서: ① 지금 상태 → ② 바로 이어갈 곳 → ③ 명령 지도 → ④ 함정 → ⑤ 결정된 것·미결

배경과 근거는 [`DESIGN.md`](DESIGN.md)(설계 정본) · [`RESULTS.md`](RESULTS.md)(측정값).
ASM 표준 근거는 Obsidian `해양/정리/구현/MITDMA 구현 설계.md` — 조항까지 추적돼 있다.

---

## ① 지금 상태

두 저장소가 각자 브랜치에 있다. **아직 main 에 안 올렸다.**

| 저장소 | 브랜치 | HEAD |
|---|---|---|
| `~/dev/ais_integrity` | `docs/datagen-pipeline` | 적재기 ASM 분기 4커밋 |
| `~/dev/integrity_msg_generator_datagen` | `feat/data-gen` | `61a7dce` (Data count 수정) |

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

## ② 바로 이어갈 곳 — threat 엔진에 ASM 규칙 6종

**적재기 ASM 분기는 끝났다.** 아래 ③·④ 가 남은 것이다.

```
③ threat 엔진에 ASM 규칙 6종   engines/threat/ 에 asm_rules.py 를 더한다
④ 채점 → 라벨 → ML             기존 score_threat.py · build_ml_table.py 를 확장
```

ASM 규칙은 **AIS 보다 라벨이 정확할 것**이다. 예고(comm state)와 실제(VSI 슬롯)를
대조하는 구조라 추정이 아니라 뺄셈이다. AIS 에서 ML F1 이 낮았던 이유가 라벨 정밀도
(3~33%)였으므로, ASM 은 90% 목표가 오히려 쉽다 — 근거는 RESULTS.md §5.

### 규칙이 읽을 것 — DB 에 이미 다 있다

| 테이블 | 무엇 |
|---|---|
| `asm_messages` | 원문 층. `!ABADM` + 짝지은 `$AIVSI` + `link` + `sentence_type='ADM'` + site + src_file |
| `asm_msg_1` · `_3` | 체인. `comm_state`(38비트 날것) + `tbc`·`block_id`·`si1~3`·`ns1~3` + `data_count` + `asm_id` |
| `asm_msg_5` | ACK. `dest_mmsi` · `ack_mask`(**1 = 실패**) · `channel_quality` |
| `asm_msg_7` | ASM FATDMA 선언. `offset1~4`·`number`·`timeout`·`increment` |

**누적 참조 해석은 적재기가 하지 않는다.** SI2 의 기준은 SI1 이 가리킨 자리다
(`MitdmaCommState.resolve()` 와 같은 계산) — 이걸 규칙 쪽에서 한다. AIS 에서
`slot_timeout`·`sub_message` 를 날것으로만 두는 것과 같은 이유다.

예고 슬롯 = `resolve(vsi_slot)`, 실제 = 다음 블록의 `vsi_slot`. 둘의 차가 곧
`ASM_PREDICT_MISMATCH` 다. 정답지 parquet 의 `asm_announced_slot` 이 채점 기준.

### 완료 — 적재기 ASM 분기 (2026-08-24 오후)

`scripts/datagen/` 네 파일 + 생성기 결함 1건.

```
load_ais_raw.py   !ABADM 분기. AIVDM 과 같은 seq 공간에서 FIFO 짝짓기
schema.py         asm_messages 원문 층 · SELECT_LOADED_FILES 를 두 층 합집합으로
parse_by_type.py  asm_msg_1·3·5·7. pyais 가 모르는 형식이라 비트를 직접 센다
to_txt.py         정답지 parquet 에 asm_* 6열 + link. VDM≠VSI 헛경고 제거
AsmTraffic.java   Data count 과다 선언 수정 (§4 함정표)
```

고치기 전 상태가 이랬다 — **AIS 짝의 47.8%(279,818행)가 남의 VSI 를 물고 있었다.**
`!ABADM` 뒤의 `$AIVSI` 를 AIS 큐가 먹어서다. 행 수는 맞아 조용히 지나간다.

```
asm_v5 · ais_datagen_s1 적재 645,612행 + ASM 8,985행 · 파싱 실패 0
verify_load  AIS 537,771 · ASM 8,985  전부 정답지와 일치
             comm state 38비트 · 상대 MMSI 까지 어긋남 0
```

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
| `ais_datagen_s1` | **2벌 · 1,289,743행** (`fix_v5` + `asm_v5`) | **실행용.** 룰엔진이 200만 행에서 스왑을 친다 — 아직 여유가 있다 |

`asm_v5` 는 2020-02-26~27, `fix_v5` 는 02-12~13 이라 날짜가 겹치지 않는다. ASM 원문은
`asm_messages`(8,985행) + `asm_msg_1·3·5·7` 에 따로 들어가 있다.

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
| 7 | `asm_v4` 이하를 버릴 것인가 | `out/asm_v1~v4` 는 Data count 결함이 있는 데이터다. 남겨 두면 나중에 실수로 쓴다 |

### 정리된 것 (이번 세션)

| 무엇 | 어떻게 |
|---|---|
| 적재기가 ASM 을 버리고 AIS 짝을 밀어냄 | 같은 seq 공간 FIFO 로 고침. verify_load 로 0건 확인 |
| 생성기 Data count 과다 선언 | `capacity` / `dataBits` 분리 + 회귀 시험 2개 |

---

## ⑥ 이 프로젝트에서 반복해서 확인된 것

- **라벨 정밀도가 ML F1 을 거의 그대로 결정한다.** GHOST_FLEET 100% → F1 1.000,
  TIMEOUT_DIST_BAD 13% → F1 0.313. 모델을 손보기 전에 라벨을 본다
- **룰이 강한 코드에서 ML 은 따라가기만 한다.** ML 이 이긴 곳은 룰이 50.9% 밖에
  못 잡던 `SLOT_RESELECT_OUT_OF_SI` 하나뿐이었다
- **분류기가 못 하는 일을 게이트+군집화가 했다.** 분류기는 룰 라벨을 배우지만,
  거리 게이트는 라벨 없이 "정상에서 얼마나 먼가" 만 본다
- **결함은 대개 조용하다.** 행 수가 맞고 오류도 안 난다. 그래서 검사기가 먼저다
