---
paths:
  - "frontend/src/app/preview.css"
  - "frontend/src/components/preview-html*"
  - "frontend/src/components/editor/{preview-pane,check-panel,check-pill}*"
  - "frontend/src/lib/{api-preview,use-preview,preview-html,use-media-blobs,use-file-save}*"
  - "frontend/src/lib/{scroll-sync-model,use-scroll-sync,check-model,doc-links}*"
---

# 미리보기 · 검사 표시

경로는 `frontend/` 기준.

- `src/lib/api-preview.ts` — 미리보기(`numbers` 줄마다 서버가 센 조항 번호 · `targets` 링크가 가리킬 문단 · `guides` 빈 장의 안내 글 — 화면은 번호를 세지 않는다) · 표 격자(`parseTable` · `formatTables`) · 판 PDF 한 파일(`fetchRevisionPdf(판 id)` — 언어 없음, 두 언어면 영어 → 한국어 세트) API와 `Issue` · `BlockInfo` · `PreviewOut`, 그림 주소.
- `use-preview.ts` — `startPreview`(열면 바로 · 그 뒤 `PREVIEW_DELAY_MS` 조용하면 보냄, 요청마다 번호 · 새 요청이 옛 요청을 끊음, 보인 미리보기 글 이후 친 글을 따라가 `mapEdits` · `findLinePos` · `readBlocks`, 다른 요청(표 · 흐름도 창)은 `trackEdits` — `mapRange`는 안쪽이 고쳐졌으면 null, 첫 미리보기 전에 블록을 물어야 하면 `waitForShown`) · `usePreview`.
- `preview-html.ts` — `sanitizePreviewHtml`(DOMPurify 전용 인스턴스 — 서버가 내는 태그 · 속성만, href는 http · https · mailto와 **문서 안 링크 한 꼴**(`<a href="#b-xxxx" data-ref="b-xxxx">` — 둘이 같은 표지일 때만, `isDocLink`), style은 글 맞춤만, 클래스는 `md-`만, src 없음, 흐름도 SVG는 태그 다섯 · 속성 열다섯 개를 SVG 안에서만 값 꼴까지 보고 — 견본은 backend `tests/dialect/flowchart/svg_samples.json`을 두 쪽이 함께 읽는다).
- `use-media-blobs.ts` — 그림 저장소(`createMediaLoader` — 인증 헤더로 받아 PNG · JPEG는 object URL, SVG · 그 밖은 data: URL(blob:은 앱 origin을 물려받아 새 탭에서 연 SVG의 스크립트가 앱에서 돈다), 주소마다 한 번, 떠날 때 object URL만 놓음, dispose 뒤에도 다시 씀) · `useMediaLoader`(편집 화면 하나에 하나 — 미리보기 · 원문 아이콘 그림 · 아이콘 고르기가 함께) · `useMediaBlobs` · `useMediaUrl` · `useIconPreviewRefresh`.
- `scroll-sync-model.ts` · `use-scroll-sync.ts` — 원문 ↔ 미리보기 굴림 따라가기(`data-line` 기준 사이를 줄 비율로, 메아리는 두 틀 막음). 굴릴 때는 맨 윗줄을, 커서를 옮기거나 글을 고친 뒤 · 미리보기가 새로 그려진 뒤(언어를 바꿔 온 때도)에는 **커서가 든 글이 보이는지까지** 맞춘다 — 사이에 큰 그림이 있으면 윗줄만으로는 쓰는 문단이 밀려난다. 그림이 늦게 들어오면 사람이 굴리기 전까지만 다시 맞춘다. 커서를 따라가는 것은 설정에서 끌 수 있다(S30) — 끄면 사람이 옮긴 커서와 친 글(CodeMirror가 `userEvent`를 적는다)만 따라가지 않는다. 앱이 옮긴 커서(미리보기의 링크 · 검사 항목 · 원본의 문단)는 청한 것이라 늘 보이니, 그런 곳을 더하면 `userEvent` 없이 보낸다.
- `check-model.ts` — `groupChecks`(막음 · 경고 · AI 의심 셋 — 의심은 경고 수에 들지 않는다) · `describeCheck`(`check.<code>`).
- `preview-pane`의 `rootRef` — 굴림 칸을 밖에 준다. 크게 대조가 원본과 굴림을 맞추고 커서의 문단을 표시하는 데 쓴다(`word-import.md`).
- `doc-links.ts` — 그린 글의 문서 안 링크(S13): 누른 것이 어디로 가는지(`readPressedLink`) · 제 칸 안에서 굴려 잠깐 표시(`followWithin`). **서버 HTML을 그리는 칸을 더하면 누름을 받아 늘 막는다**(`PreviewHtml`은 스스로 한다) — 두면 주소에 `#b-…`가 붙고 페이지가 옮는다. 그 화면에 없는 곳이면 아무 일도 하지 않는다. 편집 화면의 미리보기는 굴리지 않고 원문의 커서만 옮긴다: 굴림 맞춤이 따라오는데 여기서도 굴리면 둘이 서로를 끈다.
- `use-file-save.ts` — 받은 파일 저장(object URL은 잠시 뒤 놓음).
- `preview.css`(미리보기 꼴 — 서버 HTML의 `md-*` 클래스를 미리보기 글 `.md-doc` 안에서만, 색은 흑백 `--doc-*` 토큰만 · 코드는 `--font-doc-mono`(PDF와 같게, 설계 개편 V4), 임시 아이콘 점선 · 빠진 그림 경고 상자 · AI 초안 블록(`data-ai-draft`)의 점선과 "AI" 꼬리표만 경고 색 — `preview-css.test.ts`가 지킨다. 조항 번호(`md-number`)와 글은 격자의 두 칸이라 넘친 줄이 글에 맞고, 절의 깊이 `data-depth`마다 `--doc-indent` 한 걸음 들인다(번호 없는 제목은 감싸개 `md-clause`가 없어 제목 요소에 깊이가 있다) — PDF의 `lib.typ`와 같은 규칙이라 함께 고친다. 문단 하나만 그리는 칸(나란히 보기 · 비교)에는 깊이가 없어 바깥 들여쓰기도 없다. 글자 크기는 `.md-doc` 한 곳이 설정의 배율 `--text-scale`을 곱하고 나머지는 모두 em이다 — px로 적으면 시험이 막는다. 흐름도는 `zoom`으로 함께 커진다)
