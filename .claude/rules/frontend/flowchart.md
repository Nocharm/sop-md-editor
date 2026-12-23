---
paths:
  - "frontend/src/components/editor/flow-*"
  - "frontend/src/components/editor/kept-flow-banner*"
  - "frontend/src/test-utils/flow-*"
  - "frontend/src/lib/flow-*"
  - "frontend/src/lib/{api-flowchart,kept-flow,use-kept-flows,use-flow-drawing,use-flow-reveal}*"
  - "frontend/src/lib/{use-block-opening,use-undo-keys,use-mount-focus}*"
---

# 흐름도 그리기

경로는 `frontend/` 기준. 계약 `docs/architecture/flowchart-api.md`.

## 자료와 셈

- `src/lib/api-flowchart.ts` — 계약 `docs/architecture/flowchart-api.md`의 꼴과 길 셋(`parseFlowchart` · `drawFlowchart` · `formatFlowchart`).
- `flow-model.ts`
  - 그래프 고치기(순수, 바뀐 것이 없으면 받은 객체 그대로 — 아무것도 달라지지 않는 되돌리기가 없다): `moveBox`(칸 · 새 행과 열 · 자리 바꾸기, 하나를 옮기면 그려진 칸을 모든 상자에) · `stepBox` · `insertBoxOnArrow` · `addNextBox`(나가는 화살표가 하나뿐인 처리 · 시작/끝이면 그 사이에, 판단이면 새 갈래) · `connectBoxes`
  - `pinDrawnCells`(적용할 때 — 하나라도 자리를 정했으면 모든 칸을, D45) · `setDirection` · `clearCells` · `matchDrawnArrow`(낡은 그림의 선 → 지금 그래프), 기록 `FlowHistory`(`recordEdit`의 mergeKey가 한 칸에 이어 친 글을 한 번에 되돌리게 묶고 `endTyping`이 끊는다)
  - `createBoxId`(이 창에서 지운 번호 · 원문의 흐름도에 있던 번호도 다시 쓰지 않는다 — 다른 언어의 옛 상자와 짝이 되지 않게). **자리 없는 상자를 어디 놓는지는 서버만 안다** — 칸은 그린 그림(`DrawnFlow`)에서 읽는다.
- `flow-geometry.ts` — 놓은 자리 → 칸(`findDropSpot`)과 그 표시 · 끄는 동안의 곧은 선 · 여는 때와 고른 상자가 밖일 때의 보기.
- `use-flow-drawing.ts` — `useFlowDrawing`(조용해지면 `DRAW_DELAY_MS` 뒤 draw, 늦은 답은 버림, 실패하면 앞 그림을 두고 까닭 · `retry`로 다시). 시험 견본은 `src/test-utils/flow-fixtures.ts`(서버 그림을 흉내 낸 `drawGraph`).

## 그리기 창

