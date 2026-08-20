# 0021 — 옵션 A/B 방향 비교 실험 (완성형 프로토타입, 그림 3종)

날짜: 2026-08-13 · 커밋: 4019a0d

## 무엇을

- `experiments/ab_direction/` 신설 — 기존 파이프라인(src/, scripts/)은 무수정
  - `common.py`: 규칙 정합 기대주기(NI) 재현(경계 ≤14/≤23·회전 3.3333초·
    NI>60 허용오차 절대 3초 — logic.py:111-121, 505-520), 증거 행 매핑
    (RI: 다음 행 / NOT_DEC: 다음 프레임·같은 슬롯 / REINIT: 예고 슬롯
    matcher), A/B 팔 정의(`arm_spec`), CV·교차 장소 평가 루프
  - `run_eval.py`: `--variant {base,A,B} --stage {cv,cross}` CLI.
    **`--stage test` 는 의도적으로 없음** (봉인 규칙의 구조화)
  - `make_figures.py`: PNG 3종 (9코드 CV 종합 / 교차 장소 양방향 /
    UNDER_REPORT PR 곡선)
  - changing_course 는 테이블에 없어 df.parquet 에서 동일 정렬로 복원
    (정렬 일치 assert)
- 산출: `output/ab_direction/{cv,cross}_{base,A,B}.json` + `figures/` (git 제외)

## 왜

시선 방향 진단(PROGRESS, 0020 이후) 후 옵션 A(라벨 재귀속) vs B(판정
지연)를 사용자가 결정해야 했다. 사용자 요청: "둘 다 만들어서 PNG 로 직접
비교하고 싶다". 간이 실험(스크래치)에서 B 우세가 나왔으나, 규칙 정합 NI
등 별도 원인 반영 없이는 공정 비교가 아니라서 완성형 프로토타입으로 재실험.

## 리뷰 포인트 — 결과 (그룹 5겹 CV F1 / 교차 장소 PR-AUC)

| 코드 | base | A | B | 판정 |
|---|---|---|---|---|
| RI_TOO_FAST | 0.958 | 0.999 | 1.000 | 동률 |
| RI_INTERVAL_BAD | 0.554 | 0.999 | 0.991 | 동률(A 근소) |
| RI_UNDER_REPORT | 0.775 | 0.923 | **1.000** | **B 승** |
| TIMEOUT_NOT_DEC | 0.097 | 0.998 | 0.997 | 동률 |
| TIMEOUT_REINIT | 0.207 | 0.997 | 1.000 | 동률 |
| (영향권 밖 4개) | — | =base | =base | 구조상 동일 확인 |

교차 장소(영향권 5개 × 양방향):
- **UNDER_REPORT 가 결정타**: B 1.000/0.998 vs A 0.743/0.882 — A 는 증거
  행(침묵 직후)에서 판정하므로 창 기준선이 파괴되는 구조적 약점 [추정
  메커니즘, 수치는 실측]
- 반대 사례 1건: NOT_DEC KMOU→부산 은 A 0.995 vs B 0.833 — B 의 전방
  timeout 조회가 한 방향에서 약함. 나머지는 동률(±0.02)
- base 의 TIMEOUT 2종 교차 장소 0.01~0.03 — 시선 방향 진단의 재확증

라벨 이동 실측(옵션 A 비용 재평가): RI 3종 이동 손실 0건, NOT_DEC 매핑
851/851, REINIT 예고 슬롯 매핑 326/326 — "옮길 곳 없는 라벨" 우려는
실재하지 않음. A/B 동시수신 중복 키 1건은 조인 dedup 으로 처리(0022 예정).

## 검증

- 스모크: REINIT A CV 가 간이 실험과 소수 4자리 일치 (재현성)
- fold 는 base 라벨·시드 42 고정 — 세 variant 동일 분할 (공정성)
- test 미접촉 (dev 만 사용, cross 는 기존 eval_cross_site.py 프로토콜 재현)
- 절대값 0.99대는 규칙 재료를 보여준 결과라 부풀려짐 — 의미는 상대 비교.
  최종 성적은 승자 본 구현 후 3단 프로토콜로 확정
