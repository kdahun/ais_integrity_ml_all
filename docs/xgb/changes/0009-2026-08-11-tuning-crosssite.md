# 0009 — 하이퍼파라미터 탐색 + 교차 장소 평가 (부산↔KMOU)

- 날짜: 2026-08-11
- 관련 커밋: bcd6644

## 무엇을 바꿨나

- `scripts/tune_model_a.py` (신규) — 코드별 랜덤 탐색 12후보 (0번=기본값),
  valid PR-AUC 로 선택 → `output/model_a/tuned_params.json`.
  대상: RI 3종 + INTRUSION_OFFENSE (포화·표본한계 코드 제외)
- `scripts/train_model_a.py` — tuned_params.json 있으면 코드별 자동 적용
- `scripts/eval_cross_site.py` (신규) — §8.3 교차 장소 평가. 겹침 선박
  285척 test 제외, 학습 장소 내 MMSI 85/15 로 조기 종료, 양성 10건 미만
  표본부족 처리 → `output/model_a/cross_site.md`

## 왜 바꿨나

feature 작업 완료 후 로드맵의 남은 두 단계. 튜닝은 오염 없는 feature 가
갖춰진 지금이 유효한 시점 (v2 §4).

## 리뷰 포인트

- **valid 이득이 test 로 이전되지 않은 사례**: RI_UNDER_REPORT 는 valid
  +0.370 인데 test −0.003 — valid 양성 선박 38척의 불안정성이 실증됨.
  튜닝 이득 주장은 test 아닌 valid 수치로만 하면 과장이 된다.
- 탐색 공간이 좁고(12후보) 같은 조합이 3코드에서 이긴 것은 우연일 수 있음.
- 교차 평가의 INTRUSION_OFFENSE(부산→KMOU)는 겹침 제외 후 양성 <10 으로
  표본부족 — KMOU 의 침범이 대부분 2장소 겹침 선박에서 나왔다는 뜻.

## 검증

- 튜닝 test 효과 (history Δ): TOO_FAST +0.021, INTERVAL_BAD +0.011,
  OFFENSE +0.030, UNDER_REPORT −0.003 (PR-AUC) — 소폭, 예상 범위
- **교차 장소 (처음 보는 장소 + 처음 보는 배)**:
  - 부산→KMOU: SLOT 2종 0.84~0.91 · RI 3종 0.56~0.64 · FATDMA 1.000
  - KMOU→부산: TOO_FAST 0.893 · SLOT 2종 0.66~0.70 · OFFENSE 0.300 ·
    FATDMA 0.996
  - 실용권 코드들이 장소를 바꿔도 같은 자릿수 성능 유지 → **장소 암기가
    아니라 규칙을 배웠다는 최종 증거**. TIMEOUT 2종은 교차에서도 바닥
    (표본 한계 재확인)
