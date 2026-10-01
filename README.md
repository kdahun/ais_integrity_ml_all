# ais_integrity — AIS/VDES 무결성 통합 저장소

세 저장소로 흩어져 있던 **규칙엔진 · XGBoost · kNN** 을 하나로 합친 것이다.
판정 엔진 셋과 화면 셋이 한 venv, 한 명령으로 돈다.

이전에는 이랬다 — venv 3개, 경로 하드코딩, `features.py` 같은 파일이 두 벌로
복사돼 손으로 동기화. 통합의 목적은 그걸 없애고, 앞으로 붙일 탐지기(제어·DOS·
스푸핑·간섭)가 **꽂히기만 하면 되는 자리**를 만드는 것이다.

- 설계 근거: [docs/ideas/2026-08-20-통합저장소-라이브러리화.md](docs/ideas/2026-08-20-통합저장소-라이브러리화.md)
- 원본 세 저장소는 **동결**되어 있다(수정 금지). 골든 테스트의 기준선이다.

---

## 30초 요약 — 지금 바로 화면 보기

```bash
cd ~/dev/ais_integrity && ./run.sh
```

세 화면이 함께 뜬다. 종료는 `Ctrl+C` — **백그라운드에 아무것도 남지 않는다.**

| 화면 | 주소 | 무엇 |
|---|---|---|
| 무결성 판정 콘솔 | http://localhost:8765 | kNN 판정 · Unknown 서류철 · 사람 판정 · 재학습 |
| 규칙 판정 대시보드 | http://localhost:8501 | 위배 정도 확인 · 보고주기 분석 · 결과 종합 |
| 신호·메시지 분석 | http://localhost:8502 | RSSI/SNR · 슬롯맵 · 침범 · 유실 · 품질 |

하나만 띄우려면 `./run.sh console` / `./run.sh rules` / `./run.sh signal`.

> ⚠ 규칙 판정 대시보드와 신호 분석은 **사내망 DB(192.168.50.9)** 에 붙는다.
> 외부망에서는 화면은 뜨지만 데이터가 비어 있다. 판정 콘솔은 로컬 산출물만
> 쓰므로 외부망에서도 완전히 동작한다.

---

## 처음 한 번 — 설치

Python 3.12 가 필요하다. pyenv 를 쓰고 있으므로 shim(`python3.12`)이 아니라
실제 인터프리터 경로를 쓴다.

```bash
cd ~/dev/ais_integrity
/Users/user/.pyenv/versions/3.12.13/bin/python3.12 -m venv venv
./venv/bin/pip install -r requirements.txt
```

이어서 동결본에서 산출물(모델 v8·채점 원장·parquet, 약 500MB)을 가져온다.

```bash
./venv/bin/python scripts/migrate/migrate_from_legacy.py --with-data
./venv/bin/python scripts/migrate/convert_artifacts.py
```

두 번째 명령이 왜 필요한가 — `artifacts/*.joblib` 은 피클이라 클래스가 어느
모듈에 살았는지가 파일 안에 문자열로 박혀 있다. v8 학습 당시엔
`loop.preprocess.Preprocessor` 였으므로 그대로 두면 로딩이 죽는다. 한 번
변환하면 통합본 고유 형식이 되어 그 뒤로는 필요 없다.

마지막으로 **이사가 판정을 바꾸지 않았는지** 확인한다.

```bash
./venv/bin/python tests/golden/golden_check.py
```

---

## 설정 — `.env.local` 한 파일

DB 접속정보처럼 **PC 마다 다른 값**은 저장소 뿌리의 `.env.local` 한 파일에만 둔다. 모든 파이썬 스크립트·판정
콘솔·대시보드·Windows 스크립트(`load_datagen.ps1`·`run_console.ps1` 등)가 시작할 때 이 파일을 읽는다.
다른 프로젝트 폴더의 파일(예전의 동결본 `secrets.toml`)은 보지 않는다 — 저장소만 받으면 어느 PC 에서든 돈다.

처음 한 번, 견본을 복사해 값을 채운다.

