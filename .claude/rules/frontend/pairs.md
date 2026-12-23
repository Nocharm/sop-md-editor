---
paths:
  - "frontend/src/components/pairs/**"
  - "frontend/src/app/documents/*/revisions/*/pairs/**"
  - "frontend/src/components/editor/{lang-tabs,drafts-notice}*"
  - "frontend/src/test-utils/pair-fixtures.ts"
  - "frontend/src/lib/{api-pairs,lang-switch-model,use-lang-shortcut,pairs-model,row-view,use-latest-turn,use-stable-handler}*"
  - "frontend/src/lib/{api-ai,api-report,ai-run-model,use-ai-run,use-pair-work}*"
---

# 짝 보기 · 언어 바꾸기 · AI 초안과 번역 확인

경로는 `frontend/` 기준.

## 짝과 언어 바꾸기

- `src/lib/api-pairs.ts` — 짝 API(backend `app/pairs/router.py` 꼴 그대로): `getPairLine(판 id, from, to, 줄)` → `{line, found}`(D26 — 서버 저장 글 기준, 짝이 없으면 넣을 자리 줄 + found 거짓) · `getPairs(판 id)` → `PairsResult{rows: PairRow[]}`(`PairRow` = block_id · `en` · `ko`(`PairSide` 줄 · HTML 또는 null) · `PairIssue[]` · AI 칸 — 쪽마다 `hash` · `is_draft` · `can_draft`, 행에 `chapter` · `suspect`, D27 짝 보기).
- `src/lib/api-report.ts` — 점검 보고서와 한 문단 보기(계약 `docs/architecture/report-api.md`): `getReport` · `getPairDetail` · `savePieces`(답은 `settleDrafts`와 같은 꼴 — 본 두 글의 해시와 함께, `texts`는 고치지 않은 조각까지 온 차례대로). 보고서의 수 · 차례 · "맞다 · 다르다"는 서버의 것이라 화면이 세거나 견주지 않는다. AI 도움은 `api-ai.ts` `askReportHelp`이고, 수정안의 `hash` · `partner_hash` · `texts`를 그대로 `savePieces`에 보낸다.
- `lang-switch-model.ts` — 순수: `orderLangs`(영어 먼저, U13) · `pickOtherLang`(Alt+L로 갈 언어, 하나면 null) · `parseTop`(URL `?top` 0~10000 정수만) · `fitTop`(잰 높이를 보이는 칸 안으로, 정수 px) · `isLangShortcut`(Alt만 + `code === "KeyL"` — macOS Option+L은 ¬, 한국어 자판은 ㅣ) · `buildSourceHref` · `buildPairsHref`(짝 보기, 문단이 있으면 `?block`).
- `use-lang-shortcut.ts` — `useLangShortcut(처리기 | null)`(창 keydown 캡처 — CodeMirror보다 먼저 받아 `preventDefault`로 글자가 안 들어감, 누른 채 두면 한 번, null이면 듣지 않아 글쇠를 그대로 둔다, 창(모달)이 열려 있어도 그대로 둔다 — 창 밖은 inert이고 옮기면 창에 쓰던 것을 잃는다).

## 짝 보기 화면

