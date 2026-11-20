# ASM 7코드 재학습 — 직접 다시 돌리는 순서 (Windows, 2026-11-18 A8)

저장소 뿌리(`ais_integrity_ml_all`)에서 PowerShell 로. 접속정보는 `.env.local` 하나(비밀번호는 화면에 안 나온다).
DB 에는 **아무것도 쓰지 않는다**(읽기만). 산출은 전부 새 폴더 `output\datagen\asm\` — 기존 `asm_df.parquet`·
`score_asm_ds00*.json`·`asm_ml_table*`·AIS·VDE 산출물은 어느 단계도 건드리지 않는다. 서버는 마지막 ⑦ 에서만 띄운다.

전제: DB `ais_datagen_s1` 에 ds_025~033 의 AIS·ASM 이 적재돼 있다(이미 됨). 정답지 `output\datagen\truth\ds_0NN.parquet`
(`link == "ASM"` 행)도 이미 있다. 룰 엔진은 2026-11-18 QUIET_TIME_BAD 부하 정의 수정판(`src\aisint\engines\asm\rules.py`).

```powershell
$P = '.\venv\Scripts\python.exe'
```

## ① 룰 판정 — 9벌 (DB 한 번 읽기, 약 15~20 분)

```powershell
& $P scripts\datagen\run_asm.py --runs ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033 --out-dir output\datagen\asm
```

→ `output\datagen\asm\asm_df_<벌>.parquet`(행별 7코드 판정) · `asm_events_<벌>.parquet`.
ASM 행은 `asm_messages.src_file` 로 그 벌 것만 고른다. AIS 위치 표·AIS 슬롯맵은 선택 벌 범위 ±1 시간의 `recv_time` 창으로만
읽는다(엔진 조회와 같은 열·같은 시각 식·같은 메시지, 분기마다 창 조건만 더함) — 엔진 조회 그대로(창 없이 전 테이블, 1~2 시간 이상)는
`--full-scan`. 판정은 벌 하루 창(KST 09:00 ~ 다음 날 09:00)으로 잘라 한다. `--runs` 없이 돌리면 예전 그대로(`asm_df.parquet` 한 장).

QUIET 수정이 다른 6코드를 안 바꿨는지(수정 전 산출은 `output\datagen\asm\pre_quietfix\` 에 보관):

```powershell
& $P scripts\datagen\asm_rule_diff.py      # QUIET 외 6코드 바뀐 행 0 · 메타 일치여야 종료코드 0 → rule_diff_quietfix.json
```

## ② 룰 채점 — 9벌 각각

```powershell
& $P scripts\datagen\asm_ml.py rule          # → output\datagen\asm\score_asm_rule.json
```

site 1 행(학습·평가 표와 같은 모집단)이 정식, 전 수신소는 참고. 학습 8벌 합계도 나온다.

## ③ ML 표 — 증거 캐시 → 벌마다(site 1 만) → 병합

```powershell
& $P scripts\datagen\asm_ais_evidence.py     # AIS 점유 칸·site 1 AIS 세기(창만, 수 분) → output\datagen\asm\_ais_slots|_ais_rssi.parquet
foreach ($d in 'ds_025','ds_026','ds_027','ds_028','ds_029','ds_030','ds_031','ds_032','ds_033') {
  & $P scripts\datagen\build_asm_ml.py --dataset $d --evidence   # → output\datagen\asm\asm_ml_<벌>.parquet
}
& $P scripts\datagen\asm_ml.py merge         # → ml_table_train.parquet(무리 A·S) · ml_table_eval.parquet(ds_033, 무리 B·F·S)
```

무리는 `output\datagen\ship_groups.json` 을 읽기만 한다. 같은 가족이 학습·평가 양쪽에 있거나 금지 feature 가 있으면 `merge` 가 멈춘다.

## ④ 조정 — 가족 4겹 OOF (학습 8벌만, 평가 벌은 안 본다)

```powershell
& $P scripts\datagen\asm_ml.py cv --what rule --tag rule
& $P scripts\datagen\asm_ml.py cv --what xgb --tag base
& $P scripts\datagen\asm_ml.py cv --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
& $P scripts\datagen\asm_ml.py cv --what xgb --tag spw50 --spw cap:50
& $P scripts\datagen\asm_ml.py cv --what xgb --tag r400e05 --rounds 400 --eta 0.05
& $P scripts\datagen\asm_ml.py cv --what xgb --tag d6m3 --min-child-weight 3
& $P scripts\datagen\asm_ml.py cv --what knn --tag cos --metric cosine
& $P scripts\datagen\asm_ml.py cv --what knn --tag cos_cg --metric cosine --code-gate
& $P scripts\datagen\asm_ml.py pick          # → output\datagen\asm\cv\chosen.json (버전×모델별 평균 OOF F1 최대)
```

## ⑤ 최종 학습 → ⑥ 평가 1회 채점

```powershell
& $P scripts\datagen\asm_ml.py final         # 전 학습 가족으로 G·R × XGB·kNN → pred_eval.parquet · models\
& $P scripts\datagen\asm_ml.py score         # ds_033 ASM 층 — 원장 eval_scoring_log.jsonl 에 scope=ASM 1행
```

⚠ `score` 는 **한 번만**. 원장에 `eval_truth=ds_033, scope=ASM` 행이 있으면 거부한다. 다시 해야 하면
`--rescore-note "사유"`(사유가 원장에 남는다). 조정은 ④ 의 OOF 로만 — 평가 벌 숫자를 보고 고치지 말 것.

## ⑦ 콘솔에서 보기

```powershell
.\run_console.ps1          # http://127.0.0.1:8765 → 📊 모델 성능 「코드별 지표」(메시지 열 AIS/ASM/VDE) · 📶 ASM 판정
# 이미 8765 가 떠 있으면 한 번 내렸다(Ctrl+C) 다시 띄워야 새 API(/api/layer_compare·/api/asm_rows)가 붙는다.
node tests\datagen_view\asm_render_check.js http://127.0.0.1:8765     # 통합 표·ASM 목록 렌더 검사(서버 떠 있을 때)
node tests\datagen_view\compare_render_check.js http://127.0.0.1:8765 # 기존 📊 검사
node tests\datagen_view\vde_render_check.js http://127.0.0.1:8765     # 기존 VDE 검사
```
