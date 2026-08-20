# 다음 세션 인수인계 — 시선 방향 수정 착수 (작성 2026-08-12)

> 이 문서만 읽으면 바로 진행할 수 있도록 정리했다. 순서: ① 지금 상태 →
> ② 오늘까지의 히스토리 → ③ **바로 할 일(시선 방향 수정 — 결정 1개 대기)**
> → ④ 옵션별 구현 체크리스트 → ⑤ 명령어·파일 지도 → ⑥ 지켜야 할 규칙.

---

## ① 지금 상태 (한눈에)

- **시스템**: 메시지 단위 XGBoost 9개(코드별) + 통합 판정 래퍼
  `IntegrityJudge`(보정 확률·Fβ 임계·A/B/C 등급·위험 점수) + 스푸핑 1호
  베이스라인. 테스트 8+27개 전부 통과, 작업 트리 깨끗.
- **메시지 단위 성적 (test, F1@tuned / PR-AUC)**:

  | 코드 | F1 | PR-AUC | 등급 | 비고 |
  |---|---|---|---|---|
  | FATDMA_INTRUSION | 1.000 | 1.000 | A | 규칙 완전 재현 (과적합 아님 — 간극 0, 교차장소 1.0) |
  | SLOT_NUM_OFFSET_SYNC | 0.887 | 0.895 | A | |
  | RI_UNDER_REPORT | 0.752 | 0.778 | B | 오늘 ablation 으로 0.617→0.778 |
  | RI_TOO_FAST | 0.697 | 0.750 | A | |
  | SLOT_NUM_MISMATCH | 0.690 | 0.887 | A | 순위 좋음, F1은 임계 이전 문제 |
  | RI_INTERVAL_BAD | 0.518 | 0.527 | B | ↓ 아래 진단의 주 수혜 후보 |
  | INTRUSION_OFFENSE | 0.360 | 0.293 | B | 배 단위로는 0.75~0.79 |
  | TIMEOUT_NOT_DECREMENTED | 0.095 | 0.041 | C | ↓ 진단으로 회생 후보 |
  | TIMEOUT_REINIT_OUT_OF_RANGE | 0.000 | 0.006 | C | ↓ feature 의미 자체가 달랐음 |

- **평가 요구사항 (사용자 확인)**: 연구과제 지표 = 정확도·F1·재현율
  (눈속임 불가). 원 요구 98%는 비현실적이라 사용자는 90%를 내부 목표로 봄.
  판정 단위(메시지/선박)는 과제에 미지정. 정확도(accuracy)만으로는 9개 중
  7개가 이미 98%+ (불균형 착시 — 단독 제출 금지).
- **연차 보고서 필요**: 학습 곡선 원본 그림은 오독 위험(점선=조기 종료
  이후는 "안 가본 길") — 보고용 그림 별도 제작 필요 (미착수).

## ② 히스토리 (오늘 2026-08-12 하루의 커밋 흐름)

이전 배경: Phase 2에서 SLOT 0.2→0.89, FATDMA→1.00 달성(변경기록
0005·0008), 튜닝+교차 장소 평가 완료(0009). 이후 재설계 결정 —
**ML이 주, 규칙엔진은 오프라인 라벨 교사, 관제사용 선별 도구**.

| 커밋 | 내용 | 변경기록 |
|---|---|---|
| e11bfa8 | 보류 282,490행 추론 분석(사유별 신호 확인) + ML_RATIONALE.md 신설 | 0010 |
| facc962 | 통합 판정 래퍼(캘리브레이션+Fβ+등급+위험점수) | 0011 |
| 5992600 | 기준 민감도 분석 — 도메인 확인 필요를 2개로 좁힘 | 0012 |
| 969ab18·0a41f9c | 스푸핑 1호(합성 4종 검증) + RSSI 정합, 실측 의심 사례 MMSI 440000000 발견 | 0013·0014 |
| 05b43fd | 스푸핑 개선 과제 기록(구현 보류) | 0015 |
| cc82576 | judge 단위 테스트 8종 + 코드리뷰 반영(클론 합성 버그 39%→79%) | 0016 |
| c086c73 | 도메인 답변: W 재검토 보류·위험도 등급 표출 전환·440000000 실존 확인 | 0017 |
| 26afcda | PROGRESS.md 신설 | 0018 |
| 887e136 | **ablation 채택 — UNDER_REPORT 0.617→0.778** (3단 프로토콜: 그룹CV→교차장소→test 1회) | 0019 |
| 4a7e2be | 환경 문맥 feature 3종 구현 — 교차 장소 악화로 **기각**, 증거용 보존 | 0020 |
| 2bd62ce | **feature 충실도 진단 — 시선 방향 불일치 발견** | (PROGRESS) |
| f064cc6 | Codex 독립 검증 결과 반영 | (PROGRESS) |

