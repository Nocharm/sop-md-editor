---
paths:
  - "backend/app/imports/**"
  - "backend/tests/imports/**"
  - "backend/scripts/make_import_samples.py"
---

# Word 들여오기 서비스 — `app/imports/`

경로는 `backend/` 기준. 결정은 설계 §13.

- `app/imports/`
  - Word 들여오기의 서비스 층(리비전 `0015` · `0017` · `0019`, **API 꼴 · 거절 코드는 `docs/architecture/word-import-api.md`** — 표 `word_imports` · `word_import_images`). **읽은 초안(원문 · 보고)은 행에 그대로 두고 사람이 고른 것은 따로 적어, 보일 때 · 검사할 때 · 만들 때 같은 함수 `compose_import`로 얹는다** — 고를 때마다 Word를 다시 읽지 않고, 본 것과 만들어지는 것이 갈리지 않는다.
  - 상태는 read → created → confirmed(대조 끝 — D66). read는 올린 사람만(남이면 404), 만든 뒤에는 그 판처럼 누구나. **한 판에 여럿이면(다시 들여오기) 마지막에 넣은 것이 지금 것이다** — `models.IS_CURRENT`(`applied_at` 있음 · `superseded_at` 없음, 판마다 하나를 부분 유일 색인이 지킨다, 리비전 `0017`).
  - id는 올린 차례라 그것으로 고르면 먼저 올린 것을 나중에 넣은 판이 남의 보고 · 파일로 확정된다. 갈음된 것도 원래 Word를 발행까지 둔다 — **저장 기록으로 되돌리면 지금 들여오기도 그 글의 것으로 돌아가** 다시 견줄 것이다.
- `reading.py`: 격리 자식을 한 번에 하나만(D70) — 요청의 읽기 · 그림 검사 · 저장을 덮는 `take_turn`(30초 줄, 넘으면 503 `import_busy`. 기다리는 요청은 파일을 메모리에 올리지 않는다)과 스레드 안의 `_child`(취소된 요청이 남긴 자식과 겹치지 않게) 두 자물쇠. 자식의 까닭 → 화면의 거절은 `_refuse` 한 곳. 보기용 사본 `make_view`도 같은 자리 · 같은 거절이다. 그림마다 올린 그림과 같은 검사(`ensure_printable_image`)를 하고, 못 쓰는 그림은 문서를 거절하지 않고 포기한 것(`is_given_up`)으로 둔다.
- `swaps.py`(순수 — 원문의 아이콘 · 그림 표시만 바꾼다. **빼기가 글 · 번호를 바꾸지 않게**: 바뀐 줄의 머리는 늘 이스케이프, 앞뒤 수는 빈칸으로 가르고, 번호가 밀리거나 두 목록이 이어지는 자리는 "—", 표는 격자로 다시 쓴다. Why에 이은 그림은 `:::why` 상자로 — 목록 바로 뒤의 문단은 마지막 항목 안으로 옮기고, 그래서 이어지게 된 뒤 목록은 표시를 바꿔 번호를 지킨다. **바꾼 원문은 늘 되읽어 다른 블록까지 견주고**, 달라진 블록은 표시 자리에 "·"를 두고 다시, 끝내 다르면 `text_lost`로 알린다)
- `compose.py`(순수 — 아이콘마다 `IconPlan`(고르지 않으면 임시 아이콘, 512 KiB 넘는 그림은 보통 그림, 읽은 뒤 사전에 들어온 그림은 잇기, **전에 사람이 이은 그림은 미리 골라 두되 `from_alias`로 알린다** — 한 사람이 잘못 이은 것이 다음 문서에 말없이 들어가지 않게. 별칭은 읽을 때의 것을 `icons`의 `alias_key`에 적어 둬 화면이 보여 준 것만 쓴다), 고름이 만드는 보고 `CHOICE_REPORT_LEVELS`(그 가운데 `image_redrawn` — 브라우저가 PNG로 다시 그린 그림마다 하나, 다르게 그려졌는지는 사람만 알아 만든 뒤의 확인 목록까지 남는다), 문서에 쓰이는데 PNG로 안 바꾼 그림 `pending`(만들기를 막음)과 화면이 바꿔 올릴 그림 `unconverted`(목록의 아이콘은 쓰이지 않아도 보여야 견준다), 보고 차례 `sort_report`).
- `service.py`
  - 읽는 자식에는 종류마다의 번호 규칙을 준다(`_load_step_numbers` — Word와 달라질 번호를 알리는 데 쓴다. 새 문서의 종류는 읽어 봐야 알고, 다시 들여올 읽기는 그 문서가 쓸 규칙 `load_target_rule_set`이다).
  - 쓰기는 모두 `lock_draft_row`부터, `create_document`는 문서 · 판 1 · 원문 · 그림 · 아이콘과 별칭 · 사건 `import`를 한 트랜잭션에(어디서 틀리든 아무것도 없다. 남의 만들기와 다투는 아이콘 · 별칭은 마지막에, 파일 해시 차례로 — 엇갈려 잠그면 교착이다). 보는 쪽은 행을 잠그지 않으니 `load_open_draft`로 — 그 사이 문서가 됐으면 지금 상태로 답한다.
  - 보통 그림으로 둔 아이콘은 큰 그림으로도 쓰인 파일이면 폭이 다른 자산을 따로 받는다 — 초안의 그림 이름은 파일 내용에서 나와 문서끼리 겹치니 **문서마다 새 자산 id**, 별칭은 바꾼 PNG가 아니라 Word 속 파일의 해시로. 만든 뒤에는 행의 원문 · 그림 · 고름을 비운다(문서가 참이다). `confirm_import`(대조 끝 — 판 잠금 → draft → 그 판의 지금 들여오기인지(아니면 `import_changed`) → 권한 → 화면이 본 모든 언어의 version(`current.check_seen_versions`) → confirmed · 사건 `import_confirm`, 남이 먼저 끝냈으면 그대로. 원문은 바뀌지 않는다).
