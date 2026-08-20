# ais_integrity_loop — 적응형 무결성 판정 루프

> idea-refine 산출물 · 2026-08-18 · 인터뷰로 확정된 의도 기반

## Problem Statement

어떻게 하면 규칙에 정의되지 않은 새로운 AIS 데이터링크 이상 유형을,
사람의 판정 한 번으로 시스템이 영구히 배우게 할 수 있을까?
(How might we close the loop: detect unknown → cluster → human judgment → retrain)

## Recommended Direction

XGBoost 없이 **최근접 이웃 엔진 하나**를 축으로 시스템 전체를 세운다.
이웃 탐색 1회의 세 출력(거리·이웃 라벨·이웃 정체)이 각각 Unknown 게이트,
멀티라벨 분류(코드별 투표), 판정 근거 제시를 담당한다. DBSCAN이 Unknown
창고를 주기 정리해 서류철을 만들고, 로컬 웹앱에서 사람이 승격/기각을
판정하면 판정이 저장되고 재학습(참조 지도 갱신)까지 버튼으로 이어진다.

특허(발명신고서) 도 2·도 5의 구성 그대로이며, 본 시스템(ais_integrity_ml,
XGBoost 트랙)을 대체하지 않는 **별도 운영 트랙 1호**다.

## Key Assumptions to Validate

- [ ] kNN 멀티라벨 투표가 운영 참고 수준의 분류 품질을 냄 — 코드별 임계
      튜닝 후 valid 성적으로 검증 (XGBoost보다 낮아도 됨, 근거 제시가 강점)
- [ ] DB(PostgreSQL) 직접 조회가 이 환경에서 실제로 가능함 — ingest 1회
      실행으로 검증
- [ ] 사람 판정 1건 → 재학습 → 같은 유형 자동 분류가 실데이터로 재현됨
      — U4(무효 항법데이터)로 end-to-end 검증
- [ ] 라벨 없는 행만을 Unknown 대상으로 제한하면 군집 순도가 올라감
      — 기존 U5·U6(기존 위반 재발견)이 사라지는지 확인

## MVP Scope

1. ingest: DB 메시지 + 규칙엔진 산출물(events) 라벨 조인 → 특징 43개 테이블
2. reference: 라벨 행 + 정상 표본으로 참조 지도(kNN 인덱스) + 코드별 임계 산출
3. classify: 멀티라벨 투표 + Unknown 게이트 (라벨 없는 행만 대상, MMSI 분리)
4. cluster: DBSCAN 배치 → 서류철(프로파일·샘플·활동일 집계)
5. webapp: 서류철 조회 → 승격(이름+정의)/기각 → judgments 저장 → 재학습 버튼
6. 검증: 승격 후 재분류에서 신규 카테고리가 자동 부여되는 것 확인

## Not Doing (and Why)

- **XGBoost** — 본 시스템(ais_integrity_ml) 트랙의 몫. 여기선 이웃 엔진 단일 축
- **실시간 스트리밍 수신** — 1호는 배치 조회. 실시간은 구조만 열어둠
- **규칙엔진 재실행·수정** — 라벨은 산출물(parquet)만 소비
- **DB 스키마 변경·쓰기** — 읽기 전용
- **시선 방향 수정** — ais_integrity_ml에서 결정 대기 중인 사안. 여기 라벨도
  같은 한계를 공유하며, 그쪽 결정이 나면 ingest만 갱신

## Open Questions

- 재학습 시 승격 카테고리의 라벨 부여 방식: 군집 행 직접 vs 정의 조건 —
  웹앱에서 둘 다 지원하되 정의 조건을 권장 기본값으로 (특허 정합)
- 코드별 임계 튜닝의 목표 지표 (Fβ? 관제 오탐 비용?) — M2에서 결정
