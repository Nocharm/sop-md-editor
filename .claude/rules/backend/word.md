---
paths:
  - "backend/app/word/**"
  - "backend/tests/word/**"
---

# Word 읽기 · 바꾸기 — `app/word/`

경로는 `backend/` 기준. 결정은 설계 §13(D52~D70), 규칙으로 못 잡는 틀린 짝의 수는 §13.2. 자식 프로세스의 파이프 · 끝내기는 `child-process.md`.

## 읽기 층

- `app/word/`
  - Word(.docx) 들여오기의 읽기 층(순수 — stdlib · `app.word` · `app.dialect`만(부모 쪽 `worker.py`는 `app.child_process`도), `tests/word/test_purity.py`가 소스를 본다 — 피클은 어디서도 쓰지 않고 동적 import는 `child.py`가 부를 함수를 찾는 한 곳만, XML 파서 · zip 열기는 `package.py`의 한 함수씩).
  - **실패 조건은 "글이나 수가 조용히 사라지거나 바뀐다" — 옮기지 못하는 것은 버리지 않고 자리 표시(`Placeholder` · `UnknownGraphic` · `Shape` `unknown:…`)나 `TreeCounts`에 남긴다.** `types.py`(구조 나무 frozen 자료형 `WordTree` ← `Paragraph`(run 목록 `Run`(첨자 · 기호 글꼴 · 숨김 · 링크 …) · `Break` · `NoteRef` · `ImageRef` · `DrawingRef` · `TextBox` · `UnknownGraphic` · `Placeholder`(수식 · 필드의 못 옮긴 조각), `ListNumber`, 책갈피, **`index` = 읽은 차례로 센 문서에 하나뿐인 문단 번호 — 블록이 온 문단(`DraftSource.marks`)과 보기용 사본의 책갈피가 이것을 쓴다, 다른 데서 다시 세지 않는다**) · `Table` ← `TableRow` ← `TableCell`, 도형 `Shape.nodes`(도형 안 글도 글상자와 같은 문단 나무 — 글은 `get_shape_text`), 각주 `Note`, 그림 `ImageFile`, 수락한 변경 추적 · 센 것 `RevisionSummary` · `TreeCounts`, 서버 한도 상수(D70) · `WordLimits` · 거절 코드 · `WordRejected(code, what, limit)`)
