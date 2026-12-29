---
paths:
  - "frontend/src/app/preview.css"
  - "frontend/src/components/preview-html*"
  - "frontend/src/components/editor/{preview-pane,table-borders,check-panel,check-pill}*"
  - "frontend/src/lib/{api-preview,use-preview,preview-html,use-media-blobs,use-file-save}*"
  - "frontend/src/lib/{scroll-sync-model,use-scroll-sync,check-model,doc-links}*"
  - "frontend/src/lib/{table-widths,use-table-widths,use-table-frames}*"
---

# 미리보기 · 검사 표시

경로는 `frontend/` 기준.

- `src/lib/api-preview.ts` — 미리보기(`numbers` 줄마다 서버가 센 조항 번호 · `targets` 링크가 가리킬 문단 · `guides` 빈 장의 안내 글 · `tables` 표마다의 열 폭 · `texts` 보이는 글자의 원문 자리 — 화면은 번호도 줄표도 세지 않는다) · 표 격자(`parseTable` · `formatTables`) · 폭을 적은 구분 줄(`writeDelimiter`) · 판 PDF 한 파일(`fetchRevisionPdf(판 id)` — 언어 없음, 두 언어면 영어 → 한국어 세트) API와 `Issue` · `BlockInfo` · `PreviewOut`, 그림 주소.
- `use-preview.ts` — `startPreview`(열면 바로 · 그 뒤 `PREVIEW_DELAY_MS` 조용하면 보냄, 요청마다 번호 · 새 요청이 옛 요청을 끊음, 보인 미리보기 글 이후 친 글을 따라가 `mapEdits` · `findLinePos` · `readLine`(그 줄이 보낸 뒤 바뀌었는지까지) · `readBlocks`, 다른 요청(표 · 흐름도 창 · 구분 줄)은 `trackEdits` — `mapRange`는 안쪽이 고쳐졌으면 null, 첫 미리보기 전에 블록을 물어야 하면 `waitForShown`) · `usePreview`.
- `preview-html.ts` — `sanitizePreviewHtml`(DOMPurify 전용 인스턴스 — 서버가 내는 태그 · 속성만, href는 http · https · mailto와 **문서 안 링크 한 꼴**(`<a href="#b-xxxx" data-ref="b-xxxx">` — 둘이 같은 표지일 때만, `isDocLink`), style은 글 맞춤과 `<col>`의 폭(`width:20%` 꼴 하나)만, 클래스는 `md-`만, src 없음, 흐름도 SVG는 태그 다섯 · 속성 열다섯 개를 SVG 안에서만 값 꼴까지 보고 — 견본은 backend `tests/dialect/flowchart/svg_samples.json`을 두 쪽이 함께 읽는다).
- `use-media-blobs.ts` — 그림 저장소(`createMediaLoader` — 인증 헤더로 받아 PNG · JPEG는 object URL, SVG · 그 밖은 data: URL(blob:은 앱 origin을 물려받아 새 탭에서 연 SVG의 스크립트가 앱에서 돈다), 주소마다 한 번, 떠날 때 object URL만 놓음, dispose 뒤에도 다시 씀) · `useMediaLoader`(편집 화면 하나에 하나 — 미리보기 · 원문 아이콘 그림 · 아이콘 고르기가 함께) · `useMediaBlobs` · `useMediaUrl` · `useIconPreviewRefresh`.
- `scroll-sync-model.ts` · `use-scroll-sync.ts` — 원문 ↔ 미리보기 굴림 따라가기(`data-line` 기준 사이를 줄 비율로, 메아리는 두 틀 막음). 굴릴 때는 맨 윗줄을, 커서를 옮기거나 글을 고친 뒤 · 미리보기가 새로 그려진 뒤(언어를 바꿔 온 때도)에는 **커서가 든 글이 보이는지까지** 맞춘다 — 사이에 큰 그림이 있으면 윗줄만으로는 쓰는 문단이 밀려난다. 그림이 늦게 들어오면 사람이 굴리기 전까지만 다시 맞춘다. 커서를 따라가는 것은 설정에서 끌 수 있다(S30) — 끄면 사람이 옮긴 커서와 친 글(CodeMirror가 `userEvent`를 적는다)만 따라가지 않는다. 앱이 옮긴 커서(미리보기의 링크 · 검사 항목 · 원본의 문단)는 청한 것이라 늘 보이니, 그런 곳을 더하면 `userEvent` 없이 보낸다.
- `check-model.ts` — `groupChecks`(막음 · 경고 · 다시 볼 곳 셋 — 의심은 경고 수에 들지 않는다) · `describeCheck`(`check.<code>`).
- `preview-pane`의 `rootRef` — 굴림 칸을 밖에 준다. 크게 대조가 원본과 굴림을 맞추고 커서의 문단을 표시하는 데 쓴다(`word-import.md`).
- **표의 열 경계 끌기(S28)** — `table-borders.tsx`. 미리보기는 서버 HTML이라 손잡이를 표 안에 둘 수 없어, `.md-doc`과 같은 상자 안의 층에 표마다 틀을 두고 `use-table-frames.ts`가 표 위에 놓는다(표를 찾는 열쇠는 `data-line` = 구분 줄의 앞 줄). 옮기는 동안의 폭은 그려진 `<col>`을 고쳐 보이고, 원문에 들어간 뒤에도 **지금 글의 답이 올 때까지**(`pending`이 풀릴 때) 둔다 — 그 앞에 친 글의 답이 먼저 와도 폭이 되돌아갔다 다시 오지 않게. 원문에 넣는 것은 `use-table-widths.ts` 하나: 차례로 보내고, 답이 온 때 그 줄이 보낸 글 그대로일 때만 갈아 끼운다(여기서 적은 줄은 보인 미리보기와 달라도 사람이 고친 것이 아니다). 포커스는 끈 뒤에는 원문으로(되돌리기), 글쇠로 옮긴 뒤에는 경계에 남는다. 다른 화면(나란히 보기 · 비교 · 검토 · 가져오기)에는 손잡이가 없다.
- `doc-links.ts` — 그린 글의 문서 안 링크(S13): 누른 것이 어디로 가는지(`readPressedLink`) · 제 칸 안에서 굴려 잠깐 표시(`followWithin`). **서버 HTML을 그리는 칸을 더하면 누름을 받아 늘 막는다**(`PreviewHtml`은 스스로 한다) — 두면 주소에 `#b-…`가 붙고 페이지가 옮는다. 그 화면에 없는 곳이면 아무 일도 하지 않는다. 편집 화면의 미리보기는 굴리지 않고 원문의 커서만 옮긴다: 굴림 맞춤이 따라오는데 여기서도 굴리면 둘이 서로를 끈다.
- **글자 ↔ 글자(S38)** — 누른 글자는 브라우저가 세운 선택의 자리로 읽고(`readTextSpot`), 원문 자리는 서버의 `texts`에서만 찾는다(`text-places.ts` — 화면이 마크다운을 읽지 않는다). 블록 글을 읽는 규칙은 검토와 같은 `block-text.ts` 하나라 길이가 다르면 쓰지 않고 그 줄로 간다. 커서의 낱말 표시 `use-cursor-word.ts`는 글을 고치면 바로 거둔다.
- **바뀐 곳의 표시(S40)** — `use-preview-changes.ts`(언제 견주는지 · 보지 않는 동안의 수) → `preview-changes.ts`(순수 — 어느 문단의 어느 낱말) → `change-marks.ts`(층에 얹기), 꼴 · 시간은 `app/motion.css`의 `change-*`. 표시는 `.md-doc` 안이 아니라 곁의 층 `change-layer`에 둔다 — 저장이 표지를 달 때마다 HTML이 다시 들어와 안에 두면 도중에 끊긴다. 글의 내용이 같으면 층을 건드리지 않고, 다르면 글이 밀렸을 수 있어 비우고 새로 얹는다. 화면에 들어온 문단만 잰다(긴 문서). 요소는 제 애니메이션이 끝나면 스스로 빠지니 이름(`change-leave` · `change-collapse`)을 바꾸면 `change-marks.ts`도. 크게 대조는 미리보기가 보이는 것으로 친다.
- `use-file-save.ts` — 받은 파일 저장(object URL은 잠시 뒤 놓음).
- `preview.css`(미리보기 꼴 — 서버 HTML의 `md-*` 클래스를 미리보기 글 `.md-doc` 안에서만, 색은 흑백 `--doc-*` 토큰만 · 코드는 `--font-doc-mono`(PDF와 같게, 설계 개편 V4), 임시 아이콘 점선 · 빠진 그림 경고 상자 · AI 초안 블록(`data-ai-draft`)의 점선과 "AI" 꼬리표만 경고 색 — `preview-css.test.ts`가 지킨다. 조항 번호(`md-number`)와 글은 격자의 두 칸이라 넘친 줄이 글에 맞고, 절의 깊이 `data-depth`마다 `--doc-indent` 한 걸음 들인다(번호 없는 제목은 감싸개 `md-clause`가 없어 제목 요소에 깊이가 있다) — PDF의 `lib.typ`와 같은 규칙이라 함께 고친다. 문단 하나만 그리는 칸(나란히 보기 · 비교)에는 깊이가 없어 바깥 들여쓰기도 없다. 표는 늘 그 자리의 폭을 다 쓰고(`table-layout: fixed`) 열은 서버가 준 `<col>`의 %다 — 내용에 따라 스스로 늘고 줄게 두면 PDF와 달라진다. 글자 크기는 `.md-doc` 한 곳이 설정의 배율 `--text-scale`을 곱하고 나머지는 모두 em이다 — px로 적으면 시험이 막는다. 흐름도는 `zoom`으로 함께 커진다)
