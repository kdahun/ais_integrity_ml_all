# 0029 — test 결과 PNG 4장 (F1 비교 + variant별 성적 총괄)

날짜: 2026-08-13 · 커밋: 50d9e87

## 무엇을

- `make_test_figures.py` 신설 → `figures/test/`:
  - `fig_test_f1.png` — 9코드 × base/A/B test F1 비교 막대
  - `fig_test_metrics_{base,A,B}.png` — variant별 test 성적 총괄 히트맵
    (정확도·정밀도·재현율·F1·PR-AUC)
- 모든 그림 제목에 데이터 출처("test 데이터 채점 · 임계값은 valid 선택")
  와 0.99대 부풀림 주의("방향 선택용, 보고용 아님") 명시
- 0028 해시 백필 (1c6cb41)

## 왜

사용자 요청: test 결과도 표가 아니라 이전처럼 PNG 로 보고 저장하고 싶다.
수치 출처를 그림 자체에 박아 "어느 데이터 성적인지" 오해를 방지(이전
CV/test 혼동 재발 방지).

## 리뷰 포인트

- 값은 test_{variant}.json 을 그대로 사용 — 재계산 없음
- ⚠ 유니코드 기호가 AppleGothic 에 없어 "[주의]" 텍스트로 대체

## 검증

- fig_test_f1 육안 검수 (라벨 겹침 없음, base=기존 성적표 수치 일치)