- `ooxml.py`(이름공간 · 요소 이름 · `iter_tagged` · `is_digits`(ASCII 숫자만 — `isdigit()`은 ²도 참이라 `int()`가 날 예외를 낸다))
- `package.py`(**안전 zip `open_package`(항목 수 · 압축 비율 · 풀린 합 · 경로 탈출 · 겹친 이름 · 암호 · STORED/DEFLATED 밖 압축 · OLE · PDF) · 크기 속임은 `read_entry`가 선언 크기까지만 풀어 CRC로 · 본문 부품 이름은 `find_main_part`가 `_rels/.rels`를 따르고 · XML을 읽는 표준 파서 호출은 `parse_xml` 하나**(expat 앞 훑기가 DTD · 깊이 · 요소 수를 나무 짓기 전에 거절), 관계의 바깥 주소는 글로만 들고 열지 않음. 쓰는 쪽은 `format_xml` · `write_package`(우리가 짠 사본만, 같은 입력에 같은 바이트))
- `numbering.py`(스타일(문단 스타일의 글자 서식 포함) · 목록 정의 · 자동 번호(lvlRestart · isLgl · startOverride만 다시 시작) → `ListNumber`, 글머리표는 기호 글꼴까지 풀어 그 모양의 유니코드로 — □ · ✓처럼 뜻이 있는 것은 `text.keeps_bullet`이 가르고 원문에도 글로 남긴다 · run의 서식이 쌓이는 차례 `list_format_layers` · 목록이 문단에 주던 들여쓰기와 번호 뒤가 탭인지 `read_list_layout`)
- `revisions.py`(변경 추적 수락 — 문단 기호만 지운 문단은 다음 문단에 합치고 필드 표지 run은 다음 문단으로, 지운 표 행은 빈 숨긴 행으로 바꿔 `read_table`이 빼게, AlternateContent의 Fallback은 세지 않는다)
- `drawing.py`(도형 캔버스 · 묶음 · 홀로 뜬 도형 → `ShapeDrawing`, 연결선 양 끝 id · 묶음 속 사진 · 차트 틀 자리)
- `reader.py`(`read_word(data, limits) → WordTree` — 필드 begin/separate/end 상태를 들고 코드 구간 글은 건너뛰되 결과 없는 필드(양식 · SYMBOL · EQ · 모르는 필드)는 값이나 `Placeholder`로, 수식은 sSup · sSub를 첨자 run으로, `list_raw_texts`는 같은 규칙으로 나무와 다른 길로 글을 모아 누락 대조 재료. `read_sources → WordSources`는 나무에 더해 문단마다 화면에 보이는 조각의 원래 요소 `Leaf`를 남긴다 — 숨긴 글 · 필드 코드 · 첨자 · 취소선(`RunFormat`, `read_format`)을 가르는 판정을 사본이 다시 하지 않게. 숨긴 run에 든 그림 · 도형 · 각주는 글과 함께 빼고 센다. 숨긴 표 행은 Word처럼 안에 보이는 것이 하나도 없을 때만 빼고(`WordTree.hidden_rows`), 뺀 행이 끊은 세로 병합은 그 아래 칸에서 새로 시작시킨다 — 그대로 두면 위의 딴 칸에 붙어 값의 임자가 바뀐다)
- `process_guard.py`(`make_process_undumpable` — 앱 lifespan이 부르는 `prctl(PR_SET_DUMPABLE, 0)`, 같은 사용자의 자식이 `/proc/<부모>/environ`을 못 읽게, 리눅스만)
- `wire.py`(**자식 ↔ 부모 선 위의 꼴 — 고정 머리 + JSON(글 · 보고 · 수) + 그림 덩이, 보기용 사본이면 크기 하나 + 덩이 하나, 피클 없음**: 머리의 크기는 정수 · 범위, JSON은 칸마다 꼴(종류 · 길이 · 개수 · 값 범위)을 보고 어긋나면 `WireError`, 되살리는 것은 `draft.py`의 클래스뿐)
- `child.py`(자식 본체 — stdin 요청을 읽어 `convert_word`나 `build_view_copy`를 부르고 stdout으로 답, 출력은 파일 기술자째 막고 까닭 코드 · 예외 클래스 이름만 답한다, 리눅스에서 `oom_score_adj` 1000 — 컨테이너 메모리가 모자라면 앱보다 먼저 죽는다)
- `worker.py`(`run_word_worker_sync`/`run_word_worker`(초안) · `run_view_worker_sync`/`run_view_worker`(보기용 사본) — 한 `_run_child`라 한도 · 기한 · 환경이 같다. **`python -I -B`로 `subprocess.Popen`(허용 목록 환경 · `start_new_session` · `close_fds`, 처음부터 환경에 시크릿 없음)**, 부르는 함수는 그 둘로 못 박음(시험용 `_target` · `_child_module`만 예외), **부모의 읽기 · 쓰기는 막히지 않는 파이프(`app/child_process.py`) + 단조 시계라 자식이 죽는 것에 기대지 않고**(안 읽음 · 답 멈춤 · 손자가 파이프를 쥐어도 60초 안에 돌아온다) 끝낼 때 어떤 길이든 묶음째 죽인다, 머리 JSON ≤ 8 MiB(못된 JSON 기준 `META_MEMORY_FACTOR` 40배와 그림 한도 200 MiB를 따로 세어 각각 backend 메모리 절반 안 — `tests/test_deploy_config.py`가 compose와 대조, 그림을 받기 전에 JSON 전체의 꼴을 보고 사전을 버린다), 받은 조각은 BytesIO에 쓰고 그림은 남은 한도를 빼며 받아 sha256을 부모가 다시 잰다, 자식은 요청을 읽은 뒤 `RLIMIT_NPROC`·`RLIMIT_FSIZE` 0(리눅스), 리눅스 RLIMIT_AS 1024 MiB) · 출처는 sop-archivist `app/sop/extract/`(파일 머리 주석). 시험 도우미 `tests/word/docx_factory.py`(표준 라이브러리만)
- `shapes.py`(실사례 꼴 일곱의 합성 docx).