작업 방법론 (확립됨): 채택 전 **3단 검증 프로토콜** = MMSI 그룹 5겹
CV(StratifiedGroupKFold, test 봉인) → 교차 장소 양방향(부산↔KMOU) →
test 1회. 이 프로토콜이 문맥 feature 채택 사고(CV +0.037이었으나 교차
장소 악화)를 실제로 막았다.

## ③ 바로 할 일 — 시선 방향 수정 (사용자 결정 1개 대기)

### 진단 (확정)

**규칙엔진은 전방(다음 메시지)을 보고 현재 행에 라벨을 붙인다. ML feature
는 전부 후방(직전 메시지)을 본다. → 라벨과 feature가 한 칸 어긋난 학습.**

- 증거: `actual_gap = vsi_time.shift(-1) − vsi_time` (실행 경로:
  `~/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/msg_analysis/logic.py:161-165`,
  주의 — lowercase ais_msg_parsing 쪽은 미실행 복사본). 우리 데이터에서
  dt_next와 **100.000% exact 일치** (Codex 독립 재현 완료).
- 라벨 1,091건을 정확한 후행 행(다음 프레임·같은 슬롯)으로 옮기면
  TIMEOUT_NOT_DECREMENTED 신호가 89%+11%=**100% 회복** (반사실 실증).

### Codex 검증이 추가로 확정한 별도 원인 (방향과 독립 — 같이 고쳐야 함)

1. **RI_UNDER_REPORT 라벨 정의**: `k≥2 + 선박×주기별 p10 floor ≥1.5`
   (우리 가정 k≥3 아님; 라벨의 39%가 missed=1)
2. **TIMEOUT_REINIT feature 의미 오류**: 규칙은 "timeout=0이 **예고한 다른
   슬롯**의 다음 프레임 timeout이 [3,7] 밖인지" 검사. 우리
   `timeout_reinit_chain`(같은 슬롯 체인)은 무관 — 라벨을 옮겨도 0%.
   올바른 대응 신호 = 후행 행의 `had_promise_prev_frame==1 ∧
   timeout_in_range==0` (이미 있는 feature!)
3. **RI_INTERVAL_BAD 구현 차이**: 속도 경계 규칙 `≤14`,`≤23`·3.3333초 vs
   우리 `<14`,`<23`·10/3 (logic.py:111-121 vs features.py:99-116);
   허용오차 규칙은 NI>60초면 **절대 3초** vs 우리는 항상 0.2·NI
   (logic.py:505-520 vs features.py grid_dev_norm); A/B 동시수신 중복 키
   1건(이벤트 26,582→행 26,583).
4. NOT_DECREMENTED 대응식은 후행 행에서 `timeout_chain_err≠0 ∨
   timeout_reinit_chain==1` (증가도 위반이라 둘 다 필요).

전문: **docs/reviews/2026-08-12-codex-diagnosis-verification.md** (원본
output/codex_review_diagnosis.md). Codex 최종 판정: 방향 불일치는 확정된
공통 결함이나 "단일 원인"은 불확실, 성능 상승 폭은 재학습 전 미검증.

### 결정 대기: 옵션 A vs B (사용자가 골라야 착수 가능)

| | A. 라벨 재귀속 | B. 판정 지연 설계 |
|---|---|---|
| 방법 | 이벤트를 "증거가 관측된 후행 메시지"로 이동 (단순 shift 아님 — TIMEOUT은 다음 프레임·해당 슬롯 행으로 정확 매핑) | 행 i의 판정을 i+1 도착 후 확정으로 정의 → dt_next·전방 조회 feature 합법화 |
| 장점 | "도착 즉시 판정" 계약 유지, 미래정보 금지 원칙 보존 | EXPECT·hold·기존 성적 연속성 보존 — 이행 위험 최소 |
| 비용 | 기대주기 lag, hold 이동 정책(후행 행이 없을 수 있음), EXPECT 재산정, 성적 이력 단절 | 지연 계약 문서화, judge API에 pending/확정 상태, TIMEOUT은 프레임·슬롯 전방 조회 feature 구현 |
| Claude 의견 | | **B 권장** — 위반은 어차피 다음 메시지가 와야 관측되므로 지연이 본질적, 연차 보고서의 개선 서사 연속성 유지 |