- `current.py`(판에 이어진 지금의 들여오기 — 얼림이 부르는 `is_awaiting_check`(막음 `import_not_confirmed`) · 발행이 부르는 `delete_word_files`(그 문서에 넣은 원래 Word 모두) · 문서 목록의 `find_unchecked_revisions` · 판정 재료 `load_situation` · 저장 기록으로 되돌릴 때의 `follow_restored_text`: 되돌린 글이 다른 Word에서 왔으면 그것이 다시 지금 것이 되고(확정 전), 들여오기 전의 글이면 확정만 풀리고, 같은 Word면 그대로. 그 글이 온 Word는 시각이 아니라 **사건에 적힌 version**으로 찾는다(`find_text_import` — 원문을 통째로 바꾸는 사건 `import` · `restore`는 payload에 `versions`를 적는다: 글을 통째로 바꾸는 길을 더하면 여기도). 잠그는 차례는 판 → 들여오기(`lock_imports`) → 원문. **documents의 service와 lifecycle이 부르므로 그 둘을 들이지 않는다**)
- `reimport.py`
  - 다시 들여오기 D66 — 그 판에 이어진 읽기(`revision_id`가 있는 read)를 넣는다. **적용하면 생길 원문은 `build_outcome` 하나가 셈해 미리보기 · 검사 수 · 적용이 함께 쓴다**: 읽은 초안 + 고른 것 → 앞 표지 물려받기 → 문서 머리는 지금 판의 것 → 사라지는 언어는 그대로 두고 알림(`REIMPORT_REPORT_LEVELS`).
  - `apply_import`는 판 → 그 판의 들여오기 → 읽기 잠금 → 판정 → 화면이 본 version → 겹치는 언어가 하나는 있는지(`import_no_shared_lang`) → 지금 판에 없는 언어를 더할지 뺄지 고른 것(`new_lang`, 없으면 `import_new_lang` — 더한 언어는 뺄 수 없어 묻지 않고 더하지 않는다) → 원문마다 `write_source(is_other_text=True)`(작성자가 아니라 `access`의 판정 — 두 언어를 함께 바꾸고 작성자는 그대로. 초안 표시는 물려받은 것만 두고, 들여온 그대로의 기록은 뒤의 저장이 덮지 않는다), 확정 전이면 앞 글을 저장 기록 `import`로 남기고, 발행된 뒤면 `lifecycle.add_next_revision`으로 연 판에 넣는다.
  - 화면에 미리 알리는 것 둘: 앱에서 고쳐 발행한 판들 `edited_revs`, 그대로 두는 언어에서 짝을 잃는 문단 수 `broken_pairs`. 문서에 이미 있는 그림은 그 자산을 쓴다
