---
paths:
  - "backend/app/pdf/**"
  - "backend/tests/pdf/**"
---

# PDF — `app/pdf/`

경로는 `backend/` 기준. 자식 프로세스의 파이프 · 끝내기는 `child-process.md`.

- `app/pdf/` — PDF(표 `revision_pdfs` 얼린 판 보관본 — 판마다 하나, 리비전 `0006` · `0008`).
- `build.py`
  - `build_pdf(trees …)` — 세트(한 언어의 나무, D6)들을 받은 차례로 `doc.json` `{sets: [{tree}], draft, files}`에 써 두고 인쇄 꼴 `styles/<kind 소문자>.typ`(+ 공용 나무 그리개 `lib.typ`, 임시 — 회사 템플릿이 오면 바꾼다)을 Typst 한 번에 조판(D28 — 인쇄 꼴이 세트마다 쪽 틀을 다시 둬 새 쪽 · 그 세트 머리의 머리말 · `lib.typ` `begin-set`으로 쪽 번호 1부터 · 바닥글 "쪽 / 그 세트 쪽 수"(`end-set` 표지 · `count-set-pages`), 글이 빈 세트도 쪽 하나, DRAFT 물자국은 모든 쪽, 문서 제목은 첫 세트), 글꼴은 `fonts/`만(본문 Pretendard → NanumGothic → Noto Sans KR, 시스템 글꼴 안 씀 · `fallback: false`), 동기라 스레드에서 · `has_print_form` · `FILE_EXTENSIONS`
  - `find_unprintable_images`(그림마다 그려 보는 판정 — 올리기 `ensure_printable_image`와 여럿을 묶는 `media.images.find_image_problems`가 부른다) · `typst_slots`(동시 Typst `PDF_MAX_CONCURRENCY` — 조판과 올린 그림 검사가 나눠 쓴다).
  - **Typst는 자식 프로세스에서만 돈다**(`typst_process.py` `compile_pdf` · `run_typst` → `typst_child.py`, app에서 `import typst`는 이 자식뿐 — 시험이 본다): Typst가 푼 그림을 최근 조판 열한 번까지 쥐고 있어 앱 안에서는 그림 많은 문서 열하나에 1.4 GiB가 남았다.
  - 자식은 올린 그림을 푸는 프로세스라 믿지 않는다: 답은 64 KiB까지만 받고, 남긴 PDF는 보통 파일인지와 256 MiB 안인지 보고 읽으며, 끝나면 묶음째 죽인다(파이프 · 끝내기는 `app/child_process.py`). 우리 환경을 하나도 못 보고, 60초 · 주소 공간 1024 MiB(리눅스) 안에서 돌며, 컨테이너 메모리가 모자라면 앱보다 먼저 죽는다(`oom_score_adj`) — 그때 거절은 `pdf_failed` `too_heavy` · `timeout`. 한 글감에서 죽으면 나머지는 새 자식이 잇는다.