⚠️ 공통: "라벨 한 칸 이동"이나 "dt_next 추가"만으로는 **불충분** — 위
별도 원인 1~4를 같은 묶음으로 고쳐야 한다.

## ④ 결정 후 구현 체크리스트 (옵션 B 기준; A면 라벨 조인 수정으로 대체)

1. [ ] CLAUDE.md 개정: "dt_next 금지" → "판정 지연 계약 하에 전방 1스텝
   허용" (개정 사유 명기)
2. [ ] features.py: `dt_next`·`dt_next_ratio`·전방 격자 편차(선행 행 기대
   주기 기준), TIMEOUT용 "다음 프레임·같은 슬롯/예고 슬롯 timeout" 조회
   feature (rule의 forward lookup 재현, logic.py:258-281 참조)
3. [ ] 기대주기 구현 정합: 속도 경계 ≤14/≤23, 3.3333초, NI>60 절대 3초
   허용오차 (별도 원인 3)
4. [ ] rule_baseline 대응식 교체: UNDER `k≥2`(+p10 floor 재현),
   NOT_DEC `err≠0 ∨ reinit`, REINIT `promise ∧ ¬in_range` (별도 원인 1·2·4)
5. [ ] build_dataset 재빌드 → 3단 프로토콜 (그룹CV → 교차장소 → test 1회)
   — 대상: INTERVAL_BAD, UNDER_REPORT, TIMEOUT 2종, TOO_FAST(잔여 5%)
6. [ ] judge.py: 지연 계약 반영(마지막 수신 행은 pending 처리) + docstring
7. [ ] judge_config 재생성 → eval_judge → 테스트 → 문서(ML_RATIONALE
   §4·§5 성적/등급 갱신, PROGRESS 체크) → 변경기록
8. [ ] A/B 중복 키 1건 처리 (라벨 조인 검토 — 옵션 무관)

## ⑤ 명령어·파일 지도

```bash
# 파이프라인 (순서대로)
./venv/bin/python scripts/build_dataset.py        # 테이블 재빌드 (feature 변경 시)
./venv/bin/python scripts/train_model_a.py        # 학습 (--codes 로 일부만)
./venv/bin/python scripts/build_judge_config.py   # 보정·임계·등급 설정 생성
./venv/bin/python scripts/eval_judge.py           # 판정 층 test 평가
./venv/bin/python tests/test_judge.py             # 판정 층 단위 테스트
./venv/bin/python tests/test_chain_features.py    # feature 단위 테스트
./venv/bin/python scripts/show_history.py         # 성적 이력
```

핵심 파일: `src/integrity/features.py`(FEATURE_COLS·FEATURE_EXCLUDE·
CONTEXT_FEATURES), `judge.py`(운영 래퍼), `scripts/train_model_a.py`
(rule_baseline 대응식), `docs/PROGRESS.md`(진행 현황 — **갱신하며 진행**),
`docs/ML_RATIONALE.md`(설계 근거), `docs/changes/`(커밋마다 필수).
규칙엔진 소스: `~/dev/ais_real_analysis/AIS_msg_analysis/dashboard/tabs/
msg_analysis/logic.py` + `dashboard2/lib/rules.py` (bridge가 dashboard
쪽을 import — lowercase 복사본 아님).

## ⑥ 지켜야 할 규칙 (확립된 것)

- **3단 검증 프로토콜** 없이 채택 금지 (valid 단독 판단 금지 — 38척 사고
  전례, 문맥 feature 사고 전례)
- test는 채택 확정 후 1회만
- 커밋마다 docs/changes/NNNN 문서 (해시 백필은 다음 커밋에서 가능)
- 주장에는 근거(수치·파일:라인) 명시, [사실]/[계획] 구분
- 성능 미달 코드도 rulebase로 빼지 않음 — ML 틀 안에서 개선, 등급으로
  정직하게 표시 (사용자 원칙)
- 사용자는 ML 초심자 — 설명은 쉽게, 새 용어는 풀어서

## 기타 대기 항목 (이번 작업 뒤)

- 연차 보고서 패키지 (정확도+F1 병기 표, 개선 궤적 그래프, 보고용 학습
  곡선 — §① 참조)
- 코드 동시발생 분석 (W 서열 재결정 입력), 선박 편중 sample weight 실험,
  SLOT_MISMATCH 임계 안정화(CV 기반), 스푸핑 개선 3건(§8.7),
  보류 라벨링(연기, §7.1) — 전체 목록은 PROGRESS.md
