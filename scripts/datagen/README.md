# 생성 데이터 → DB 적재

생성기(`integrity_msg_generator_datagen`)가 만든 데이터를 **새 DB**(`ais_datagen_db`)에
넣는다. 설계 정본은 [`docs/datagen/DESIGN.md`](../../docs/datagen/DESIGN.md).

## 한 줄로

```bash
scripts/datagen/collect.sh 5 ds 900000     # 5벌 생성 → 검증 → 적재 → 대조
```

벌마다 일곱 단계다. 하나라도 실패하면 그 자리에서 멈춘다.

```
next_epoch.py   DB 의 마지막 시각 + 하루 → EPOCH_BASE
  ↓
생성기 roster → generate
  ↓
verify.py       (생성기 저장소) 산출물 7항목
  ↓
to_txt.py       manifest → 실해역 형식 TXT
  ↓
load_ais_raw.py 누적 적재
  ↓
verify_load.py  DB 행 ↔ 정답지 대조
  ↓
정리            TXT·산출물 삭제 (KEEP=1 이면 남긴다)
```

## 파일

| | |
|---|---|
| `collect.sh` | 위 일곱 단계를 벌 단위로 반복 |
| `to_txt.py` | manifest → TXT. `received:true` 만, KST 시각, VDO 포함, 정답지는 제외 |
| `next_epoch.py` | DB·`out/` 의 마지막 시각을 읽어 다음 기점을 찍는다 |
| `verify_load.py` | DB 행을 정답지와 하나씩 대조. `src_file` 로 벌 범위를 자른다 |
| `loaded.py` | 이 RUN_ID 가 이미 DB 에 있는가 (중복 적재 방지) |
| `dbconf.py` | 접속정보 한 곳. 실해역 DB 이름은 거부한다 |
| `load_ais_raw.py`·`parse_by_type.py`·`rx_sites.py`·`schema.py` | 동결본 `ais_real_analysis` 적재기의 **사본**. 아래 수정을 얹었다 |

## 동결본 적재기에서 바꾼 것

원본은 `~/dev/ais_real_analysis/ais_msg_parsing/db/` — **수정 금지 동결본**이라 사본을 뜬다.

| 무엇 | 왜 |
|---|---|
| `!AIVDO` 분기 추가 | 원본은 버렸다. VDO 유무가 해안국 사칭 판정의 직접 증거다 |
| `ais_messages.sentence_type` 컬럼 | VDM/VDO 를 인덱스로 가르기 위해 |
| `ais_msg_16`·`22`·`23` 스키마 | 원본에 없다. 생성 데이터는 위협 1(비인가 제어)을 만들려고 이 셋을 쏜다 |
| `v_vsi` 뷰를 `TYPE_SCHEMAS` 에서 조립 | 타입을 추가하면 뷰가 자동으로 따라온다 |
| 경로·DB 를 인자·환경변수로 | 원본은 저장소 안 고정 경로를 봤다 |
| 실해역 DB 이름 거부 | `ais_analysis_db` 에 섞이면 되돌릴 수 없다 |

`ais_fsr` 는 **빈 테이블로 만든다.** 생성기에 `$AIFSR` 이 없어 넣을 데이터는 없지만,
룰베이스의 캐시 지문 SQL 이 `count(*) FROM ais_fsr` 을 불러 테이블 자체는 있어야 한다.

## DB 접속

`dbconf.py`(→ `src/aisint/dbenv.py`)가 정한다 — 저장소 뿌리 `.env.local` 의
`AIS_DB_HOST`/`PORT`/`USER`/`PASSWORD`/`NAME` (README "설정"). 외부 secrets.toml 은 보지 않는다.

**생성 데이터 DB 이름(`AIS_DB_NAME`)에 실측 이름(`ais_analysis_db`)이 오면 거부한다** — 생성 데이터가
실측에 섞이면 되돌릴 수 없다. 비면 `ais_datagen_db`. 실측 DB 는 `AIS_REAL_DB_NAME` 으로 따로 둔다.
