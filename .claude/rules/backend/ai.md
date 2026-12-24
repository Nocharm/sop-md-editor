---
paths:
  - "backend/app/ai/**"
  - "backend/tests/ai/**"
  - "backend/app/pairs/verdict*.py"
  - "backend/tests/pairs/test_verdicts.py"
  - "backend/scripts/fake_ai_server.py"
---

# 사내 AI — `app/ai/`

경로는 `backend/` 기준. 결정은 설계 §14(D71~D85). **사내 모델로만 부른다** — 외부 모델 SDK · MCP는 시험이 막는다. `app/ai/prompts/`는 사내 모델이 읽는 글이라 Claude에 맞춰 고치지 않는다 — 회사에서 가져온 수로만 고친다.

## 모델 부르기

- `app/ai/` — 사내 AI 모델(D71 · D72 · D83 · D84, 리비전 `0013`, 계약 `docs/architecture/ai-api.md`).
- `client.py`
  - **망으로 나가는 곳은 이 파일 하나** — 표준 라이브러리 `http.client`, 프록시 · 3xx 없음, 접속 10초 · 답 4 MiB 상한, 끊으면 다른 스레드에서 소켓을 닫고 답 중간에 걸려도 `finally`에서 닫음. 접속 기한 · 접속 실패는 `connection`(답이 늦은 `timeout`과 다름), 알린 길이보다 짧게 끊긴 답도 `connection`, **접속한 상대가 공인 IP(`is_public_address`)면 글을 보내기 전에 `public_address`**(`AI_ALLOW_PUBLIC_ADDRESS`로만 풂). `is_usable_url` · `is_usable_token`은 어떤 글에도 예외 없이 참거짓(보이는 ASCII뿐 · 사용자 정보 없음 · IDNA), 부를 때의 `ValueError` · `InvalidURL`은 `from None`으로 `config`.
  - `call_chat` → `AiReply(content, is_cut, 토큰)`, 실패는 `AiCallError(code)`뿐 — timeout · connection · server_error · client_error · bad_reply · config · public_address, 주소 · 토큰 · 글은 예외에 안 실음.
  - `read_endpoints` — `AI_ENDPOINTS` JSON이나 한 벌 설정, 칸의 형이 틀리면 `ValueError("bad_endpoints")`, `token: null`은 토큰 없음
- `llm.py`
  - **`call_chat`을 부르는 곳은 여기 하나 — 시험이 소스를 본다.** `ask_model(feature, login_id, system, task, payload, fields, pieces, is_disconnected, limit_seconds, …)`: 꺼졌으면 `AiOff` · 자리(`AI_MAX_CONCURRENCY`)가 없으면 **들어온 차례를 지켜 `BUSY_WAIT_SECONDS`(30초)까지 기다리고(그동안에도 끊김을 본다) 그래도 없으면 `AiBusy`**, 자리 기다림도 전체 240초에 든다 → 모델을 적힌 차례로(답하지 않은 모델은 5분 맨 뒤로, 메모리) 접속 실패 · 5xx는 1초 뒤 같은 모델에 한 번 더, 안 되거나 시간 초과 · 4xx · 읽을 수 없는 답은 다음 모델 → 모두 안 되면 `AiUnavailable(reason timeout · refused · bad_reply)`, 요청 전체 240초(모델 하나의 기한은 `AI_TIMEOUT_SECONDS`를 240의 절반까지만). 같은 모델이 서버 둘에 있으면 기록 · 로그 · 관리 화면에 "서버/모델"(`get_model_label`).
  - **부른 화면이 끊으면** `is_disconnected`(FastAPI `request.is_disconnected`)를 0.25초마다 보다 일꾼을 취소해 1초 안에 모델 소켓도 닫고 `AiDisconnected`. 데이터는 임의 값이 붙은 구분 줄 사이의 JSON 한 줄(`wrap_data`), 답은 `read_json_object` — 생각 글(`</think>`까지) · 울타리 · 앞뒤 말을 걷고 마지막 JSON의 정해진 칸만, 마지막 `"items": [`부터 한 번만 훑고(`MAX_ANSWER_CHARS` 상한 — 망가진 답이 루프를 막지 않음), 닫히지 않은 `<think>`로 시작하면 `bad_reply`, 글 속 `</think>`면 전체에서 한 번 더, 잘린 답은 끝까지 쓰인 항목만(`read_complete_items`).
  - 호출마다 `ai_calls` 한 줄, `LlmReply.call_id`로 `usage.note_failures`가 못 쓴 조각의 까닭 수를 더함