- `src/components/editor/flow-dialog.tsx`(`FlowDialog` — 그래프 · 고른 것 · 되돌리기를 든다. `source`가 null이면 새 흐름도로, 원문의 언어로 시작 → 처리 → 끝. 머리에 `flow-undo` · `flow-redo` · `flow-auto-layout` · `flow-shortcuts` · `flow-cancel` · `flow-apply`, 왼쪽 `flow-palette.tsx`(`flow-add-<kind>` — 끌어 놓거나 눌러 더한다). 적용 `flow-apply`는 지금 그래프의 그림을 받은 뒤(아직이면 먼저 청한다) `pinDrawnCells` → `formatFlowchart` → `onApply(서버가 쓴 글)`이고, 너무 커서 그릴 수 없으면 막는다(`isTooBigToDraw` — format은 받아 주지만 넣으면 다시 열 수 없다). 그림을 못 받았으면 `flow-draw-again`. 적용하지 못하면 창과 그림을 둔 채 까닭 `flow-error`와 `flow-copy`. 읽지 못한 줄 `flow-lost-lines`(알림들은 `flow-notices.tsx`), 고친 뒤 닫으면 한 번만 묻는다 `flow-unsaved` · `flow-stay` · `flow-leave`).
- 가운데 `flow-canvas.tsx` — **React Flow(`@xyflow/react`)를 들이는 유일한 파일**(ESLint가 막는다), `next/dynamic`으로 창을 열 때만 받고 조각을 못 받으면 그 칸에만 `flow-canvas-missing`. React Flow에는 끌기 · 변에서 잇기 · 확대만 맡기고 상자 크기 · 선 · 글 줄은 서버 값 그대로 그린다.
- **그림 위에서 다 고친다(설계 S15)** — 변의 `+`(`flow-handle-<id>-<변>`)는 누르면 그쪽에 새 상자, 끌면 잇기, 빈 곳에 놓으면 거기에 새 상자. 화살표가 들어오거나 글이 달린 화살표가 나가는 변에는 두지 않는다(`findBusySides`). 두 번 누르기 · F2 · Enter는 그 자리에서 쓰기(`flow-box-writer` — 창이 든 `writingId`, 방금 더한 상자는 새 그림이 온 뒤에 열린다). 고른 상자 곁의 도구 `flow-box-tools`(다른 상자와 화살표 글을 덮지 않는 쪽에 — `findToolsSide`), 고른 화살표 곁의 `flow-arrow-tools`(판단이면 답 `flow-answer-<i>` — 화면이 아니라 원문의 언어로)와 양 끝 `flow-arrow-end-<source | target>`. 화살표를 고르면 상자의 것은 거둔다. 얹는 부품은 `flow-canvas-parts.tsx`(React Flow를 들이지 않는다).
- **빠진 것 알림** `flow-checklist` — 시작 · 끝의 수는 화면이 세고(`countEnds`), 나머지는 draw의 답에 실린 서버 검사(`flowchart_branch` · `flowchart_unlinked` · `flowchart_box_empty`)를 센 것이다. 누르면 `args.id`의 상자로. 막지 않는다.
- 그림은 글을 치는 동안만 조용해지기를 기다려 청하고, 상자 · 화살표를 고친 것은 바로 청한다(`useFlowDrawing`의 `isTyping`).
- 꼴은 `@layer xyflow`(차례는 `globals.css` 맨 위). testid `flow-box-<id>`(`data-kind` · `data-row` · `data-col` · `data-picked`) · `flow-line-<graph.arrows 자리>` · `flow-drop-mark`. 오른쪽 `flow-inspector.tsx`(300px, 이 칸만으로 다 그릴 수 있다) — 고른 상자 `flow-box-kind-<kind>` · `flow-box-text` · 나가는 화살표 `flow-arrow-<i>`(그 상자에서 몇째, 0부터 — `flow-arrow-<text | target | insert | delete>-<i>`) · `flow-next-box` · `flow-connect-target` + `flow-connect` · `flow-box-delete`, 안 골랐으면 `flow-box-list`(`-<id>`) · `flow-direction`.
- 훅: `use-undo-keys.ts`(창 안 Ctrl+Z — 글 칸에 친 글이 있으면 그 칸에 맡긴다) · `use-mount-focus.ts`(창이 열린 뒤 첫 포커스) · `use-flow-reveal.ts`(고른 상자를 보이는 곳으로). 시험에서는 그림 칸을 `src/test-utils/flow-canvas-stub.tsx`로 바꾸고(`vi.mock`), 진짜 React Flow는 `flow-canvas.test.tsx`만 쓴다.

- **상자의 링크(S13)** — 상자 곁의 도구 `flow-tool-link`와 오른쪽 칸 `flow-box-link`(어디로 가는지) · `flow-box-link-remove`. 고르는 창은 원문과 같은 `link-picker.tsx`를 창 안에 연다 — 열린 동안 `use-undo-keys`는 쉰다(찾기 칸의 Ctrl+Z가 그림을 되돌리지 않게). 갈 수 있는 곳 `places`와 저장을 시키는 `onListPlaces`는 편집 화면이 준다. 상자의 작은 화살표 `mark`는 서버가 준 선 그대로 그린다.

