# 다음 세션 시작 프롬프트

아래 블록을 그대로 붙여넣으면 된다. 세부는 `NEXT_SESSION.md` 가 갖고 있으므로
프롬프트는 **어디를 읽고 무엇부터 할지**만 정한다.

---

## 기본 — 이어서 작업할 때

```
ais_integrity 생성데이터·ASM 트랙을 이어서 진행한다.

먼저 읽을 것 (이 순서로):
  1. docs/datagen/NEXT_SESSION.md   ← 상태·명령·함정·결정이 전부 여기
  2. docs/datagen/DESIGN.md §0      ← 확정 의도. 뒤집지 말 것
  3. docs/datagen/RESULTS.md §4·§8  ← 측정값과 미결

브랜치가 main 이 아니다. 확인하고 시작할 것:
  ais_integrity                    docs/datagen-pipeline
  integrity_msg_generator_datagen  feat/data-gen

이번 작업: 적재기에 ASM(!ABADM) 분기를 넣는다.
지금은 ASM 행이 버려지는 것에 더해, ASM 뒤의 $AIVSI 를 AIS 가 먹어
VDM↔VSI 짝짓기가 통째로 무너진다. NEXT_SESSION.md §2 에 고칠 파일 4개가 있다.

작업 방식:
  · 기능 하나씩 구현 → verify.py 통과 확인 → 커밋 → 다음
  · 실행(학습·채점·서버)은 돌리기 전에 물어볼 것
  · 백그라운드에 뭘 남겼으면 반드시 알릴 것
```

---

## 변형 — 다음 주 논의를 먼저 할 때

```
ais_integrity 생성데이터 트랙의 미결 사항을 정리하고 싶다.

docs/datagen/NEXT_SESSION.md 와 RESULTS.md §8 을 읽고,
미결 5개 각각에 대해 "지금 아는 것 / 확인하려면 무엇을 재야 하는지 /
결정이 뒤의 작업을 어떻게 가르는지" 를 정리해 줘.

특히 §8-1(룰베이스가 주입된 위반 다섯을 0건 잡는 것)은
생성기 저장소의 Java 채점기가 같은 데이터에서 91~100% 를 보고했다.
둘 중 어느 쪽이 맞는지 한 건씩 대조해 확정하는 것이 1순위다.

코드는 아직 고치지 말고 분석과 근거만.
```

---

## 변형 — 상태만 빠르게 확인할 때

```
docs/datagen/NEXT_SESSION.md 를 읽고,
지금 어디까지 왔는지 · 바로 이어갈 곳이 어디인지 · 막고 있는 것이 무엇인지
세 문단으로 요약해 줘. 코드는 건드리지 말 것.
```
