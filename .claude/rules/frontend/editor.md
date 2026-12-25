---
paths:
  - "frontend/src/components/editor/**"
  - "frontend/src/app/documents/*/revisions/*/page*"
  - "frontend/src/lib/cm-*"
  - "frontend/src/lib/{use-codemirror,marker-model,editor-sync,front-matter}*"
  - "frontend/src/lib/{autosave-model,use-autosave,last-saves,use-deadline}*"
  - "frontend/src/lib/{tab-storage,kept-text,use-kept-text,use-forget-others,use-leave-warning}*"
  - "frontend/src/lib/{insert-model,table-grid-model,table-widths,paste-model,api-media}*"
  - "frontend/src/lib/{link-model,use-doc-links}*"
  - "frontend/src/lib/{use-side-work,use-cursor-block}*"
---

# 원문 편집 화면

경로는 `frontend/` 기준. 흐름도 창은 `flowchart.md`, 미리보기는 `preview.md`, 원래 Word 칸은 `word-import.md`.

## 판 화면 — `app/documents/[id]/revisions/[rid]/page.tsx`

- 원문 편집 — `?lang=`, 없거나 그 언어 원문이 없으면 첫 원문(연 뒤에는 그 언어에 머문다 — 다시 읽은 판의 첫 원문은 달라질 수 있다), `?line`(0부터) · `?top`(`parseTop`, 그 줄을 편집기 위에서 px) · `?thread=<의견 id>`(`buildThreadHref` — 의견 칸을 열고 그 카드를 고른 채로), 보던 오른쪽 칸은 이 화면이 `useSideWork`로 들어 언어를 바꾸거나 저장된 글로 다시 열어도 남는다, 머리의 경로 · 제목 · 메타를 지어 `SourceEditor`에 넘김, 원문을 읽는 동안은 단추 없는 머리.
- 언어를 옮기면 `buildSourceHref`로 `router.push`, 더하면 판을 `getRevision`으로 직접 받아 그 판으로 그린 **뒤에** 옮긴다 — 다시 읽기(reload)는 기다릴 수 없고 낡은 판에는 새 원문이 없어 첫 원문으로 떨어진다. 받은 판은 `useKeptResource`의 `update`로 얹는다 — 먼저 나간 읽기의 늦은 답이 덮지 못하고(직접 받은 답이 늦었으면 보낸 차례 `turn`을 보고 버린다) 한 번 더 읽어 서버와 맞춘다.
- 서버의 글(저장이 받아들여진 글 · 다시 읽은 글)이 머리 칸에서 달라졌으면(`lib/front-matter.ts` `readFrontMatterText` — 자리만, 뜻은 서버가 읽는다) 같은 길로 판을 다시 받아 문서 번호 · 제목 · Rev.를 새로 그린다 — 편집기의 key는 그대로라 커서 · 되돌리기가 남고, 못 받으면 옛 머리를 두고 다음 저장 때 다시 한다.
- 판과 원문은 `useKeptResource`로 읽는다 — 다시 읽다 끊겨도 편집기가 오류 글로 바뀌지 않고, 닿을 때까지 다시 읽는다(원문은 처음 읽기도 — 얼린 것을 알아챈 화면이 스스로 새로 읽는다), 짝 보기는 `…/pairs`

## 편집기와 표지

