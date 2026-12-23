---
paths:
  - "frontend/src/components/review/**"
  - "frontend/src/components/editor/editor-side*"
  - "frontend/src/app/documents/*/revisions/*/review/**"
  - "frontend/src/app/review.css"
  - "frontend/src/test-utils/review-*"
  - "frontend/src/lib/{api-review,block-text,review-model,review-errors,reveal-model,picked-text,thread-requests}*"
  - "frontend/src/lib/{unsent-work,use-unsent-work,use-editor-review,cm-review-marks,use-side-work,use-cursor-block}*"
  - "frontend/src/lib/{use-text-selection,use-text-highlights,use-flow-texts,use-reveal,use-kst-today,use-focus-move,use-on-visible,use-on-earlier-answer}*"
---

# 검토 — 의견 · 차수

경로는 `frontend/` 기준. 계약 `docs/architecture/review-api.md`.

## 자료와 훅

- `app/documents/[id]/revisions/[rid]/review/page.tsx`(검토 화면 — `?lang`(없으면 화면 언어 → 첫 원문) · `?thread`)
- `review.css`(미리보기 위 검토 표시 — `::highlight(review-open | review-selected)` · 고른 문단 테두리 `[data-review-current]`(AI 초안이면 그 점선을 남기고 안쪽 그림자로) · 흐름도의 상자 · 화살표 글은 상자 테두리의 색과 굵기로 `[data-review-open | picked | current]` · 고르는 중인 흐름도 전체는 그림의 테두리, 문서 모양이 아니라 얹는 표시라 `preview.css`와 따로)
- `src/lib/api-review.ts` — 계약 `docs/architecture/review-api.md`의 꼴과 길 전부(차수 · 의견 · 글 · 받기 · 나에게 온 것 — 받기와 차수 만들기는 편집 화면이 쓴다. `acceptThread(의견, version, 제안 글)`의 제안 글은 누른 카드가 보이던 `suggestion_text` 그대로).
- `block-text.ts`
  - 블록 글(순수 DOM, 서버 `app/dialect/positions.py` `read_visible_text`와 같은 규칙 — 두 쪽 시험이 `backend/tests/review/block_text_cases.json`을 같이 본다): `readBlockText` · `buildAnchorFromRange`(고른 범위 → 닻, 문맥은 32글자, 앞 문단 맨 끝에서 끌기 시작했으면 골라져 보이는 다음 블록) · `findBlockAt`(그 자리의 블록 — 조항 번호는 블록 글 밖에 그려져, 번호에서 끌거나 누른 것은 곁의 글로 본다) · `findBlockRange`
  - `findMarkRange`(그 자리의 글이 고른 글과 같을 때만 — 칸 경계 · 줄바꿈은 빈칸으로 봄) · `isPointInRange` · `readTopBlock`(언어를 바꿀 때 읽던 블록과 높이). 그린 흐름도는 `<g>`마다 한 줄이고 닻은 상자 하나를 넘지 않는다(여럿을 끌면 첫 상자까지 — 서버가 걸친 것을 거절한다), 자리를 재고 표시하고 굴릴 때는 글이 아니라 그 상자(`findFlowText`)로.
  - 그림째 고른 범위는 글 없는 닻(`quote: ""`, 흐름도 전체)이고 `findFlowPart`가 닻에서 그 상자나 그림을 찾는다.
