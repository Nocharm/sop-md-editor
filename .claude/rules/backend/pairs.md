---
paths:
  - "backend/app/pairs/**"
  - "backend/tests/pairs/**"
---

# 두 언어의 짝 — `app/pairs/`

경로는 `backend/` 기준. 결정은 설계 §10(D23~D30) · §14(D80~D82). 번역 확인의 결과(`verdicts.py` · `verdict_store.py`)는 `ai.md`.

- `app/pairs/` — **짝 판정 한 곳**(D24 — 미리보기 · 얼림 · 짝 보기가 같은 함수를 부른다. `__init__` · `numbers` · `units` · `wrong_lang` · `flowcharts` · `check`는 순수 — stdlib · `app.dialect` · `app.templates.numbering`만, `tests/pairs/test_check_pairs.py`가 import를 본다. DB · API 쪽 모듈은 따로 두고 `__init__`이 다시 내보내지 않는다).
- `units.py`(D82 `pair_units` — 단위 묶음 · 한글 단위 이음말(일반 · 분석 · 주의의 일 · 분 · 주는 단위가 아님) · 범위와 늘어놓기로 퍼지는 단위, v1 `sop/checks.py`에서 옮김 · `read_unit_groups`(글 → 수마다 단위 꾸러미) · `compare_unit_groups`는 서로 맞는 것을 뺀 나머지가 두 쪽 모두에 남을 때만 다르다고 함 · 읽은 단위는 `_Text.units`와 `lru_cache` 두 곳에(400자 넘는 글은 `_Text`에만) · stdlib만)
- `wrong_lang.py`(D82 — `is_wrong_lang_text(글, 언어)`: 영어에 한글 낱말(로마자가 없으면 한 글자도), 한국어에 한글 없이 보통 꼴 영어 낱말 셋 이상(약어 · 단위 · 화학식은 안 셈) · `has_untranslated_row`: 영어 표에서 한글 낱말만 있는 줄 · 블록은 글이 다른 짝의 남은 쪽에만 `pair_wrong_lang`, 머리 title · dept는 `pair_header_lang` · 초안 대상을 가르는 `is_mostly_wrong_lang`(글자의 절반 넘게 다른 언어 — 약어 · 단위는 안 셈) · `has_translatable_text`(옮길 글자가 있나) · `has_letters`(그 언어의 글자가 하나라도 있나) · stdlib만)
- `numbers.py`: `extract_numbers`(숫자 사이 `-` · `–`는 가름표, 글자 · 숫자에 붙지 않은 `-` · `−`만 부호, `,` + 숫자 셋은 천 단위, 점이 둘 이상이면 마디, float를 넘는 덩이는 뺌) · `find_unmatched_numbers`(±`NUMBER_TOLERANCE` 0.5%, 값 차례로 맞대어 남는 수를 글 차례로).
- `flowcharts.py`(D49 흐름도의 모양 — `read_pair_chart`(그리지 못했거나 막음 이슈가 있으면 None → 짝 검사가 쉼) · `check_flowchart_shape` → 이슈 하나: 상자(id · 종류) → 화살표(어디서 → 어디로) → 배치(방향 · 놓인 칸) 차례, 다른 쪽에 있는 글이 이쪽에 비었으면(`get_written_text`) 빠진 쪽만 막음. 고침은 셋이 같다 — 이쪽 울타리의 안쪽 줄만 바꾸는 TextEdit 하나(`align_flowchart`), 그것이 지울 이쪽 글은 args `lost` — **빈 글이 아니면 화면이 묻고 얹는다**, 쓴 글이 2만 자를 넘으면 고침 없음).
- `check.py`
  - `PairSide`(lang · parsed · tree, 블록 색인 `blocks`(표지 → `PairBlock`) · 겹 색인 · 고친 뒤 다른 블록이 그대로인지 견줄 `outline`은 처음 물을 때 한 번 · `find_token`) · **블록 글의 해시 `PairBlock.text_hash` 한 곳**(`plain` = 화면에 보이는 글에서 조항 번호를 뺀 것, 아이콘 · 합친 모양 · 화살표가 잇는 상자처럼 글이 아닌 것은 들지 않는다 — 초안 확인이 "본 그 글인지", 번역 확인이 "그 뒤로 바뀌지 않았는지"를 이것으로 본다)
  - **번역 안 한 블록의 판정 `find_untranslated`**(`same_text` · `wrong_lang` — `pair_same_text` · `pair_wrong_lang`과 같은 함수로) · `build_pair_side` · `check_pairs(mine, other)`(줄 · block_id · 고침은 mine 기준, 짝 없음만 빠진 쪽에, 표지 없는 블록과 같은 표지의 둘째는 짝짓지 않음, 차례는 늘 영어 차례의 가장 긴 증가 부분열(`PRIMARY_LANG`), 머리는 `PAIRED_FRONT_MATTER`만 · 못 읽는 머리가 있으면 안 봄, 제목 · 7마디 번호 문단의 조항 번호는 수에서 뺌, 글 검사는 짝인 글(`_Text` — 블록마다 하나, 흐름도는 상자 · 화살표 글마다, 코드는 없음)끼리 견줘 코드마다 이슈 하나(줄은 걸린 첫 글), 빈 값은 `—`, 정렬은 `collect_checks`와 같음)
  - `find_insert_spot`(짝 없음 고침의 자리 — other 차례에서 앞의 가장 가까운 짝 블록 끝 줄 뒤, 없으면 mine 첫 블록 앞, 블록이 없으면 마지막 글 줄 뒤. 그 블록을 둘러싼 겹(상자 · 목록 · 목록 항목 · 인용, 토큰에서 읽음) 가운데 other에서 빠진 블록을 품지 않는 바깥 겹이 있으면 그 겹의 끝 줄(상자는 닫는 `:::`) 뒤 · 여는 줄 앞 — 두 언어의 같은 깊이 겹은 토큰 종류가 같을 때만 같은 겹으로 본다. 앞뒤를 빈 줄로 가르고(인용 안이면 `>`), 줄은 얹은 뒤 그 블록이 시작할 줄 — 글 끝을 넘을 수 있다)
  - `read_block_text`(표지까지, 표 · 울타리는 표지 줄부터, 목록 · 인용 머리 포함 — 상자 `:::` 줄은 블록 밖이라 들어가지 않는다). `build_missing_insert(mine, other, block_id, anchor_id=None, *, text=None, is_draft=False) → PairInsert(pos, line, text)`(**짝 자리에 블록을 넣는 한 길** — `anchor_id`는 other 차례에서 바로 앞의 짝 블록이고 없으면 스스로 찾는다, 짝 없음 고침(다른 언어 사본 · 초안 표시를 뗌)과 AI 초안(`text` = 옮긴 블록 글을 표지 · 머리째, `is_draft`가 표지에 `.ai-draft`를 단다)이 같은 자리 · 빈 줄 · 겹 규칙을 쓴다 — 여러 블록의 anchor_id는 `list_insert_anchors`, 글 조각만 바꾼 사본은 `rewrite_block_text`).
