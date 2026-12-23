---
paths:
  - "backend/app/documents/**"
  - "backend/tests/documents/**"
---

# 문서 · 판 · 원문 — `app/documents/`

경로는 `backend/` 기준.

- `app/documents/` — 문서 · 판 · 언어별 원문 · 저장 기록 · 판 사건(**문서를 넣는 일은 `add_document` 한 곳** — 뼈대에서 만들기와 Word 들여오기가 같이 쓰고 commit은 부르는 쪽, 활성 규칙 · 부서는 `load_new_document_refs`)(표 `documents` · `revisions` · `revision_sources` · `source_snapshots` · `revision_events`, 리비전 `0004` · `0007` — FK는 CASCADE, 규칙 묶음 참조만 빼고).
- `service.py`
  - **판 · 원문 · 검토를 바꾸는 일은 모두 `lock_revision`(판 행 FOR UPDATE)부터**, **원문 쓰기 판정은 `can_write_source`(draft이고 작성자) 한 곳**, `save_source`의 저장 차례(판 → 원문 잠금 · draft · 작성자 · version → `_mark_blocks`(스레드에서, 잠금은 쥔 채 — 저장 · 되돌리기 · 제안 받기가 같은 길: 붙은 표지 줄 나누기 → 표지 달기(그 행에 있던 글의 확인 안 한 초안이 표시를 잃었으면 표시까지). 그래서 `write_source`를 부를 때 `source.source`는 아직 앞 글이어야 하고, 저장된 글은 보낸 글과 다를 수 있다) → 조건부 UPDATE → 같은 사람 autosave 기록을 창 시작 `window_started_at`부터 10분 안이면 덮기(창은 고정) → 목록 사본 rev · doc_no · title)가 판정이다(원문을 쓰는 다른 길 — 되돌리기 · 제안 받기와 취소 — 도 `lock_source` → `check_writable` → `write_source` 그대로. 다시 들여오기처럼 앞 글을 고친 것이 아니라 다른 글로 갈아 끼우는 쓰기는 `is_other_text` — 앞 글의 초안 표시를 되살리지 않고 그 기록을 닫아 둔다), `add_source`(둘째 언어 더하기 D23 — 판 잠금 → draft · `lang_exists` · 권한 → 다른 언어 원문을 표지째 복사하고 `set_front_matter_value`로 머리 `lang`만 바꿔 작성자 = 더한 사람 · 기록 `created` · 사건 `language` `{lang, from_lang}`), **더할 언어 판정은 `list_addable_langs`(service 한 곳, `lifecycle`이 다시 내보낸다) — `RevisionOut.addable_langs`**, 목록 사본(doc_no · title · rev)은 `documents.created_lang`(D29)의 원문을 저장할 때만 고친다, `restore_snapshot`(들여온 판이면 지금 들여오기도 그 글의 것으로 — `imports/current.py`)
  - `change_author`(작성자나 관리자 → 재직자) · `record_event`(payload에 원문 글 금지).
