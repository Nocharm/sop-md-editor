---
paths:
  - "backend/app/dialect/**"
  - "backend/tests/dialect/**"
---

# 방언 — `app/dialect/`

방언 핵심(순수 — stdlib · markdown-it · PyYAML만, `tests/dialect/test_parse.py`가 하위 폴더까지 import를 본다). 경로는 `backend/` 기준, 문법 표는 설계 §6.2.

- `parse_document`(표지 줄을 지우고 읽어 표 · 울타리 앞에 붙이기 · 제목 · 문단 끝 표지 · `:icon[키]` 토큰 · 병합 표 격자 · **`mermaid` 울타리마다 `read_flowchart_text`(읽기만 — 그리기는 나무를 만들 때, 저장이 기다리지 않게)를 한 번 불러 `token.meta["flowchart"]`에 두고 이슈를 원문 줄로 옮김**(`flowchart_empty` · `flowchart_too_big`은 여는 울타리 줄, 나머지는 안쪽 줄 + 울타리 줄 + 1 — 목록 · 인용 · 상자 안은 `token.content`가 이미 머리를 뗀 글이라 줄 번호만 맞춤, 이슈는 `parsed.issues`로 가서 `check_dialect`가 냄) · front matter는 `yaml.BaseLoader`만)
- 표지 안의 클래스는 둘 — 초안 표시 `{#b-xxxx .ai-draft}`(D73)와 제목의 번호 없음 `.no-number`(S9), 저마다 한 번 · 차례는 상관없고 다른 클래스는 글로 둔다. **표지를 새로 적는 곳은 `format_marker`로만** — 손으로 이으면 표시가 거기서 사라진다. 번호 없음은 `BlockRef.is_unnumbered`(제목만), 제목이 아닌 블록에 남은 것은 `ensure_block_ids`가 지우고, 켜고 끄는 고침은 `build_number_edit`. 초안 표시의 값은 `BlockRef.is_draft` · 나무 노드 `draft` · 미리보기 `data-ai-draft`(PDF 인쇄 꼴은 이 칸을 읽지 않는다). `ensure_block_ids`가 복사해 붙인 표지는 표시째 새 표지로(통째로 바꾼다 — id 글자만 바꾸면 되돌릴 때 글자가 남는다) · 붙은 문단은 남은 표지로 표시를 옮기고 · 글만 지워 홀로 남은 초안 표지 줄은 닿아 있는 표지 없는 블록에 주거나 그 자리에 둔다(되돌린 글 · 거기 새로 쓴 글이 찾아간다)
- `split_glued_markers`(표 · 울타리의 첫 줄에 붙은 표지 줄을 다시 나눔) · `find_draft_mark`(제 표지의 표시 자리) · `find_draft_marks`(그 블록을 초안으로 만드는 표시 모두 — 저장 전의 붙인 문단, 표 아래에 붙은 문단) · `build_confirm_edits`(확인 = 표시 글자만 지우는 TextEdit) · `add_draft_mark`(블록 글에 달기 — 닫는 `#` · 밑줄로 쓴 제목도) · `build_draft_edit`(원문의 블록에 다는 고침) · `remove_draft_marks`(다른 언어로 베낄 때 뗌 — `add_source` · 짝 없음 고침), `check_dialect`의 `ai_draft`(막음, 고침 = 그 글자만 지움)
- **표시의 마지막 문은 `draft_marks.py` `restore_draft_marks(앞에 저장된 글, 친 글)`** — `ensure_block_ids`와 같은 고침에, 편집으로 표지와 헤어진 초안의 글(낱말과 이웃한 두 낱말)이 든 표시 없는 블록의 표시까지. 같은 id가 표시 없이 남은 글은 사람이 확인한 것이라 두고, 의심스러우면 단다(문턱과 잰 수는 파일 머리).
- **초안 수 × 블록 수로 느는 일을 넣지 않는다** — 저장은 단일 워커에서 돈다: 흔한 말로는 후보를 찾지 않고(그런 말뿐인 새 글은 초안으로 본다) 견준 수가 한도를 넘으면 새로 쓴 블록을 모두 초안으로 본다(`test_draft_marks.py`가 가장 나쁜 붙여넣기를 보통 저장과 견준다).
- `compose_edits`(고침 두 벌 → 처음 글 기준 한 벌)
- 표지 정규식은 글자 그대로의 선택 묶음이라 선형 — `test_linear_time.py`
- `ensure_block_ids` · `apply_edits` · `set_front_matter_value`(머리 한 칸 바꾸기 · 더하기, 못 읽는 머리는 그대로) · `build_doc_tree`(D6 JSON 나무 — 흐름도 노드는 `{t, line, id, v, svg, w, h, boxes, arrows}`: `v`는 원문 그대로(못 그릴 때 보이는 글), `svg` · `w` · `h`는 그린 것(못 읽었거나 한도를 넘으면 null), `boxes` `{id, kind, text, line}` · `arrows` `{source, target, text, line}`의 line은 원문 줄 · 나무를 읽는 `iter_flowchart_nodes`는 목록 · 인용 · 상자 안까지)
- **번호 세기는 `numbers.py` `number_clauses` 한 곳**(S9 · S10 — 원문에는 번호가 없다. 미리보기 · PDF · 검사 · 짝 보기 · 판 비교 · Word 들여오기가 모두 여기서 센 값을 쓴다). 제목은 맨 위의 것만 세고 번호 목록이 그 번호를 잇는다. 번호 없음 제목은 그 아래까지 세지 않는다(뒤의 번호는 그대로 이어지고 `depth`는 단계를 따른다). 규칙 묶음의 `numbering.steps`가 `plain`이면 목록은 1, 2, 3이라, `build_doc_tree(parsed, *, steps)`는 그 값을 꼭 받는다 — 판의 것은 `templates.service.load_rules(…).numbering_steps`. 글과 모양만 읽는 곳은 `steps=None`(번호 없는 나무 — `render_html`이 거절한다).
- **번호는 표지가 붙은 요소 밖에 그린다**(`md-clause` · `md-steps`의 `md-number`) — 의견의 닻이 `[data-block-id]` 안의 글자를 센다. 나무의 `depth`(HTML `data-depth`)는 맨 위 블록에만 있는 절의 깊이로, 화면과 PDF가 이것으로 들여쓴다.
- `render_html`(그린 흐름도는 `<figure class="md-flow-figure" data-line data-block-id>` + 서버 SVG, 못 그린 것은 `<pre class="md-flowchart">`, 아이콘은 `IconView.asset_id`가 있으면 `data-asset-id`도 — 들여오기 미리보기에서 아직 사전에 없는 그림)
- `check_dialect`(흐름도 이슈는 읽을 때 이미 나 있다) · 표 `split_table_row` · `read_table_grid` · `format_table`(`max_pad`면 열 맞춤을 그 칸까지만 — Word에서 들여온 긴 칸) · `validate_grid`
- **표의 폭은 `tables.py` 한 곳**(S28) — 구분 줄의 줄표 수가 폭의 비율이고 모두 셋이면 자동이다. %로 바꾸는 것은 `calc_shares`이고 미리보기 · PDF · 편집기의 꼬리표는 나무의 `shares`를 그대로 쓴다: 그리는 쪽에서 글을 재거나 폭을 다시 셈하지 않는다. 자동 폭은 원문이 아니라 보이는 글로 재므로(링크의 주소 · `**`는 폭이 아니다) 나무를 만들 때 낸다. **앱이 쓰는 줄표는 모두 `pick_weights`를 지난다** — 같은 %가 되는 가장 짧은 줄표다: 어림해 적으면 화면에서 1%씩 옮긴 것이 되돌아가고, 사람이 적은 수를 그대로 옮기면 긴 줄표가 남는다. 줄 맞춤의 빈칸은 칸 글만 보고 채운다 — 줄표 수까지 따라가면 줄표 수 × 줄 수만큼 부푼다. 바깥에서 받은 격자는 `measure_table`로 쓸 글자 수를 먼저 세고 쓴다(긴 칸 하나와 많은 줄도 몇백 배가 된다).
- **구분 줄은 글이 아니라 모양이다** — 블록의 원문 줄을 견주거나 해시하는 곳을 더하면 `drop_delimiter`로 뺀다(판 비교 · 들여온 초안의 확인 목록 · 받은 제안의 취소가 그렇다). 두지 않으면 열 사이를 끌었을 뿐인 표가 바뀐 표가 된다. 보이는 글(`read_visible_text` · 짝의 해시)에는 처음부터 없다.
- `is_headless`(머리 줄이 모두 빈 표 — 나무 · 미리보기 · PDF · 블록 글 `_trace_table`이 그 줄을 같이 빼고 `header_rows: 0`, 원문에는 빈 머리 줄이 남는다 — 이 판정을 바꾸면 넷을 함께) · 나무 제목의 `sentence`(문장으로 쓴 제목, 미리보기 `md-sentence` · `lib.typ` 보통 굵기) · 문단의 `table_title`(바로 아래 표의 제목 — PDF가 표와 함께 놓는다) · UTF-16 `offsets`(글 하나에서 많은 자리를 바꾸면 `Utf16Index`)
- `positions.py`(화면 글 `read_visible_text`(그린 흐름도는 상자 · 화살표 글)와 그 글 조각마다 온 원문 자리 `trace_block` — 토큰 차례로 인라인 원문을 다시 걷고, 링크 · 코드 · 이스케이프가 끝나는 곳은 파서의 그 규칙에 묻는다. 하나라도 어긋나면 None이라 그 블록은 제안을 못 받고 미리보기에서 누른 글자로 가지 못한다(`text_places.py`가 같은 길을 쓴다) — 인라인 문법을 더하면 여기도).
- 검사 코드는 `Issue("<code>", …)` 첫 인자 글자 그대로.