- `app/documents/[id]/revisions/[rid]/pairs/page.tsx`(고른 행 · 묻는 일 · 옮겨 가기 — 고른 행은 색인이 아니라 **블록 표지**로 든다. `?block=<표지>`면 그 행으로 가서 고르고 포커스(`pairs-block-gone` = 그 블록이 없음), 편집 화면으로 갈 때 제 주소에도 적어 뒤로 오면 그 행이다 · 머리에 `LangTabs current="pairs"` · `pairs-count` · `pairs-prev` · `pairs-next` = 검사가 붙었거나 확인하지 않은 AI 초안인 행(마우스로 누르면 포커스도 그 행으로, 글쇠면 단추에 — 거듭 쳐서 훑는 사람이 확인하지 않게) · 탭은 고른 행의 그 언어 줄, 없으면 0. 초안을 넣는 동안은 줄이 밀려 `getPairLine`으로 다시 묻고, 그 답이 늦으면 버린다 — `lib/use-latest-turn.ts`)
- **위의 대시보드**(설계 S32) `components/pairs/check-dashboard.tsx` — 고리(`pairs-share` — 점검이 켜졌으면 점검한 비율, 아니면 두 언어에 다 있는 비율) · 볼 까닭 넷의 칸 `pairs-look-<untranslated|draft|suspect|differ>`(`data-count`, 누르면 다음 그 행으로 — 끝에서 처음으로 돈다) · 장마다의 막대 `pairs-chapter-bar-<표지>`. 한 문단보다 많이 돌리는 동안에는 고리 대신 `pairs-run`(퍼센트 · 막대 · 남은 때 어림 · `pairs-ai-stop`). 셈은 모두 `lib/pair-progress.ts`(순수 — `listLookKinds` · `readShare` · `buildChapterProgress` · 칸의 칩 `listIssueChips`). 굴러 사라지면(`lib/use-in-view.ts`) `check-bar.tsx`가 따라온다 — **자리를 차지하지 않게** 높이 0인 붙은 칸 안에 띄운다(나타나며 아래를 밀면 다시 보이게 되어 깜빡인다).
- `check-notes.tsx` — 끝난 한마디 · 까닭 · 못 만든 목록 · 다시 볼 알림. 진행과 점검의 수는 `role="status"`의 숨은 글(`pairs-ai-progress` · `pairs-ai-check-summary`)로도 늘 둔다.
- `lib/use-diff-highlights.ts` — 다른 숫자 · 단위와 의심이 짚은 낱말을 CSS Custom Highlight로 칠한다(자리 찾기 `diff-ranges.ts`, 색 `review.css` `pairs-diff`).
- `components/pairs/pair-table.tsx`(붙은 머리 = 언어 이름 + 표시 없는 짝이 맞다는 뜻이 아니라는 한 줄 `pairs-ai-check-note`, 그 위에 얇은 줄 `bar`. 글쇠 ↑ ↓ · Enter = 확인하고 다음 초안 · Tab은 고른 행 하나. **Enter가 읽지 않은 초안을 확인하지 않게** 누른 채 둔 것 · 포커스가 온 지 0.4초 안에 친 것은 듣지 않고, 굴려 지나가 안 보이는 행은 보이게만 한다. **글이 바뀌었다는 알림이 달린 행의 첫 확인(Enter · 단추)은 알림만 거둔다** — 판정은 `judgeConfirm` 한 곳, 알림이 뜨거나 걷힌 지 0.4초 안의 것도 듣지 않는다. "확인 ↵"의 ↵는 포커스가 그 행이나 그 단추에 있을 때만)
- `pair-table-row.tsx`(**행마다 memo** — props는 글 · 수 · 참거짓이거나 그대로인 객체만, 처리기는 `useStableHandler`로 늘 같은 함수. 행마다 격자 한 줄이라 두 칸 같은 높이. 왼쪽 띠의 색은 막음 · 볼 것 · 확인할 번역, 무엇인지는 칸의 칩이 말한다. testid `pairs-table` · `pairs-row-<i>`(`data-row-id` · `data-selected` · `data-has-issues`) · `pairs-cell-<i>-<en|ko>` · `pairs-missing-<i>-<lang>` · `pairs-draft-<i>-<lang>` · `pairs-issues-<i>`, 칸 두 번 누름 = 그 줄로 편집 화면. 칸 안의 `[data-ai-draft]` 미리보기 표시는 행의 꼬리표와 겹치지 않게 거둔다)
- `lib/pairs-model.ts`(`listMismatchRows` · `stepMismatch`, 끝에서 돌지 않음 · `buildPairView` = 행마다의 AI 사정 `RowWork` · 장 묶음 · 못 만든 것 · `listRowDrafts` = 확인하거나 버릴 것과 그때의 두 해시 · `findNextDraft` · 행에 다는 알림 `RowNotice` — `placeSettled` = 답의 건너뛴 까닭 · `placeReread` = 다시 읽어 보니 글이 바뀐 초안 · `replaceRows`)
- `lib/row-view.ts`(`isRowSeen` · `scrollToRow` — 창보다 긴 행은 첫머리로 · `revealRow`, 붙은 머리는 `data-pairs-head`).
- `components/preview-html.tsx` `PreviewHtml`은 판 비교 · 짝 보기 · 검토 화면이 같이 쓰는 정화 + `md-doc` — `{__html}` 객체를 고정한다(React 19는 글이 같아도 새 객체면 `innerHTML`을 다시 써서, 부모가 다시 그릴 때마다 고른 글 · 칠한 글 · 채운 그림이 사라진다). 문서 안 링크를 누르면 `onFollow`가 있으면 그것을, 없으면 제 글 안에서 그 블록을 찾는다 — 짝 보기는 부탁 `follow`로 그 행에 간다(행이 없으면 그대로).

