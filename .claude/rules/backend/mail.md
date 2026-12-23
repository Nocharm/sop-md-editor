---
paths:
  - "backend/app/mail/**"
  - "backend/tests/mail/**"
  - "backend/scripts/fake_smtp_server.py"
---

# 메일 — `app/mail/`

경로는 `backend/` 기준. `SMTP_HOST` · `MAIL_FROM` · `MAIL_DOMAIN` · `APP_PUBLIC_URL`이 다 있고 쓸 수 없는 설정이 없을 때만 켜진다.

- `app/mail/` — 사내 SMTP 메일(D39, 리비전 `0011`, 표 `mail_outbox` — kind는 글(CHECK 없음, `MailKind` Literal로만 묶음) · state `queued` · `sent` · `failed` · `skipped`(CHECK) · `dedupe_key` 유일 · `expires_at`(기본 만든 뒤 3일) · (state, next_attempt_at) 색인).
- `addresses.py`(`build_mail_address(login_id, domain)` — 영문 · 숫자 · `._+-`만, 아니면 None · `build_app_link(path)` — `APP_PUBLIC_URL` 뒤에 경로, 비면 None).
- `outbox.py`(**`queue_mail(session, *, kind, to_login, subject, body, dedupe_key=None, expires_in=3일) → QueuedMail(id, queued, state)` — commit 안 함**, 메일이 꺼졌으면 skipped `mail_off` · 주소로 못 쓰는 id면 skipped `bad_address`, 같은 `dedupe_key`가 있으면 넣지 않고 `queued=False` + 그 줄 — 경합은 유일 제약 + `ON CONFLICT DO NOTHING`(방언 insert)).
- `sender.py`
  - `send_due_mails` 한 바퀴 — 보낼 때가 된 줄을 오래된 것부터 `ROUND_LIMIT` 50, 접속 하나를 다시 쓰고 smtplib은 `asyncio.to_thread`. **줄마다: 묵었으면 skipped `expired` · 시도 기회를 다 썼으면 failed → `attempts + 1`과 다음 시각을 먼저 commit(실패하면 보내지 않음) → 보내기 + 결과 commit을 `asyncio.shield`로**(취소되면 최대 8초 끝나길 기다려 적고, QUIT 없이 소켓을 끊고 다시 취소를 올림). 실패는 1 · 5 · 15 · 60분 뒤 다시 · 다섯 번째 failed, 바로 failed는 받는 사람이 없음(5xx 가운데 향상 코드 5.1.x)뿐, 접속 · 로그인 · TLS 실패는 그 바퀴 나머지 줄도 한 번씩 실패로 셈, 다시 쓰던 접속이 본문 전에 끊기면(421 · 접속당 상한) 새로 접속해 같은 시도로 한 번 더. 기한: 접속 · 명령 응답 20초, **본문 뒤 최종 응답은 300초**(릴레이가 검사하고 답함). `SMTP_SECURITY` none · starttls · tls(`ssl.create_default_context` + `SMTP_CA_FILE`을 더함), 로그인 직전에 실제 소켓이 `ssl.SSLSocket`인지 보고 아니면 `SMTP_ALLOW_PLAINTEXT_AUTH`일 때만.
  - `last_error`는 `<예외 클래스> <SMTP 코드>`뿐 · `build_message`는 옛 `Message`(compat32) + `email.header.Header`(한글 제목을 접어도 빈칸이 안 사라짐) · 본문 text/plain UTF-8 quoted-printable, 제목의 줄바꿈 · 제어 글자는 빈칸, Date는 `clock.now()`, Message-ID는 줄마다 고정(id + 만든 때), EHLO 이름은 `MAIL_DOMAIN`, `Auto-Submitted: auto-generated`; `run_mail_loop` 15초마다 · 한 바퀴의 예외는 클래스 이름만 남기고(실패 · 다시 시도는 warning) 다음 바퀴로 — lifespan이 메일이 설정됐을 때만 띄운다
- `week.py`(`read_mail_week` — 최근 7일의 보냄 · 실패 · 날마다의 수와 마지막에 보낸 때. 메일 화면과 관리 첫 화면이 같은 것을 읽는다)
- `router.py`(`require_sysadmin`: `GET /api/admin/mail?limit=`(1 ~ 200, 기본 50 → `{configured, missing, problems, max_attempts, week, mails}`, 본문 · 주소 없이 새것부터. 줄마다 받는 사람의 이름 · 부서와 문서 — **메일 줄에는 문서가 적혀 있지 않아** 앱이 지은 제목에서 읽는다(`app/review/mail_texts.py` `read_subject_label` · `read_label_number` — 제목의 꼴을 바꾸면 함께). 그 번호의 문서가 있을 때만 `document`이고, 아니면 `about`의 글뿐이다) · `POST /api/admin/mail/test`(202 `{id, state}` — 부른 관리자에게 시험 메일 한 통, 메일이 꺼졌으면 409 `mail_not_configured`) · `POST /api/admin/mail/{id}/retry`(failed · skipped를 queued로, 시도 0 · 기한 다시 — 없으면 404 `mail_not_found`, 꺼졌으면 409 `mail_not_configured`, 그 상태가 아니면 409 `mail_not_retryable`)). 운영 절차 `docs/deploy/setup-once.md` A8 — 사설 CA는 배포 폴더 `certs/`(compose가 `/certs:ro`, 배포가 지우지 않음), dev 인증 스택에 `SMTP_HOST`가 있으면 `ci/deploy.sh`가 거절(`SMDE_DEV_MAIL=allow`로 탈출).

## 시험 — `tests/mail/`

(고정물 `fake_smtp` — 가짜 SMTP를 빈 포트에 진짜 소켓으로 띄우고 `settings`를 그쪽으로, 시험마다 `mail_outbox`를 비움): 주소 · 설정(빠진 env 이름 · problems) · 쌓기(꺼짐 · bad_address · dedupe · 경합 · commit 안 함) · 보내기(도착한 글 · 머리 끼워 넣기 · 한글 제목 되읽기 · 쓰기가 막힌 DB · 보내는 중 취소 · 느린 응답 · 줄마다 commit · 이벤트 루프가 안 막힘 · 끊긴 접속 · 묵은 줄 · 5.1.x만 바로 failed · 로그에 주소 · 암호 · 본문 없음) · TLS(`test_tls.py` — 자체 서명 인증서는 시험 안에서 `cryptography`로) · 관리자 API · retry · 리비전 `0011` · lifespan.