- `usage.py`(`record_call` — 짧은 세션, 못 써도 호출은 그대로 · `purge_old_calls` 30일 — 기동 때와 줄을 쓸 때 6시간마다 · `read_feature_uses`(사람이 멈춘 `disconnected`는 실패에 안 세고 `busy`의 조각은 물은 조각이 아님) · `read_model_last_results` · `read_model_median_ms` 답한 호출만의 가운데값 · `read_daily_calls` 날마다 부른 수 — 관리 첫 화면이 읽는다)
- `models.py`(`AiCall` 표 `ai_calls` — 글 없이 누가 · 기능 · 모델 · 토큰 · 걸린 시간 · 결과 코드 · 조각 수 · 까닭별 수)
- `admin_router.py`(`require_sysadmin`: `GET /api/admin/ai` — 켜짐 · 문제 이름(`bad_endpoints` · `bad_url` · `bad_token` · `no_model` · `public_address`) · 모델마다 가장 최근 결과(`state`) · 보통 걸리는 시간 · 마지막 성공 · 실패 · 30일 사용량, 공인 주소로는 보내지 않는지(`is_private_only`) / `POST /api/admin/ai/test` — 고정 글 한 번, 실패는 오류가 아니라 `ok=false` + 코드) · `prompts/`(`translate.md` · `check.md` · 점검 보고서의 `correct.md` · `terms.md` — 고치면 `llm.PROMPT_VERSIONS`를 올린다, `tests/ai/test_structure.py`가 글의 지문과 대조. 파일 이름은 모델에 시키는 일이고, 사용량의 기능 이름(`draft` · `report` …)과 다를 수 있다). 로그에는 기능 · 모델 이름 · 코드 · 수 · 걸린 시간만. nginx `/api/ai/` · `/api/admin/ai/`는 270초.

## 초안의 판정과 고침