## AI 실행

- `src/lib/api-ai.ts` — 계약 `docs/architecture/ai-api.md`의 꼴과 길(`getAiState` · `draftBatch` · `checkBatch` · `askReportHelp` · `setPairCheckDismissed` · `settleDrafts` — 관리 길은 `api-admin.ts`의 몫).
- `ai-run-model.ts` — 한 번 돌리기의 순수 상태(D79, 초안과 번역 확인이 같이 쓴다): 일감 `buildDraftPlan`(블록 하나만도) · `buildCheckPlan`, 묶음을 `RUN_LANES` 2씩, `ai_busy`면 그 묶음만 `BUSY_RETRY_MS` 10초 쉬고, 그 밖의 까닭이면 더 보내지 않되 함께 보낸 것의 답은 받는다.
- **얼마나 했는지는 세지 않는다** — 답마다 온 `state`의 남은 수를 시작할 때와 견주고, 서버가 이제 남지 않았다고 한 블록(다른 탭이 만듦)은 보내지 않는다. `describeAiError` · `isAiAnswerLost`(503이어도 까닭 코드가 있으면 서버가 답한 것).
- `use-ai-run.ts` — `startAiRun`(React 밖, 멈춤 `stop` · 떠남 `dispose` 둘 다 요청을 끊고 `onCut`) · `useAiRun`(화면에 돌리기 하나, 화면이 내려가면 끊는다). 시험 견본 `src/test-utils/pair-fixtures.ts` — 짝 행 · `AiState` · 초안을 만들고 확인하는 가짜 서버 `createPairServer`(묶음의 답은 시험이 하나씩 돌려준다).

## AI 초안

(D74 · D75)

