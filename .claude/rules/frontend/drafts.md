---
paths:
  - "frontend/src/components/drafts/**"
  - "frontend/src/app/documents/*/revisions/*/drafts/**"
  - "frontend/src/lib/draft-focus-model*"
---

# AI 초안 확인

경로는 `frontend/` 기준(설계 §15 S17). 한 문단씩 원문과 AI의 글을 크게 놓고 확인 · 고치기 · 버리기 · 다시 만들기. 자료와 요청은 나란히 보기와 같은 `lib/use-pair-work.ts` 하나다(`pairs.md`) — 여기서 새 길을 내지 않는다.

- `app/documents/[id]/revisions/[rid]/drafts/page.tsx` — `?block=`부터. 들어오는 곳은 셋: 편집 화면의 검사 판(`check-open-drafts`) · 나란히 보기의 AI 줄(`pairs-open-drafts`) · 점검 보고서(`report-open-drafts`).
- **확인한 것도 목록에 남는다**(`known` — 이 화면이 본 초안). 버린 것은 빠지고(`dropped`), 다시 만들려고 버린 것은 `emptied`라 "확인함"으로 세지 않는다. 상태 네 가지는 `draft-focus-model.ts` `listItems` 한 곳.
- 글은 서버가 나눈 조각(`GET …/pairs/{표지}`의 `pieces`)이다 — 문단은 크게 하나, 표와 흐름도는 조각마다 나란히, 나눌 수 없으면(`null`) 그린 모습과 편집 화면으로 가는 길. 고쳤으면 `PUT …/pieces`가 저장과 확인을 함께 하고, 거절되면 고친 글과 까닭을 둔 채 머문다. 앱이 먼저 견준 것(`facts`)은 표시일 뿐 막지 않는다.
- `piece-field.tsx` — 글자 칸의 글은 투명하고 뒤에 겹친 같은 글이 보인다: 숫자와 단위를 칠하고, 링크의 주소 · 굵게의 별표는 흐리게(`lib/piece-text.ts` `splitPiece`). 두 겹의 글꼴 · 여백이 같아야 하니 `TEXT_CLASS` · `SIZE_CLASS`를 함께 쓰고, 글자의 폭을 바꾸는 꼴(굵게 · 기울임)은 쓰지 않는다. 읽기만 하는 원문은 표시를 걷고 링크는 이름표만 보인다.
- **읽지 않은 초안을 확인하지 않게** — 항목마다 새로 마운트되며 확인 단추에 포커스가 가고(Enter로 잇는다), 글쇠로 누른 것은 `CONFIRM_HOLD_MS` 안과 누른 채 둔 동안 듣지 않는다. 그사이 글이 바뀌었으면 알림을 보이고 한 번 더 누르게 한다(`judgeConfirm`). 장을 한꺼번에 확인할 때는 묻는다.
- 확인하면 그 문단에 `HELD_STEP_MS` 머물다 넘어간다(`use-held-step.ts`, S37). 그 사이 상태는 이미 confirmed라 단추가 "다음"이다 — 이어 누른 Enter가 읽지 않은 다음 것을 확인하지 않는 까닭이니, 이 차례를 바꾸지 않는다.
- testid `draft-*` · `drafts-*`.