```powershell
Copy-Item .env.example .env.local      # mac: cp .env.example .env.local
```

| 이름 | 무엇 | 필수 | 비우면 |
|---|---|---|---|
| `AIS_DB_HOST` | DB 서버 주소 (Windows 작업 PC 는 `192.168.50.9`) | ✔ | 멈추고 안내 |
| `AIS_DB_PORT` | DB 포트 | | `5432` |
| `AIS_DB_USER` | DB 아이디 | ✔ | 멈추고 안내 |
| `AIS_DB_PASSWORD` | DB 비밀번호 | ✔ | 멈추고 안내 |
| `AIS_DB_NAME` | 생성 데이터 DB (ds_00x) | | `ais_datagen_db` |
| `AIS_REAL_DB_NAME` | 실해역 DB (부산 실측) | | `ais_analysis_db` |
| `PYTHONIOENCODING` | 한글 출력 (`utf-8`) | | 시스템 기본 |
| `AISINT_SEA_MASK` | ON_LAND 룰의 바다·육지 격자 | | 저장소의 `config/sea_mask.json` |
| `AISINT_GENERATOR_OUT` | 생성기 산출물 폴더 | | 형제 폴더 `../integrity_msg_generator_datagen/out` → `../integrity_msg_generator/out` |

규칙.

- **`.env.local` 은 git 에 올라가지 않는다**(`.gitignore`). 그래서 비밀번호를 여기 적는다. 견본 `.env.example` 만 올린다.
- **창에서 준 값이 이긴다.** `$env:AIS_DB_HOST='...'` 처럼 이미 설정된 환경변수와 스크립트 인자(`-DbHost` 등)는
  파일보다 우선이다. 파일은 기본값 자리다.
- **경로는 프로젝트 기준이다.** 절대경로를 코드에 박지 않는다. 경로 값에 상대경로를 적으면 저장소 뿌리 기준으로 푼다.
- **DB 가 둘이다.** 생성 데이터 스크립트는 `AIS_DB_NAME` 을 쓰고, 그 값이 실해역 이름이면 거부한다(섞이면 되돌릴 수
  없다). 실해역 kNN·규칙엔진 실해역 경로는 `AIS_REAL_DB_NAME` 을 쓴다.
- `AISINT_KNN_HOME` 은 넣지 않는다 — 판정 콘솔이 어느 kNN 산출물을 볼지는 `run_console.ps1 -KnnHome` 으로 고른다.

**값이 없거나 틀리면** 스크립트가 원인과 고칠 곳을 알려 주고 멈춘다. 비밀번호는 어떤 메시지에도 찍히지 않는다.

| 상황 | 안내 |
|---|---|
| `.env.local` 이 없음 | 어디에 만들지와 `Copy-Item .env.example .env.local` |
| 필수 값이 비었음 | 비어 있는 이름 목록 (예: `AIS_DB_PASSWORD`) |
| 아이디·비밀번호 틀림 | `AIS_DB_USER`·`AIS_DB_PASSWORD` 확인. 주소가 localhost 면 WSL Postgres 가능성도 |
| 서버에 닿지 않음 | `AIS_DB_HOST`·`AIS_DB_PORT` 확인, DB 컨테이너(Rancher Desktop postgis)가 켜졌는지 |
| DB 이름이 없음 | `AIS_DB_NAME`·`AIS_REAL_DB_NAME` 확인 |

접속 확인은 `python scripts/knn/check_db.py`(실해역). 접속정보를 읽는 코드는 `src/aisint/dbenv.py` 한 곳,
파일을 읽는 코드는 `src/aisint/envfile.py`(파이썬)·`envfile.ps1`(PowerShell), 경로 기본값은 `src/aisint/paths.py` 다.

### Windows 작업 PC 에서 화면·적재

`run.sh` 는 macOS 용이라 이 PC 에서는 PowerShell 스크립트를 쓴다.