- `review-model.ts` — 카드 거르기(`keepIds`는 거르기에 걸려도 남긴다) · `placeThread` · `diffWords`(낱말 비교) · `toTextMark`(칠할 글 — 받은 제안의 자리에는 넣은 글) · `ComposeDraft`(다시 고르면 쓰던 글을 이어받는 `buildDraft`) · `ThreadRequest`(카드가 부르는 쪽에 부탁하는 일) · `CardWork`(카드 하나에서 하던 일 — 쓰던 답글 · 고치던 글 · 보내는 중 · 안 된 까닭, 되면 `clearSentWork`가 함께 간 글만 비움) · `buildReviewHref`(언어 · 의견까지) · 마감 · 때 · 이름.
- `reveal-model.ts` — 굴릴 만큼(`computeReveal`) · 고른 글 옆 도구 자리(`placeToolbar`).
- `use-on-visible.ts`(탭으로 돌아옴)
- `use-on-earlier-answer.ts`(화면을 열 때 이미 보내는 중이던 것이 풀림 — 보내는 사이 화면 · 언어를 옮겼다 곧바로 돌아온 화면이 목록을 다시 읽는다)
- `use-text-selection.ts`(칸 안 고르기가 끝나면 범위와 마지막으로 누른 자리(글쇠로 골랐으면 null), 풀리면 null — 끄는 동안과 `data-selection-tool` 안의 누름은 무시)
- `use-text-highlights.ts`(CSS Custom Highlight — 이름이 문서에 하나라 한 화면에 한 번, 없는 브라우저는 고른 블록에 테두리만, 흐름도의 글은 늘 상자에 표시)
- `use-flow-texts.ts` `useFlowTexts`(흐름도를 글쇠로 — 그림마다 Tab 한 자리로 그림에 서고 거기서 Enter · Space면 흐름도 전체, 화살표 키로 글에 옮겨 가면 그 글, 고를 수 있을 때만 `role` · `tabindex`를 단다. 골라 둔 것의 표시도 여기서)
- `use-leave-warning.ts`(`useLeaveWarning` — 잃을 글이 있을 때만 `beforeunload`, 차수 창 · 흐름도 창이 쓴다 · 보내지 않은 의견은 인증 층의 `useTabTextWarning`)
- `use-focus-move.ts`(보낸 뒤 갈 곳을 잃은 포커스를 새 카드로 · `isFocusFree` — 그 사이 사람이 옮겨 갔으면 빼앗지 않는다).
- **보내지 않은 글은 `unsent-work.ts`가 든다** — 새 의견 초안과 카드마다 하던 일(`CardWork`)을 사람 · 판 · 언어마다 하나로. 화면이 아니라 모듈이 들어 앱 안의 다른 화면에 다녀와도 남고 보내는 사이 떠나도 답이 오면 비워진다, 쓴 글은 `smde.unsentReview.1.<로그인 id>.<판 id>.<언어>` sessionStorage에도 둬 새로 고침 · 다시 로그인 뒤에 되살린다(보냈거나 버리면 지움, 꼴을 바꾸면 번호를 올린다). 같은 탭에 다른 사람이 로그인하면 지운다(위 `tab-storage.ts`). 화면은 `use-unsent-work.ts` `useUnsentWork(판 id, 언어)` → `cards`(`ThreadPanel`의 `work`) · `compose`(`post`가 보낸 초안일 때만 비운다, 보낼 꼴은 `buildThreadInput`) · `isSending`(답을 기다리는 의견 · 답글이 있다 — 이 화면이 뜨기 전에 보낸 것도). 두 화면이 같이 쓰는 나머지: `picked-text.ts` `readPickedText`(고른 글의 닻 + 도구 자리 + 어떻게 골랐는지 `how`, 흐름도 전체면 누른 자리 곁에) · `selectFlowPart`(누른 상자의 글 전체나 — 빈 곳 · 선이면 — 흐름도 전체를 브라우저의 고르기로, 그다음은 끌어 고른 것과 같은 길) · `releaseFlowPart`(골라 둔 것을 다시 누를 때마다 — 풀지 않으면 두 번 눌러도 낱말이 골라지지 않는다) · `getPickKey`(도구의 key)
- `thread-requests.ts` `sendThreadRequest`(카드의 부탁 → API, 받기 · 받기 취소는 빼고)
- `review-errors.ts` `describeReviewError`(안 된 까닭을 말로 — 답이 끊긴 것(`isAnswerLost` — 이미 됐을 수 있다)과 친 글을 저장하지 못해 보내지 않은 것(`autosave-model.ts` `UnsavedTypingError`)을 가른다). 부탁이 안 되면 어떤 까닭이든 목록을 다시 읽는다.

## 카드와 칸 — `src/components/review/`