## 바꾸는 층

- (블록 · 두 언어 · 도형 흐름도). **실패 조건은 읽기 층과 같다 — 애매하면 글 그대로 · 표 그대로 두고 보고한다.** 밖에서 부르는 것은 `convert.py` 하나: `convert_word(data, limits, *, file_name, layout(사람이 고른 배치 — `languages.LAYOUTS`, 없으면 글로 정함), icons(sha256 → 사전 열쇠), steps(문서 종류 → 번호 목록의 번호 규칙), make_id) → ImportDraft`(나무 → 머리 칸 → 블록 → 언어 가르기 → 짝짓기 → 원문 쓰기 · 되읽기 → 누락 대조 → 번호 대조 → 보고. 표지 뽑기만 넣어 주면 같은 입력에 같은 글, 원문이 50만 자를 넘으면 `too_large` `source`).
- `draft.py`: 자식이 부모에 넘기는 값의 전부 `ImportDraft` — 원문 `DraftSource`(`marks` = 블록 표지 → 온 Word 문단의 `index`, 기본값이 없어 빠뜨리면 만들 때 멈춘다 — 블록을 새로 만드는 곳은 `_Entry.paragraph`를 채운다) · 머리 칸과 읽은 곳 `DraftField` · 보고 `ReportItem`(코드 · must/note · 블록 표지 · 짧은 글 · 수) · 그림 `DraftImage` · 모르는 아이콘 `DraftIcon` · 글 없는 수 `counts`. 글 · 수 · 튜플 · 바이트만 두고 사전이나 다른 클래스를 넣지 않는다(`test_the_draft_is_only_data`).
- `meta.py` `read_head`: 머리말 → 표지 표 → 본문 앞 줄 → 파일 이름(파일 속성의 제목은 옛 문서 것이 남아 맨 뒤).

### 재료 — 글 · 번호 · 표

순수 — 아래 셋은 판정과 글 조각만 낸다.

- `text.py`: run → 조각 `Piece` · 줄과 줄 밖 덩이 `InlineReader.read_parts`(첨자 · Symbol · Wingdings → 유니코드 `map_script` · `map_symbols`, 못 바꾸면 `^x` · `_x` · U+FFFD와 까닭 `Finding`), 판정용 줄글 `read_node_text`, 견주는 꼴 `squash_text`(빈칸만 뺀 글 — 10⁶과 106은 다르다), 대조 재료 `read_shown`(자동 번호를 붙인 문단 글) · `count_objects`(그림 · 아이콘 수와 각주), 이스케이프 자리 `find_escapes`. **바꿔 쓰는 글자는 모두 PDF 글꼴에 있어야 한다**(`test_every_char_we_write_can_be_printed`).
- `clauses.py`: 줄 앞 번호 `read_mark`(조항 · 단위 붙은 값 · 목록 · 글자 · 부록)와 문서 전체에서 가장 많이 이어지는 조항 줄기 `find_clauses` — 앞 번호 하나와만 견주면 한 줄을 잘못 받은 뒤가 다 무너진다. 자동 번호 · 띠 표 · 제목 스타일은 세게, 손 번호와 한 단짜리 자동 번호는 약하게 보고 부록 안 번호는 받지 않는다(번호가 앞 조항을 이으면 "첨부 1 …"은 부록이 아니라 본문의 한 줄). "3. …"이 장인지 목록의 셋째인지는 문서 전체를 두 뜻으로 읽어 값이 큰 쪽(`_find_chapters`), 가를 수 없으면 답 `Chain.unsure`에 남아 보고된다. **값("5.0 mL")의 수는 번호가 아니다** — 끝의 0은 장마다 .0을 붙이는 문서의 장으로 받았을 때만 뗀다.
- `tables.py`: 격자 `build_grid`(2 mm 안 되게 어긋난 세로줄 붙이기 · 병합 · 머리 행)와 갈래 `classify_table`(empty · band · toc · frame · columns · steps · category · data). **푸는 것은 두 열뿐**(D56) — 셋째 열 · 내용 칸의 세로 병합 · 모르는 머리 행이 있으면 줄과 열의 짝을 잃지 않게 표로 두고, 국문 | 영문도 두 칸이 서로의 번역인 글일 때만 푼다.