```powershell
.\run_console.ps1                         # 판정 콘솔 :8765 (🗺 군집 지도 · 📊 모델 성능)
.\load_datagen.ps1 ds_008                 # 생성 데이터 한 벌 적재 + 대조
```

생성 데이터로 룰·XGBoost·kNN 을 비교하는 순서는 [docs/datagen/2026-10-01-model-compare-RUN.md](docs/datagen/2026-10-01-model-compare-RUN.md).

---

## 명령 지도

모든 명령은 저장소 루트에서 실행한다.

### 화면

```bash
./run.sh                    # 세 화면 전부 (Ctrl+C 로 전부 종료)
./run.sh console            # 판정 콘솔만        :8765
./run.sh rules              # 규칙 판정 대시보드  :8501
./run.sh signal             # 신호·메시지 분석    :8502
```

### kNN 트랙 — 탐지 → 창고 → 서류철 → 판정 → 재학습

```bash
./venv/bin/python scripts/knn/check_db.py       # DB 연결 확인
./venv/bin/python scripts/knn/run_ingest.py     # DB 직결 적재 (외부망이면 --source parquet)
./venv/bin/python scripts/knn/run_train.py      # 참조+코드별 kNN+게이트+임계 → 버전 +1
./venv/bin/python scripts/knn/run_test_eval.py  # test 채점 (원장에 기록)
./venv/bin/python scripts/knn/run_cluster.py    # Unknown 창고 + DBSCAN 서류철
```

### XGBoost 트랙

```bash
./venv/bin/python scripts/xgb/build_dataset.py       # 라벨 결합 → 학습 테이블
./venv/bin/python scripts/xgb/train_model_a.py       # 코드별 모델 9종
./venv/bin/python scripts/xgb/build_judge_config.py  # 캘리브레이션·임계·등급
./venv/bin/python scripts/xgb/eval_judge.py          # 통합 판정 평가
```

### 규칙엔진 — 라벨 원천 다시 만들기

```bash
./venv/bin/python scripts/rules/get_events.py   # → output/shared/{df,events,vessels}.parquet
```

이건 **모든 학습의 상류**다. 다시 돌리면 라벨이 바뀌고, 그러면 kNN·XGBoost
모델을 다시 학습해야 한다. 함부로 돌리지 말 것.

### 검증

```bash
./venv/bin/python tests/golden/golden_check.py  # 동결본과 v8 판정 비트 비교
```

---

## 구조 — 왜 이렇게 나뉘어 있나

```
src/aisint/
  contract.py        ★ 판정 계약 — 이 구조의 중심
  core/              세 엔진 공통: feature·코드·분할·라벨·전처리·정책
  engines/
    rulebase/        규칙 29개 (결정적)   + adapter.py
    xgb/             XGBoost 코드별 9종   + adapter.py
    knn/             kNN + Unknown 군집화·재학습 + adapter.py
  risk/              G1181 위험군 — **설계만, 구현 없음**
  apps/
    console/         FastAPI 판정 콘솔
    rules_view/      Streamlit 규칙 판정 대시보드
    signal_view/     Streamlit 신호·메시지 분석
```

### 계약이 중심인 이유

위배 기준 §3 의 위험 점수 계산식이

```
위협별 증거량 = Σ[ 확률가중 초과율(코드) × C_등급(코드) ]
```

이므로, 위험군 층이 엔진에게 요구하는 것은 정확히 넷이다 —
**확률 · 임계 초과 · 등급 · Unknown 비율**. 그 넷을 `contract.py` 에 못 박아
두면 엔진이 무엇이든 위험군 층과 화면은 손댈 필요가 없다.

새 탐지기를 붙이는 방법도 그래서 한 줄이다.

```python
from aisint.engines import register
register("spoofing", lambda: MySpoofingDetector())
```

엔진을 쓰는 쪽은 이름만 안다.

```python
from aisint.engines import get
result = get("knn").detect(rows)      # 계약을 지킨 프레임
```

### 엔진 내부는 건드리지 않았다