- (D74~D79 · D83, 순수 — stdlib · `app.dialect` · 순수한 `app.pairs` · `app.templates`의 규칙과 번호 · 글꼴 표만, `tests/ai/test_structure.py`가 import를 본다). **모델과는 글 조각만 오가고, 답은 남이 쓴 글로 본다.** `segments.py`(`read_segments` — 블록 → 조각과 그 원문 자리: 표는 보이는 칸, 흐름도는 글을 적은 상자 · 화살표(화살표 여럿이 나눠 쓰는 글은 한 조각 — 두 언어가 달리 묶었으면 짝이 안 맞아 대상이 아니다), 나머지는 한 줄. 목록 머리 · 표지 · 합침과 사람이 적은 조항 번호는 조각에 들지 않는다(앱이 센 번호는 원문에 없다 — 보내는 글의 윗 제목에만 붙는다). 코드 · 못 읽은 흐름도 · 굳은 줄바꿈이 든 문단은 None). **문서 안 링크는 두 길이다**: 다른 언어로 옮길 때는 이름표를 조항 번호로 바꾼 `[5.3.2](#b-…)` 통째가 아이콘처럼 한 조각이고(답이 그대로 돌려줘야 한다, 베낄 글은 `Segment.copy`), 그 언어의 글을 고칠 때(한 문단 보기 · 보고서의 수정안)는 `keeps_labels=True`로 적힌 그대로다 — 번호로 바꿔 보내면 다른 낱말을 고친 저장이 사람이 쓴 이름표를 지운다
- `targets.py`(**초안 대상 판정 한 곳 `list_targets`** — 짝 보기의 `can_draft` · 상태의 묶음 · 초안 요청이 같은 것을 본다. 사람이 쓴 글은 대상이 아니고 만든 언어 쪽은 없는 블록뿐이다. **표 · 흐름도 안의 칸은 `segments.can_replace` 하나로 정한다** — 빈 칸 · 똑같은 칸 · 그 언어의 글자가 하나도 없는 옛 사본만 바꾸고 나머지는 `kept`. `fingerprint`는 모델을 기다리는 사이 두 쪽 원문이 그대로인지 · `build_batches` 2,000자 · 40조각)
- `payloads.py`(조각마다 물을 때 새로 뽑는 임의 열쇠 `draw_keys`(차례 번호면 하나 빠뜨리고 다시 매긴 답을 못 알아본다) · 조각과 함께 보내는 것 — 앞뒤 글 · 윗 제목 · 템플릿의 두 언어 장 이름 · 이 문서에서 확인한 비슷한 짝 넷, 칸 이름은 `prompts/translate.md`와 같아야 한다)
- `replies.py`(**답 확인 한 곳 `check_reply`** → 계약의 까닭 코드. 원문에 적힌 글자가 아니라 글자 참조(`&#x202E;` · 상자의 `#8238;`)를 푼 글로 본다 — 보이지 않는 글자를 참조로 숨기지 못하게. `language`는 그 언어의 글자가 있는지와 원문에 없던 한자 · 가나 · 키릴 글자까지(사내 모델은 중국어가 섞일 수 있다), `links`는 참조식 링크를 그 문서의 정의(`ParsedDocument.references`)로 풀어 본다. `read_items`는 모르는 열쇠나 겹친 열쇠가 하나라도 있으면 답 전체를 믿지 않고(`mixed` — 모두 다시 묻고, 계약의 까닭은 `no_reply`), 빠진 것이 있는데 다른 조각도 걸려도 같다(`drafts._take_replies`). `SOFT_PROBLEMS`(숫자 · 단위)는 한 번 더 묻고 그래도 같으면 넣는다 — 짝 검사가 그 행에 알린다 · **사람이 친 조각은 `check_typed_text`** — 모델의 답과 달리 줄 머리 표시는 막지 않고 쓸 때 이스케이프한다 · `encode_text` 그 자리에 쓸 꼴(줄 머리 이스케이프 · 칸의 `|` · Mermaid))
- `insert.py`(`plan_insert` — **얹은 원문을 다시 해석해** 초안 블록 밖이 그대로 · 종류와 모양이 짝과 같음 · 새 막음 없음일 때만, 아니면 나눠 보아 탓인 블록만 뺀다(`shape`) — 고침을 만들 수 없는 블록은 얹기 전에 그것만 뺀다 · 초안 표시는 방언의 `build_missing_insert(is_draft=)` · `build_draft_edit`로만 단다 · `discard_drafts` — 다른 언어의 사본으로, 글 조각만으로 사본이 되지 않으면 블록을 통째로. 둘 다 한꺼번에 얹어 보고 어긋나면 달라진 구간 곁의 블록부터 나눠 찾으며(`_find_suspects`), 다시 해석하는 횟수는 `MAX_REPARSES` 16까지 — 넘으면 못 정한 블록을 돌려준다(`changed`) · `plan_texts` — 사람이 고친 조각이나 보고서의 수정안을 제자리에: 블록 밖 · 모양 · 조각 수가 그대로이고, 다시 읽은 조각이 친 글 그대로이고, 새 막음이 없을 때만. 까닭 코드 `PieceProblem`은 화면 문구 `rule.piece_text_invalid.<까닭>`과 함께 움직인다. 갈 곳이 없는 링크(`DEAD_LINK`)는 사람이 고친 조각이면 막고(`links`), 초안이면 보지 않는다 — 가리킨 블록이 아직 그 언어에 없을 뿐일 수 있다).