- `src/lib/use-codemirror.ts` — `useCodeMirror`(ref 콜백이 편집기를 만들고 없앤다, `initial` · `extensions`는 만들 때 한 번 — 다른 글은 부르는 쪽이 key로 새로 마운트, `readOnly`와 줄 번호 `hasLineNumbers`는 Compartment로 바꾼다(줄 번호는 설정에서 끌 수 있어 `editorSetup`에 없다 — 접는 표시는 늘 있다), `initialSelection`이 있으면 그 줄을 가운데에 · `initialTop`도 있으면 `scrollIntoView(head, { y: "start", yMargin: initialTop })`).
- `cm-document-look.ts` — `documentLookExtension`(원문을 마크다운인 채로 읽기 좋게, 설계 S11 · S12): 줄마다 `cm-depth-<0–5>`(preview.css와 같은 들여쓰기 규칙) · `cm-heading-<n>`(크기 — 밑줄 없음) · `cm-mono`(표 · 울타리만 고정폭), 문법 표시(`#` · `1.` · `**`)는 흐리게, 표 · 울타리 위의 표지 줄은 줄째 숨기고 커서가 건너뛴다. 조항 번호(`cm-clause-number`)와 빈 장의 안내 글(`cm-guide`)은 미리보기 답의 `numbers` · `guides`를 `use-document-marks.ts` `useDocumentMarks`가 `setDocumentMarks`로 놓은 것 — 여기서 세지 않고, 새 답이 오기까지 친 글을 따라 옮긴다. 표의 구분 줄 끝에 붙는 폭(`cm-table-widths`, S28 — "20 · 45 · 35%" · "자동")도 같은 길이다: 줄표를 치는 동안에는 앞의 폭이 남고 새 답이 고치며, 그 줄이 구분 줄이 아니게 되면(줄 끝의 Enter · 표를 지움) 바로 치운다. 안내는 쓸 수 있는 판에만, 제목 아래 빈 줄에(누르면 거기서 쓴다) 놓고 그 줄에 글이 생기면 바로 치운다. 편집기의 꼴은 이 파일이 정하고 `basicSetup`의 강조 꼴은 쓰지 않는다. **px는 `text-size.ts` `scaleText`로 적는다**(설정의 글자 크기 — `cm-front-matter` · `cm-markers`도). CSS만 바뀌는 것이라 편집기는 모른다: `useTextSizeMeasure`가 줄 높이를 다시 재게 한다.
- `cm-markers.ts` — `blockMarkerExtension`(표지 `{#b-…}`를 숨긴다 + 원자 범위 — 초안 표시(`.ai-draft`)와 번호 없음 표시(`.no-number`)가 든 표지는 꼬리표(`cm-draft-tag` · `cm-no-number-tag`)로, 울타리 안의 표지 모양 글은 코드라 보인다).
- `cm-front-matter.ts` — `frontMatterExtension`(문서 머리: 마크다운 강조가 이 덩이를 밑줄 제목으로 읽는 것을 걷고, 칸 이름 `doc_no:`를 화면 말로 그린다 — 글은 그대로이고 이름은 원자 범위라 그 앞에 치거나 통째로 지울 수 없다. 화면 언어가 바뀌면 `useFrontMatterLabels`가 다시 그리게 한다).
- 저장이 새로 다는 표지는 줄 끝의 빈칸 **뒤에** 온다(backend `markers._build_insert`) — 빈칸까지 치고 멈춘 커서가 표지 앞에 남아, 이어 친 낱말이 앞 낱말에 붙지 않는다. **사람의 고침(치기 · 지우기 · 붙이기 · 끌어 놓기)은 표지가 제 글 곁에 남게 transactionFilter가 자리를 옮긴다** — 표지가 떨어지면 두 언어의 짝 · 의견의 닻이 끊기고 초안 표시(D73)를 잃는다. 되돌리기 · 서버 고침 · 확인은 그대로 둔다. 글 끝의 Enter는 표지 뒤로, 표지 뒤의 Backspace는 글을, 표 · 울타리 위 표지 줄에 친 글은 그 위로. 초안 표지는 제 글이 남아 있으면 지워지지 않고(울타리 안의 표지 모양 글은 코드라 지워진다), 초안의 글만 잘라내면 클립보드에 표지를 함께 싣는다(저장을 지나 다른 곳에 붙여도 표시가 남게), 붙인 글의 표지가 이미 원문에 있으면 붙이는 그 자리에서 새 id를 준다(원래 블록이 짝을 지키고 되돌리면 남는 것이 없다). IME는 옮길 수 없어 조합 전 keydown에서 커서 · 고른 범위를 옮긴다. 문서 안 링크도 같은 생각이다(아래 "문서 안 링크"). 어디로 옮기는지는 `marker-model.ts`(순수 — `placeChange` · `listKept` · `stepBackspace` · `stepDelete` · `planCut` · `renewCopiedIds`). 보기 · 입력 도움일 뿐 판정 아님 — 떨어진 표시를 다시 다는 마지막 문은 backend `draft_marks.py`이고, 글쇠가 만드는 글과 저장의 답은 두 쪽 시험이 `backend/tests/documents/draft_edits.json`을 같이 본다(`cm-markers-draft.test.ts`).