세 엔진 본체는 동결본에서 그대로 왔고, 계약 변환은 전부 `adapter.py` 에 있다.
그래서 **v8 성적 재현 위험이 없다** — 실제로 골든 테스트가 동결본과 통합본의
판정 sha256 이 같음을 확인한다.

---

## 산출물 배치

```
artifacts/        kNN 모델 v8 (참조 지도 98MB · 코드별 엔진 64MB · 임계·게이트)
data/             적재 테이블 · Unknown 창고 · 서류철 · 판정 이력
output/
  shared/         세 엔진 공통 원천 — events·df·train_table·train_meta·model_a
  knn/            kNN 채점 원장(test_eval_log.jsonl)과 버전별 성적 v3~v8
  rules/          규칙엔진 디스크 캐시 (DB 지문 키)
```

`output/shared/` 는 기존 `ais_integrity_ml/output/` 의 1:1 사본이다. 경로 의미가
드리프트하지 않도록 일부러 쪼개지 않았다.

용량이 커서 git 에는 넣지 않는다(모델 하나가 98MB). 예외는 채점 원장 하나 —
작고, 재채점을 막으려면 이력에 남아야 한다.

---

## 지켜야 할 규칙

- **분할은 MMSI 단위.** 같은 배가 train/test 에 동시에 있으면 안 된다.
- **hold 행은 해당 규칙군 코드의 학습·평가에서 제외** (행 전체 제외 금지).
- **test 는 채점 원장이다.** `output/knn/test_eval_log.jsonl` 의 재채점 경고를
  무시하지 말 것. 보고용 수치는 자연분포 full test 기준으로 낸다.
- **feature 금지 목록**: mmsi 자체, 규칙엔진 판정값(`ri_reason`·`actual_gap`·
  `is_violation`·`chain_kind` 등). `dt_next` 계열 전방 feature 는 "판정 지연(B팔)"
  로 합법이지만, 실시간 즉시 판정이 아니라 **후행 증거 도착 후 확정**임을
  문서·발표에 정확히 쓸 것.
- **동결본 세 폴더는 수정하지 않는다.** 골든 테스트의 기준선이다.

---

## 알려진 이슈

1. **`apps/rules_view/ml_artifacts.py:23` 의 하드코딩 경로가 깨져 있다** —
   `/Users/dahun/dev/HEBSCAN` 은 다른 사용자 홈이다. 이관 전부터 그랬고,
   손대지 않고 그대로 두었다. "ML 분석 결과" 페이지의 재실행 기능이 동작하지
   않는다. 고치려면 그 경로를 현재 환경에 맞게 바꿔야 한다.
2. **규칙엔진이 검증받은 것보다 새 pandas 에서 돈다.** 동결 규칙엔진 venv 는
   pandas 2.3.3 / numpy 2.2.6 이었는데 통합본은 pandas 3.0.5 / numpy 2.5.2 다
   (kNN 트랙에 맞춘 결과). kNN 판정은 골든 테스트로 동일함을 확인했지만,
   **규칙엔진 산출물에 대한 동등한 검사는 아직 없다.** `get_events.py` 를
   다시 돌릴 일이 생기면 결과를 동결본과 대조할 것.
3. **위험군(`risk/`)은 설계만 있고 구현이 없다.** 구현 전에 정해야 하는 것이
   둘 있다 — θ 캘리브레이션과 등급 경계 재보정. `risk/score.py` 의 docstring
   참조.

---

## 다음 할 일

Codex 로드맵(자연분포 평가 전환 → 슬롯 계층형 판정 → …)을 이 통합본 위에서
진행한다. 상세는 [docs/knn/NEXT_SESSION.md](docs/knn/NEXT_SESSION.md) 와
[docs/knn/reviews/2026-08-18-codex-90pct-strategy.md](docs/knn/reviews/2026-08-18-codex-90pct-strategy.md).

문서 지도 — `docs/knn/`(kNN 설계·이력) · `docs/xgb/`(ML 근거·변경기록·특허) ·
`docs/rules/`(규칙엔진·DB 파이프라인) · `docs/ideas/`(통합 설계).
