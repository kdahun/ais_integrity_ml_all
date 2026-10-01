# ais_integrity 작업 규칙

AIS/VDES 무결성 **통합 저장소**. 판정 엔진 셋(규칙 29개 · XGBoost 코드별 9종 ·
kNN 적응형 루프)과 화면 셋이 한 venv 에서 돈다. 2026-08-20 에 세 저장소
(`ais_real_analysis` · `ais_integrity_ml` · `ais_integrity_loop`)를 합쳐 만들었다.

**세션 시작 시 `README.md` → `docs/knn/NEXT_SESSION.md` 순으로 읽을 것.**
사용자는 ML 초심자 — 설명은 쉽게, 목적부터.

## 사용자 작업 방식 (중요)

- 사용자는 **직접 실행하며 배우기를 원한다.** 학습·채점·서버 실행을 대신
  돌리기 전에 "제가 돌릴까요, 직접 하시겠어요?"를 확인하라. 설명 먼저,
  실행은 그다음.
- 백그라운드에 뭘 남겼으면 **반드시 알려라** — "몰래 돌아가는 것"에 민감하다.
  `./run.sh` 는 Ctrl+C 로 자기가 띄운 것을 전부 내린다.

## 불변 규칙

- **분할은 MMSI 단위** — 같은 배가 train/test 에 동시에 있으면 안 된다.
  승격 신규 카테고리의 참조/검증 분할도 MMSI 단위 (단일 MMSI 는 폴백+경고).
- **hold 행은 해당 규칙군 코드의 학습·평가에서 제외** (행 전체 제외 금지).
- **test 는 채점 원장**(`output/knn/test_eval_log.jsonl`) — 재채점 경고를
  무시하지 말 것. 보고용 최종 수치는 자연분포 full test 기준.
- **feature 금지**: mmsi 자체, 규칙엔진 판정값(`ri_reason`·`actual_gap`·
  `is_violation`·`chain_kind` 등). `dt_next` 계열 전방 feature 는 "판정 지연
  (B팔)"로 합법 — 단 이는 실시간 즉시 판정이 아니라 후행 증거 도착 후
  확정임을 문서·발표에 정확히 쓸 것.
- **시선 방향 A/B 채택은 보류** (2026-08-18 사용자 결정). 그전까지 전 코드 B팔.
- **동결본 3개는 수정 금지.** `~/dev/ais_integrity_loop`,
  `~/dev/ais_integrity_ml`, `~/dev/ais_real_analysis` 는 골든 테스트의
  기준선이다. 읽기만 한다.

## 구조 원칙

- **`contract.py` 가 중심이다.** 위배 기준 §3 이 요구하는 넷(확률·임계 초과·
  등급·Unknown 비율)을 못 박은 곳. 엔진을 추가하거나 바꿀 때 여기부터 본다.
- **엔진 본체는 건드리지 않는다.** 계약 변환은 전부 `engines/*/adapter.py`.
  이 원칙을 깨면 v8 재현 보장이 사라진다.
- **새 탐지기는 `engines.register()` 로 꽂는다.** 위협 1~4(제어·DOS·스푸핑·
  간섭)가 붙을 자리. 계약만 지키면 위험군 층과 화면은 손댈 필요가 없다.
- `core/` 를 고치면 세 엔진에 동시에 영향이 간다. 고친 뒤 골든 테스트 필수.

## 위험군 (G1181)

현행 명세는 Notion `(무결성) / ML 분석2 / 위배 기준` — 위협 5종 + 영향등급
H/M/L 이다. 코드로 옮긴 것이 `src/aisint/risk/threats.py`.

⚠ 같은 워크스페이스의 `ML 설계 검증 / 탐지 기준 카탈로그`(2026-08-11)에 있는
**A/B/C/D 군 + Tier 1/2/3 은 폐기된 구버전**이다. 검색이 그쪽을 먼저 띄우니
주의할 것.

현재 9코드는 전부 **위협 5번(오작동 장비·잘못된 설정, 영향 Low)** 하나에
속한다. `risk/score.py` 의 §3 증거량·§4 승격 규칙은 **명세만 있고 구현이
없다** — θ 캘리브레이션과 등급 재보정이 먼저다.

## 실행 환경·명령 지도

전체 명령은 `README.md` 참조. 자주 쓰는 것만:

```bash
./run.sh                                        # 세 화면 (8765·8501·8502)
./venv/bin/python scripts/knn/run_train.py      # 재학습 → 버전 +1
./venv/bin/python scripts/knn/run_test_eval.py  # test 채점 (원장 기록)
./venv/bin/python tests/golden/golden_check.py  # 동결본과 v8 판정 비교
```

Python 3.12 venv (pyenv shim 말고 `~/.pyenv/versions/3.12.13/bin/python3.12`).
DB 접속정보·PC 별 경로는 저장소 뿌리 `.env.local` 하나(견본 `.env.example`, git 제외) — 읽는 곳은
`src/aisint/dbenv.py`. 외부 폴더 파일·절대경로를 새로 끌어오지 말 것(README "설정").

## 문서 지도

- **생성데이터 트랙: `docs/datagen/NEXT_SESSION.md` 를 먼저 읽을 것** (설계 `DESIGN.md`,
  측정값 `RESULTS.md`). ASM/MITDMA 표준 근거는 Obsidian
  `해양/정리/구현/MITDMA 구현 설계.md`
- 통합 설계: `docs/ideas/2026-08-20-통합저장소-라이브러리화.md`
- kNN 트랙: `docs/knn/` (DESIGN·TASKS·NEXT_SESSION·reviews)
- XGBoost 트랙: `docs/xgb/` (ML_RATIONALE·changes·patent)
- 규칙엔진: `docs/rules/`