### 블록 · 원문 쓰기 · 누락 대조

- `blocks.py` `build_blocks`: 나무를 차례대로 덩이로 편 뒤 조항이 정해지면 방언 블록 `Block`(언어 꼬리표 · 목록 자리 · 표 `TableText` · 도형 자리 `place` + `drawings`, 흐름도로 읽힌 도형은 `flow` · `flow_stats`)으로 맺는다. 번호 절반이 조항이 아닌 단계 표 · 띠 표는 도로 표로 닫고, 버린 글은 모두 `Dropped`로 남는다(버리는 것은 글뿐인 줄이다 — 그림 · 아이콘 · 각주가 든 줄은 남기고, 번호 칸을 옆 칸 글에 합칠 때 번호 말고 든 것도 함께 옮긴다). `nest_between_items`(번호 사이에 낀 글을 항목 안으로 — 블록을 고쳐 쓴다)와 `nest_deep_clauses`(일곱 마디부터의 조항은 제목이 될 수 없어 앞 제목 아래의 단계로 — 다음 조항까지의 글이 그 안에 있어야 번호가 이어진다), `mark_unnumbered`(Word에서 번호가 없던 제목을 번호 없음으로 — 그 단계에 번호가 있는 제목이 있을 때만. 아래 조항의 번호가 그 제목의 자리를 말한다: 앞 조항을 이으면 그만큼 내리고, 아니면 번호를 잃은 조항이라 센다. 짝인 두 제목은 `convert.py` `_match_unnumbered`가 같게 맞춘다), `open_whys`(번호 항목 안이나 바로 뒤에서 Why 아이콘으로 시작하는 문단을 `:::why` 상자로)는 언어를 가른 뒤 줄기마다. **그 문단이 상자가 되는 판정은 `is_why_paragraph` 한 곳** — 들여온 뒤 사람이 그림을 Why에 이을 때(`app/imports/swaps.py`)도 이것이고, 두 길의 결과가 같은지 `tests/imports/test_swaps.py`가 무작위 절차로 견준다.
- `markdown.py` `write_source`: **조항 번호는 적지 않는다**(S9) — 짝짓기까지는 Word의 번호(`Block.parts`)를 쓰고, 적지 않은 번호는 `Written.numbers`로 · 앱이 대신 보일 번호는 `Written.shown`으로 돌려준다. **쓴 원문을 `app.dialect`로 되읽어** 글 · 목록 번호 · 제목 단계 · 표 모양 · 글자마다의 취소선과 링크 주소가 다른 블록만 한 단계씩 서식을 덜고 이스케이프를 늘린다(그대로 → 취소선만 → 취소선 끝의 부호를 밖으로 → 모두 이스케이프 → 링크 · 목록 표시도 글로), 끝까지 다르면 `text_lost`, 못 남긴 취소선 · 주소는 `strike_lost` · `link_lost`. 번호 목록이 다시 시작하면 `.` ↔ `)`로 새 목록을 열어 번호를 지킨다. 블록이 화면에 보이는 꼴은 `read_blocks`(표지 → `BlockReading`) — 원문을 고쳐 쓰는 `swaps.py`도 이것으로 앞뒤를 견준다.
- `renumbered.py`: 번호 대조 — Word의 번호와 앱이 센 번호가 다르거나 번호를 잃은(`→ —`) 조항은 꼭 볼 것 `clause_renumbered`(한 곳에서 밀린 것은 한 줄, 원문마다), 번호 목록과 꼴만 바뀐 번호는 알림 `number_restyled`, 번호가 없었는데 앱이 세는 제목은 `number_added`. 글은 그대로라 누락 대조에는 걸리지 않는다. 무작위 문서에서 달라진 조항의 수와 보고의 수가 같은지 `test_renumbered.py`가 본다.
- `audit.py`: 누락 대조 `find_lost` — `list_word_texts`(`raw_texts`에 자동 번호 · 첨자를 덧입힌 글)가 되읽은 원문에 개수까지 있는지(조항 번호는 원문에 없어 쓰는 쪽이 넘긴 것을 글 앞에 놓고 — `list_units(tree, numbers)`), 부호 · 기호까지 견준다(바뀌어도 되는 것은 번호 · 글머리표의 모양뿐, 번호 값과 글자 번호 "가."는 같아야 한다). 그림 · 아이콘은 나무의 수와 `count_shown_objects`를, 각주는 글을 견준다 — **이 셋(자동 번호 · 그림 · 각주)은 raw_texts에 없어, 여기서 보지 않으면 아무도 모른다.** **보고 코드와 무게는 `REPORT_LEVELS` 한 곳** — 더하면 화면 문구 `import.<code>`(en · ko)도.