## 문서 안 링크 (S13)

- `cm-doc-links.ts` — 원문에는 이름표만 보이고 `[`와 `](#b-…)`는 숨긴 원자 범위다. 링크는 정규식이 아니라 `syntaxTree`로 찾는다(코드 글 속의 것은 글자다). **숨긴 것의 반쪽만 지워지지 않게 한다** — `[` 하나가 글자로 드러나고 링크가 끊긴다: 지우는 고침이 반쪽에 걸리면 나머지도 걷고(transactionFilter — 되돌리기 · 서버 고침은 그대로), 숨긴 것 곁의 Backspace · Delete는 보이는 글자를 지운다. 번호뿐인 이름표는 통째로 — 한 글자만 지우면 저장이 번호를 되살린다.
- 갈 수 있는 곳(`LinkPlaces`)은 미리보기 답의 `targets` · `blocks`다. 답이 오기 전에는 "없는 곳"이라고 하지 않는다(`ids`가 null). 막음 색은 보기일 뿐, 판정은 backend `link_target_missing`.
- 고르는 창 `link-picker.tsx`(`doc-link-*`)는 원문과 흐름도 상자가 함께 쓴다. 열 때 `flush()`를 시키되 기다리지 않는다 — 목록이 살아 있어 방금 쓴 문단은 새 미리보기와 함께 나타난다. 넣는 글은 원문의 언어로, 커서가 링크 안이면 새로 넣지 않고 가리키는 곳만 바꾼다.

## 자동 저장

- `src/lib/editor-sync.ts` — `mapServerEdits`(서버가 단 표지를 보낸 뒤 친 글 위로 옮김, 닿은 고침은 버려 다음 저장이 다시 단다) · `serverEditAnnotation` · `buildServerEditSpec`(되돌리기 기록 밖).
- `autosave-model.ts` — `nextSaveState`(충돌 · 읽기 전용은 끝 상태, `auth` = 로그인 끝 401 — 고침마다 보내지 않고 Ctrl/Cmd+S · flush만 다시) · `classifySaveFailure` · `shouldRetrySave`(0 · 5xx만 기다려 다시, 4xx 거절은 다음 고침이나 Ctrl/Cmd+S에) · `isSaveShortcut` · `AUTOSAVE_DELAY_MS` · `AUTOSAVE_RETRY_MS` · `LAST_SAVE_WAIT_MS`.
- `use-autosave.ts` — `startAutosave`(편집기 하나의 제어기 — 한 번에 요청 하나, `stop`은 서버에 없는 글을 먼저 남기고(`onLeave` → `kept-text`, 그 글이 들어가면 지운다) 한 번 보낸다, 서버 표지를 얹다 던지면 error로 · 글은 그대로, `onSaved`는 받아들여진 보낸 글, `hasUnsaved`는 거절당해 충돌 · 읽기 전용이 된 글도 센다) · `useAutosave`(`hasUnsaved`면 창을 닫을 때 물음 · 탭 숨김 때 보냄 · Ctrl/Cmd+S · `onNotDraft` = 판이 이미 초안이 아니라고 저장이나 받기가 거절됨 — 화면의 판이 낡았으니 다시 읽는다).
- `last-saves.ts` — `waitForLastSaves(판 id, 언어들)`(닫힌 편집기가 보낸 것의 답까지, 떠난 때부터 `LAST_SAVE_WAIT_MS`를 넘기지 않고 — 판 화면이 판 · 원문을 읽기 전에, 판 단추가 얼리기 전에 기다린다. 짝 보기가 초안을 넣고 확인하는 쓰기도 여기 적힌다. 곧바로 돌아와도 방금 친 글이 보이고 다음 저장이 스스로와 부딪치지 않게).
- `use-deadline.ts` — `sleep` · `endWithin`(기다림에 끝을 두는 약속 — 훅은 아니지만 타이머라 이 이름의 파일에).
- **서버가 원문을 쓰는 일(의견 받기)은 `applyServerWrite(요청)` 한 길로** — flush → 지금 version으로 요청(그동안 저장을 보내지 않고, 잇달아 부르면 차례로) → 답의 `edits`를 서버 고침으로 얹고 version을 맞춘 뒤 되돌리기 기록을 비운다(`cm-history.ts` `clearHistory` — 서버가 내가 친 글 안을 바꿨으면 그 앞을 되돌릴 때 글이 깨진다. 원문 편집기는 `basicSetup` 대신 `editorSetup`을 쓴다: 같은 것에 기록만 칸에 넣은 것). 친 글을 먼저 저장하지 못했으면 묻지 않고 `UnsavedTypingError`, 거절이면 까닭을 던지고 글 · version은 그대로(충돌 · 쓸 수 없음은 그 상태로), 얹지 못하면 충돌로 둬 다음 저장이 서버 글을 덮지 않는다. `isServerWriting` 동안은 화면이 원문을 잠그고, `syncedVersion`은 편집기 글이 그 version의 글과 똑같을 때만 있다(저장된 글 기준의 자리를 놓을 때 본다).