## 초안 API (리비전 `0014`)

- `access.py`(**AI 판정 한 곳 `build_access`**, D84 — 초안 만들기 · 확인 · 버리기는 그 언어의 작성자(`can_write_source`), 번역 확인은 두 작성자나 관리자, 모두 초안 판에서만)
- `views.py`(`PairView` — 저장된 두 언어 · 규칙 · 판정 · 대상. **짝 보기와 AI의 답이 여기서 같은 함수로 행(`build_view_rows`)과 남은 수(`build_state`)를 만든다** — 화면은 세지 않는다)
- `drafts.py`
  - `create_drafts` — **읽기(짧은 세션) → 모델 부르기(세션 없음) → 쓰기**. 만들기 · 확인 · 버리기와 조각 고치기(`pairs/pieces.py`)의 쓰기는 `writing.py` `write_plan` 하나: **계획(해석 · 확인)은 잠그기 전에** 세우고, 잠근 뒤에는 저장과 같은 길(`lock_source` → `check_writable` → 두 원문의 version 대조 → `write_source`)만 — 그사이 누가 저장했으면 잠금을 놓고 새 글에 다시 세워(5번까지) 글이 바뀐 블록만 `changed`.
  - 저장 기록 `ai_draft`(바꾸기 전 글)는 같은 (원문, 사람, `run`)의 첫 쓰기 앞에만(기억은 메모리 — 재시작하면 하나 더 남을 뿐), 그리고 **버릴 때마다** — 그 쓰기는 열려 있던 자동 저장 기록도 덮지 않는다(`write_source(keeps_autosave=)`). 한 요청의 물음들은 240초를 나눠 쓰고(`_Asker`) 첫 물음이 안 되면 그 까닭을 올리며, 뒤의 물음이 안 되면 받은 것까지만 쓴다 · `settle_drafts` — 확인 · 버리기, AI가 꺼져도, 화면에서 나란히 본 **두 글의 해시** 가운데 하나라도 다르면 `changed`(판정은 `writing.is_as_seen` 한 곳)
- `router.py`(`GET /api/ai/revisions/{id}` · `POST …/draft`(화면이 떠났으면 499) · `POST /api/revisions/{id}/sources/{lang}/drafts`). 로그에는 판 id · 언어 · 수 · 까닭 코드만.

## 번역 확인 API (리비전 `0016`, D80 · D81)

- `pair_checks.py`
  - `create_checks` — **읽기(짧은 세션) → 모델 부르기(세션 없음, DB 연결도 행도 안 잡는다) → 쓰기(짧은 세션 한 번)**. 원문은 읽기만 하고 쓰지 않는다. 안 본 짝(`PairView.check_pairs` 가운데 결과가 없는 것)만 같은 글끼리 모아 한 번 묻고, 답의 열쇠가 모르는 · 겹친 것이거나 판정이 한 칸 밀린 듯하면(`find_shifted` — 말한 낱말이 제 짝에 없고 빠진 열쇠가 있거나 다른 짝에 있다) 그 답을 하나도 쓰지 않고 새 열쇠로 모두 한 번 더 묻는다(`MAX_ASKS`), 그래도 그러면 모두 `no_reply`.
  - 보낸 묶음의 크기도 서버가 다시 보고(4,000자 · 20짝 넘으면 나눠 묻고 짝 하나가 8,000자를 넘으면 `too_long`) 답 읽기는 스레드에서, 마지막 읽기는 `_load_checkable_view`라 묻는 사이 얼면 409. 결과는 `ON CONFLICT DO UPDATE … WHERE 저장된 줄이 ok`라 같은 짝을 두 사람이 동시에 물어도 줄이 하나고, 먼저 쓴 줄은 덮지 않되 ok인 줄만 의심(또는 더 새 프롬프트 판의 ok)으로 덮는다 — 닫힌 의심은 되살아나지 않는다.
  - 모델을 기다리는 사이 글이 바뀌어도 열쇠가 물은 글의 해시라 틀린 결과가 붙을 길이 없다 · `set_dismissed` — "이상 없음" 닫기 · 되돌리기, 문서의 마지막 판이 초안이고 `can_check`일 때만, 조건부 UPDATE라 처음 닫은 사람 · 때가 남고 AI가 꺼져도 된다
