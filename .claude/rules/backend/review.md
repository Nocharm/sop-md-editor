---
paths:
  - "backend/app/review/**"
  - "backend/tests/review/**"
---

# 검토 — `app/review/`

경로는 `backend/` 기준.

- `app/review/` — 검토(설계 §6.5, 결정 D31~D41은 설계 §11, **API 꼴 · 거절 코드는 `docs/architecture/review-api.md`** — 바꾸면 그 문서와 화면을 같은 커밋에서, 리비전 `0012`).
- `models.py`: 표 다섯 `review_rounds`(판마다 번호, draft → open → closed — 한 판에 초안 · 열린 차수는 하나, 부분 유일 색인 `ix_review_rounds_active`) · `review_round_reviewers` · `review_threads`(닻 `block_id` · `quote` · `prefix` · `suffix` · `start`(블록 글 안 Python 글자 자리) · `twin_context` · `block_length` = `Anchor` 일곱 칸, 받은 제안은 `applied` JSON에 넣은 글의 닻과 원문 조각 전 · 후 = `AppliedSuggestion`, 그 옆 `covered`는 그 고침에 덮인 다른 의견의 {id: 자리}, 따라 고칠 것의 `is_undone`은 되돌릴 일) · `review_messages`(첫 글이 본문) · `review_notices`(묶음 메일로 보낼 알림).
- `access.py`: **검토 판정 한 곳**(D33, 순수) — `build_access(판, 언어 → 작성자, 차수들, login_id, sysadmin)` → `list_review_actions` · `list_round_actions` · `list_thread_actions` · `list_message_actions` · `can_see_round`(초안 차수는 여닫는 사람 = 작성자 · 관리자에게만 — 남에게는 404). 받은 의견은 받은 글이 원문에 그대로일 때만 `unaccept`, 사라졌으면(저장 기록으로 되돌림 · 손으로 고침) `reopen`. 쓰기는 이 목록에 있을 때만 하고 응답 `actions`도 이 목록 그대로다.
- `context.py`(`load_context` — 판의 작성자 · 차수 · 검토자를 읽어 판정까지, 쓰기는 판을 잠근 뒤 부른다 · `load_messages` · `find_followed_ids` · `load_review_summaries` — `RevisionOut.review`, 판이 몇이든 질의 둘)
- `rounds.py`(차수 만들기 · 고치기 · 보내기 · 닫기 · 버리기 · 검토 끝 — 그대로 두는 검토자 · 마감일은 다시 따지지 않고 보낼 때는 모두 다시 본다, 사건 `review_round`는 보낸 차수만)
- `threads.py`
  - 의견 달기 · 답글 · 고치기 · 지우기 · 거절 · 닫기 · 다시 열기 · 받기 · 받기 취소 — 해석은 스레드에서, 닻은 늘 서버가 지금 원문에서 다시 만든다. 받기: `lock_source` · `check_writable` → 작성자가 화면에서 본 제안 글(`suggestion_text`)이 지금 것과 같은지(그 사이 검토자가 고쳤으면 409 `review_suggestion_changed`) → `apply_suggestion` → 바꾸기 전 글을 `review` 기록으로 → `write_source` → 같은 블록의 다른 닻을 `carry_anchor`로 옮김(덮인 것은 `covered`에 적어 두고, 취소할 때 `restore_anchor`로 제자리에) → 다른 언어에 따라 고칠 것(D37) → 사건 `review_accept` → 알림 → commit 하나, 취소는 그 반대로.
  - 원문 글자 수 한도를 넘게 하는 고침은 `too_long`(저장과 같은 한도 — 넘기면 그 뒤로 저장이 안 된다). 따라 고칠 것은 의견이 다시 열려도 남고 받기 취소만 손대지 않은 짝을 지운다 — 손댄 짝은 되돌릴 일로 바꾸고, 그쪽이 이미 따라 고쳤으면 되돌릴 일을 새로 연다