## 탭에 남기는 글

- `tab-storage.ts` — 사람이 쓴 글을 이 탭의 sessionStorage에 두는 바탕(`keepInTab`은 못 남기면 false · `readInTab` · `removeInTab`).
- **열쇠는 `<머리><로그인 id>.<판 id>.<언어>`** — 같은 탭에 다른 사람이 로그인해도 앞사람의 글을 보지 않게. 로그인한 사람을 알 때마다 인증 층이 다른 사람의 것(주인을 모르는 옛 꼴까지)을 지운다: `use-forget-others.ts` `useForgetOthers` → `forgetOthersText` · `forgetOthersFlows`(그리던 흐름도 — 아래 줄) · `forgetOthersWork`. 지금 사람은 `signed-in-user.ts` `useLoginId`(토큰의 `preferred_username`, dev면 고른 사용자). 그 사람의 글이 하나라도 있으면(`hasUnsentWork` · `hasKeptText` · `hasKeptFlow`) 어느 화면에서 창을 닫아도 묻는다 — 화면이 아니라 인증 층이 `use-leave-warning.ts` `useTabTextWarning`을 건다(탭에 남기는 글의 종류를 더하면 여기에도).
- `kept-text.ts` — 저장하지 못한 원문(`smde.keptText.1.…`, 모듈이 들고 탭에도 둔다. 아직 복사하지 않은 글이 있는데 또 떠나면 함께 둔다 — 새 글이 앞의 글을 덮지 않게. `listKeptLangs(사람, 판 id)`는 얼리기 앞에서 — 그 언어를 열어야 보이는 글이다), `use-kept-text.ts` — `useKeptText`(`keep`은 로그인하러 가기 전에(탭에 남기지 못했으면 떠나지 않으니 모듈에서도 잊는다) · `leave`는 서버에 없는 글을 둔 채 편집기가 닫힐 때, 새것부터 하나씩 내놓음, 서버 글과 같으면 지움, 버리기 · 같은 글 저장이 지움 — 편집기에 넣지 않는다. 충돌 막대에서 버리겠다고 한 글은 `autosave.discard()`라 남기지 않는다).

## 넣기 · 붙여넣기