## 문서 안 링크 (S13)

- `[5.3.2](#b-xxxx)` — 표지의 꼴은 `types.py` `BLOCK_ID_PATTERN` 하나를 표지 · 링크 주소 · 흐름도의 `click`이 함께 읽는다(화면의 두 정규식 `preview-html.ts` · `cm-doc-links.ts`도 같은 꼴).
- **보일 번호는 `link_labels.py` 한 곳이 정한다.** 나무를 만들 때 이것으로 바꿔 미리보기 · PDF · 나란히 보기가 저장 전에도 낡은 번호를 보이지 않고, 저장은 같은 답을 원문에 적는다(`links.py` `follow_own_labels`). 번호로 시작하지 않는 이름표와 번호가 없는 곳(표 · 그림 · 번호 없는 제목)의 이름표는 사람의 글이라 두고, 값일 수 있는 수("2.5 mL" · "3 way valve")도 둔다 — 단위의 꼴은 `units.py` 하나를 Word 읽기(`word/clauses.py`)와 나눠 쓴다.
- `build_doc_tree(…, follows_links=False)`는 Word의 글과 견줄 때만. `read_block_node`(블록 하나)는 문서의 번호를 몰라 이름표가 적힌 그대로다.
- 원문 자리는 `positions.py` `TracedText.links`로만 — 링크는 정규식으로 찾지 않는다(코드 글 · 참조식 링크 · 표의 칸). 울타리 안의 자리는 `find_fence_place`.
- `link_target_missing`(막음 — 표지가 아닌 `#…` 주소도, 고침은 링크만 걷고 글을 남긴다) · `link_malformed`(경고 — 링크로 읽히지 않고 글로 남은 것). 갈 곳이 없는 링크는 화면과 PDF에서 글로만 그린다.
- **블록의 표지를 바꾸는 곳은 `retarget_links`도** — 다시 들여오기가 표지를 물려줄 때처럼, 그 표지로 가던 링크와 상자가 함께 옮아야 한다.