- `src/components/review/`
  - 카드 · 칸 · 쓰기는 자료와 처리기를 props로만 받아 검토 화면과 편집 화면이 같이 쓴다. `review-screen`(검토 화면 한 언어 — 자료 셋(차수 · 의견 · 그린 문서)을 읽고 API를 부르는 곳. 언어를 바꿔도 다시 마운트하지 않아 읽던 블록에서 잇는다, 보내는 동안은 새 의견을 시작하지 못한다, 의견의 `versions`가 그린 원문 version과 다르면 `review-stale-bar` · `review-refresh`, 받기 · 받기 취소는 가리고 카드에 `review-open-in-editor-<id>`)
  - `review-header`(`review-round-chip` · `review-general-add` · `review-done` · `review-undo-done` · `review-open-editor`(서버 `can_write`일 때)) · `thread-panel`(거르기 한 줄 — `review-count`는 보이는 쪽의 수(열린 것이면 열린 수) · `review-filter-state | person | block` · `review-empty`, 카드마다 하던 일은 `work`로 받는다, 지워진 의견에 쓰던 글은 `review-orphan-<id>`, `focusKey`가 바뀌면 고른 카드로 포커스, `top` = 편집 화면의 차수 요약 자리 · `composer` = 새 의견 쓰기)
  - `thread-card`(머리의 그림은 `pickLook` — 열린 것은 종류, 닫힌 것은 끝난 꼴. 닫힌 카드의 단추는 닫은 사람 줄에 올렸을 때만, `review-card-<id>` `data-kind | state | anchor | selected`, 고른 글은 `-quote-` · 제안은 `-suggestion-` · 따라 고칠 것은 `-origin-`(그 받기가 취소됐으면 서버의 `is_undone`으로 이름과 글이 "되돌릴 일" — `getTaskKey`), 까닭 한 줄은 낡음 `-stale-` · 넣을 수 없는 제안 `-blocked-`(`apply_blocked`) · 받은 글이 원문에서 사라짐 `-accept-lost-`(받은 의견에 서버가 `reopen`을 줄 때), 단추 `review-action-<action>-<id>`(`resolve`는 `apply` = 반영함과 `resolve` = 닫기 둘), 답글 칸 `review-reply-input-<id>`은 고른 카드에만 — 쓰던 글이 있으면 거절 · 닫기에 함께 실리고, 답글을 달 수 없게 되면 읽기 전용으로 남는다(`review-reply-locked-<id>`), 고치던 글이 지워졌으면 `review-edit-lost-<id>`, `hiddenActions` + `openHref`)
  - `message-item`(`review-message-<id>` · `-edit-` · `-delete-` → `-delete-confirm-`, 고치기 칸은 `review-message-form-<id>-*` — 카드에 하나씩, 고칠 수 없게 되면 읽기 전용으로 남는다) · `thread-composer`(`review-compose-*`, 글은 부르는 쪽이 든다, 제안 칸의 줄바꿈은 빈칸, `lockedReason`이면 읽기 전용 + `-locked`)
  - `unsent-note`(보낼 수 없게 된 글의 까닭 · 복사 `<id>-copy` · 버리기 `<id>-discard`) · `selection-toolbar`(`review-toolbar-comment | suggest` — 흐름도 전체에는 의견만, 글쇠로 고른 흐름도의 것이면 포커스를 받고 Escape면 돌려준다, 두 번 누를 수 있는 흐름도를 눌렀으면 0.3초 늦게 보인다. 링크가 있는 상자면 `review-toolbar-follow` — 의견을 남길 수 있는 동안 상자를 누르는 것은 고르기라(D51) 여기서 간다. 고를 수 없는 때에는 누르면 바로 가고, 글쇠로도 `use-flow-texts.ts`가 링크가 있는 상자에만 Tab을 준다) · `round-chip`
  - `review-requests`(홈 — 없으면 아무것도 없음, `review-request-<판 id>`).

## 차수 창

- `src/components/review/` `round-summary`(검토자는 칩 `round-person-<login>` — 끝냈으면 초록 체크, 아니면 시계, `round-open | edit | send | close | discard`, 닫기 · 버리기는 `-confirm`을 한 번 더, 메일이 꺼진 서버면 `round-send`가 보내지 않고 차수 창을 연다 — 직접 알릴 링크가 거기 있다, 거절된 까닭은 그 차수가 바뀌면 지운다) · `round-dialog`(`round-due` · `round-message` · `round-save-draft` · `round-submit` · `round-error` · `round-mail-off` · `round-copy-link`, 적은 것을 둔 채 닫으면 `round-unsaved`로 한 번 묻는다 — `round-stay | leave`, 브라우저 창을 닫을 때도) · `reviewer-picker`(`round-reviewer-search` · `round-reviewer-option-<login>` · 고른 사람 `round-reviewer-<login>` · `round-reviewer-remove-<login>` · `round-dept-pick | select | person-<login>`).

## 편집 화면에서

- `src/lib/use-editor-review.ts` `useEditorReview` — 차수와 이 언어의 의견 읽기, 원문 칠하기, 고른 카드 ↔ 원문, 카드의 부탁 보내기(받기 · 받기 취소는 `applyServerWrite`로, 나머지는 `sendThreadRequest`). 의견의 자리는 서버가 저장된 글에서 찾은 것이라 `versions[언어]`가 자동 저장의 `syncedVersion`과 같을 때만 새로 놓고, 저장하고 나면 다시 읽는다(차수도 의견도 없는 판은 읽지 않는다). 받기의 답만 끊겼으면 다시 읽은 의견의 version으로 안다 — 이 편집기보다 높고 저장 안 된 글이 없으면 `onSourceMoved`(저장된 글로 다시 열기).
- `cm-review-marks.ts` — 원문 위 표시(`placeReviewThreads` · `selectReviewThread` 효과, 친 글을 따라 옮김, 글 자리를 모르면 문단 첫 줄, `readMarkedThreads` = 누른 글의 의견들, `revealReviewThread`. 바탕은 반쯤 비치게 — 고른 글의 바탕이 글 뒤 층이다).
- `use-cursor-block.ts`(커서가 든 블록 — 보인 미리보기의 blocks로)
- `use-side-work.ts` `useSideWork` — 보던 칸 + `useUnsentWork`. 편집기는 언어 · 판 상태 · version마다 새로 뜨므로(key) 판 화면이 들고 `SourceEditor`의 `sideWork`로 넘긴다. 되살린 글이 있으면 의견 칸으로 연다.
