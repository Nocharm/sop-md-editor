---
paths:
  - "frontend/src/components/imports/**"
  - "frontend/src/components/editor/{original-,print-}*"
  - "frontend/src/app/original.css"
  - "frontend/src/app/import/**"
  - "frontend/src/test-utils/import-fixtures.ts"
  - "frontend/src/lib/{api-imports,import-model,import-draft,import-checks,import-check-model}*"
  - "frontend/src/lib/{use-import-draft,use-import-images,use-import-focus,use-import-checks,use-abort-on-unmount}*"
  - "frontend/src/lib/{metafile,picked-file,cm-docx-drop}*"
  - "frontend/src/lib/{api-original,original-render,original-metafiles,original-model,original-text,original-fonts,original-tabs,use-original-view,use-original-frame}*"
  - "frontend/src/lib/{print-match,print-model,print-render,print-sample,use-print-view,use-print-paper,use-print-upload,use-print-failure}*"
  - "frontend/src/lib/{follow-model,use-compare-follow}*"
---

# Word 들여오기 · 원본 Word 칸(Word · 출력물 PDF)

경로는 `frontend/` 기준. 계약 `docs/architecture/word-import-api.md`.

## 올리기 · 미리보기 · 만들기

- `lib/api-imports.ts`(계약 `docs/architecture/word-import-api.md` 꼴 그대로 — 판정은 서버, 업로드는 multipart · 그림은 PNG 바이트 PUT · 못 바꾼 그림은 DELETE로 포기)
- `lib/import-model.ts`(순수 — 올리기 앞 거름 `checkImportFile` · 보고 차례 · 아이콘 고름 · 만들기 본문 · `buildCountsText` = "수만 복사" 글: 배치 · 짝 · 표 갈래 · 그림 · 코드별 수 · 시간만, 이름은 `COUNT_NAME_PATTERN`의 고정 머리만 통과해 글 · 파일 이름 · 블록 id가 들어갈 길이 없다 — 서버가 세는 머리가 빠지면 backend `tests/test_invariants.py`가 막는다. 단추는 `components/imports/copy-counts.tsx` 하나를 미리보기와 편집 화면의 확인 띠가 함께 쓴다)
- `lib/metafile.ts`(emf · wmf → Web Worker `metafile.worker.ts` — emf-converter lite · OffscreenCanvas, 일의 본체는 `metafile-core.ts`(한 변 6000 · 기록 상한 경고는 실패), 기한 · 화면을 떠남은 signal로 `terminate()`, gif · bmp → canvas, 이유와 함께 실패를 돌려준다)
- `picked-file.ts`(고르는 순간 `arrayBuffer()`를 시작해 그 바이트를 올린다 — 회사 PC 문서 보안은 늦게 읽으면 거절)
- `import-draft.ts`+`use-import-draft.ts`(미리보기에서 친 머리 칸 · 아이콘 고름을 들여오기마다 탭에 남김, 창을 닫을 때 묻고 다른 사람 것은 지움)
- `use-import-images.ts`(needs_png 그림을 한 번에 하나 바꿔 올리는 일꾼 — 그림마다 15초 기한 · 기한을 넘긴 그림은 탭이 기억 · 바꾸기 실패와 올리기 실패를 가름 · 포기는 어느 상태에서든)
- `use-import-focus.ts`(보고에서 누른 블록으로 굴림)
- `cm-docx-drop.ts`(편집기에 놓은 .docx → 새 문서 창을 권함, 원문은 안 바뀜). 화면: `components/imports/`(`upload-step` — 새 문서 화면과 다시 들여오기 창의 `import-*`, Word와 PDF의 자리 둘을 감싼 칸 하나가 놓는 곳이다. 출력물 PDF를 함께 고르면 Word를 읽은 뒤 올린다 — **못 올려도 들여오기는 이어지고** 까닭은 다음 화면이 한 번 말한다(`use-print-failure.ts`). Word 없이 놓은 PDF는 Word 자리로 보내 읽을 수 없는 까닭을 말한다 · `import-screen` — `app/import/[id]/page.tsx`의 본문, 못 끝낸 들여오기로는 주소로만 돌아온다 · `import-preview` · `report-list` · `icon-choices` · `image-list` · `meta-form`). 미리보기 그림은 `createMediaLoader({ assetPath })`로 들여오기의 그림 길에서 받고, 미리보기 · 아이콘 칸은 배치 · 아이콘 · 그림이 바뀌면 key로 새로 세운다(그림 저장소는 주소마다 한 번만 받는다).