- `leave_out.py`(순수 — 새 언어를 넣지 않기로 골랐을 때 그 언어가 처음부터 없던 초안을 만든다: 원문 · 그 언어에만 걸린 보고 · 아이콘을 빼고, 까닭이 한쪽 언어에만 적힌 함께 쓰는 표의 보고는 남는 언어로 옮긴다(표지 표의 온 문단이 같으면 같은 블록이다 — 칸마다 두 언어인 표는 글이 갈려 글로는 모른다). 배치 "한 언어"로 갈음하지 않는다: 그것은 Word를 통째로 그 언어로 읽어 영문 세트까지 국문 원문에 넣는다)
- `inherit.py`(순수 — **글이 그대로인 짝은 표지도 짝도 의견도 그대로**: 두 언어의 글이 모두 같은 짝을 먼저 맞추고(되풀이되는 글은 다른 언어의 글이 가른다. 똑같은 짝끼리는 남은 것끼리, 더 는 것은 새 표지), 그다음 언어마다 — 한 번씩만 나오는 글은 옮겨도 같은 블록이고 거기 붙은 같은 글은 함께 옮겨 간 것, 남은 것은 그 사이 구간에서 가장 많이 맞는 차례로. **앞에서 한 짝이던 두 글을 새로 읽은 것이 갈랐거나 엇갈려 이었으면 앞의 짝을 지킨다**(사람이 이어 둔 것이다) — 짝 없는 문단이 느는 때와, 같은 수인데 되풀이되는 글이면 새로 읽은 것을 따른다. 그래서 표지의 표는 언어마다 따로다(`get_name(lang, 표지)`). 새 표지가 앞 표지와 우연히 같으면 다시 뽑고, 확인 안 한 AI 초안과 같은 글이면 초안 표시도 그대로. 번호 없음 표시는 새 Word의 것이라 물려받지 않는다. 문서 안 링크의 이름표는 번호 대신 가리킨 블록의 글로 견준다 — 번호는 밀리고 표지는 새로 뽑혔어도 같은 곳을 가리킨 문단은 같은 문단이다. 물려받은 표지로 바꿀 때 그리로 가던 링크도 함께 바꾼다)
- `report.py`(순수 — 보고의 줄 · 글 해시(표의 폭은 글이 아니라 뺀다), 만든 뒤에는 지금 원문에서 그 블록이 그대로 · 고쳐짐 · 지워짐인지. 본 것인지는 서버에 두지 않는다)
- `views.py`(`ImportView` · 미리보기 — 검사 수와 미리보기는 문서 화면과 같은 `collect_checks` · `build_preview_out`)
- `original.py`(원래 Word 칸 — 사본은 저장하지 않고 물을 때마다 만들고, 표지 표 `word_imports.marks`(언어 → 표지 → 문단 번호)는 읽을 때 한 번 적은 것이다: **원문의 표지를 다른 것으로 바꿔 넣는 길은 이 열쇠도 함께 바꾼다**)
- `printout.py`(원본의 출력물 PDF, 설계 S14 — 원래 Word와 같은 줄의 `print_*` 칸(리비전 `0019`)이라 같이 살고 같이 지워진다: **파일을 지울 때 비우는 칸은 `models.FILES_GONE` 한 곳**이다. 열어 보지 않고 처음(`%PDF-`)과 끝만 본다. **파일 이름은 주소가 아니라 머리 `X-File-Name`으로 받는다** — uvicorn · nginx의 접속 로그가 주소를 통째로 적는다. 바꾸는 사람은 만들기 전이면 올린 사람, 뒤면 `access`의 `change_print`이고 그 판의 지금 들여오기에만 — 다시 들여온 Word는 앞 출력물을 물려받지 않는다. 만들기와 엇갈리면 잠근 것을 놓고 판부터 다시 잠근다(차례는 늘 판 → 들여오기))
- `summary.py`(`RevisionOut.imported` · `RevisionOut.reimport` · 출력물의 이름과 크기 `build_print_out` — 바이트는 읽지 않는다)
- `access.py`(**들여온 판의 단추 판정 한 곳** — `list_import_actions`: confirm · 파일 지움 · 출력물 바꾸기는 작성자 · 관리자, `find_allowed_reimport`: 확정 전 초안이면 `replace`(작성자 · 관리자, 열린 검토 차수가 없을 때), 마지막 판이 발행됐고 한 번이라도 Word에서 온 문서면 `next`(누구나 — 그 사이 앱에서 고쳐 발행한 판이 있어도))
- `cleanup.py`(만들지 않은 것은 7일 뒤 파일째, 한 시간마다)
- `router.py`(모든 응답 `no-store`, Word에서 나온 바이트는 문서 그림과 같은 sandbox CSP · nosniff이고 PNG · JPEG 말고는 내려받기로만). 로그에는 크기 · 시간 · 까닭 코드 · 수만 — 파일 이름도 대외비다.