## 두 언어

순수 — **애매하면 짝짓지 않고, 글은 두 쪽에 두고, 알린다**.

- `languages.py` `split_languages(blocks, pinned=, has_halves=)`(배치 판정, 이름은 `LAYOUTS`. 어느 세트의 것인지 모르는 줄은 `Block.is_copy`로 두 세트에)
- `pairing.py`(확률이 `MIN_POSTERIOR`를 넘는 둘만 짝, 못 믿을 짝은 `Row.is_weak`, 조항째 알림 `pair_check` — 무게를 고치면 `test_pairing_limits.py`와 설계 §13.2의 수도)
- `bilingual.py`(한 줄 · 한 칸의 두 언어 `split_line` · `split_table`, 애매하면 `is_sure` 끔)
- `glossary.py`(거의 한 가지로 옮기는 낱말만, 여러 뜻이면 `~`)
- `build_blocks` · `classify_table`의 `opens_columns`와 `find_lang_columns`의 `is_known`은 국문 | 영문 표를 풀지 정한다. 번역 짝은 두 원문에서 같은 표지를 쓰고, 안에서는 자리를 "언어:표지"로 적는다.

## 문서 안 링크 — `links.py` (S13)

순수 — **틀린 링크는 번호가 밀릴 때 글까지 틀리게 고친다. 확실할 때만 잇고, 아니면 글로 둔다.**

- 언어마다 원문을 쓰기 앞에 부른다. 블록의 표지는 그전에 뽑아 둔다(`convert._draw_ids` — 짝이 같은 표지를 쓰려고). 링크는 Word의 번호가 아니라 **블록에** 걸고, 이름표의 번호는 원문을 다 써서 센 뒤에 바꾼다(`write_numbers`). 누락 대조는 바꾸기 전의 나무(`follows_links=False`)를 본다.
- 책갈피는 두 언어의 블록을 함께 찾는다 — 국문을 베껴 옮긴 영문의 상호 참조는 아직 국문의 책갈피를 가리킨다. 한 블록에 합쳐진 문단(캡션 · 번호 칸 · 표의 칸)의 것은 `Block.others`로: 블록을 합치는 곳을 더하면 여기도 채운다.
- 손으로 적은 "5.3.2 참조"는 두 마디부터 · 그 번호가 하나뿐일 때 · 값이나 그림 · 표의 번호가 아닐 때 · 곁에 딴 문서의 번호가 없을 때만. 이은 곳은 알림 `reference_linked`, 갈 곳이 없어 글로 둔 것은 `link_plain`.

## 도형 흐름도 — `flow.py`

