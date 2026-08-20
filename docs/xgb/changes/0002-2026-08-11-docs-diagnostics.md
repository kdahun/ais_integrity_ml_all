# 0002 — 설명 문서 + 진단 도구 + 학습곡선 기록

- 날짜: 2026-08-11
- 관련 커밋: f5acb53

## 무엇을 바꿨나

- `docs/HOW_IT_WORKS.md` (신규) — 초심자용 전체 설명서 (파이프라인·하이퍼파라미터·성적 읽는 법)
- `docs/FEATURES.md` (신규) — 입력 feature 30개 설명표. HOW_IT_WORKS 의 "27개" 오기 수정
- `scripts/show_inputs.py` (신규) — feature 결측률 + 예시 메시지 4건 출력
- `scripts/diagnose_model_a.py` (신규) — 진단 그림 8장 생성 (output/model_a/fig/)
- `scripts/train_model_a.py` (수정) — eval_set 에 train 추가, eval_metric 에
  logloss 추가, 학습 곡선(curves)을 metrics_{code}.json 에 저장
- `scripts/summarize_model_a.py` (수정) — vessels.parquet 실제 스키마('판정',
  선박×장소 단위)에 맞춰 MMSI 별 최악 판정으로 축약 후 대조
- `CLAUDE.md`, `docs/changes/` (신규) — 커밋마다 변경 기록을 남기는 체계 도입

## 왜 바꿨나

사용자가 ML 배경 없이 결과를 검증할 수 있어야 함 — "코드가 도는지, 하이퍼
파라미터가 뭔지, 분할·지표가 어떻게 되는지"를 문서와 그림으로 확인 가능하게.
학습 곡선 기록은 과적합 진단(train↑ valid→ = feature 부족 서명)을 위해 필요.

## 리뷰 포인트

- train_model_a.py 의 eval_set 순서: [(train), (valid)] — **조기 종료는 마지막
  eval_set 의 마지막 metric(valid aucpr) 기준**. 순서를 바꾸면 train 기준으로
  멈추는 조용한 버그가 된다.
- 곡선 기록을 추가해도 모델 성적은 이전 커밋과 동일해야 함 (동일 시드·파라미터).
- diagnose 의 분할 재계산은 train 때와 같은 시드(42) — split_by_mmsi 가
  결정적이므로 두 스크립트의 분할이 일치한다는 가정에 의존.
- 진단 그림의 정확도 지표는 참고용 — 불균형 탓에 INTR_OFFENSE 는 정확도
  0.999 에 F1 0.000 (그림에 주석 있음).

## 검증

- 재학습 후 9개 코드 test PR-AUC 이전과 동일 (RI_TOO_FAST 0.7340 등) — 곡선
  기록이 성적에 영향 없음 확인
- 그림 8장 생성 및 육안 확인 (한글 폰트, 레이아웃, fig1 제목 겹침 수정)
- show_inputs.py: Type3 의 timeout 계열 100% NaN 등 결측 구조 확인