## 들여온 초안의 확인 (D66)

- `components/imports/import-check-bar.tsx` `ImportCheckBar`(편집 화면 머리 아래 한 줄 + 펼치는 목록 — 목록을 짚으며 원문 · 미리보기 · 원래 Word를 나란히 견주는 일이라 검사 알약처럼 떠 있는 판을 쓰지 않는다: 견줄 글을 가린다. 꼭 볼 것 → 알림, 누르면 그 블록으로, 다른 언어면 저장하고 옮겨서, 지워진 블록은 누를 곳이 없다. **접은 띠는 아무것도 읽지 않는다** — 수는 판이 준 `must_count`와 이 브라우저의 표시로 알고, 보고는 `CheckReport`가 펼친 동안만 읽는다(서버가 두 원문을 읽어 자리를 찾는 일이다). 끝내기 `import-check-finish`는 안 본 것의 수를 한 번 묻고 막지 않는다, `import-check-*` testid)
- `lib/import-check-model.ts`(순수 — 지금 여는 언어의 자리는 화면의 미리보기 블록, 다른 언어는 서버가 저장된 원문에서 찾아 준 줄과 `block_state`) · `lib/import-checks.ts` + `use-import-checks.ts`(대조하며 본 것 — "봄" 표시와 연 언어의 version. 며칠 대조하니 탭이 아니라 `localStorage` `smde.importChecks.1.<로그인 id>.<들여오기 id>`, 글 없이 보고의 단계 · 순번 · 코드 · 표지와 수만, 끝내면 지운다).
- **대조는 이 사람이 편집 화면에서 연 글로만 끝난다** — `useSeenVersion`이 원문을 열 때와 제 저장을 서버가 받을 때마다(`useAutosave`의 `onAccepted` — 떠난 뒤에 온 마지막 저장의 답까지) 그 언어의 version을 적고, 연 적 없는 언어는 0으로 보낸다. 판을 다시 읽은 것은 본 것이 아니다: 남이 고친 글도, 새로 더한 언어도 열어야 한다.
- 어제 본 version이 지금 것이면 다시 열지 않아도 된다. 서버가 `version_conflict {lang}`으로 거절하면 그 글을 여는 `import-check-open-unseen`. 펼침 · 마지막으로 누른 줄(`currentId` — 새로 선 목록이 그 줄에서 이어 간다)은 판 화면이 `ImportCheckState`로 든다(언어를 바꾸면 편집기가 새로 뜬다).
- 얼림이 `import_not_confirmed`로 막히면 편집 화면은 그 자리에서 펼쳐 포커스를 주고, 판 목록은 `?import=check`(`buildImportCheckHref`)로 온다. 탭으로 돌아오면 판을 다시 읽어, 남이 끝냈으면 띠와 `imported-chip.tsx`(판 머리 · 판 목록 `revision-imported-<id>` · 문서 목록 `docs-imported-<id>`)가 사라진다.

## 다시 들여오기 (D66)

- 판 메뉴 `⋯`의 `reimport-menu`(서버 판정 `RevisionDetail.reimport`가 있을 때만 — 앱에서 고쳐 발행한 판에도 있다. 친 글을 먼저 저장해 앞 글과 함께 저장 기록에 남긴다) → `components/imports/reimport-modal.tsx`(무엇이 바뀌고 지켜지는지 한 줄 + `UploadStep revisionId`) → 들여오기와 같은 미리보기 화면: `view.target`이 있으면 머리 칸(`meta-form`) 대신 `reimport-panel.tsx`(원문마다 바뀜 · 지금 판에 없음 · 그대로 둠과 짝이 끊기는 문단 수, 앱에서 고친 판, Word와 다른 머리 칸 — 입력은 없다, 지금 판의 값이 지켜진다)과 만들기 자리의 `import-apply`.
- **지금 판에 없는 언어도 든 Word는 적용 앞에 묻는다**(`new-language-dialog.tsx` `reimport-new-lang-*` — "국문만 바꾸기"가 기본이고 "영문도 더하기" · 취소. 더한 언어는 뺄 수 없어, 고른 것을 `new_lang`으로 보내고 서버는 없으면 거절한다. 배치 "한 언어"를 권하지 않는다 — Word를 통째로 그 언어로 읽어 두 언어가 한 원문에 섞인다. 새 문서를 만들 때는 묻지 않는다).
- 적용은 **누른 화면이 보인 version · 배치 · 갈래(`mode`)**를 보낸다 — 그 사이 판이 발행돼 "초안을 바꾼다"가 "새 판을 연다"로 바뀌는 일이 없게 서버가 견줘 거절하고, 화면은 다시 읽어 지금 것을 보인다(`STALE_CODES`). 버리면 문서 목록이 아니라 그 판으로 돌아간다. 같은 메뉴의 `original-delete-menu` → `delete-original-dialog.tsx`(원래 Word 지우기 D67, 한 번 묻는다).
- 저장 기록으로 되돌리면 지금 들여오기가 앞 Word의 것이 될 수 있어 `SourceEditor`가 판도 다시 읽는다.