- `freeze.py`(`settle_review_on_freeze` — 얼림이 부른다: 열린 차수는 `frozen`으로 닫고 초안은 버리고 열린 의견 id를 돌려준다. `app.documents`가 들이는 검토 모듈은 이것과 `context`뿐 — 순환 import)
- `notices.py`(`record_notice` — 메일이 켜졌을 때만, 한 일에 받는 사람마다 한 줄, 자기 자신은 뺌 — 차수에서 뺀 검토자를 거르는 것은 부르는 `threads.py` · `request_review_mail(session, round, reviewers, *, actor)` — `mail_jobs.queue_review_requests`로 사람마다 요청 한 통)와 `notices.move_author_notices`(작성자 넘기기 `change_author`가 부름 — 그 언어의 안 보낸 new · follow_up 알림을 새 작성자에게)
- `mail_texts.py`(**글 짓기 — 순수**: 요청 · 묶음 · 마감 전날의 제목 · 본문, 한국어 먼저 `--` 뒤 영어, 이름은 한국어 부분 korean_name → name → login · 영어 부분 name → korean_name → login, 줄의 고른 글 · 제안 · 글은 80자, 묶음은 30줄까지 문서마다 "외 n개", 제목 · 한 줄 글의 줄바꿈 · 제어 글자는 빈칸. 관리의 메일 화면이 제목에서 문서를 되읽으니(`read_subject_label` · `read_label_number`) 제목의 꼴을 바꾸면 함께)
- `mail_jobs.py`
  - **받는 사람이 끈 메일(설정, S30)은 여기서만 거른다** — 묶음과 마감만 끌 수 있고 요청은 늘 간다. 켠 때와 끈 때는 `app/preferences.py` `load_mail_switches`가 준다. 끈 사람의 알림 줄도 여느 때처럼 닫고, 다시 켜면 꺼 둔 동안의 의견 · 켜기 전에 알림 때가 지난 마감은 보내지 않는다(끄기 전에 달린 것은 보낸다). 켜자마자 몰려오지 않게 하는 것이라, 메일 종류를 더하면 이 둘을 함께 정한다
  - **검토 메일 일** — `queue_review_requests`(줄이 정말 쌓인 사람만 `requested_at`, dedupe 없음) · `send_review_digests`(받는 사람마다 가장 오래된 알림이 `REVIEW_DIGEST_MINUTES`를 넘기면 그 사람의 안 보낸 것 전부를 한 통으로, `sent_at`과 `queue_mail`이 한 트랜잭션 · 사람마다 commit · 재직자가 아니면 줄만 닫음 · 링크는 작성자면 편집 화면 검토자면 `/review` 화면)
  - `send_review_due_mails`(마감 전날 09:00 KST부터 마감일 끝까지, 열린 차수에서 `검토 끝`을 안 누른 검토자 · 09:00보다 늦게 부탁받은 사람은 뺌 · `dedupe_key review_due:<차수>:<login>:<마감일>` · 마감일 낮에 따라잡으면 "오늘까지") · `queue_changed_due_mails`(열린 차수의 마감을 당겨 알림 때가 이미 지났으면 안 끝낸 검토자에게 같은 dedupe_key로 바로 — `notices.notify_due_changed`가 `update_round`에서 부름) · 직원 행이 없는 사람은 떠난 사람이 아니라 보냄 · 3일 넘게 묵은 알림은 보내지 않고 닫음 · 되돌릴 일(`is_undone` 따라 고칠 것)은 따로 세고 "되돌릴 일(이미 따라 고쳤으면 되돌리세요)"로 적음 · 제목은 한국어 · 영어 짧게, 요청 · 마감 링크에는 lang 없음 · `purge_sent_notices`(보낸 지 30일) · `run_review_mail_loop` 60초 — lifespan이 메일이 설정됐을 때만 띄움, 한 바퀴의 예외는 클래스 이름만 남기고 넘어감
- `views.py`(차수 응답 · 사람 칸은 직원 표 한 번)
- `thread_views.py`(의견 응답 — 언어마다 원문을 한 번만 해석해 닻을 모두 푼다)
- `stored_anchors.py`(의견 행 ↔ 닻 — 닻을 통째로 읽고 쓰는 것은 여기 하나라, `Anchor`에 칸을 더하면 `review_threads`에도 더한다. 저장이 링크 이름표의 번호를 바꾸면 `carry_over_labels`가 그 블록의 닻과, 제안에 옮겨 적은 그 번호를 함께 옮긴다. `documents.service`가 부르니 documents의 service · lifecycle을 들이지 않는다)

## 의견 닻

