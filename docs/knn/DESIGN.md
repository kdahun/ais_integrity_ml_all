# ais_integrity_loop 설계서

> **작성 2026-08-18** · 목적: kNN 단일 엔진 기반 적응형 무결성 판정 루프
> (탐지 → Unknown → 군집 → 사람 판정 → 재학습). XGBoost 없음.
> 특허 발명신고서 도 2(구성부 110~210)·도 5(신규 후보군 루프)의 구현체.
> 사용자는 ML 초심자 — 각 절 서두에 "왜"를 한 줄로 명시한다.

## 0. 한 장 요약

```
[배치 ingest]  DB 메시지 ─┐
               events 라벨 ─┴→ 특징 43개 테이블 (data/table.parquet)
[학습]         라벨 행+정상 표본 → 참조 지도(kNN 인덱스) + 코드별 임계 (artifacts/)
[판정]         행마다 이웃 7 탐색 1회
                 ├ 거리 평균 ≤ 임계 → 코드별 투표 → 멀티라벨 + 근거 이웃
                 └ 거리 평균 > 임계 → Unknown 창고 (data/unknown/)
[배치 정리]    DBSCAN → 서류철 dossiers (data/dossiers/)
[웹앱]         서류철 열람 → 승격(이름+정의)/기각 → judgments.jsonl
[재학습]       판정 반영 → 참조 지도 재구축 + 카테고리 등록 → 버전 증가
               → 같은 유형이 다음 판정부터 자동 분류 (루프 완성)
```

## 1. 데이터 흐름과 원천

**왜**: 독립 프로젝트지만 정답(라벨)의 원천은 규칙엔진뿐이므로, 메시지는
DB에서 직접, 라벨은 규칙엔진 산출물을 조인한다 (인터뷰 확정).

- 메시지: PostgreSQL `ais_msg_1`/`ais_msg_3` UNION + `ais_messages` 조인
  (규칙엔진 로더와 같은 쿼리 구조, 읽기 전용).
  접속정보: `~/dev/ais_real_analysis/ais_msg_parsing/dashboard/.streamlit/secrets.toml`
- 라벨: `ais_integrity_ml/output/events.parquet` (+ registry.json) —
  코드별 조인 키는 ais_integrity_ml/src/integrity/labels.py 방식을 따름
  (시간 7종: site·mmsi·vsi_time / 침범 2종: site·mmsi·frame·channel·slot)
- 특징 43개: `src/loop/features.py` — ais_integrity_ml 검증본의 복사본
  (출처·복사일 헤더 명시, 이후 독립 진화)

산출: `data/table.parquet` (행 = 메시지, 특징 43 + 라벨 9 + hold 3 + 메타)

## 2. 참조 지도와 멀티라벨 kNN

**왜**: 이웃 탐색 1회가 분류·게이트·근거를 모두 공급하는 단일 엔진.

- 참조 집합: train 버킷(MMSI 분할, splits.py 복사본, seed 42)의
  라벨 행 전부 + 정상 행 표본. 표준화(중앙값 대치 + StandardScaler, train fit).
- 분류: `KNeighborsClassifier` 다중출력 — 이웃 k=7의 코드별 투표율 = 확률.
  **코드별 임계값**은 valid 버킷에서 Fβ 최대점으로 튜닝 (희소 코드 대응).
  거리 가중 투표(weights='distance') 사용.
- Unknown 게이트: 같은 탐색의 평균거리 > 임계(정상 valid 분포 p99 기본,
  설정 가능). **게이트 대상은 라벨·hold 판정과 무관하게 모든 신규 행**이나,
  비지도 신규 탐색 풀은 `라벨 없음` 행만 (아래 §3).
- 산출(artifacts/): scaler.pkl, index.pkl(참조 행 식별자 포함),
  thresholds.json, gate.json, model_version.json

### Codex 리뷰 반영 (ais_integrity_ml 2026-08-18 리뷰의 결함 수정)

1. **비지도 풀에서 라벨 행 제외** — `라벨 0개` 조건 필수 (오염 21% 제거)
2. **기준·보정·대상 MMSI 분리** — 참조=train, 게이트 보정=valid,
   신규 탐색 풀=참조와 MMSI 겹치지 않는 행만