## 창을 여는 길 셋

- 넣기 메뉴 `insert-flowchart` · 줄 첫머리 `/flowchart`(둘은 커서가 흐름도 안이면 그것을, 아니면 새 흐름도) · 미리보기의 흐름도 두 번 누름(`preview-pane` `onOpenFlowchart` — 읽기 전용이면 null이라 여느 글처럼 낱말을 고른다. 의견을 남길 수 있을 때는 첫 누름이 상자나 흐름도 전체를 고르고 원문으로는 가지 않으며, 둘째 누름에 고르기를 거두고 연다).
- 표 창과 흐름도 창을 `src/lib/use-block-opening.ts` `useBlockOpening` 하나가 연다: 보인 미리보기의 줄 → `findBlockRange` → `BlockTarget`(흐름도는 `parseFlowchart`까지 `FlowTarget`), 여는 동안 · 열린 동안 바뀐 글은 `EditTracker`. **첫 미리보기가 오기 전에는 기다렸다가 판단한다** — 모르는 채 "밖"으로 보면 흐름도 안에 흐름도를, 표 안에 표를 넣는다.
- 한도를 넘었거나 읽지 못했거나 그사이 바뀌었으면 열지 않고 넣기 막대 곁 `flow-open-note` · `table-open-note`(`data-kind` waiting · no-preview · opening · changed · too-big · failed)에 까닭. 두 번 누름은 **첫 누름이 닿은 그림**으로 정한다 — 첫 누름에 원문이 그 줄로 굴러 미리보기도 움직인다.
- 그 사이 새 미리보기가 왔으면 같은 표지의 새 그림에서 줄을 읽는다(없으면 열지 않는다). 적용은 고치던 흐름도면 그 줄만, 새것이면 커서 아래에(목록 항목 안이면 들여서).

## 그리던 흐름도 남기기

- 그리기 창이 **고칠 때마다** 이 탭에 남긴다 — 로그인이 끝나거나 새로 고쳐도 같은 사람이 이어서 그린다. `src/lib/kept-flow.ts` — 열쇠 `smde.keptFlow.2.<로그인 id>.<판 id>.<언어>`(`tab-storage.ts`, 남기는 꼴을 바꾸면 번호를 올린다)에 흐름도마다 `KeptFlow`(그래프 + `FlowOrigin` = 블록 표지 · 그리기를 시작한 때의 블록 글, 새 흐름도면 둘 다 null).
- 적용했거나 버리거나 처음으로 되돌리면 지우고, 창을 띄운 채 화면을 떠나면 남는다. 그 흐름도를 열면(`findKeptFlow` — 표지로, 표지가 없었으면 글로) 창이 먼저 묻는다: `flow-kept`(`data-kind` same · changed = 그사이 원문이 바뀜 · gone = 원문에 없음) · `flow-kept-resume` · `flow-kept-discard`, 정하기 전에는 도구 줄과 그림이 `inert`이고 닫으면 그대로 남는다.
- **changed는 그대로 적용하지 않는다** — 적용할 때 `flow-overwrite`(`-stay` · `-apply`)로 한 번 더 묻는다. 새 흐름도를 넣을 때는 원문에 없는 것(`findLooseFlow`)을 내놓는다. 편집 화면에는 남아 있다는 막대 `kept-flow-banner`(`editor-kept-flow` · `-copy` · `-discard`), 훅은 `use-kept-flows.ts` `useKeptFlows`.
- **적용이 어떤 까닭으로든 실패하면 그린 것을 가지고 나갈 길이 있다**(`flow-notices.tsx` `FlowProblem`): `flow-copy`는 서버가 쓴 글이 있으면 그것, 없으면 `flow-outline.ts` `describeFlowchart`의 상자 · 화살표 목록(흐름도 문법의 사본이 아니다 — 문법은 서버만 쓴다). 401이면 창 안의 `flow-signin`(+ `flow-signin-note`)이 편집 화면의 다시 로그인과 같은 길로 가고, 이 탭에 남기지 못했으면 떠나지 않는다.