- `partner.py`(DB 쪽, D25 · D30): `load_both_sides(session, revision_id)`(두 언어의 `StoredSide` — 원문 id · version · 작성자 · 해석, 한 언어뿐이면 빈 것) · `load_versions`(글 없이 version만 — 잠근 뒤 대조할 때) · `keep_side`(쓰면서 이미 해석한 것을 둔다 — 지난 version은 비운다) · `load_partner_side(session, revision_id, mine_lang)` — 다른 언어 저장 원문의 id · version만 읽고 `(원문 id, version)` LRU(`PARTNER_CACHE_SIZE` 8, 단일 워커라 잠금 없음)에 없을 때만 글을 읽어 스레드에서 해석, 없으면 None(한 언어뿐 → 짝 검사 없음). `clear_partner_cache`는 시험용.
- `rows.py`(D26 · D27, 순수 밖 — `documents.compare`를 들인다): `find_pair_line(source, target, line)`(블록 안이면 그 짝의 첫 줄, 머리 · 첫 블록 앞은 (0, True), 빈 줄 · 글 끝 너머는 바로 앞 블록의 짝, 짝 없으면 `find_insert_spot` 줄 + False) · `build_pair_rows`(머리 행 `front-matter` + 영어 차례 행, 한국어에만 있는 블록은 한국어의 앞 짝 블록 행 뒤, 행마다 두 언어의 `PairCell`(줄 · HTML · 해시 · 초안인지 · 초안을 받을 수 있는지) · 든 장 `chapter` · `check_pairs` 양쪽 이슈 `(언어, Issue)`. **행을 만드는 함수는 이것 하나** — `only`면 AI가 바꾼 몇 행만).
- `router.py`: `GET /api/revisions/{id}/pair-line?from&to&line`(→ `{line, found}`, `from == to` 422 `pair_same_lang`) · `GET /api/revisions/{id}/pairs`(→ `{rows}`, 행은 `app/ai/views.py` `build_view_rows`로) — 원문이 하나면 409 `pairs_need_two_langs`, 저장된 두 글의 해석은 `partner.py` 캐시에서, 로그인한 누구나.
- `schemas.py`: 응답 꼴 — 짝 보기와 AI의 답이 같은 `PairRowOut`을 쓴다(`suspect`는 번역 확인의 결과로 `app/ai/views.py`가 채운다).
