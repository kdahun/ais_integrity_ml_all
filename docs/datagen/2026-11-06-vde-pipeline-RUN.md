# VDE-TER 파이프라인 — 직접 다시 돌리는 순서 (Windows, 2026-11-06 A7)

저장소 뿌리(`ais_integrity_ml_all`)에서 PowerShell 로. 접속정보는 `.env.local` 하나(비밀번호는 화면에 안 나온다).
AIS·ASM 테이블·모델·원장 기존 행은 어느 단계도 건드리지 않는다. 서버는 마지막 ⑨ 에서만 띄우고 Ctrl+C 로 내린다.

전제: 생성기가 `integrity_msg_generator/out/ds_025~033.vde.*` 를 만들어 두었다(지시서 B7). DB 에 AIS·ASM ds_025~033 은 이미 있다.

## ⓪ 시험 (DB 없이, 1 초)

```powershell
.\venv\Scripts\python.exe tests\vde\decode_check.py      # 디코더·문장·슬롯맵 = 생성기 GUI 기록 2,860패킷 100 %
.\venv\Scripts\python.exe tests\vde\rules_gui_check.py   # GUI 정상 기록에서 룰 양성 0 (RR_FLOOD 는 버튼 연타 — 참고)
```

## ① 적재 + 관문 B (벌마다 약 1~2 분)

```powershell
.\load_vde.ps1 ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033
#   다시 넣을 때:  .\load_vde.ps1 ds_025 -Force      (그 벌의 VDE 행만 지우고 다시)
```

`vde_messages`(site 1 수신 패킷 — 문장 원문 + 디코드 열) · `vde_shore_txlog` · `vde_shore_txlog_gaps` 에 넣고,
정답지는 `output\datagen\truth_vde\<벌>.parquet` 으로 뺀다. 관문 B = DB 행과 정답지 수신 행이 키
(mmsi · frame · vsi_slot · leg) 100 % 일치 + 메시지 종류·수신 국·Link ID·RSSI·SNR 일치 + CRC 전부 통과.

## ② RSSI 문턱 (학습 8벌만 본다)

```powershell
.\venv\Scripts\python.exe scripts\datagen\vde_rssi_thr.py      # → output\datagen\vde\rssi_thr.json
```

## ③ 룰 + 채점 (9벌)

```powershell
.\venv\Scripts\python.exe scripts\datagen\run_vde.py ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033
.\venv\Scripts\python.exe scripts\datagen\score_vde.py ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 --out output\datagen\vde\score_vde_train.json
.\venv\Scripts\python.exe scripts\datagen\score_vde.py ds_033 --out output\datagen\vde\score_vde_ds033.json
```

`output\datagen\vde\<벌>\vde_df.parquet`(행별 판정 · 종류 · 보류) · `vde_events.parquet`.

## ④ ML 표

```powershell
.\venv\Scripts\python.exe scripts\datagen\build_vde_ml.py ds_025 ds_026 ds_027 ds_028 ds_029 ds_030 ds_031 ds_032 ds_033 --merge
```

벌별 `ml_<벌>.parquet` → 학습 `ml_table_train.parquet`(무리 A·S) · 평가 `ml_table_eval.parquet`(무리 B·F·S).

## ⑤ 조정 — 가족 4겹 OOF (학습 8벌만)

```powershell
$P = '.\venv\Scripts\python.exe'
& $P scripts\datagen\vde_ml.py cv --what rule --tag rule
& $P scripts\datagen\vde_ml.py cv --what xgb --tag base
& $P scripts\datagen\vde_ml.py cv --what xgb --tag d4m5 --max-depth 4 --min-child-weight 5
& $P scripts\datagen\vde_ml.py cv --what xgb --tag spw50 --spw cap:50
& $P scripts\datagen\vde_ml.py cv --what xgb --tag r400e05 --rounds 400 --eta 0.05
& $P scripts\datagen\vde_ml.py cv --what xgb --tag d6m3 --min-child-weight 3
& $P scripts\datagen\vde_ml.py cv --what knn --tag cos --metric cosine
& $P scripts\datagen\vde_ml.py cv --what knn --tag cos_cg --metric cosine --code-gate
& $P scripts\datagen\vde_ml.py cv --what xgb --tag base_noid --drop-identity     # ID 외우기 점검(채택 후보 아님)
& $P scripts\datagen\vde_ml.py pick                                            # → output\datagen\vde\cv\chosen.json
```

## ⑥ 최종 학습 → ⑦ 평가 1회 채점

```powershell
& $P scripts\datagen\vde_ml.py final        # 전 학습 가족으로 G·R × XGB·kNN → pred_eval.parquet
& $P scripts\datagen\vde_ml.py score        # ds_033 VDE 층 — 원장 eval_scoring_log.jsonl 에 scope=VDE 1행
```

⚠ `score` 는 **한 번만**. 원장에 `eval_truth=ds_033, scope=VDE` 행이 이미 있으면 거부한다. 다시 해야 하면
`--rescore-note "사유"`(사유가 원장에 남는다). 조정은 ⑤ 의 OOF 로만 — 평가 벌 숫자를 보고 고치지 말 것.

## ⑧ 엑셀 (코드 한눈에 + VDE)

```powershell
& $P scripts\datagen\export_ml_inputs_xlsx.py --vde --out output\datagen\ml_inputs_review_20261107_vde.xlsx
```

기존 엑셀 파일은 덮어쓰지 않는다(새 파일).

## ⑨ 콘솔에서 보기 (:8765)

```powershell
.\run_console.ps1          # 브라우저 http://127.0.0.1:8765  → 📊 모델 성능(맨 아래 VDE 블록) · 📡 VDE 판정
# 다 보면 Ctrl+C 로 내린다
node tests\datagen_view\vde_render_check.js http://127.0.0.1:8765    # (서버 떠 있을 때) VDE 화면 렌더 검사
```