## 흐름도 — `app/dialect/flowchart/`

흐름도(D42~D51, 순수 — stdlib · `app.dialect.types`만, `tests/dialect/flowchart/test_pure.py`가 import를 본다). 계약 `docs/architecture/flowchart-api.md`, 결정은 설계 §12.

- `types.py`(`Flowchart` · `Box` · `Arrow` · 한도 상수) — 상자의 링크 `Box.link`는 `click n4 href "#b-xxxx"` 한 줄(S13). 표지로 가는 것만 읽고 나머지 click은 읽지 못한 줄이다. 두 언어가 같은 표지를 쓰니 링크는 짜임이지 글이 아니다: `align_flowchart`가 물려주고 `diff_flowchart`가 바뀜으로 본다. 상자의 **글에 적은 번호는 따라가지 않는다**.
- `mermaid.py`
  - Mermaid 부분 집합 `read_flowchart(울타리 안 글) → (그래프 | None, Issue 목록)` — 읽지 못한 줄과 진짜 Mermaid가 다르게 읽을 줄(맨 앞의 `~~~` · `-- No-->` · `x-->` · `style`이 든 줄의 코드)은 줄마다 `flowchart_syntax`, 머리 · 상자가 없으면 `flowchart_empty`, 이슈의 줄은 **울타리 안 줄**
  - `format_flowchart`(쓰는 꼴 하나 — 한 줄이 아닌 주석 · 총 글자 한도 초과는 ValueError) · `escape_label`(글, 같은 줄 앞의 상자 id) · `unescape_label` · `trace_label`(푼 글 조각 ↔ 원문 자리) · `probe_flowchart`(그래프와 그런 곳의 수 — 검토의 제안이 늘리지 않는지 본다)
  - `decode_numeric_reference`(숫자 참조 7자리 상한, 풀기 · 되짚기 · 쓰기가 함께) · `clean_label_text`(CR → 줄바꿈, 제어 글자 버림) — 한도(글자 · 상자 · 화살표)는 읽는 동안 걸어 `flowchart_too_big`
