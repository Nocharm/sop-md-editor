# frontend/CLAUDE.md

frontend(Next.js 16 · React 19 · Tailwind 4) 구조와 frontend에만 걸리는 규칙. 이 폴더의 파일을 읽을 때 실린다. 개요 · 명령 · 배포 제약은 루트 [`CLAUDE.md`](../CLAUDE.md). 경로는 `frontend/` 기준.
Next 16은 학습한 것과 다르다 — 코드를 쓰기 전에 `node_modules/next/dist/docs/`의 해당 절을 읽는다. 이 폴더의 교훈은 sop-archivist `docs/lessons/react-ts-patterns.md`(읽기 전용 형제 저장소).

## 구조 (작업이 모듈을 더할 때 한 줄씩)

- `src/app/` — `layout.tsx`(글꼴 변수 · `Providers` · `TopBar`) · `page.tsx`(홈 = 문서 목록) · `documents/[id]/page.tsx`(문서 머리 + 판 목록) · `documents/[id]/revisions/[rid]/page.tsx`(원문 편집 — `?lang=`, 없거나 그 언어 원문이 없으면 첫 원문, 화면은 `SourceEditor`) · `globals.css`(Tailwind + 토큰 이름 잇기) · `preview.css`(미리보기 꼴 — 서버 HTML의 `md-*` 클래스를 미리보기 글 `.md-doc` 안에서만, 임시 아이콘 점선 · 빠진 그림 경고 상자) · `fonts.ts`(`next/font/local` Pretendard, 파일 · 라이선스는 `fonts/`). 글꼴은 저장소에 — 서버 빌드는 외부에서 못 받는다.
- `src/styles/tokens.css` — 색 · 글꼴 토큰(라이트). 원시 값(hex · oklch)은 이 파일에만.
- `src/lib/api.ts` — `apiFetch`(JSON, 204 → undefined) · `apiFetchBlob`(파일 + 서버가 지은 이름) · `ApiError{status, code, context}` · `setTokenSource`(keycloak 모드에서 T17이 꽂는다 — 꽂혀 있으면 `X-Dev-User`를 보내지 않는다) · `describeApiError`(`rule.<code>` → `status.<n>` → `error.generic`, 서버 원문은 보이지 않는다). 경로는 `/api`부터 적는다.
- `src/lib/auth-mode.ts` — `fetchAuthMode`(실패하면 가장 엄격한 keycloak). `dev-auth.ts` — `LOCAL_USERS`(backend `DEV_USERS`와 같은 값) · `readDevUser` · `writeDevUser`(`smde.devUser`).
- `src/lib/i18n-messages.ts` — `MESSAGES` en · ko(`rule.<code>`는 backend `raise_rule` 코드마다, `check.<code>`는 `Issue` 코드마다 — backend `tests/test_invariants.py`가 대조). `i18n.tsx` — `I18nProvider` · `useT` · `useLang`(`smde.lang`, 기본 en, 외부 저장소로 읽어 effect 없음) · `formatMessage`(React 밖 — 편집기 확장의 / 메뉴 이름).
- `src/lib/use-me.ts` — `useMe`(`GET /api/me`). `id.ts` `genId` · `clipboard.ts` `copyText`.
- `src/lib/api-documents.ts` — 문서 · 판 · 원문 · 저장 기록 · 종류 · 부서 · 직원 API와 응답 꼴(`DocLang`은 문서 언어, 화면 언어 `Lang`과 따로). `documents-model.ts` — 만들기 입력 검증 · 판 이름표 · 찾기 · `displayPersonName`(korean_name \|\| name \|\| login_id) · `formatDateTime` · `formatTime`(Asia/Seoul). `use-api-resource.ts` — API 한 번 읽기 훅(key가 바뀌면 다시 읽음, `reload`).
- `src/lib/use-codemirror.ts` — `useCodeMirror`(ref 콜백이 편집기를 만들고 없앤다, `initial` · `extensions`는 만들 때 한 번 — 다른 글은 부르는 쪽이 key로 새로 마운트, `readOnly`는 Compartment로 바꾼다). `cm-markers.ts` — `blockMarkerExtension`(표지 `{#b-…}` 흐리게 + 원자 범위, 줄 끝 표지 뒤에 친 한 줄 글은 표지 앞으로 옮기고 IME는 조합 전 keydown에서 커서를 옮김 — 표지 id가 타자에 바뀌지 않게, 보기 · 입력 도움일 뿐 판정 아님) · `findLineEndMarkerStart`.
- `src/lib/editor-sync.ts` — `mapServerEdits`(서버가 단 표지를 보낸 뒤 친 글 위로 옮김, 닿은 고침은 버려 다음 저장이 다시 단다) · `serverEditAnnotation` · `buildServerEditSpec`(되돌리기 기록 밖). `autosave-model.ts` — `nextSaveState`(충돌 · 읽기 전용은 끝 상태) · `shouldWarnOnLeave` · `classifySaveFailure` · `shouldRetrySave`(0 · 5xx만 기다려 다시, 4xx 거절은 다음 고침이나 Ctrl/Cmd+S에) · `isSaveShortcut` · `AUTOSAVE_DELAY_MS` · `AUTOSAVE_RETRY_MS`. `use-autosave.ts` — `startAutosave`(편집기 하나의 제어기 — 한 번에 요청 하나, `stop`은 남은 글을 한 번 보낸다) · `useAutosave`(떠날 때 경고 · 탭 숨김 때 보냄 · Ctrl/Cmd+S).
- `src/lib/api-preview.ts` — 미리보기 · 번호 다시 매기기 · 표 격자(`parseTable` · `formatTables`) · PDF API와 `Issue` · `BlockInfo` · `PreviewOut`, 그림 주소. `use-preview.ts` — `startPreview`(열면 바로 · 그 뒤 `PREVIEW_DELAY_MS` 조용하면 보냄, 요청마다 번호 · 새 요청이 옛 요청을 끊음, 보인 미리보기 글 이후 친 글을 따라가 `mapEdits` · `findLinePos` · `readBlocks`, 다른 요청(번호 · 표 창)은 `trackEdits` — `mapRange`는 안쪽이 고쳐졌으면 null) · `usePreview`. `preview-html.ts` — `sanitizePreviewHtml`(DOMPurify 전용 인스턴스 — 서버가 내는 태그 · 속성만, href는 http · https · mailto, style은 글 맞춤만, 클래스는 `md-`만, src 없음). `use-media-blobs.ts` — 그림 저장소(`createMediaLoader` — 인증 헤더로 받아 object URL, 주소마다 한 번, 떠날 때 놓음, dispose 뒤에도 다시 씀) · `useMediaLoader`(편집 화면 하나에 하나 — 미리보기 · 원문 아이콘 그림 · 아이콘 고르기가 함께) · `useMediaBlobs` · `useMediaUrl` · `useIconPreviewRefresh`. `scroll-sync-model.ts` · `use-scroll-sync.ts` — 원문 ↔ 미리보기 굴림 따라가기(`data-line` 기준 사이를 줄 비율로, 메아리는 두 틀 막음). `check-model.ts` — `groupChecks`(막음 먼저) · `describeCheck`(`check.<code>`). `use-file-save.ts` — 받은 파일 저장(object URL은 잠시 뒤 놓음).
- `src/lib/insert-model.ts` — 넣기 도우미(순수): `buildInsertion`(빈 줄이 아니면 빈 줄 띄고 다음 줄, 위아래 글과는 늘 빈 줄로 가름, Why · 참고 · 주의 · 그림은 목록 항목 안이면 내용 들여쓰기만큼, 상자는 고른 글을 감쌈, 아이콘은 커서 자리) · `readInsertContext`(줄과 위아래 줄) · `readListContentIndent` · `INSERT_ITEMS` · `filterInsertItems`(id와 en · ko 이름) · `findIconChoices`(merged는 빼고 끝 아이콘으로) · `formatIconMarkdown` · `formatImageMarkdown`. `table-grid-model.ts` — 표 격자(backend GridOut 꼴): 합치기(다른 병합을 자르거나 머리 줄과 몸을 이으면 null) · 나누기 · 행열 넣기(병합을 가로지르면 span+1) · 지우기(owner 줄이면 다음 줄이 이어받음) · `findTableRange`(보인 미리보기 blocks의 표 줄 → 지금 글 범위). `paste-model.ts` — `convertPastedHtml`(turndown + 표 규칙, D22 — 칸 줄바꿈 `<br>`, 표 안 표는 ` / `로 폄, 병합은 첫 칸에만 글, 그림은 버리고 셈) · `placePastedMarkdown`(블록으로 시작 · 끝나면 그쪽을 앞뒤 글과 빈 줄로, 문단 글은 그 줄에). `api-media.ts` — 아이콘 사전 · 등록 · 문서 그림 올리기(multipart).
- `src/lib/cm-slash-menu.ts` — 줄 머리 / 메뉴(basicSetup 자동 완성에 languageData로) · `dispatchInsertion`(넣기 한 거래, `input.insert`, 읽기 전용이면 false). `cm-paste.ts` — 붙여넣기 · 끌어 놓기(서식 글 변환, 그림 파일은 자산으로 — 올리는 동안 자리를 따라감, 글만 오면 CodeMirror에). `cm-icon-preview.ts` — 원문 `:icon[키]` 뒤 1em 그림(보기일 뿐, `refreshIconPreview`로 다시 그림).
- `src/components/editor/` — `source-editor`(화면 전체: 위 줄 `renumber-run` · `pdf-download` · 저장 상태, 그 아래 `insert-toolbar`, 왼쪽 원문 · 오른쪽 `preview-pane`, 아래 `check-panel`, 넣기 창 `table-grid-dialog`(`table-grid-*`) · `image-dialog`(`image-dialog-*`, 작성자만) · `icon-picker`(`icon-picker-*`) · `icon-register-dialog`(`icon-register-*`). 자동 저장 · 미리보기가 부모, 편집기 칸은 자식이 `useImperativeHandle`로 view를 넘긴다 — 읽기 전용이 자동 저장 상태에서 나와서. 검사 고침 · 번호는 사람 고침으로 — dirty · 되돌리기에 들어가고 읽기 전용이면 막음) · `preview-pane` · `check-panel`(`check-item-<i>` · `check-fix-<i>`) · `pdf-button` · `save-status` · `conflict-banner`(`editor-*` testid).
- `src/lib/api-revisions.ts` — 판 흐름(`freezeRevision` · `unfreezeRevision` · `publishRevision` · `openNextRevision`) · `compareSources`(`rev-<판 id>` · `snap-<기록 id>`) · `listEvents` · `readFreezeBlockers`(409 `checks_blocking`의 목록)와 `BlockDiff`. `compare-model.ts` — `groupUnchanged`(같은 블록 접기, 펴려면 `locateGroups`의 자리) · `pickWordsForSide` · `buildCompareHref`. 자동 저장 제어기의 `flush()`는 얼림 · PDF · 되돌리기 앞에서 친 글이 서버에 갈 때까지 기다린다(실패하면 까닭과 함께 멈춤).
- `src/components/revisions/` — `revision-actions`(서버 `actions`만 그림 · 얼림 앞 `flush` · `revision-action-<action>`) · `freeze-blocked-dialog` · `unfreeze-dialog` · `publish-dialog` · `published-banner` · `history-panel`(저장 기록 · 사건 · 지금과 비교 · `history-restore-<id>`). 비교 화면은 `app/documents/[id]/compare/page.tsx`(`compare-*` testid). `src/test-utils/dom-harness.tsx` — 화면 시험 도우미(fetch 표 · testid 누르기).
- `src/components/documents/` — `document-list` · `new-document-modal` · `revision-list` · `author-change-modal`(`docs-*` · `new-doc-*` · `revision-*` · `author-change-*` testid).
- `src/components/` — `providers.tsx` · `top-bar.tsx`(`top-bar-*` testid) · `ui/button.tsx` · `ui/modal.tsx`(네이티브 `<dialog>`, `size` md · wide).