- `router.py`: `POST /api/revisions/{id}/sources`(본문 `{lang}` → 201), 읽기 · 만들기 · 비교는 로그인한 누구나(D10), `id_edits`는 보낸 글 기준 UTF-16, `RevisionOut.actions`는 `list_revision_actions` 그대로(화면은 이것만 보고 판 단추를 그린다), `RevisionOut.imported`는 Word에서 들여온 판의 요약(`app/imports/summary.py`), `equis` · `equis_match`는 받아 둔 EQUIS 결과(`app/equis/views.py` — 여기서는 묻지 않는다).
- **어디까지 왔는지는 `steps.py` 한 곳** — 작성 · 검토 · 확정 · EQUIS 등록 · 발행의 상태(`RevisionOut.steps`)와 지금 할 단계. 판 상태 · 열린 차수 · 끝난 차수 · EQUIS가 현행으로 알렸는지만 보고, 내 할 일(`routers/todos.py`)도 이것을 쓴다.
- 다음 판의 Rev.는 여는 사람이 정한다 — 없으면 `lifecycle.suggest_next_rev`(첫 마디 +1, 나머지 0)이고 두 언어 머리에 `write_rev`로 적는다. 앞 판과 같으면 422 `next_rev_same`. Word를 다시 들여와 여는 새 판도 같은 번호다(`imports/reimport.py` `load_target`).
- `lifecycle.py` — 판 흐름(D8): **판 단추 판정은 `list_revision_actions` 한 곳**(얼림 = draft, 얼림 풀기 · 발행 = frozen — 그 판 원문의 작성자 중 하나나 관리자, 다음 판 = 마지막 판이 published면 누구나, 거절 403 `not_allowed`). `freeze_revision`의 차례가 판정이다: 판 FOR UPDATE(저장과 같은 잠금) → draft · 권한 → **`freeze_checks.py` `gather_freeze_issues` — 점검 보고서와 함께 쓰는 한 곳**(언어마다 `collect_checks` + `check_freeze_extras`(doc_no · rev 필수 · 앞 판과 같은 rev · 다른 문서의 doc_no · 대조를 끝내지 않은 들여온 초안 `import_not_confirmed` — 판 전체라 첫 원문에 한 번) + 원문이 둘이면 `check_pairs` 양쪽, D25. 확정은 캐시 없이 잠근 채 읽은 글을 준다 — 확정할 때만 보는 검사를 더하면 여기에) → block이면 409 `checks_blocking {issues: [{lang, code, line, args}]}` → 물자국 없이 한 번 조판(두 언어면 한 파일에 두 세트, D28) → 상태를 조건부 UPDATE · 원문 version 대조(sqlite 경합) → 보관본 하나 · 언어마다 `freeze` 기록 · 검토 정리(`app/review/freeze.py`) · 사건(`pdf_sha256` 글 하나, 남은 의견 `open_thread_ids`) → commit 하나(실패하면 draft 그대로). 얼림 풀기는 보관본을 지우고 사유 · 지운 sha256(없었으면 null)을 사건에, 발행은 승인일 ≤ 시행일(422 `dates_order`)이고 그 문서에 넣은 원래 Word를 모두(갈음된 것까지) 같은 트랜잭션에서 지운다(D67), 다음 판은 활성 규칙 묶음 · 원문 그대로 복사(작성자 = 연 사람, 마지막 판이 published가 아니면 409 `revision_open`) — commit 없는 `add_next_revision`을 다시 들여오기도 쓴다.
- `compare.py`
  - 블록 비교(설계 §6.1): 표지로 짝짓고 새 글 차례 + 지운 블록은 옛 글의 앞 짝 블록 뒤, 짝 차례는 가장 긴 증가 부분열 밖이면 moved, 원문이 다르면 changed + 낱말 비교(줄로 먼저 짝지어 바뀐 줄 안에서만 — 긴 표에서 제곱으로 느려지지 않게, 줄 수 곱 `LINE_DIFF_LIMIT` · 낱말 수 곱 `WORD_DIFF_LIMIT`을 넘는 덩이는 지움 하나 · 더함 하나).
  - 블록마다 원문 줄(표지 뺀)과 미리보기 HTML(목록 · 인용 · 상자 안이면 그 블록으로 가는 감싸개만 남겨), 문서 머리는 가짜 블록 `front-matter`(그 HTML은 공개 `render_front_matter_html`, 블록마다는 `render_blocks_html`이 나무를 한 번만 만들어 — 짝 보기가 쓴다, `only`면 그 표지만).
  - **번호만 밀린 것은 바뀜이 아니다** — 센 번호는 견주는 글에 없고(그 판의 규칙으로 센 값을 미리보기에만 그린다 — `CompareText.steps`), 목록 표시의 수와 들여쓰기도 접어 견준다(`_fold_list_heads`). 제목의 번호를 켜고 끈 것은 바뀜이다 — 견주는 글에 `{.no-number}`로 남긴다(`_read_block_source`).
  - `load_compare_text`: `rev-<id>`(판의 지금 원문) · `snap-<id>`(저장 기록, 다른 언어 원문의 기록이면 404, 32비트 밖 id도 404 — 패턴은 10자리까지). API `GET /api/compare`는 같은 문서끼리만(422 `compare_other_document`), 해석 · 비교는 스레드에서.
  - **흐름도 짝**: 원문이 다른 짝이 둘 다 그릴 수 있는 흐름도면 `diff_flowchart`로 두 그림에 `md-flow-added` · `-removed` · `-changed`를 달아(`render_svg(drawing, FlowMarks)`를 나무 노드의 `svg`에 갈아 끼워 같은 `render_html`로 — 표시가 없으면 미리보기와 같은 글) `old_html` · `new_html`로, 그림마다 바뀐 것을 말로 `old_marks` · `new_marks`(`FlowNote` — 스크린 리더용). 표시할 것이 없는데 그림이 다르면(자리 · 방향만) `layout_only`. 한쪽만 그릴 수 있거나 둘 다 못 그리면 글 비교만(`layout_only` false · marks null).