- `src/lib/insert-model.ts` — 넣기 도우미(순수): `buildInsertion`(빈 줄이 아니면 빈 줄 띄고 다음 줄, 위아래 글과는 늘 빈 줄로 가름, Why · 참고 · 주의 · 흐름도 · 그림은 목록 항목 안이면 내용 들여쓰기만큼, 상자는 고른 글을 감쌈, 아이콘은 커서 자리) · `readInsertContext`(줄과 위아래 줄) · `readListContentIndent` · `INSERT_ITEMS` · `filterInsertItems`(id와 en · ko 이름) · `findIconChoices`(merged는 빼고 끝 아이콘으로) · `formatIconMarkdown` · `formatImageMarkdown`.
- `table-grid-model.ts` — 표 격자(backend GridOut 꼴 — 폭 `weights`는 칸 · 줄을 고쳐도 두고, 열을 더하거나 지우면 null(자동)이다): 합치기(다른 병합을 자르거나 머리 줄과 몸을 이으면 null) · 나누기 · 행열 넣기(병합을 가로지르면 span+1) · 지우기(owner 줄이면 다음 줄이 이어받음) · `findBlockRange`(보인 미리보기 blocks에서 그 자리를 품은 표 · 울타리 → 그 표지와 지금 글의 범위 — 흐름도도 쓴다).
- `paste-model.ts` — `convertPastedHtml`(turndown + 표 규칙, D22 — 칸 줄바꿈 `<br>`, 표 안 표는 ` / `로 폄, 병합은 첫 칸에만 글, 그림은 버리고 셈) · `placePastedMarkdown`(블록으로 시작 · 끝나면 그쪽을 앞뒤 글과 빈 줄로, 문단 글은 그 줄에).
- `api-media.ts` — 아이콘 사전 · 등록 · 문서 그림 올리기(multipart).
- `src/lib/cm-slash-menu.ts` — 줄 머리 / 메뉴(basicSetup 자동 완성에 languageData로, 그림은 `INSERT_ITEMS`의 `icon`) · `dispatchInsertion`(넣기 한 거래, `input.insert`, 읽기 전용이면 false. `over`는 고른 것보다 넓게 갈음할 때 — 링크 안에서 고르면 링크째).
- `cm-paste.ts` — 붙여넣기 · 끌어 놓기(서식 글 변환, 그림 파일은 자산으로 — 올리는 동안 자리를 따라감, 다 올라간 때 원문이 잠겨 있으면 풀린 뒤 그 자리에, 글만 오면 CodeMirror에).
- `cm-icon-preview.ts` — 원문 `:icon[키]` 뒤 1em 그림(보기일 뿐, `refreshIconPreview`로 다시 그림).

## 화면 부품 — `src/components/editor/`