## 불변식

- **판정 사본을 두지 않는다** — 방언 해석 · 검사 · 고침 · `can_write`는 서버가 보낸 값을 그린다.
- **effect · 타이머는 `src/lib/use-*.ts` 공용 훅에만**(ESLint가 막는다, 시험 파일 제외). 파생값은 렌더 중에, 동작은 이벤트 처리기에서.
- **`crypto.randomUUID` · `crypto.subtle` · `navigator.clipboard`를 직접 쓰지 않는다** — 서버는 평문 HTTP다. `genId()` · `copyText()`.
- **인터랙티브 요소에 `data-testid`**(`surface-role`). 맨 `fetch(`는 `api.ts` · `auth-mode.ts`에만.
- **문구는 en · ko 한 쌍**(`i18n-messages.test.ts`가 키 · {변수} 집합을 본다). 새 `raise_rule` 코드는 `rule.<code>`, 새 `Issue` 코드는 `check.<code>`를 같은 커밋에서(backend `tests/test_invariants.py`가 두 언어 문구와 {변수}를 본다).
- 포트 **3787**, `/api`는 `BACKEND_URL`(기본 :8787)로 프록시.

## 규칙 — frontend에서 불러오는 것

@../rules/languages/typescript.md
@../rules/frontend/identifiers.md