## 원래 Word 칸 (D67)

- 판의 `RevisionDetail.imported`가 있을 때만 — 다음 판은 앞 판의 글을 베낀 것이라 null이다.
- `src/lib/api-original.ts`(보기용 사본 · 블록마다의 문단 번호 · 원래 파일 · 출력물 PDF, 대외비라 모두 `cache: "no-store"`. **올리는 파일의 이름은 머리 `X-File-Name`으로** — 주소에 실으면 접속 로그에 남는다)
- `original-render.ts`(사본을 docx-preview로 그려 거른다 — 그리개는 `import()`로만, ESLint가 막는다. **그린 요소 · 속성 · CSS는 아는 것만 남기고, 스크립트(`FRAME_SANDBOX`)와 바깥 요청(`FRAME_HTML`의 CSP)이 막힌 iframe 안에만 넣는다** — 이 둘을 늦추거나 그린 것을 앱의 문서에 바로 붙이지 않는다. 같은 그림은 한 번만 읽어 나눠 쓴다(`sharePictures` — 머리말 로고가 쪽마다 새 글자가 되지 않게). 틀에 넣은 뒤 `keepReadable`이 그려진 색을 재어 바탕에 묻힌 글(흰 종이의 흰 글 · 짙은 바탕의 검은 글)의 색만 바꾼다. `original-tabs.ts`가 탭을 다음 탭 자리까지 벌리고(배치된 뒤에야 안다 — 자리는 서버가 클래스 이름 `smde-tab-…`에 적어 보낸다. 번호 뒤도 탭이다), `original-fonts.ts`가 없는 글꼴에 같은 갈래의 이름을 이어 적는다. 표시할 자리 `markTarget`(바로 앞 블록의 자리면 점선 + 툴팁) · 누른 자리 `readPressed`(누른 표 안의 딴 표 문단까지), 화면이 얹는 말 `labelOriginal`, 서버가 붙인 이름은 계약 문서 "보기용 사본")
- `original-metafiles.ts`(사본 안의 EMF · WMF — 자리만 두고 문서를 먼저 보인 뒤 들여오기와 같은 Web Worker(`metafile.ts`)로 하나씩 그려 채운다, 칸이 보이지 않으면 멈춘다. 들여올 때 올린 PNG는 만든 뒤 Word 속 어느 파일의 것인지 남지 않아 쓰지 않는다. **두 쪽이 같은 그리개라 틀려도 똑같이 틀리니, 그린 그림에는 늘 "Word에서 견주기"를 붙인다**)
- `original-model.ts`(순수 — 블록 ↔ 문단 번호 `findPlace`(들여온 뒤에 쓴 블록은 바로 앞 블록의 것) · `findBlock`, 종이 배율, 글 색 `pickInk`)
- `use-original-view.ts`(그린 것 하나를 모듈이 들어 편집기가 새로 떠도 다시 받거나 그리지 않는다, 그리다 멈추면 덜 꾸민 사본(`?plain=true`)으로 한 번 더 그리고 `original-plain`이 그렇다고 말한다, 실패는 남기지 않아 칸을 다시 열거나 `original-retry`를 누르면 다시 한다)
- `use-original-frame.ts`(틀 채우기와 틀이 닫히기 전에 도로 가져오기 · 폭 맞추기 · 커서 따라가기 — 사람이 굴리거나 누른 뒤 1초는 쉰다(누른 글은 손 밑에서 움직이지 않고 표시만 옮는다) · 문단 누르기 · 링크를 새 탭으로 · 틀 안의 Ctrl · Alt 글쇠를 앱으로 — 틀 안에서는 스크립트가 돌지 않아 리스너는 모두 이쪽이 단다). 화면은 `components/editor/original-side.tsx`(두 보기를 겹쳐 둔다 — 한 번 본 것은 숨기기만. 고르는 탭 `editor-side-word | print`와 곁의 단추는 `original-tabs.tsx`가 미리보기 · 의견과 한 줄에 그린다(S23): 두 탭은 자물쇠를 단 다른 묶음이고 고른 탭도 회색이다(S39 — 고친 글이 반영되지 않는 칸. 종이 위의 띠 `original-strip`은 크게 대조에만 없다). 출력물이 있으면 그것부터, 없으면 PDF 탭은 꺼지고 올리기 단추가 선다. 무엇을 보일지와 방금 바꾼 출력물은 `lib/use-original-print.ts`) 안의 `original-pane.tsx`(`original-pane` · `original-frame` · `original-loading` · `original-error` · `original-retry` · `original-marks-error` · `original-plain`). 원본이 지워진 판(발행한 뒤)은 두 탭 모두 꺼지고 까닭은 탭의 title에
- `original-download.tsx`(`original-download` · `-error`). 그리는 시험은 진짜 그리개로 backend `tests/word/view_samples.json`을 읽어 글 · 첨자 · 취소선 · 수식의 꼴까지 견준다(`readMarked`) — 그리개 판을 올리면 여기서 먼저 본다.

