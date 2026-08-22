#!/bin/sh
#
# 생성 → 검증 → TXT → DB 적재를 벌 단위로 반복한다.
#
#   scripts/datagen/collect.sh 5              ds_001 … ds_005 (시드 자동)
#   scripts/datagen/collect.sh 5 train 9000   train_001 …, 시드 9000부터 (재현 가능)
#   KEEP=1 scripts/datagen/collect.sh 3       적재 후 TXT·manifest 를 지우지 않는다
#
# 벌마다 하는 일
#   ① next_epoch.py 로 DB 의 마지막 시각을 읽어 그보다 하루 뒤를 기점으로 잡는다
#      — out/ 을 비워도 DB 에 있는 날짜와 겹치지 않는다
#   ② 생성기 roster → generate (시드가 다르면 선박·항적·유실·슬롯이 전부 달라진다)
#   ③ verify.py — 통과하지 못하면 그 자리에서 멈춘다. 적재 후에는 못 잡는 결함들이다
#   ④ to_txt.py → 실해역 형식 TXT
#   ⑤ load_ais_raw.py — 누적 적재(--rebuild 없음). src_file 이 달라 그냥 쌓인다
#   ⑥ verify_load.py — DB 행을 정답지와 대조
#   ⑦ TXT·산출물 정리 (KEEP=1 이면 남긴다)
#
# DB 접속정보는 scripts/datagen/dbconf.py 가 정한다 — 환경변수 우선, 없으면
# 동결본의 secrets.toml. dbname 은 항상 ais_datagen_db(실측 DB 는 거부).
set -e
cd "$(dirname "$0")/../.."                       # ais_integrity 루트

COUNT="${1:-1}"
PREFIX="${2:-ds}"
BASE_SEED="${3:-}"

GEN="${AISINT_GENERATOR:-$HOME/dev/integrity_msg_generator_datagen}"
ROOT="$PWD"
PY="$ROOT/venv/bin/python"
DATA_DIR="$PWD/data/datagen"
: "${JAVA_HOME:=$HOME/.sdkman/candidates/java/current}"
export JAVA_HOME

[ -d "$GEN" ] || { echo "생성기 저장소가 없다: $GEN"; exit 1; }

printf '\n\033[1m▶ %s벌 생성 → 적재 (이름 %s_NNN)\033[0m\n' "$COUNT" "$PREFIX"

i=1
while [ "$i" -le "$COUNT" ]; do
    id=$(printf '%s_%03d' "$PREFIX" "$i")
    [ -n "$BASE_SEED" ] && seed=$((BASE_SEED + i - 1)) || seed=$((RANDOM * 32768 + RANDOM))

    # 이미 DB 에 들어간 벌은 건너뛴다. 중간에 멈춘 뒤 다시 돌려도 중복 적재가 안 된다.
    if $PY scripts/datagen/loaded.py "$id" >/dev/null 2>&1; then
        printf '\n\033[33m── %s  이미 DB 에 있다 — 건너뛴다\033[0m\n' "$id"
        i=$((i + 1)); continue
    fi

    epoch=$($PY scripts/datagen/next_epoch.py)
    printf '\n\033[1m── %s\033[0m  시드 %s · 기점 %s\n' "$id" "$seed" "$epoch"

    ( cd "$GEN" && RUN_ID="$id" SEED="$seed" sh ./run.sh roster >/dev/null 2>&1 \
                && RUN_ID="$id" SEED="$seed" EPOCH_BASE="$epoch" sh ./run.sh generate >/dev/null 2>&1 )

    ( cd "$GEN" && ./verify.py "$id" ) || { echo "검증 실패 — 여기서 멈춘다"; exit 1; }

    $PY scripts/datagen/to_txt.py "$id"
    ( cd scripts/datagen && "$ROOT/venv/bin/python" load_ais_raw.py \
        --data-dir "$DATA_DIR" | tail -6 )
    $PY scripts/datagen/verify_load.py "$id"

    if [ -z "$KEEP" ]; then
        rm -f "$DATA_DIR"/*/"${id}"_*.txt
        rm -f "$GEN/out/$id".nmea "$GEN/out/$id".manifest.jsonl.gz \
              "$GEN/out/$id".manifest.jsonl "$GEN/out/$id".roster.jsonl "$GEN/out/$id".seed
        printf '  정리: TXT·산출물 삭제 (KEEP=1 이면 남긴다)\n'
    fi

    i=$((i + 1))
done

printf '\n\033[1m\033[32m▶ 완료\033[0m\n'
$PY - <<'PYEOF'
import sys
sys.path.insert(0, "scripts/datagen")
import psycopg2, dbconf
c = psycopg2.connect(**dbconf.dsn())
with c.cursor() as cur:
    cur.execute("SELECT count(*), count(DISTINCT src_file), min(recv_time), max(recv_time) "
                "FROM ais_messages")
    n, f, t0, t1 = cur.fetchone()
    cur.execute("SELECT pg_size_pretty(pg_database_size(current_database()))")
    print(f"  DB {dbconf.dsn()['dbname']}  {n:,}행 / 파일 {f}개 / {cur.fetchone()[0]}")
    print(f"  기간 {t0} ~ {t1} (KST)")
c.close()
PYEOF
