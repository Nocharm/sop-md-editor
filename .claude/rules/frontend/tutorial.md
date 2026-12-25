---
paths:
  - "frontend/src/components/tutorial/**"
  - "frontend/src/lib/{tutorial,use-tutorial,api-practice}*"
---

# 튜토리얼 (설계 §15 S36)

경로는 `frontend/` 기준. 연습 문서의 자료와 빠지는 곳은 `.claude/rules/backend/practice.md` · `docs/architecture/practice-api.md`.

- **화면의 부품은 튜토리얼을 모른다.** `lib/tutorial-screen.ts`가 testid와 편집기(`EditorView.findFromDOM`)로만 읽고, 층(`tutorial-layer.tsx`, 레이아웃에 하나)이 위에 얹는다 — 부품에 튜토리얼용 props나 갈래를 넣지 않는다. 편집기는 보이는 줄만 그리니 글은 DOM이 아니라 편집기의 상태에서 읽는다.
- 장면은 `lib/tutorial-scenes.ts` 하나(순수) — 단계마다 화면 · 밝힐 곳(앞의 것부터 있는 것 하나) · 넘어가는 때. 할 일이 있는 단계는 `isDone`이나 `leadsTo`로 저절로 넘어가고 "다음"이 없다. 글을 치는 단계는 저장까지 기다린다 — 치는 도중에 넘어가지 않게. **짚는 testid · 라벨 · 표지를 바꾸면 `tutorial-scenes.test.ts`가 잡는다**, 누르는 차례가 바뀐 것은 스모크 31 · 32가 잡는다.
- 단계가 바뀌면 카드가 보이기 **전에** 커서와 자리를 놓는다(`use-tutorial.ts`의 layout effect) — 다음 간격까지 미루면 그 틈에 누른 것이 앞 단계의 커서에 들어가고 단계가 넘어가지 않는다(2026-12-25 스모크가 잡음).
- 카드 글은 `tutorial.<역할>.<장면>.<단계>.do | 1 | 2 | 3`(두 언어, S34의 말투) — 할 일 한 줄과 짧은 줄 셋까지. 단추 이름은 화면의 라벨 그대로 부른다(시험이 대조하는 목록에 더한다).
- **밝은 테는 누름을 막지 않는다** — 다른 곳을 눌러도 화면은 여느 때처럼 움직이고, 길을 잃으면 카드가 "그 화면으로 이동"을 준다. 창(`<dialog>`)이 열리면 카드를 그 창 안에 그린다(밖은 inert라 눌리지 않는다). 카드를 누르면 검사 판은 닫힌다(바깥 누름) — 판을 열어 둔 채 하는 단계에는 "다음"을 두지 않는다.
- 어디까지 했는지는 장면까지만 `me.preferences.tutorial`에 있다(다른 PC에서도 잇는다). 장면 안의 단계는 새로 고치면 처음부터 — 단계마다 커서와 자리를 스스로 놓으니(`cursor` · `show`) 장면의 첫 단계는 어느 상태에서나 시작할 수 있어야 한다.
- 건너뛴 장면의 오류는 확정에서 막힌다 — 막힘 창이 뜨면 카드가 "남은 오류 정리"로 바뀌고(`detour`) 서버가 정리한 뒤 화면을 새로 연다.
- 시작하는 곳은 둘 — 첫 화면의 카드(`start-cards.tsx`, 한 번 시작하거나 닫으면 다시 나오지 않는다)와 왼쪽 막대의 물음표(`help-menu.tsx`). 둘 다 `use-tutorial-start.ts`를 쓴다.