3. **활동일 집계** — 서류철 지속성은 max-min 아니라 고유 활동일 수
4. **MMSI 유효성** — 0/무효 MMSI는 별도 플래그로 집계 (선박 수에서 제외)
5. **z-프로파일 기준** — 정상 행 전용 평균·표준편차로 계산 (전체 train 아님)
6. **eps 자동 조정 루프** — 마지막 eps 변경 후 반드시 재클러스터링
7. 순환값(course·heading·hour)은 sin/cos 변환, status는 원-핫 —
   거리 왜곡 제거 (v1에서 적용, 특징 수는 43→약 50으로 늘어남)

## 3. Unknown 창고와 DBSCAN 배치

**왜**: 반복 판단은 본질상 배치 작업 — 실시간 게이트와 시계를 분리.

- 창고: 게이트 초과 행을 `data/unknown/` parquet에 누적 (판정 이력 포함)
- 배치(`scripts/run_cluster.py`): 창고에서 **라벨 없는 행만** 뽑아 DBSCAN.
  min_samples·eps는 config로 노출, k-거리 중앙값 시작 + 자동 조정(수정판).
- 서류철(dossier) JSON: 군집별 크기·유효 선박 수·수신지·활동일·
  z-프로파일(정상 기준)·대표 샘플 행·최근접 기존 카테고리와 거리·
  체크리스트 자동 집계 항목 5종 → `data/dossiers/D####.json`

## 4. 사람 판정과 재학습 (루프의 마지막 화살표)

**왜**: 특허 도 5의 "운영자/전문가 확인 → Cn+1 등록"의 구현.

- 판정 기록: `data/judgments.jsonl` (append-only)
  ```json
  {"dossier": "D0003", "decision": "promote|reject|hold",
   "category": "INVALID_NAV_DEVICE", "label_mode": "definition|rows",
   "definition": {"pos_valid": 0, "speed_marker": true},
   "note": "...", "by": "user", "at": "2026-08-18T14:00:00"}
  ```
- 승격 라벨 부여 2방식 (웹앱에서 선택, 기본=definition):
  - **definition**: 사람이 적은 조건식을 전체 테이블에 적용해 라벨 생성
    (재현 가능, 신규 데이터에도 적용 — 특허의 "정의 기반" 경로)
  - **rows**: 군집 소속 행에 직접 라벨 (빠른 실험용)
- 재학습(`scripts/run_retrain.py`, 웹 버튼과 동일 경로):
  판정 반영 → 카테고리 레지스트리에 신규 코드 추가 → 참조 지도·임계 재구축
  → model_version +1 → 이후 판정에서 신규 카테고리 자동 부여.
  kNN이라 재학습 = 인덱스 재구축(수 분)이며 GPU·장시간 학습 없음.

## 5. 웹앱 (FastAPI + 단일 페이지)

**왜**: 판정은 사람이 화면에서 근거를 보고 눌러야 기록·재현된다.

- `GET /` 대시보드: 테이블·버전·창고 규모, 서류철 목록 (상태: 대기/판정됨)
- `GET /dossier/{id}`: z-프로파일 막대, 샘플 행(이상 값 하이라이트),
  체크리스트 5문항 자동 집계, 최근접 카테고리 거리
- `POST /judge`: 판정 저장 (승격 시 이름·정의·라벨 방식 입력)
- `POST /retrain`: 재학습 실행 (진행 로그 스트림), 완료 후 버전 표시
- `GET /verify/{category}`: 승격 카테고리가 재분류에서 실제로 부여되는지
  확인하는 검증 화면 (성공 기준의 UI 구현)
- 스택: FastAPI + uvicorn, 프런트는 정적 index.html + fetch (빌드 도구 없음)

## 6. 마일스톤 (TASKS.md 상세)

M1 ingest → M2 참조·분류 → M3 창고·군집 → M4 웹앱 → M5 재학습 루프
→ M6 end-to-end 검증 (U4 유형 승격 → 자동 분류 재현)

## 7. 하지 않는 것

XGBoost / 실시간 스트리밍 / 규칙엔진 재실행 / DB 쓰기 /
시선 방향 수정(ais_integrity_ml 결정 대기 — 결정 시 ingest만 갱신)