- `check_replies.py`(순수 — 열쇠 읽기 `read_check_items`, 판정 `read_verdict`: ok · meaning · missing 밖이면 안 본 채, **모델이 말한 낱말이 그 글에 없으면 낱말만 버리고**, 까닭은 `clean_note`로 HTML · 링크 · 주소 · 보이지 않는 글자를 걷고 300자에서 자른 글로만)
- `models.py`의 `AiPairCheck`(표 `ai_pair_checks` — 열쇠 (문서, 영어 글 해시, 한국어 글 해시) 유일, ok인 줄도 남김, 모델 · 프롬프트 판 · 닫은 사람 · 때). **대상과 의심의 자리는 `app/pairs/verdicts.py` 한 곳**(순수 — `find_exclusion`: 짝 없음 · 글이 같음 · 종류가 다름 · 표 모양이 다름 · 확인 안 한 초안 · 물을 글 없음, `list_check_pairs`, `pick_suspect`, `list_suspect_issues`(미리보기 — 친 글의 해시로 봐 고치면 사라짐, 닫은 의심은 안 냄), `count_checks`)
- `pairs/verdict_store.py`(`load_verdicts` — 질의 하나로, 짝 보기 · 상태는 지금 글의 영어 해시에 붙은 줄만, 미리보기는 열린 의심만(`only_open`) — 1,700행에서도 행마다 묻지 않고 옛 글의 줄이 쌓여도 읽는 양이 글 크기를 못 넘는다) · `PairView.verdicts` · `build_state`의 `check`(`seen` · `suspects` · `unseen` · `skipped`는 누구에게나 같고 `batches`만 물을 수 있는 사람에게 — 두 쪽 4,000자 · 20짝. 지금보다 낮은 프롬프트 판의 ok는 `unseen`) · 행의 `suspect`(`PairRow.suspect`). 이슈 무게는 셋(`Severity` = block · warn · **suspect** — 얼림을 막지 않고 경고 수에도 안 듦)이고 관리자 규칙은 `RuleSeverity`(block · warn)만 받는다. 길: `POST /api/ai/revisions/{id}/check` · `PATCH /api/ai/pair-checks/{id}`.

## 점검 보고서의 도움 (설계 §15 S16)

- `report_help.py` `create_report_help` — **제안만 하고 아무것도 쓰지 않는다.** 물음 둘(`correct` = 요약과 수정안 · `terms` = 두 가지로 옮긴 용어)을 **차례로** 묻는다: 나란히 물으면 한 사람의 한 번이 사내 모델의 자리 둘(`AI_MAX_CONCURRENCY` 2)을 다 쓴다. 첫 물음은 둘째의 몫(`TERMS_SHARE_SECONDS`)을 남기고 묻고, 하나가 안 되면 `failed`에 까닭을 적고 나머지를 준다 — 모두 안 됐을 때만 `ai_unavailable`.
- `help_payloads.py`(순수 — 보낼 것) · `help_replies.py`(순수 — 답 보기). **모델의 말은 앱이 확인한 것만 내놓는다**:
  - 수정안은 `check_reply`(초안과 같은 확인, 견주는 글은 고치기 전의 그 조각)를 지나 `plan_texts`로 얹어 보고 그 행의 `check_pairs`를 다시 돌려, 알린 코드가 사라지고 새 코드가 없을 때만. 의심은 해시에 붙어 있어 글이 바뀌기만 하면 사라지니 짚었던 낱말이 없어졌는지로 본다. 낱말이 반도 안 남은 글은 한 칸 밀린 답으로 본다(수가 우연히 맞으면 얹어 봐도 모른다).
  - 요약은 든 수가 모두 보낸 데이터에 있을 때만, 용어는 `pairs/facts.py` `find_term`으로 그 글들에서 찾았을 때만.
  - 근거(`evidence`)는 같은 장에서 **단위까지 같은 값**이 선 다른 문단이고, 확인 안 한 초안은 근거로 싣지 않는다.
  - 용어를 볼 짝은 8,000자까지라, 긴 문서에서는 여러 짝에 나오는데 영어에 함께 든 낱말이 적은 낱말의 짝부터 고른다(`pick_term_pairs`).