## 출력물(PDF) 보기 · 크게 대조 (S14)

- `print-render.ts`(pdf.js — `import()`로만, ESLint가 막는다. 일꾼도 `new Worker(new URL(…))`로 우리 묶음에 담는다: 회사 망에는 인터넷이 없다). **legacy 묶음을 쓴다** — 보통 묶음은 갓 나온 브라우저의 기능(`Map.getOrInsertComputed` · `Math.sumPrecise`)을 그대로 불러, 몇 달 묵은 브라우저에서는 열리지 않는다. 판을 올리면 그대로인지 본다. 메모 · 양식 · 스크립트는 부르지 않고, 링크는 문서 안의 것만 따라간다. 글꼴이 붙지 않은 PDF의 한글은 빠질 수 있다(CMap을 싣지 않았다 — Word가 저장한 PDF에는 글꼴이 붙는다).
- `print-match.ts`(순수 — 문단마다 종이의 자리. **맞추는 글은 지금 원문이 아니라 원본 Word의 문단 글**(`original-text.ts`가 보기용 사본에서 읽는다)이라, 고친 블록도 표지 표를 거쳐 제자리를 찾는다. 틀린 자리보다 모르는 자리가 낫다 — 모자라면 자리를 주지 않고 화면이 앞 문단을 점선으로 보인다. 시험은 작은 경우 `print-match.test.ts` · 진짜 PDF `print-sample.test.ts`(backend `tests/imports/print_sample.json`))
- `use-print-view.ts`(연 PDF 하나를 모듈이 든다 — 종이를 먼저 보이고 문단의 자리는 뒤따라 온다. **바꾸거나 지우면 `forgetPrint`**) · `use-print-paper.ts`(가까운 쪽만 캔버스를 쥔다 · 배율을 바꿔도 보던 곳 · 커서 따라가기는 원본 Word 칸과 같은 규칙) · `print-pane` · `print-upload`(올리기 단추 — 원본 칸에 끌어 놓아도 올라간다) · `print-menu`(`print-*` testid, 바꾸기는 서버 판정 `change_print`만).
- **크게 대조** — 원문 칸을 내리지 않고 가린다(`source-editor`의 `isComparing`): 커서와 굴림의 축이라 어느 쪽을 눌러도 원문의 커서가 옮고 두 칸이 그것을 본다. 두 칸의 굴림은 `use-compare-follow.ts`가 같은 문단끼리 맞추고(자리 짝은 `follow-model.ts`가 어긋난 것을 뺀다), 누른 뒤 0.5초는 서로 끌지 않는다. 미리보기의 표시는 `app/original.css` — `preview.css`는 흑백 PDF의 모양이라 두지 않는다.