- (순수 — stdlib · `app.dialect`만, `tests/review/test_anchors.py`가 import를 본다. `__init__`은 이 둘만 내보내고 DB · API 쪽 모듈은 제 파일에서 바로 들인다).
- `blocks.py`: `ReviewSource`(`build_review_source` — 원문 하나를 한 번 해석해 두고 물은 블록만 글 · 지도를 만든다, `outline`은 고친 뒤 견줄 문서 짜임) · `ReviewBlock`(화면 글, 칠할 범위 `find_source_range`(사이의 표시째) · 고칠 범위 `find_edit_range`(원문에서도 이어질 때만) · 글자마다의 서식 `marks` · 닻과 고침이 넘지 않는 범위 `parts` — 그린 흐름도는 상자 · 화살표 글 하나씩, 다른 블록은 글 전체 · 그린 흐름도를 울타리 글로 본 `undrawn`).
- `anchors.py`(D34 · D35, 쓰는 차례와 블록 글 규칙은 파일 머리)
  - **닻 판정 한 곳** — `capture_selection`(화면이 고른 글 → 저장할 닻, 낡은 화면일 수 있어 보낸 문맥이 다 맞는 곳만) · `build_anchor`(문맥은 고른 글이 든 줄(표의 한 줄 · 문장) 전체와 적어도 32자) · `find_anchor`(블록이 그대로면 그 자리 → 앞뒤에 글자가 붙어 다른 수 · 낱말이 된 곳은 빼고(`_read_attached` — 다시 찾기 · 옮기기 · 되돌리기가 함께 쓰는 경계 판정 하나, 5분 → 25분, 낱말 뒤의 조사는 괜찮다) → 줄이 글자까지 그대로인 곳 → 문맥이 가장 많이 맞는 곳. 고른 글 + 맞은 문맥이 `MIN_ANCHOR_EVIDENCE` 12자에 못 미치거나(하나뿐인 글이면 한쪽 문맥이 끝까지 맞으면 된다), 만들 때 있던 쌍둥이만큼만 맞거나(`twin_context` · `block_length`), 처음 자리로 보이는 곳이 따로 있으면 낡음 — 칸을 고치고 그 줄을 베낀 표에서 옛 값에 붙지 않게)
  - `resolve_anchor`(ok · stale · general) · `build_suggestion_edits`(바뀐 낱말만 고치는 고침, 해석하지 않아 목록에서 "받기 가능"을 정한다) · `apply_suggestion`(얹어 다시 해석해 그 블록 글만 바뀌고 다른 글자의 서식과 나머지 짜임이 같을 때만, 마크다운으로 읽히면 이스케이프해 · 굵게 끝을 깨면 표시 밖에 다시 넣어 보고, 아니면 `stale` · `markup`) · `can_revert`
  - `revert_suggestion`(넣은 글의 원문이 글자까지 그대로일 때만. 표의 머리와 몸에 걸친 글을 받았으면 원문 조각에 구분 줄이 끼어 있어, 그 뒤에 폭만 고친 것은 지금 구분 줄로 맞춰 본다 — `_follow_delimiter`. 받을 때 확인 안 한 AI 초안이었으면(`AppliedSuggestion.is_draft`) 그사이 확인했어도 표시를 되살린다 — 돌아오는 글은 아무도 확인하지 않은 AI의 처음 글이다) · `carry_anchor`(받기 · 취소로 바뀐 블록의 다른 닻을 새 글로 — 어디가 바뀌었는지 아는 그때만 정확하다. 바뀐 글에 덮이면 고치기 전 자리로 못 박아 다른 똑같은 글에 붙지 않게)
  - `restore_anchor`(덮였던 닻을 받기 취소 뒤 제자리로). 애매하면 늘 낡음 · 못 넣음. **흐름도의 닻은 상자 하나에 단다** — `prefix` 맨 앞에 상자 id(`LABEL_NAME_END`까지)를 적어 두고 그 상자의 글에서만 찾는다(새 칸 · 계약 없음. 문맥만으로는 똑같은 "확인" 상자로 옮겨 붙는다).
  - 화살표는 끝이 바뀌어 이름이 사라져도 같은 상자에서 나가는 똑같은 글이 하나뿐이면 따라간다. 상자 글의 고침은 `_build_label_edits`가 Mermaid가 읽을 꼴로 쓰고, 고친 울타리를 다시 읽어 그 글만 달라지고 Mermaid가 다르게 읽을 곳이 늘지 않을 때만 받는다(시험은 공식 문법의 렉서로 또 읽는다).
  - 그리지 못한 흐름도의 제안은 받아서 그림이 되더라도 울타리 글(`undrawn`)로 견주고 되돌린다. 그린 것의 짜임(`outline`의 모양)은 글을 도려낸 울타리 원문이라 방향 · 상자 · 화살표 · 칸이 글자까지 그대로일 때만 받는다.

## 시험 — `tests/review/`

권한 표(누가 × 무엇을 × 어떤 상태, `test_access.py`) · 차수 · 의견 · 받기 · 따라 고칠 것 · 알림 · 닻(순수 `test_anchors.py` · `test_anchor_drift.py`(작성자가 고친 뒤 잘못 붙음 · 낡음의 상한 — 흐름도는 둘 다 0) · `test_carry.py`(받기 · 취소를 섞은 무작위)) · 흐름도 상자의 의견을 API로(`test_flowchart_comments.py`) · 리비전 `0012` · 계약 대조(`test_contract.py` — 문서의 ts 꼴 · 길 · 거절 코드가 앱과 같은지) · 목록에 있는 것은 되고 없는 것은 거절되는지 무작위로(`test_listed_actions.py`). 도우미는 `__init__.py`, 질의 수 세기는 고정물 `count_queries`.
