# 0022 — A/B 실험 지표 확장 (정확도·정밀도·재현율·F1·PR-AUC·logloss)

날짜: 2026-08-13 · 커밋: 636814c

## 무엇을

- `experiments/ab_direction/common.py`: `_f1_best` → `_metrics_best` —
  F1 최대 임계에서의 정확도·정밀도·재현율·F1 + 임계 무관 PR-AUC·logloss 를
  cv(코드별 fold 평균±편차)·cross(방향별) 결과에 모두 기록
- `show_metrics.py` 신설 — JSON → markdown 표 전체
  (`output/ab_direction/metrics_summary.md` + stdout)
- 0021 커밋 해시 백필 (4019a0d)

## 왜

사용자 요청: "정확도·정밀도·재현율·F1·loss 를 base/A/B 각각 보고 싶다".
연차 보고서 지표(정확도·F1·재현율)와 같은 축으로 A/B 를 비교할 수 있게 됨.

## 리뷰 포인트

- 재실행 결과 F1·PR-AUC 는 이전 실행과 동일 (시드 고정 재현성).
- 정확도 착시 실증: base 의 TIMEOUT 2종은 F1 0.03~0.21 인데 정확도는
  0.986~0.999 — "정확도 단독 제출 금지" 근거 데이터가 표로 확보됨.
- **logloss 해석 주의**: scale_pos_weight 로 확률이 부풀려져(보정 전)
  순위가 완벽해도 logloss 가 클 수 있다 (예: REINIT A/B 0.598, FATDMA
  0.429 — F1 1.000 인데도). 운영에서는 judge 층 캘리브레이션이 이를
  교정하므로 이 실험의 logloss 는 참고용. A/B 우열 판단은 F1·PR-AUC 로.

## 검증

- cv/cross 6실행 재수행 → metrics_summary.md 생성 확인
- make_figures.py 하위 호환 (f1_mean·pr_auc 키 유지) — 그림 재생성 정상