- `fence.py`(`split_fence_block` · `join_fence_block` · `format_flowchart_block` — 목록 · 인용 · 상자 안 울타리의 머리를 떼고 읽고 쓸 때 안쪽 줄에 다시 붙임(`>` 바로 뒤에 붙은 목록 표시는 빈칸을 하나 더 — 인용이 하나를 먹는다), 앞 표지 줄 · 닫는 줄 뒤는 그대로, 닫지 않은 울타리 · `~~~` · 네 개짜리 백틱 포함. **안쪽을 바꿔 쓸 때는 파서가 본 줄 `FenceLines`(`tree.py` `read_fence_lines`)를 준다** — 글만 보고 가르는 것은 짐작이라 닫지 않은 울타리 · 탭에서 파서와 갈린다)
- `check.py`(`check_flowchart` — 글 없는 상자 · 이어지지 않은 상자 · 판단 갈래 · 한도 `flowchart_too_big`, 글꼴 · 인쇄 크기는 아님 · 문구에 쓸 상자 이름 `name_box` · `sketch_box`(괄호로 종류까지))
- `change.py`(`align_flowchart` 다른 언어 모양에 이쪽 글 — 상자는 id에 이웃 · 종류까지 봐서 같은 상자일 때, 판단의 답은 그 판단의 답이 모두 하나로 정해질 때만(화살표에 상자를 끼우거나 뺀 것은 따라간다) · `list_lost_texts` 그때 사라지는 이쪽 글 · `get_written_text` **빈 글 판정 한 곳**(공백뿐 · 자리 표시 id `n4`) · `diff_flowchart` 비교 표시)
- `labels.py`(그림에 쓰이는 글 `list_labels` — SVG가 `<g>`를 쓰는 차례, 저마다 이름(상자 id · 화살표 `나간>들어간` — 두 언어의 짝 열쇠)과 나가는 상자 `source` · 원문 자리 · 줄. **검토의 흐름도 블록 글이 이 차례다** · 글의 일부를 고칠 때 원문에 적을 조각 `write_label_changes` — 그대로 둔 옆 글자까지 달리 적어야 하면("<"가 태그가 됨) None).
- `cells.py`(칸 배치 `place_boxes` — 자동은 본줄 + 옆 갈래, 자리 있는 상자는 그대로 두고 없는 것만 채움 · `find_back_arrows`)
- `routes.py`(통로 격자의 가장 싼 길 · 차선 · 겹치면 다시 찾기 `find_routes` — 일 크기 어림 `estimate_route_work`가 `ROUTE_WORK_LIMIT`을 넘으면 그리지 않고 다시 찾기 횟수도 줄이며, 어림이 놓친 입력은 한 그림에서 힙을 꺼낸 횟수가 `ROUTE_POP_BUDGET`을 넘으면 ValueError로 끊는다 — `view.py`가 `is_over_budget`으로 · 나무가 `over_budget` 칸으로 · 검사가 `flowchart_too_big`으로 알린다)
- `text.py`(Pretendard 폭 표 `measure_text` · 줄 나누기 `wrap_text` — 줄을 이으면 원래 글)
- `draw.py`(`is_drawable(chart)`(수 · id 64자 · 글 500자 · 길 찾기 일 크기) · `draw_flowchart(chart) → FlowDrawing` frozen — 한도를 넘으면 ValueError, 판단 답이 한 변을 나눠 쓰면 글을 꺾이는 쪽 · 곧은 쪽 반대로, 셋 이상이면 갈라진 뒤 토막 곁에 — 칸 이름은 `docs/architecture/flowchart-api.md`와 같다, 칸 · 길은 글을 안 봐 두 언어가 같다)
- `svg.py`(`render_svg(drawing, marks=None)` — `FlowMarks`는 판 비교 표시 added · removed · changed를 클래스 `md-flow-<값>`으로, 제어 글자는 대체 글자 · 글은 이스케이프)
- `view.py`(**읽기와 그리기를 가른다** — `read_flowchart_text(글) → FlowchartRead(chart, issues)`는 싸고 `lru_cache(128)`, **파서가 이것만 부른다**(저장이 그리기를 기다리지 않게, 어림 한도 `flowchart_too_big`까지). `read_flowchart_block(글) → FlowchartView(chart, issues, drawing, svg, is_over_budget)`는 **나무를 만들 때(`tree.py`)와 parse API만** 그린다(검토의 원문 자리 `positions.py`도 부르지만 나무가 그린 그 글이라 캐시다) — 캐시에 있으면 잠금 없이, 없으면 글마다 잠금 하나(느린 흐름도 하나가 다른 글을 막지 않고 같은 글은 한 번만). 못 읽으면 chart · svg None, 길 찾기 예산을 넘으면 `is_over_budget`, 돌려준 값은 고치지 않는다). 시험 도우미 `tests/dialect/flowchart/__init__.py` `count_calls`(그리는 일은 벽시계가 아니라 불린 횟수로 잰다 — 꺼낸 칸 · 잰 글자)
- `geometry.py`(기하 검사 — 상자를 지나는 선 · 글 넘침을 글꼴 파일로 다시 잼)
- `random_charts.py`(고정 씨앗 만들개). 시험 `tests/dialect/flowchart/`(공식 문법 사본 `flowchart.ebnf`의 렉서로 우리가 쓴 글과 손으로 적은 아무 글을 대조하는 것 포함).