- `styles/lib.typ`의 번호와 들여쓰기(S9 · S12) — 번호는 나무의 글을 그대로 찍고 제목에는 `numbering`으로도 넘겨 PDF 책갈피에 실린다. 절이 깊어질 때마다 5 mm, 다섯 걸음까지만 들이고, 들인 자리에 다 들어가지 않는 그림 · 흐름도는 왼쪽 끝에서 시작한다(`place-block`) — 깊은 절에서 작아지지 않게. 표는 아니다(아래). 들여쓰는 규칙은 화면의 `preview.css`와 같다: 한쪽을 고치면 다른 쪽도.
- **표의 폭**(S28) — 열은 나무의 `shares`(%)를 `fr`로 받아 놓인 자리를 다 쓴다. 폭을 재서 왼쪽 끝으로 빼던 것은 없앴다: 화면과 다른 자리에 찍히고, 표는 이제 제 폭이 없다. Typst는 낱말을 끊지 않고 옆 칸 위에 겹쳐 찍으니 칸보다 긴 낱말에만 글자 사이에 틈을 넣는다(`break-long`) — 폭 없는 글자(U+200B)를 쓰면 PDF에서 그 낱말을 찾지 못한다. `h(0pt)`는 Typst가 버려 틈이 되지 않는다.
- 문서 안 링크(S13) — 나무를 그리는 함수는 모두 `env`(그림 파일 · 몇째 세트 · 가리킨 곳)를 받는다. 자리 이름 `name-anchor`에는 세트 번호가 든다: 두 언어가 같은 표지를 써서, 빼면 한국어 세트의 링크가 영어 세트로 간다. **이름 없는 자리로 잇는 링크가 하나라도 있으면 조판이 통째로 멈춘다** — 그래서 잇는 것은 `build.py` `find_link_targets`에 있는 블록뿐이고, 블록의 종류를 더하면 `put-anchor`도 단다. 흐름도는 그림 한 장이라 링크가 있는 상자마다 빈 칸을 얹는다.
- `flowchart_print.py`
  - **흐름도 인쇄 크기 판정 한 곳** `check_flowchart_print`(그림이 한 쪽 폭 · 높이에 맞게 줄어든 글자 크기가 `MIN_PRINT_SIZE` 7pt보다 작으면 `flowchart_small` 경고 — `calc_print_scale`는 `styles/lib.typ` `render-flowchart`와 같은 식이고 `tests/pdf/test_flowchart_pdf.py`가 PDF 글자의 실제 크기로 묶는다. 겹(목록 약 10 · 11.5pt · 상자 12 · 인용 8pt — Typst 칸 폭으로 잰 상수)과 단계 번호 칸 · 절의 들여쓰기(`lib.typ`의 `indent-step` · `max-indent` · `number-gap`과 같은 값)만큼 좁아진 칸 폭으로 배율을 세고 글자 크기는 소수 한 자리로 내려 6.99가 7.0으로 보이지 않게 한다. 그리는 중에야 안 크기 초과 `over_budget`도 여기서 `flowchart_too_big` 막음으로).
  - 흐름도는 `lib.typ` `render-flowchart`가 서버 SVG를 `layout`으로 칸 폭 · 쪽 높이(위아래 `flow-gap` 12pt와 제목 셋 몫 `flow-room` 48pt를 뺀 — 제목만 홀로 쪽에 남지 않게. layout이 주는 높이는 남은 높이가 아니라 쪽 전체)에 맞춰 줄여 끼운다.
- `glyphs.py`: **글꼴 판정 한 곳** `check_glyphs`(덮지 못하는 글자 → `glyph_missing` 막음, 표 `font_coverage.json` — 글꼴을 바꾸면 `scripts.build_font_coverage`로 다시, 사설 영역은 표에 넣지 않음. 표 하나를 본문 · 코드 글꼴이 같이 쓰니 `fonts/`의 글꼴은 `sop.typ` · `wi.typ` 본문 목록과 `lib.typ` `code-fonts` 모두에).
- `service.py`: **판의 PDF 한 파일 — 원문마다 한 세트를 `PRINT_ORDER`(영어 → 한국어, 값은 `documents.service.PRINT_LANGS`) 차례로**(`render_revision_pdf` · `typeset_revision(…, trees: 언어 → 나무)`), 그림은 세트들이 쓰는 것을 모두(한 세트에만 있는 것도 — 아이콘은 언어마다 그 사전에서 아는 키) — 폭을 아는 그림(`assets.width_mm`)은 그 폭으로, 칸보다 넓으면 칸에 맞춰, 모르면 칸의 80%(`lib.typ` `render-picture`), 이름 `build_pdf_filename(첫 세트 머리, langs, draft)`(`SOP-QA-001_Rev4_en-ko.pdf`, 한 언어는 `…_ko.pdf`, 초안 `_DRAFT`), 초안은 요청마다 DRAFT 물자국으로 조판(`typst_slots` 안에서), 얼린 · 발행 판은 보관본(판마다 하나 — `store_revision_pdf` · `delete_stored_pdfs`(지운 sha256 하나 · 없으면 None)는 commit하지 않는다 — 얼림 · 얼림 풀기가 부른다, 보관본을 줄 때는 이름에 쓸 첫 원문만 해석), Typst 오류는 로그에 클래스 이름 · 판 id만 남기고 422 `pdf_failed`(인쇄 꼴이 없는 종류는 reason `no_print_form`).
- `router.py`: `GET /api/revisions/{id}/pdf`(언어 질의 없음 — 남은 `?lang=`은 무시, 로그인한 누구나, `filename*=UTF-8''`).
