# 0024 — variant별 진단 그림 세트 (diagnose fig3~8 스타일, base/A/B 각 6장)

날짜: 2026-08-13 · 커밋: 960746d

## 무엇을

- `common.py` cv_eval 확장: 전 코드 fold 예측 저장(SAVE_PREDS=EVENT9) +
  fold 0 학습 곡선(train/평가 fold, logloss·aucpr)과 best_iteration 기록
- `make_variant_reports.py` 신설 — diagnose_model_a.py 의 fig3~8 을
  variant 마다 재현: 성적 총괄 히트맵 / 학습 곡선 2종 / PR 곡선 9칸 /
  혼동행렬 9칸 / 과적합 간극. 산출: `figures/{base,A,B}/` 각 6장
- 원본은 test 성적이지만 봉인 규칙 때문에 **그룹 CV 성적**으로 제작(제목 명시)

## 왜

사용자가 원한 것은 기존 파이프라인 진단 그림(fig3~8)을 base/A/B 별로 보는
것 — 두 차례 형식 오해(표, 지표별 막대) 끝에 예시 이미지로 확정.

## 리뷰 포인트

- fig3 히트맵 수치는 5 fold 예측 **합산 + 단일 임계** 기준이라 fold 평균표
  (metrics_summary.md)와 소수점이 다를 수 있다 (예: base UNDER F1 0.751
  vs fold 평균 0.775) — 둘 다 정당한 집계, 기준을 그림 제목에 명시
- 학습 곡선은 fold 0 대표 1개 (5 fold 전부는 비용 대비 정보 중복)
- A/B 의 TIMEOUT 곡선은 평가 fold 가 0라운드부터 1.0 — 전방 정렬 후 신호가
  자명해져 나무 몇 그루로 끝난다는 뜻 (과적합 아님, 규칙 재현)

## 검증

- 재실행 후 18장 생성, base fig3 / A fig5 / B fig7 육안 검수 — 원본 스타일
  (Blues 히트맵·train/valid 색·점선 조기종료) 일치 확인
- F1·PR-AUC fold 평균은 이전 실행과 동일 (시드 고정)