## 시험 — `tests/imports/`

들여오기(합성 docx를 진짜 자식으로 읽는다, 도우미 `__init__.py`): 올리기 → 만들기 → PDF(`test_import_flow.py` — 두 언어 · 실사례 꼴 일곱 · 같은 그림의 문서 둘 · 중간 실패 · 두 번 누르기 · 로그에 글 없음) · 고르기(`test_choices.py` — 배치 · 아이콘 네 갈래 · 별칭 · Why · 바꾼 PNG · 포기) · 표시 바꾸기(`test_swaps.py` — 위험한 자리와, 표시 옆에 `#` · `-` · `1.` · `~` 따위가 붙은 무작위 문서에서 되읽은 글 · 번호 · 표 모양이 그대로인지) · 파일마다 · 자식의 실패마다 거절(`test_refusals.py`) · 줄 서기(`test_queue.py`) · 원래 Word(`test_original.py` — 만들어진 원문의 표지마다 그 책갈피의 문단이 그 글인지) · 출력물 PDF(`test_printout.py` — 사람과 때마다의 거절 · Word와 함께 지워지는 길 · 다시 들여오기 · 로그에 이름 없음 · 목록이 바이트를 읽지 않음) · 7일 지움(`test_cleanup.py`) · 대조 끝과 발행 때의 파일 지움, 확인 목록의 자리(`test_confirm.py`) · 표지 물려받기(순수 · 되풀이되는 글이 섞인 무작위 문서에서 그대로인 짝이 그대로인지, `test_inherit.py`) · 저장 기록으로 되돌리면 어느 Word의 것이 되는지(`test_restore.py` — 한 언어씩 · 셋을 오가며 · 확정 · 적용과 엇갈려) · 다시 들여오기의 두 갈래 · 언어가 달라지는 경우 · 때와 사람마다의 거절 · 올린 차례와 거꾸로 넣기(`test_reimport.py`) · 새 언어를 넣지 않기(`test_leave_out.py` — 국문 판에 영문 · 영문 판에 국문, 대조 끝 · 되돌리기 · 표지 · 표지 표까지) · 리비전 `0017` · 계약 대조(`test_contract.py` — 뒤 스텝의 길 · 코드는 `LATER`에서 뺀다) · 리비전 `0015` · `0019`. 스모크 문서: `test_samples.py`(`make_import_samples`의 다섯과 SOP의 출력물 PDF(Word와 같은 글이 같은 차례로 · 여섯 쪽)를 읽어 배치 · 짝 막음 0 · 꼭 볼 것 수(`MUST_BEFORE_PNG` · `MUST_AFTER_PNG` — 스모크 23이 같은 수를 기대한다) · 거절 코드 셋 · EMF 기록 · 별칭 · 매번 같은 바이트까지, 한쪽을 고치면 `frontend/scripts/pw-smoke.mjs`도). 출력물에서 문단 찾기는 화면의 일이라 표본 `print_sample.json`(합성 SOP의 보기용 사본 + PDF)을 frontend 시험이 읽는다 — 합성 SOP나 사본의 꼴을 바꾸면 `python -m tests.imports.print_sample`로 다시 뽑는다.