- `flow.py`(순수 — 도형 흐름도를 `Flowchart` 초안으로, **틀린 화살표나 바뀐 글이 조용히 들어가지 않는 것이 원칙**): `find_flows(drawings, read_shape)`가 한 자리의 도형 그림들을 `FlowDraft`(그래프 · 못 넣은 글 `rest` · 짐작한 것의 이름 `guesses` · 못 이은 선 `loose` · 도형 글을 읽다 생긴 `findings` · 글 속 그림 `inner`) 또는 그대로 둘 그림 묶음으로 가른다.
- 도형 글은 부르는 쪽(`blocks.py` `_read_flow_shape`)이 `text.py`의 읽기(첨자 · 기호 · 각주)로 읽어 넘기고, 연달아 낱개로 띄운 도형은 한 그림으로 보고 붙은 도형 id로만 잇는다. 마름모 = 판단 · 둥근 것 = 시작/끝 · 나머지 = 처리(선이 붙은 도형 · `flowChart*` · 마름모는 늘 상자), 선은 `straight/bent/curvedConnector`와 `line`만(순서도 연결 기호는 상자).
- 선은 붙은 도형 id → 없으면 끝점에서 가까운 도형(촉이나 붙은 도형이 있으면 대각선 12%, 둘 다 없으면 실제로 닿을 때만), 같은 거리면 작은 도형, 양쪽 촉은 화살표 둘, 점 끝은 촉이 아님, 촉 없는 선은 두 상자의 자리로 위 → 아래. 테두리 없는 글상자는 글 없는 도형 위면 그 도형의 글, 아니면 가장 가까운 선의 글(가까운 짝부터 · 판단의 출구 먼저 · 제 선을 빼앗겼거나 비슷하게 가까운 선이 둘이면 글로 남김).
- 자리는 `%% grid`(비슷한 높이 한 행 · 비슷한 가운데 한 열). 상자 셋 미만 · 선 없음 · 한도 초과 · 절반 넘게 못 이음(글 없는 블록 화살표 · 자유형 `custGeom`도 못 이은 선으로 셈) · 사진 · 차트가 든 그림 · 쓰고 다시 읽어 같지 않거나 못 그리면 `None`이라 부르는 쪽이 `graphic_lost`로 둔다. 바탕판(다른 상자를 품은 도형)은 상자가 아니고 이름은 `rest`. 표 칸 안 도형은 줄이라 흐름도로 두지 않는다.
- 보고(모두 꼭 볼 것)는 셋 — `flow_draft`(초안이다) · `flow_guessed`(짐작한 선 · 글의 이름) · `flow_loose`(못 이은 선 수), 글 없는 수는 `counts`의 `flow.box` · `flow.arrow` · `flow.guessed` · `flow.loose`. `match_flow_boxes(ko, en)`은 영어 흐름도 상자 id를 같은 종류 · 같은 칸 · 이웃 · 예/아니오로 한국어 id에 맞춘다 — `pairing.py`가 짝지은 흐름도 블록마다 쓰기 전에 부른다(모양이 다른 둘은 짝짓지 않고 알린다 — 앞 상자가 빠진 그림에서 예/아니오의 id가 엇갈릴 수 있다).

## 보기용 사본 — `view_copy.py`

