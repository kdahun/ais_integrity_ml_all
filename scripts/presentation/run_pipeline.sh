#!/bin/sh
# ML 파이프라인 전량 재실행 — 룰 판정부터 차트까지 한 줄로.
#
# 왜 한 스크립트인가: 단계마다 산출물이 다음 단계의 입력이라, 하나만 다시 돌리면
# 범위가 어긋난다(실제로 events 는 한 벌, threat 은 두 벌이라 위배율이 104% 가
# 나온 적이 있다). 순서를 코드로 고정한다.
set -e
cd "$(dirname "$0")/../.."
PY=./venv/bin/python
: "${AIS_DB_NAME:=ais_datagen_s1}"
export AIS_DB_NAME
LOG=${LOG:-output/발표/pipeline.log}
mkdir -p "$(dirname "$LOG")"

step() { printf '\n\033[1m▶ %s\033[0m  %s\n' "$1" "$(date +%H:%M:%S)"; }

step "① 룰베이스 판정";      $PY scripts/datagen/run_rules.py
step "② 위협 엔진 판정";      $PY scripts/datagen/run_threat.py
step "③ ASM 판정";           $PY scripts/datagen/run_asm.py
# 채점은 <b>DB 에 적재된 벌 전부</b>를 대조해야 한다. 한 벌만 주면 나머지 벌의
# 정상 판정이 통째로 오탐으로 잡힌다 — 실제로 fix_v5 만 줬을 때 유령 선단
# 정밀도가 100% → 42% 로, 위치 위조가 11.8% → 5.9% 로 떨어졌다.
: "${RUNS:=fix_v5 asm_v6}"
step "④ 채점 (룰·위협·ASM) — 벌: $RUNS"
  $PY scripts/datagen/score_rules.py  --runs $RUNS || true
  $PY scripts/datagen/score_threat.py --runs $RUNS || true
  $PY scripts/datagen/score_asm.py    --runs $RUNS
step "⑤ ML 표 (AIS·ASM)"
  $PY scripts/datagen/build_ml_table.py
  $PY scripts/datagen/build_asm_ml.py
step "⑥ 학습"
  $PY scripts/datagen/train_ml.py
  $PY scripts/datagen/train_ml.py --table output/datagen/asm_ml_table.parquet \
      --prefix asm_ --min-pos 50
step "⑦ 평가"
  $PY scripts/datagen/eval_ml.py
  $PY scripts/datagen/eval_ml.py --table output/datagen/asm_ml_table.parquet --prefix asm_
step "⑧ 실해역 적용";        $PY scripts/datagen/apply_real.py
step "⑨ 미분류 군집";        $PY scripts/datagen/unknown_cluster.py
step "⑩ 차트 생성";          $PY scripts/presentation/make_charts.py
step "완료"
