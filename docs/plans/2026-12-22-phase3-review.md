# 3단계 — 검토 (계획)

> 2026-12-22 · 설계 [`../specs/2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md) §6.5(검토 — U5 · U6) · §6.1(판 상태) · §6.11(사람 · 권한) · §9 D8 · D10을 만든다. 결정 D31~D41은 추천이다 — 확인 페이지(다음 세션이 만든다)에 답이 없으면 추천대로 간다(사용자 2026-12-22 "배포는 잘 됐다고 보고 3~6단계를 쭉"). 스텝마다 브랜치 하나 → 브랜치 diff 검토 한 번(opus) → main에 `--no-ff` → 브랜치 지우기. 하위 에이전트는 서버 · 브라우저 · docker를 띄우지 않는다(단위 시험 · lint · tsc까지) — 스모크 · 화면 확인은 메인 세션.

## 1. 목표 · 하지 않는 것 · 실패 조건

**목표**
- 작성자가 판의 검토 차수를 연다 — 검토자 · 마감일 · 메일 글, 초안으로 두었다가 보내기(U6). 차수 동안에도 작성자는 계속 쓴다.
- 검토자는 원문을 몰라도 미리보기에서 글을 골라 의견 · 고침 제안을 남긴다(U5).
- 작성자는 편집 화면에서 의견을 받기(제안 글이 원문에 들어감, 받기 취소 가능) · 거절 · 답글 · 닫기 하고, 한 언어에서 받은 고침은 다른 언어에 "따라 고칠 것"으로 남는다.
- 얼릴 때 안 닫힌 의견을 경고하고 목록을 판 기록에 남긴다(막지 않음).
- 메일: 검토 요청 · 새 의견과 답글 묶음 · 마감 전날 알림을 사내 SMTP로.

**하지 않는 것**: 부서 단위 읽기 제한 · 권한 표(D41 — 시범 뒤), 흐름도 상자 의견(4단계), 의견을 AI 재료로 쓰기(6단계), 메일 회신으로 답글 달기, 얼림 · 발행 알림 메일, Keycloak 계정이 없는 사람의 검토.

**실패 조건**: 검토자의 제안이 작성자 모르게 원문을 바꾼다 · 받은 제안이 엉뚱한 자리에 들어간다 · 작성자가 고친 뒤 의견이 다른 글에 붙어 보인다(못 찾으면 "낡음"이어야 한다) · 받는 순간 작성자가 친 글을 잃는다 · 메일이 조용히 안 간다 · 메일 주소 · SMTP 암호 · 원문 글이 로그에 남는다.

## 2. 알아낸 것 (2026-12-22)

- 판 상태는 `revisions.state` draft · frozen · published(CHECK, D8). 판 단추는 `lifecycle.list_revision_actions` 한 곳 — 얼림 · 얼림 풀기 · 발행은 그 판 원문의 작성자 중 하나나 관리자. 사건 `revision_events.kind`와 저장 기록 `source_snapshots.reason`은 CHECK 목록이라 바꾸면 리비전.
- 미리보기 HTML은 블록마다 `data-line` · `data-block-id`(제목 · 문단 · 표 · 그림 · 울타리, 목록 · 인용 · 상자는 안의 블록이 갖는다). 인라인 나무 노드는 text · strong · em · strike · code · link · soft(줄바꿈) · br · raw · icon · img — 화면의 블록 글은 그 요소의 textContent다.
- 원문 쓰기는 `documents.service`의 `_lock_source` → `_check_writable`(draft · 작성자 · version) → `_write_source` 차례 하나, API 위치는 UTF-16(`app/dialect/offsets.py`).
- 사람 고르기 API `GET /api/directory/employees?q=&limit=`(이름 · 부서 이름 — 부서 코드는 없다)와 부서 목록. dev 사용자 넷(dev.admin · qa.lead · qa.member · prod.member).
- 메일을 보내는 곳이 없다. sop-archivist는 `MAIL_DOMAIN`으로 `<login_id>@<domain>`을 만들기만 한다. 사내 SMTP 경로는 모른다(설계 §8-3).

## 3. 결정 (D31~D41, 추천)

| # | 결정 | 까닭 |
|---|---|---|
| D31 | **"검토 중"은 판 상태가 아니다** — `revisions.state`는 그대로(draft · frozen · published), 검토 차수는 draft 판에 붙는 따로 표. 화면은 상태 칩 옆에 차수 칩("Review R2 · due 12-30", 보내기 전이면 "Review R2 draft") | 차수 동안에도 작성자가 쓴다(§6.5) — draft에 열린 차수가 붙었을 뿐이다. D8 상태 기계와 얼림 검사를 건드리지 않는다 |
| D32 | **차수** `review_rounds`(판마다 번호 1, 2, …, 상태 draft → open → closed, 마감일 `due_on`(KST 날짜 — 보낼 때 필수, 오늘 이후), 메일 글, 보낸 · 닫은 때와 사람, 닫은 까닭 closed · frozen). 한 판에 draft · open 차수는 하나. 검토자 `review_round_reviewers`(로그인 id · 넣은 사람 · 요청 메일 시각 · "검토 끝" 시각) — 재직자만, 그 판 원문의 작성자는 뺀다. draft · open 동안 더하고 뺀다(open에 더한 사람에게는 요청 메일, 뺀 사람의 의견은 남는다). 여닫기 · 고치기는 그 판 원문의 작성자 중 하나나 관리자(얼림과 같은 사람). 얼리면 열린 차수를 frozen으로 닫는다 | §6.5 "차수 열기". 사람만 고르고, 부서는 그 부서 사람 목록을 여는 빠른 길(§6.5) |
| D33 | **누가 무엇을** — 판정은 `app/review/access.py` 한 곳, 응답에 `actions`로(화면은 이것만 그린다). 의견 새로 달기: 판이 draft이고 차수가 open일 때 그 차수 검토자(의견 · 제안)와 작성자들(의견만 — 작성자는 원문을 직접 고친다). 답글: 참여자(작성자들 · 이 판의 모든 차수 검토자 · 관리자), 판이 draft일 때. 받기 · 받기 취소: 그 언어 원문의 작성자(`can_write_source`). 거절 · 닫기 · 다시 열기: 그 판 원문의 작성자 중 하나나 관리자. 자기 글 고치기 · 지우기: 그 글 뒤에 답글이 없을 때만(첫 글을 지우면 의견째). "검토 끝": 검토자 자신(open 차수). 읽기는 로그인한 누구나(D10) | 원문은 작성자만, 검토자는 의견 표에만 쓴다(§6.5) — 쓰기 충돌이 없다 |
| D34 | **닻**: (언어, 블록 표지, 고른 글 `quote`, 앞뒤 문맥 32자 `prefix` · `suffix`, 처음 자리 `start`) — 블록 글은 미리보기에서 그 블록 요소의 textContent와 같은 글(서버가 나무에서 같은 차례로 만든다). 읽을 때마다 지금 저장된 원문에서 다시 찾는다: 블록이 없으면 낡음(`block_missing`), 글이 없으면 낡음(`text_changed`), 여러 곳이면 앞뒤 문맥이 더 맞는 곳 → 처음 자리에 가까운 곳. 표지 없는 의견은 문서 전체 의견. 위치는 API에서 UTF-16 | §6.5 "닻: 블록 표지 + 블록 안 글 위치(고른 글 + 앞뒤 문맥)". 검토자는 미리보기만 본다 — 원문 위치를 모른다 |
| D35 | **제안 받기 = 서버가 원문에 넣는다**: 편집기는 자동 저장을 flush하고 그 version으로 `accept` → 서버가 저장과 같은 잠금 · 가드(draft · 작성자 · version)에서 닻을 다시 찾아, 고른 글이 원문 한 덩이에 그대로 있을 때만(사이에 `**` · 링크 · 아이콘 같은 표시가 끼면 안 된다) 바꾸고 version +1 · 저장 기록 `review`(바꾸기 전 글) · 사건 `review_accept`. 응답의 고침(UTF-16)을 편집기는 서버 고침처럼 얹는다(되돌리기 기록 밖, 커서 그대로). 못 넣으면 409 `review_cannot_apply {reason: stale · markup}` — 작성자가 직접 고치고 닫는다. **받기 취소**: 넣은 글이 그 자리에 그대로면 원래 글로 되돌리고 의견은 다시 open, 바뀌었으면 409 `review_unaccept_changed` | §6.5 "받기(제안 글이 원문에 들어감, 되돌리기 가능)". 편집기 Ctrl+Z로 되돌리면 의견 상태와 원문이 어긋난다 |
| D36 | **의견 종류 · 상태**: 종류 comment · suggestion · follow_up, 상태 open · accepted · rejected · resolved. 의견 하나 = 글 여럿(`review_messages` — 첫 글이 본문, 나머지는 답글). 제안 글은 의견에(`suggestion_text`), 받을 때의 원래 글 · 넣은 글을 남긴다(받기 취소 · 기록) | §6.5 "누가 무엇을 제안했고 무엇이 받아들여졌는지가 판에 남는다" |
| D37 | **따라 고칠 것**: 두 언어 판에서 제안을 받으면(또는 작성자가 "반영함"으로 닫으면) 다른 언어의 같은 표지 블록에 시스템 의견(종류 follow_up, 블록 전체, 본문은 "en에서 받은 고침: '…' → '…'")을 연다 — 그 언어 작성자가 닫는다. 같은 표지 블록이 없으면 문서 전체 의견으로. 열린 의견으로 세어 얼림 경고에 든다 | §6.5 "한쪽 언어에서 받은 고침은 짝에 '따라 고칠 것'으로" — 짝 검사(D24)는 글 바뀜을 못 본다 |
| D38 | **얼림**: 열린 의견(모든 종류)이 있으면 화면이 수와 함께 묻고(서버는 막지 않음), 얼림이 열린 차수를 frozen으로 닫고 사건 `freeze` payload에 남은 의견 id 목록(`open_thread_ids`)을 더한다. 얼림을 풀어도 의견 · 차수는 그대로 — 새 차수를 연다 | §6.5 "막지는 않는다" |
| D39 | **메일** — 표준 라이브러리 `smtplib`(새 의존성 없음). env `SMTP_HOST` · `SMTP_PORT`(25) · `SMTP_SECURITY`(none · starttls · tls) · `SMTP_ALLOW_PLAINTEXT_AUTH`(false) · `SMTP_CA_FILE`(사설 CA, 배포 폴더 `certs/`를 `/certs:ro`로) · `SMTP_USERNAME` · `SMTP_PASSWORD` · `MAIL_FROM` · `MAIL_DOMAIN`(받는 주소 `<login_id>@<domain>` — sop-archivist와 같은 꼴) · `APP_PUBLIC_URL`(메일 속 링크의 앞, `http://<server-ip>:<APP_PORT>`) · `REVIEW_DIGEST_MINUTES`(30). 넷(host · from · domain · public url) 중 하나라도 비거나 쓸 수 없는 설정(모르는 SECURITY · 허용 없는 평문 로그인 · 암호 빔 · CA 파일 못 읽음 · 꼴이 틀린 MAIL_FROM)이 있으면 앱은 뜨고 메일만 꺼짐(관리 응답 `missing` · `problems`에 이름만) — 메일 줄은 `skipped`로 남고 차수 창이 "메일 꺼짐 — 링크를 직접 알리세요"와 링크를 보인다. 보내기는 `mail_outbox` 표(queued → sent · failed · skipped)를 lifespan 고리가 15초마다(보내기 전에 attempts + 1을 먼저 commit, 실패는 1 · 5 · 15 · 60분 뒤 다시, 다섯 번이면 failed, 받는 사람이 없음(5xx 가운데 향상 코드 5.1.x)만 바로 failed — 나머지 5xx는 다시, 까닭은 예외 클래스 · SMTP 코드만, 만든 뒤 3일이 지난 줄은 skipped `expired`, 관리자 `POST /api/admin/mail/{id}/retry`로 failed · skipped를 다시). **보내는 것**: 검토 요청(보내기 · open 차수에 더한 사람 — 사람마다 한 통), 묶음(새 의견 → 작성자들, 답글 → 그 의견 참여자, 받기 · 거절 · 닫기 → 의견을 단 사람 — `review_notices`에 쌓아 받는 사람마다 30분에 한 통), 마감 전날 09:00 KST(검토 끝을 안 누른 검토자). 글은 한국어 다음 영어(앱 문구는 두 언어, 작성자가 쓴 메일 글은 그대로), text/plain UTF-8. 개발 · 스모크는 가짜 SMTP `backend/scripts/fake_smtp_server.py`(:9788, 받은 메일을 폴더에 .eml로) | 설계 §6.5 "메일" · §6.12 "사내 SMTP 릴레이(주소 · 계정은 .env)". 묶음 주기는 빌더(§7) |
| D40 | **화면**: (1) 편집 화면 오른쪽 칸 머리에 `미리보기 | 의견 n` 바꾸기 — 의견 칸 = 차수 요약(번호 · 마감 · 검토자와 끝 표시 · 단추) + 거름(열림/전체 · 사람 · 이 블록) + 의견 카드(고른 글, 제안은 지움 · 더함 꼴, 이름 · 부서 · 때, 답글, 서버 actions 단추). 카드를 누르면 원문 그 자리로 가 고른 글을 칠한다(낡으면 블록 머리). (2) 차수 창(검토자 찾기 + 부서에서 고르기, 마감일, 메일 글 — 기본 글을 채움, `초안 저장` · `보내기`). (3) 검토 화면 `/documents/[id]/revisions/[rid]/review?lang=` — 미리보기(읽기) + 오른쪽 의견 칸, 글을 고르면 떠 있는 `의견` · `고침 제안`, 문서 전체 의견 단추, 맨 위에 차수 띠(마감 · `검토 끝`). 작성자도 열 수 있다. (4) 홈 문서 목록 위 "검토 요청" 줄(나에게 열린 차수 — 문서 · Rev. · 마감 · 끝 표시 → 검토 화면). (5) 얼림 확인 창(남은 의견 n). (6) 관리 화면 Mail 탭(최근 50통 — 종류 · 받는 사람 수 · 제목 · 상태 · 시도 · 때) | §6.3 그림의 `[의견 14]` 자리, §6.5 "검토자 화면: 미리보기(읽기) 중심". 1080 폭에서 세 칸은 좁다 |
| D41 | **권한(D10)은 시범 동안 그대로** — 로그인한 누구나 모든 판을 읽는다. 부서 단위 읽기 제한 · 권한 표는 시범 뒤 따로 계획 | 시범은 한 부서다. 읽기 제한은 모든 읽기 API(목록 · 판 · 미리보기 · 짝 · 비교 · PDF · 그림 · 기록)를 건드리는 가로 변경이라 시범 직전에 넣으면 위험이 크다 — 확인 페이지에서 묻는다 |

## 4. 구조

- backend `app/review/`: `anchors.py`(순수 — stdlib · `app.dialect`만: 블록 글(나무 → textContent와 같은 글) · 블록 글 ↔ 원문 위치 지도(글 덩이를 원문에서 차례로 찾아 맞춤, 줄바꿈에서 나눔, 못 찾은 덩이는 지도 밖) · `find_anchor`(정확히 같은 글 → 문맥 → 처음 자리) · `map_text_range`(원문 한 덩이일 때만) · UTF-16 바꿈) · `models.py` · `access.py`(판정 한 곳 — 차수 · 의견 actions) · `service.py`(차수 · 의견 · 글 · 받기 · 받기 취소 · 따라 고칠 것 · 알림 쌓기) · `mail_jobs.py`(묶음 · 마감 전날, 메일 글 짓기) · `router.py`.
- backend `app/mail/`: `models.py`(`mail_outbox`) · `addresses.py`(`build_mail_address`) · `outbox.py`(`queue_mail` — commit 안 함, 꺼졌으면 skipped, `dedupe_key`가 같으면 넣지 않음) · `sender.py`(`smtplib`을 스레드에서, 고리 15초) · admin `GET /api/admin/mail`.
- 리비전 `0011` `mail_outbox`, `0012` 검토 표 다섯(`review_rounds` · `review_round_reviewers` · `review_threads` · `review_messages` · `review_notices`) + CHECK 넓히기(사건 kind에 `review_round` · `review_accept` · `review_unaccept`, 저장 기록 reason에 `review`).
- API(모두 로그인, 판정은 access): `GET /api/revisions/{id}/review`(차수 목록 · 판 actions(`open_round`) · 열린 의견 수 · 나(검토자인지 · 끝)) · `POST /api/revisions/{id}/review/rounds`(`{reviewers, due_on, message, send}`) · `PATCH /api/review/rounds/{id}` · `POST /api/review/rounds/{id}/send` · `…/close` · `…/done`(`{done}`) · `GET /api/revisions/{id}/review/threads?lang=`(닻을 지금 원문으로 풀어 — `anchor{state ok · stale · general, reason, block_line, text_start, text_end, from, to, applicable}`, 글들, actions) · `POST /api/revisions/{id}/review/threads` · `POST /api/review/threads/{id}/messages` · `PATCH` · `DELETE /api/review/messages/{id}` · `POST /api/review/threads/{id}/accept`(`{version}` → `{thread, version, edits}`) · `…/unaccept` · `…/reject` · `…/resolve` · `…/reopen` · `GET /api/review/assigned`(나에게 열린 차수). `RevisionOut`에 `review` 요약(차수 칩 · 열린 의견 수).
- 거절 코드(`rule.<code>` en · ko): `review_round_active` 409 · `review_round_not_draft` 409 · `review_round_closed` 409 · `review_no_reviewers` 422 · `review_due_required` 422 · `review_due_past` 422 · `review_reviewer_invalid` 422(`{login_id, reason: unknown · inactive · author}`) · `review_not_participant` 403 · `review_thread_closed` 409 · `review_anchor_not_found` 422 · `review_cannot_apply` 409(`{reason}`) · `review_unaccept_changed` 409 · `review_message_locked` 409 — 원문 version은 지금처럼 `version_conflict`, 판은 `revision_not_draft`.
- 프런트: `lib/api-review.ts` · `lib/review-model.ts`(순수 — 골라낸 글 → 닻(블록 요소 안 UTF-16 자리 · 문맥), 카드 거름) · `components/review/`(`thread-panel` · `thread-card` · `round-dialog` · `round-chip` · `selection-toolbar`) · 검토 화면 `app/documents/[id]/revisions/[rid]/review/page.tsx` · 편집 화면 오른쪽 칸 바꾸기 · 원문 칠하기(CodeMirror decoration) · 얼림 확인 창 · 홈 "검토 요청" · 관리 Mail 탭.

## 5. 스텝

R1 ∥ R2 → R3 ∥ R4 → R3m ∥ R5 → R6(2026-12-22 실행하며 다듬음 — 아래 "실행 중 다듬은 것"). R1과 R2는 다른 워크트리에서 함께 돈다(R2만 env · compose · 리비전을 고친다 — 겹치는 것은 `backend/CLAUDE.md` 구조 줄 · `PROGRESS.md`뿐).

**실행 중 다듬은 것 (2026-12-22)**
- API 꼴을 먼저 [`../architecture/review-api.md`](../architecture/review-api.md)로 굳혀 backend(R3)와 화면(R4)이 나란히 간다. 거절 코드 문구(`rule.review_*`)도 그때 함께 넣었다 — 두 스텝이 문구 파일을 동시에 고치지 않게. 이 계획의 4절 API 목록과 다르면 계약 문서가 우선이다.
- R3을 둘로 — 차수 · 의견 · 받기 · 얼림(`feat/review-core`)과 검토 메일(`feat/review-mail`, R3m: 알림 쌓기 · 요청 · 묶음 · 마감 전날 메일). 메일이 없어도 검토가 돈다.
- D34의 블록 글은 textContent 그대로가 아니라 "보이는 글"로 정했다: 문단 안 줄바꿈은 빈칸, `<br>`은 줄바꿈, 표 칸 사이는 탭, 사전에 없는 아이콘 · 빠진 그림 · 원시 HTML 글은 건너뜀 — textContent는 아이콘 등록 여부로 글이 달라지고 칸 글이 붙는다. 같은 글이 있어도 문맥 증거가 모자라면 낡음으로 본다(엉뚱한 자리에 붙지 않게).
- D35의 받기는 고른 글을 통째로가 아니라 바뀐 낱말만 바꾼다 — 검토자는 문장을 통째로 고르고 낱말 하나를 고치는데, 문장 안의 굵게 · 링크 때문에 못 넣는 일을 줄인다. 넣은 뒤 다시 해석해 그 블록만 기대대로 바뀌었을 때만 받는다.
- 거절 · 닫힌 의견에 답글을 달면 다시 열린다(검토자의 이의가 묻히지 않게). 관리 Mail 탭에 "나에게 시험 메일"(회사에서 SMTP를 처음 켤 때 차수 없이 확인).

| 스텝 | 브랜치 | 맡김 | 한 문장 |
|---|---|---|---|
| R1 | `feat/review-anchors` | opus | 블록 글 · 원문 위치 지도 · 닻 다시 찾기 · 제안 범위(순수 모듈) |
| R2 | `feat/mail-outbox` | sonnet | SMTP env · 메일 줄 표 · 보내기 고리 · 가짜 SMTP · 관리자 메일 목록 API |
| R3 | `feat/review-core` | opus | 차수 · 의견 · 받기 · 따라 고칠 것 · 얼림 연결 backend |
| R3m | `feat/review-mail` | sonnet | 검토 알림 쌓기 · 요청 · 묶음 · 마감 전날 메일 |
| R4 | `feat/review-page` | opus | 검토 화면(고르기 → 의견 · 제안) · 의견 칸 부품 · 홈 "검토 요청" |
| R5 | `feat/review-editor` | sonnet | 편집 화면 의견 칸 · 받기 흐름 · 차수 창 · 차수 칩 · 얼림 확인 창 |
| R6 | `feat/review-finish` | sonnet | 관리 Mail 탭 · 스모크 14~17 · 문서 |

### R1 `feat/review-anchors` (opus)
- `backend/app/review/__init__.py` · `anchors.py` + `tests/review/test_anchors.py`.
- 블록 글: 나무 블록(`build_doc_tree`)에서 `app/dialect/html.py` `write_inlines`와 같은 차례로 글을 모은다 — text · code는 v, link · strong · em · strike는 안쪽, soft는 `\n`, br · icon · img · raw는 글 없음(화면 textContent와 같게), 표는 칸 차례로 이어 붙임, 그림은 캡션, 울타리는 v. 블록의 끝 줄이 필요하면 해석 토큰의 `map`을 쓴다(나무는 첫 줄만 안다).
- 지도: 글 덩이(줄바꿈에서 나눈 조각)를 블록의 원문 줄 범위에서 앞에서부터 차례로 찾는다. 찾으면 (글 자리, 원문 자리, 길이), 못 찾으면 그 덩이는 지도 밖(이스케이프 `\*` · 글자 참조 등).
- `find_anchor(block_text, quote, prefix, suffix, start)` · `map_text_range(block, start, end)` → 원문 (from, to) 또는 None(까닭 markup) · `resolve_anchor(parsed, anchor)` → 상태 · 까닭 · 블록 줄 · 글 자리 · 원문 자리 · 받기 가능.
- 시험: 문단 · 굵게 안 · 굵게를 가로지름(지도 밖) · 링크 · 아이콘 · 표 칸 · 칸 안 `<br>` · 목록 항목 · 인용 · 상자 · 번호 제목 · 울타리 · 여러 줄 문단(soft) · 한글 · 이모지(UTF-16) · 같은 글 여러 곳 · 블록 없음 · 글 바뀜. 화면 textContent와 같은지는 R4가 서버 HTML 견본으로 vitest에서 맞대어 본다.
- 끝: pytest · ruff.

### R2 `feat/mail-outbox` (sonnet)
- settings 칸 아홉(D39) · `.env.example` · compose backend `environment:`(세 곳 — `tests/test_deploy_config.py`가 본다), `is_mail_configured()`.
- `app/mail/`(4절), 리비전 `0011_mail_outbox`, lifespan에 보내기 고리(메일이 설정됐을 때만), `GET /api/admin/mail?limit=`(require_sysadmin, 본문 없이).
- 가짜 SMTP `backend/scripts/fake_smtp_server.py`(표준 라이브러리 asyncio — 220 · EHLO/HELO · MAIL · RCPT · DATA(점 풀기) · RSET · NOOP · QUIT, 받은 메일을 `--out` 폴더에 `<n>.eml`로, 실행법은 파일 머리).
- 시험: 주소 꼴 · 꺼짐이면 skipped · dedupe · 보내기 성공(가짜 SMTP에 진짜 소켓) · 실패 다시 시도와 failed · 로그에 주소 · 암호 없음 · admin 403 · 리비전 올리고 내리기.
- 문서: `docs/deploy/setup-once.md` .env 줄과 "메일 처음 켜기" 절, `backend/CLAUDE.md` 구조 줄.
- 끝: pytest · ruff · `sh ci/test-deploy.sh`.

### R3 `feat/review-core` (opus)
- 리비전 `0012`, `app/review/` models · access · service · mail_jobs · router, 얼림 연결(D38), `RevisionOut.review`, 거절 코드와 프런트 문구(`rule.<code>` en · ko — `tests/test_invariants.py`), 사건 · 저장 기록 CHECK.
- 받기는 `documents.service`의 잠금 · 가드 · `_write_source`를 다시 쓴다(새 차례를 만들지 않는다).
- 시험: 차수 흐름(초안 · 보내기 · 더하기 · 빼기 · 닫기 · 얼림이 닫음) · 권한 표(누가 어떤 actions) · 의견 · 답글 · 고치기 잠김 · 받기(자리 · version · 저장 기록 · 사건 · 못 넣는 까닭) · 받기 취소 · 따라 고칠 것 · 닻 다시 찾기(작성자가 고친 뒤) · 알림 쌓기 · 묶음 메일 한 통 · 마감 전날(dedupe) · 요청 메일.
- 끝: pytest · ruff.

### R4 `feat/review-page` (opus)
- `lib/api-review.ts` · `lib/review-model.ts`(고른 글 → 닻 — 블록 요소 textContent 안 UTF-16 자리, 블록 둘을 가로지르면 첫 블록 끝까지) · `components/review/thread-panel` · `thread-card` · `selection-toolbar` · 검토 화면 · 홈 "검토 요청" · i18n(`review.*`).
- 서버 HTML 견본(R1 시험의 블록들)으로 textContent와 서버 블록 글이 같은지 vitest.
- 끝: lint · tsc · vitest.

### R5 `feat/review-editor` (sonnet)
- 편집 화면 오른쪽 칸 `미리보기 | 의견 n`, 의견 칸(R4 부품) · 카드를 누르면 원문 칠하기, 받기 흐름(flush → 읽기 전용 → accept → 서버 고침 얹기 → 자동 저장의 version 맞추기), 차수 창 · 차수 칩 · `⋯`의 검토 요청, 얼림 확인 창(남은 의견).
- 끝: lint · tsc · vitest.

### R6 `feat/review-finish` (sonnet)
- 관리 Mail 탭, 스모크 14~17, `frontend/scripts/README.md`(가짜 SMTP · env), 설계 §6.5에 구현 메모, CLAUDE.md들 구조 줄.
- 메인 확인: build 경고 0 · 스모크 1~17 · 화면(en · ko) · 가짜 SMTP 메일 글.

## 6. 스모크 14~17 (더함 — 1~13은 그대로)

- 14 `review-round` — dev.admin이 판을 만들고 qa.member를 검토자로 · 마감일 · 초안 저장 → 보내기 → 차수 칩 "R1" · 가짜 SMTP 폴더에 qa.member 요청 메일 한 통(링크가 검토 화면).
- 15 `review-comment` — qa.member로 바꿔 홈 "검토 요청" → 검토 화면 → 문단 글을 골라 고침 제안 · 다른 글에 의견 · 문서 전체 의견 → 카드 셋.
- 16 `review-accept` — dev.admin 편집 화면 → 의견 3 → 제안 받기 → 원문에 들어감(편집기 글 · 저장됨) · 카드 accepted → 받기 취소 → 원래 글 · open → 다시 받기 → 의견 하나 닫기.
- 17 `review-freeze-warning` — 얼림 → 확인 창 "남은 의견 1" → 얼림 → frozen · 사건에 남은 의견 · 차수 닫힘.

## 7. 사용자가 할 일 (회사)

1. 사내 SMTP 릴레이 주소 · 포트 · STARTTLS · 계정 여부, 보내는 주소(`MAIL_FROM`), 메일 도메인(`MAIL_DOMAIN` — sop-archivist 서버 `.env`와 같은지).
2. 서버 `.env`에 SMTP 줄 · `APP_PUBLIC_URL` → 배포 → 관리 Mail 탭에서 첫 요청 메일이 sent인지, 받은 메일의 링크가 열리는지.

## 8. 아직 모르는 것

- 사내 SMTP가 앱 서버에서 받아 주는지(인증 · 허용 IP) — 사용자에게.
- 로그인 id로 만든 주소를 실제로 받는지(sop-archivist `MAIL_DOMAIN` 꼴과 같다고 가정).