- `view_copy.py`(순수 — D67의 보기용 사본. **실패 조건은 읽기 층과 같다: 화면에 빠진 글은 "원래 없던 글"로, 다르게 보이는 글(10⁶이 106, 지운 글이 산 글)은 "잘못 들어온 글"로 읽혀 맞는 원문을 틀리게 고치게 한다**): `build_view_copy(data, limits, *, is_plain=False) → docx 바이트`. 받은 XML을 고쳐 쓰지 않고 읽기 층이 보인다고 본 조각(`Leaf`)만으로 문단 · 표를 새로 짠다 — 그리개(docx-preview)가 아는 요소만 쓰고, 자동 번호는 읽기 층이 센 글자 그대로, 각주 번호는 문서가 정한 법(구역 · 설정의 `footnotePr`)대로 글로(번호 정의는 넣지 않는다), 본문의 문단마다 책갈피 `p<index>`.
- **받은 요소를 하나도 그대로 넣지 않는다** — 그리개는 이름공간을 보지 않고 이름만 보며 값을 CSS 글에 그대로 끼우므로, 서식은 `view_format.py`의 허용 목록 `RULES` · `RUN_RULES`(요소 · 속성 · 값의 꼴 — 더하면 `test_view_format.py`가 모든 속성에 못된 값을 넣어 본다), 수식은 `view_math.py`로 새로 짓는다. **run의 서식은 `FormatWriter.write_run`이 글자 스타일까지 한 벌로 합쳐 직접 적는다** — 그리개는 스타일의 첨자를 그리지 않고, 밑줄과 취소선은 뒤에 적힌 것만 산다(그래서 취소선이 맨 끝).
- **문서의 스타일은 사본에 없다(설계 S14)** — 그리개의 CSS가 Word의 차례를 지키지 못해(표 스타일의 안쪽 선 · 머리 행 음영 · 칸 여백이 사라지고 문서 기본이 표 스타일을 이긴다) 겹친 결과를 우리가 낸다. `view_cascade.py`(순수 — 문서 기본 → 표 스타일과 그 조건부 부분 → 문단 스타일 → 직접. 칸마다 네 변 · 음영 · 여백 · 세로 자리, 격자 폭은 칸들이 적은 폭과 맞을 때만 믿는다) · `view_paragraph.py`(문단의 모양을 같은 것끼리 스타일 `smde-p<n>`으로 모은다 — **그리개는 문단에 직접 적은 글자 크기와 색을 읽고 버린다**. 탭 자리는 탭의 글자 스타일 이름에 적어 화면이 벌린다) · `view_lines.py`(줄 높이 — Word의 한 줄은 글꼴이 정한 높이라 글꼴마다의 배수 `_FACTORS`를 곱한다. 동아시아 글꼴은 파일의 값에 3할을 더한 것이다).
- **표는 Word가 쪽을 나눈 행에서 나눈다** — 그리개는 표 안의 쪽 나눔을 모른다. 사이에 쪽만 넘기는 `smde-host` 문단을 두고 머리 행(`w:tblHeader`)을 책갈피 없이 다시 적는다. 행 가운데에서 나뉜 것은 그 행째 앞 쪽에 둔다. **나눌 자리는 파일이 정하므로 다시 적는 것은 세어 가며 한다**(`_Spare` — 받은 문서와 합쳐 `WordLimits` 하나까지, 큰 머리 행은 되풀이하지 않는다). 한 번 읽은 것을 여러 자리에 다시 적는 길을 더하면 여기에 태운다.
- 음영 무늬(`solid` · `pctN`)와 형광펜은 색 하나로 섞는다. `view_math.py` `write_math`: 그리개가 빠뜨리는 것(괄호의 가름 글자 · 글자 위의 표시)은 글자로 옮기고 있어야 할 짝은 빈 것으로 채우며, 그릴 수 없거나 머리말 · 각주 안이면 뜻을 적은 글로. 글상자 · 그리지 못하는 도형은 도형마다 한 줄인 표(바탕색은 칸의 음영), 자르거나 돌린 그림은 자르기 전 그림 + 표시, 떠 있는 것은 글 흐름 안으로, 쪽 나눔은 Word가 마지막에 나눈 자리로, 새 구역은 새 쪽에서 앞 구역의 머리말을 이어(그리개는 둘 다 모른다), 머리말의 쪽 번호는 "#".
- `is_plain`은 화면이 그리다 멈췄을 때 받는 둘째 사본 — 수식은 글로, 스타일이 준 모양 · 테마 없이. 매크로 · 붙은 개체 · 바깥 그림 · 글꼴은 들어갈 길이 없고 링크는 `text.LINK_PREFIXES`만. 화면이 함께 아는 이름은 계약 문서 "보기용 사본". 표본 `tests/word/view_samples.json`은 두 쪽 시험이 같이 본다 — 글자만이 아니라 첨자 · 취소선 · 수식의 꼴(`10^{6}` · `~{지운 글}`)까지 견준다(사본의 꼴을 바꾸면 `python -m tests.word.view_samples`와 `python -m tests.imports.print_sample`로 다시 뽑는다).

## 시험

- 기대 원문 `tests/word/golden/`(사람이 문서를 보고 손으로 적어 견준 뒤에만 고친다 — 바꾼 글을 그대로 베껴 넣지 않는다)
- 번호 정답 열아홉 `number_cases.py`(문서를 글로 적고 기대 차례를 곁에)
- 무작위 문서 `random_docs.py`(글마다 하나뿐인 표를 넣어 누락 대조와 다른 길로 센다)
- 일부러 망가뜨린 원문 `test_audit.py`
- 블록이 제 문단을 가리키는지 `test_marks.py`
- 검토가 찾은 "보고 없이 사라지던 꼴" `test_silent_loss.py`(규칙을 고치면 먼저 여기에 재현을 넣는다)
- 긴 줄 `test_linear_time.py`(정규식을 더하면 여기 꼴로 잰다).
- 보기용 사본의 모양 `test_view_cascade.py`(문단은 `read_dressed`로 우리 스타일을 풀어 본다) — 정말 그렇게 보이는지는 브라우저에서.
- 도우미 `converting.py`.