## 시험 — `tests/ai/`

AI 층(진짜 소켓의 원시 서버 `serve_raw` · 가짜 AI 서버, `call_chat`만 `FakeChat`으로): 클라이언트(200 · 401 · 3xx · 503 · 깨진 본문 · null · 잘림 · 상한 · 기한 · 취소하면 받는 쪽이 끊김을 봄 · 예외에 주소 · 토큰 없음) · `llm`(모델 차례 · 다시 하기 · 5분 쉬기 · 동시 수와 `ai_busy` · 전체 기한 · 끊기 · 구분 줄 · 답 읽기 · 사용량 · 30일 지우기 · 로그에 글 · 주소 · 토큰 없음) · 관리 API(권한 · 틀린 `AI_ENDPOINTS`로도 기동 · 시험) · 가짜 서버 장면 · 구조(`test_structure.py` — `chat/completions`는 `client.py`에만, `call_chat`은 `llm.py`에만, 외부 모델 SDK · MCP는 코드 · 의존성에 없음, 초안의 순수 모듈) · 리비전 `0013`. 초안: 조각 · 대상 · 답 확인 · 보내는 것 · 넣기와 버리기를 원문만 주고 본다(`test_segments.py` · `test_targets.py` · `test_replies.py` · `test_payloads.py` · `test_insert.py` — 무작위 원문에 못된 답을 넣어 초안 블록 밖이 한 글자도 안 바뀌는지까지), API로는 만들기 · 확인 · 버리기(`test_drafts.py` · `test_settle.py` — 모델은 `FakeModel`이 생각하는 사이(`on_call`) 다른 사람이 저장하거나 얼리거나 화면이 떠난다) · 권한(`test_access.py`) · 계약 대조(`test_contract.py` — 문서의 ts 꼴 · 길 · 까닭 코드가 앱과 같은지) · 리비전 `0014`. 사람이 고친 조각: `test_plan_texts.py`(무작위 글을 쳐 넣어도 그 문단 밖이 그대로인지까지). 점검 보고서의 도움: `test_help_payloads.py`(두 프롬프트의 칸 이름 대조) · `test_help_replies.py`(믿지 않을 답) · `test_report_help.py`(API · 하나가 안 되면 · 차례 · 기록). 번역 확인: `test_pair_checks.py`(묻기 · 해시가 바뀌면 안 본 짝 · 다음 판에서 이어짐 · 빼는 짝 다섯 · 낱말 거르기 · 답에 없는 짝 · 열쇠가 뒤섞인 답 · 닫기와 되돌리기 · 권한 · 얼린 판 · AI가 꺼져도 · 얼림을 막지 않음 · 미리보기 · 동시 요청 · 묶음 크기 · 큰 문서의 질의 수 · 로그에 글 없음, 모델은 `FakeChecker`) · `test_check_replies.py` · `tests/pairs/test_verdicts.py` · 리비전 `0016`. 스모크 문서: `test_smoke_document.py`(브라우저 스모크 27~30단계가 쓰는 한 문서 — 문단 · 목록과 아이콘 · 병합 표 · 흐름도 — 를 진짜 가짜 AI 서버로 초안 · 확인 · 번역 확인 · 문제없음 · 얼림까지 같은 API로 돌린다. 문서는 `frontend/scripts/pw-smoke.mjs` `AI_BODIES`와 같은 글이라 한쪽을 고치면 다른 쪽도).