- `src/components/editor/`
  - `source-editor`(화면 전체, 창 높이에 맞춤: `PageHeader` 메타 줄 끝에 `lang-tabs`(+ 실패 까닭 `lang-switch-error`), 단추 자리에 저장 상태(저장됐으면 체크와 때만) · 이력 아이콘 `history-toggle` · `pdf-download`(이름은 "PDF"만) · 판 주 단추와 `⋯`, 그 아래 `insert-toolbar` + 오른쪽 `preview-toggle`(오른쪽 칸 켜고 끄기 — 숨기기만), 띠들, 기록 판, 왼쪽 원문 · 오른쪽 `editor-side`(아래 "검토 — 편집 화면"), 오른쪽 아래 `check-pill`(두 칸 아래는 알약 자리만큼 비움), 넣기 창 `table-grid-dialog`(`table-grid-*`) · `flow-dialog`(`flow-*`) · `image-dialog`(`image-dialog-*`, 작성자만) · `icon-picker`(`icon-picker-*`) · `icon-register-dialog`(`icon-register-*`). 자동 저장 · 미리보기가 부모, 편집기 칸은 자식이 `useImperativeHandle`로 view를 넘긴다 — 읽기 전용이 자동 저장 상태에서 나와서. 검사 고침은 사람 고침으로 — dirty · 되돌리기에 들어가고 읽기 전용이면 막음. 기록에서 되돌리면 판이 새 원문으로 다시 그릴 때까지 읽기 전용)
  - `insert-toolbar`(테두리 없는 한 줄 — `insert-heading` | numbered · bullet(아이콘만) | why · table · icon · flowchart · link | `insert-more` 메뉴 안에 image(작성자만) · note · warning · hr. `insert-heading`의 마지막 항목은 번호 없는 제목 — 커서의 제목이면 `cm-markers.ts` `toggleHeadingNumber`로 켜고 끄고, 아니면 새로 넣는다. 쓸 수 없는 판 — 확정된 판 · 남의 글 — 에는 막대 대신 그 자리에 까닭 `editor-readonly-reason`) · `preview-pane` · `check-pill`(색 칩 `check-count-block` · `check-count-warn` · 있을 때만 `check-count-suspect`, `data-severity`, 누르면 `check-panel` — 항목을 눌러도 열린 채, Escape · 바깥 누름으로 닫음)
  - `check-panel`(판 내용, 줄마다 `data-code`, 높이 60vh까지 · 안에서 굴림. 고칠 수 있는 줄에는 흐린 표지가 있고, 올리면 같은 자리에 단추가 뜬다 — S25. `check-item-<i>` · `check-fix-<i>` — 서버가 `args.lost`로 지울 글을 알린 고침(흐름도 모양 맞추기)은 그 글을 보이고 묻는다 `check-fix-ask | confirm | cancel-<i>`, 새 미리보기가 오면 물음을 걷는다. 고침 단추 이름은 `ai_draft`면 "확인"(`check-panel.confirm`), `pair_missing`이면 "복사해 오기"(`check-panel.copy`) — 고침은 표시만 지운다)
  - `pdf-button`(판 PDF 한 파일 — 서버가 이름을 주지 않으면 `revision-<id>.pdf`) · `save-status` · `conflict-banner` · `auth-banner`(로그인 끝 — 복사 · 다시 로그인, 글을 남기지 못하면 떠나지 않음) · `kept-text-banner`(저장하지 못해 남긴 글 — 새것부터 하나씩 복사 · 버리기. 복사하지 않은 글은 `editor-kept-text-discard-confirm | cancel`로 한 번 묻고, 두 번 누름의 둘째는 듣지 않는다) · `kept-flow-banner`(그리던 흐름도)
  - `copy-text-button`(막대들과 `unsent-note`의 "내 글 복사", 흐름도 창의 "그린 글 복사"(`label`), testid `<id>` · `<id>-result`)(`editor-*` testid). **언어 바꾸기(D26)** — 탭 · Alt+L(두 언어일 때만 `useLangShortcut`에 처리기): 자동 저장 `flush()`(실패면 까닭을 띄우고 머문다 — 짝 줄은 서버 저장 글로 찾는다) → 커서 줄과 그 줄 머리의 높이(`lineBlockAt` 높이 지도 — `coordsAtPos`는 그려진 범위 밖이면 null, `fitTop`으로 보이는 칸 안) → `getPairLine` → `onOpenSource(언어, 짝 줄, top)`, 짝 보기는 flush 뒤 `onOpenPairs`, 더하기는 flush → `addSource` → `getPairLine` → `onLanguageAdded`(규칙 거절이거나 답을 받지 못했으면 `onRevisionChanged`로 판을 다시 읽음). 옮긴 뒤에는 바쁜 채로 둔다(편집기가 내려간다).
  - 판 단추가 바쁜 동안 — 얼리기를 누른 때부터 얼린 판이 그려질 때까지 — 에는 옮기지 않는다(얼리는 잠금은 그 편집기의 것이라 다른 언어에 친 글이 얼린 판에 막힌다). Alt+L은 받되 아무 일도 하지 않는다(¬가 들어가지 않게). `lang-tabs`(`LangTabs` — 분할 단추 `lang-tab-<en|ko>` · 두 언어일 때만 `lang-tab-pairs`(검토 화면은 `hasPairs={false}`), 지금 탭은 `aria-current="page"` + accent-soft · 누르면 아무 일 없음, 더할 언어는 흐린 `lang-add-<lang>`, `busy`면 모두 막힘, 두 언어면 묶음 `title` · `aria-keyshortcuts="Alt+L"`, 있는 언어 · 더할 언어는 서버 값만).
- `src/components/editor/editor-side.tsx` — 오른쪽 칸 [미리보기 | 의견 n | 원본 Word](`editor-side-preview | threads | original` · `editor-thread-count`, 원본 Word는 들여온 판에만 — `word-import.md`) + 새 의견(미리보기에서 골라 `review-toolbar-*` · `review-paragraph-add` = 커서 문단 전체 · `review-general-add`, 보내기 전에 `flush`, 보내는 동안은 새로 시작하지 못한다).
- **두 칸 모두 내리지 않는다** — 미리보기는 `invisible`(자리를 지켜야 굴림 맞춤이 잰다), 의견 칸은 `hidden`(거르기 · 굴린 자리가 남게), 원본 Word의 두 보기는 처음 열 때 붙여 그 뒤로 `invisible`. **크게 대조**(`original-compare`, `useSideWork`가 든다)면 이 칸이 두 칸 폭을 쓰고 원문 칸이 `invisible`이 된다 — 넣기 막대와 오른쪽 칸 끄기는 쉰다. 다른 칸을 열면 끝난다. 머리의 차수 칩 `editor-round-chip`은 의견 칸을 열고 `⋯`의 `round-open-menu`는 차수 창을 연다.
