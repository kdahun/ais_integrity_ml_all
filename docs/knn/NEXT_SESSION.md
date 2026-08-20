# 다음 세션 인수인계 (작성 2026-08-18)

> 이 문서만 읽으면 바로 이어갈 수 있게 정리. 순서: ① 지금 상태 → ② 성적표
> → ③ 보류 중 결정 → ④ 다음 할 일(로드맵) → ⑤ 히스토리 요약.

## ① 지금 상태

- **모델 v8** — 사용자가 직접 DB 직결 ingest → 재학습 → test 채점까지 완주
  (2026-08-18). **DB 경로 검증 완료**: v8 성적이 parquet 우회(v5)와 동일
  수준 → 파이프라인 신뢰 확보.
- 루프 실증 완료: D0002(무효 항법데이터) 승격 → INVALID_NAV_DEVICE(10종째)
  → 참조 밖 행 86% 자동 분류 (단일 MMSI 라 낙관치 — 경고 출력됨).
- code-review 10건 중 9건 수정 완료(커밋 8be86d4), 1건 이관(승격 카테고리의
  코드별 엔진 통합 — 로드맵 구조 작업과 함께).
- 판정 콘솔: `./serve.sh` → http://localhost:8765

## ② v8 성적표 (test F1, 임계는 valid 고정 — 표본 프로토콜)

| ≥0.90 (4) | 근접 (4) | 미달 (1) |
|---|---|---|
| TIMEOUT_REINIT 1.000 | SLOT_OFFSET_SYNC 0.872 | INTRUSION_OFFENSE 0.549 |
| FATDMA 0.996 | RI_UNDER_REPORT 0.850 | (자연분포로는 0.27 수준) |
| RI_TOO_FAST 0.961 | RI_INTERVAL_BAD 0.821 | |
| TIMEOUT_NOT_DEC 0.916 | SLOT_MISMATCH 0.777 | |

⚠ 위 수치는 "양성 보강 표본" 프로토콜. **운영/보고용은 자연분포 full test**
기준으로 다시 재야 하며(Codex 재채점: UNDER 0.798·INTRUSION 0.270 등),
그 전환이 로드맵 0번이다.

## ③ 보류 중 결정 (사용자 몫)

1. **시선 방향 A/B 채택** — 본 트랙(ais_integrity_ml)의 A/B 결정 대기.
   결정 시 이 트랙은 "INTERVAL만 A팔"이 유력 (Codex 진단 test 0.936).
2. 90% 목표의 기준 고정: 표본 F1 vs 자연분포 F1 (연차보고에는 자연분포 권장).

## ④ 다음 할 일 — Codex 로드맵 (docs/reviews/2026-08-18-codex-90pct-strategy.md)

| 순위 | 작업 | 기대 효과 |
|---|---|---|
| 0 | **자연분포 평가 전환 + 분할 재설계** (양성률 비대칭 교정: TOO_FAST train 20.9% vs test 2.1%) | 수치 신뢰성 |
| 1 | **슬롯 계층형 판정** — 불일치 게이트(결정적) → 선박 delta 패턴으로 OFFSET/MISMATCH 분기 | 두 코드 0.95+ |
| 2 | INTERVAL만 A팔 (결정 1 이후) | 0.94 |
| 3 | UNDER: 선박별 p10 상태 feature (achieved_ratio_floor 이식) | 0.90+ |
| 5 | INTRUSION: 선박 쌍(pair) 관계 테이블 | 0.90의 유일 경로 |

이관 과제: 승격 카테고리의 코드별 엔진 통합(percode 일반화 — TASKS M10).
특허 트랙: ../ais_integrity_ml/docs/patent/ 수정 초안의 사용자 검토 → PPT
반영 + v8·루프 실증을 실시예에 추가.

## ⑤ 히스토리 요약 (커밋 로그와 대응)

- 5a4b064 최초 커밋 (M1~M9: ingest→kNN→창고→서류철→웹→재학습, v5)
- 8be86d4 리뷰 결함 9건 수정 (게이트 재보정 의무화 등)
- e402855·e569590 serve.sh
- 상세는 docs/TASKS.md (M1~M10), 성능 여정: v2 전역투표 → v4 B팔+슬롯 공간
  → v5 RI 공간 (TIMEOUT 0.02→1.0, TOO_FAST test 붕괴 진단·수복) → v8 DB 검증