- `src/lib/use-pair-work.ts` `usePairWork` — 짝 행과 `AiState`를 읽고, 만들기 · 확인 · 버리기의 답에서 바뀐 행만 바꿔 끼운다. 모두 다시 읽는 때는 줄이 밀림(돌리기가 끝남 · 버림) · 답이 끊기거나 거절됨 · 손대려던 블록이 지워짐 · 탭으로 돌아옴 넷뿐. 확인 · 버리기는 화면에서 **나란히 본 두 글의 해시**(`hash` · 다른 언어 칸의 `partner_hash`, 그 칸이 없으면 null — 빠지면 422)와 함께 하나씩 차례로(한 요청에 `SETTLE_LIMIT` 2,000블록까지) 보내고, 서버가 건너뛴 `changed`는 답의 행과 견준 까닭(글이 바뀐 언어 · 이미 확인됨 · 할 수 없음)을 그 행에 알린다 — 원문이 바뀐 것을 언어로 말하지 않으면 그대로인 초안만 다시 보고 확인한다. 화면이 스스로 다시 읽었을 때 초안의 어느 쪽 글이든 바뀌었으면 같은 알림을 단다(행과 한 자료 `ShownPairs`라 글과 함께 바뀐다).
- **여기서 보낸 쓰기는 `trackLastSave`로 적는다**(끊은 묶음은 `CUT_WRITE_MS` 1.5초) — 확인하자마자 편집 화면을 열어도 첫 저장이 제가 시킨 쓰기와 부딪치지 않는다.
- 시키는 곳은 대시보드다 — `pairs-ai-draft-<lang>`("번역 없음" 칸) · `pairs-look-draft` 확인할 번역의 수, 누르면 다음 초안 · `pairs-open-drafts` 한 문단씩 크게 확인하는 화면(`drafts.md`) · `pairs-ai-failed`(목록 `pairs-ai-failed-<표지>` → 그 행) · 까닭 `pairs-ai-error | settle-error | state-error` · `pairs-ai-changed | changed-show` 알림이 달린 행의 수, 누르면 그 첫 행. 쓸 수 있는 언어 · 남은 수는 `AiState.drafts`만 본다)
- `pair-cell-side.tsx`(초안이 선 바로 그 칸의 오른쪽 — 표지 `pairs-draft-<i>-<lang>`과 단추가 **같은 자리에 겹쳐** 줄에 올리거나 글쇠로 오면 단추가 뜬다(`reveal` · `reveal-rest`). 자리의 폭이 늘 같고 확인하면 `pairs-confirmed-<i>-<lang>`이 그 자리에 남아 글이 다시 흐르지 않는다. 행의 `pairs-confirm | discard-<i>-<lang>` · `pairs-make-<i>` · `pairs-making-<i>` · 장 제목의 `pairs-chapter-<i>`(늘 보인다)) · `pair-row-notes.tsx`(물음 `pairs-ask-<i>`(`pairs-ask-yes | no-<i>`, 처음 포커스는 취소, 취소하면 물은 단추(`data-asks`)로 — 행으로 돌리면 이어 친 Enter가 버리려던 초안을 확인한다. 물을 때 화면에 있던 초안만 그때의 해시로, 장이면 방금 글이 바뀐 것의 수도 적는다), 까닭 `pairs-failure-<i>` · `pairs-changed-<i>`). AI가 꺼져도 확인 · 버리기는 된다. 편집 화면의 검사 판 맨 위 `check-open-drafts`(`components/editor/drafts-notice.tsx` — `ai_draft`가 있고 두 언어일 때)는 저장한 뒤 초안 확인 화면(`drafts.md`)의 첫 초안으로 간다.

## 번역 확인

- (D80 · D81) 대시보드의 고리 칸에 `pairs-ai-check`(`AiState.is_on && can_check`일 때만, 초안 만들기와 같은 실행이라 둘이 동시에 돌지 않는다) · 끝의 `pairs-ai-check-summary`("의심 n · 본 짝 n · 안 본 짝 n" — `check.unseen`을 쓰고 `batches` 길이가 아니다, AI가 꺼졌으면 의심만)
- `pairs-ai-skipped`(물을 수 없어 뺀 짝 `check.skipped`의 까닭 목록, `listSkipped`) · `pairs-ai-dismiss-error`. 의심 행은 `components/pairs/pair-suspect-note.tsx`(`pairs-suspect-<i>` `data-state` open | dismissed · `-words-` · `-note-`(화면 언어) · `-dismiss-` · 닫은 뒤 `-undo-`에 누가 · 언제) — 행 아래의 옅은 줄과 눈 그림의 칩으로, 칸 안의 검사 칩과 자리로 갈린다.
- **의심이 없는 짝에는 아무 표시도 달지 않는다.** 닫은 의심은 살펴볼 행(`hasOpenSuspect`)이 아니다. `use-pair-work.ts`의 `dismiss`는 404 · 409 · 끊김이면 모두 다시 읽는다. 편집 화면은 `check-pill`의 `check-count-suspect`(0이면 없음) · 검사 판의 `check-open-pairs-<i>`, 얼림 확인 창은 `freeze-ai`(`buildFreezeAiNotice` — 지금 글을 AI가 본 짝(`check.seen`)이 하나도 없으면 안 본 짝은 알리지 않고 의심만, `GET /api/ai/revisions/{id}`를 못 읽거나 5초 안에 답이 없으면 `freeze-ai-unread` 한 줄, 한 언어 판의 409 `pairs_need_two_langs`는 알릴 것이 없음 — 막지 않음) · 점검이 있는 판에는 `pairs-ai-check-note`(표시 없는 짝이 맞다는 뜻이 아님)를 표의 머리에 늘 둔다.
