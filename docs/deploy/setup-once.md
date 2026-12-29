# 처음 한 번 — 서버 배포 준비

서버에 이 앱(sop-md-editor)을 **처음 세울 때 한 번만** 하는 일. 이후 배포는 GitLab 파이프라인이 `ci/deploy.sh`로 한다 — 서버에서 `git clone`이나 `docker compose up`을 손으로 치지 않는다. 같은 서버에 sop-archivist(7777 · 4444)와 bpm(9900 · 9901 · 9910)이 있다.

> 서버 명령은 bash(리눅스) 기준이다. 실서버 IP · 사내 호스트명 · 계정은 이 문서에 쓰지 않는다 — `<server-ip>` · `<keycloak-host>` · `<계정>`을 실제 값으로 바꿔 읽는다. 실값과 시크릿은 서버의 `.env`에만 둔다.

> 차례대로 따라 할 명령은 [`first-deploy.html`](first-deploy.html)(브라우저로 연다)에 있고, 이 문서는 칸과 기능마다의 자세한 설명이다. env를 더하거나 바꾸면 두 곳을 함께 고친다.

| 순서 | 할 일 | 절 |
|---|---|---|
| ① | 서버 전제 — Docker · Compose, 베이스 이미지 4개, 빈 포트 | A1 |
| ② | 배포 폴더와 `.env` | A2 |
| ③ | Keycloak 클라이언트 `sop-md-editor-frontend` | A3 |
| ④ | GitLab 러너 연결과 CI/CD 변수 | A4 |
| ⑤ | 첫 배포와 확인 | A5 |
| ⑥ | 백업 폴더 · 첫 덤프 확인 | A6 |
| ⑦ | HR 동기화 처음 켜기 — 미리 보기 · 한 번 맞추기 뒤에 자동 | A7 |
| ⑧ | 메일 처음 켜기 — 시험 메일이 sent가 된 뒤에 검토 차수를 연다 | A8 |
| ⑨ | AI 켜기 — 관리 화면 시험이 ok가 된 뒤에 쓴다 | A9 |
| ⑩ | Word 들여오기 — 앞단 본문 크기 · 큰 문서의 메모리 | A10 |
| ⑪ | EQUIS 조회 켜기 — 연결 시험이 ok가 되면 끝 | A11 |

## A1. 서버 전제

```bash
docker --version && docker compose version   # Compose v2
df -h .                                      # pgdata 볼륨 여유
ss -ltn | grep -E ':(7777|4444|9900|9901|9910) '   # 다른 스택이 쓰는 포트 — 이 앱의 APP_PORT는 이 다섯이 아닌 빈 포트
```

서버는 Docker Hub에 못 닿는다. 베이스 이미지는 sop-archivist · bpm과 **같은 태그**만 쓰고, 없는 것은 amd64 tar로 반입한다(`docker save` → scp → `docker load`): `python:3.11-slim` · `node:24.22.1-alpine` · `nginx:1.27-alpine` · `postgres:16-alpine`. 이미지 빌드 중 받는 것은 PyPI · npm뿐이다(글꼴은 저장소 `backend/app/pdf/fonts/`).

## A2. 배포 폴더와 `.env`

배포 폴더는 서버 계정의 `/data/home_<계정>/deployments/sop-md-editor`(운영)와 `.../sop-md-editor-dev`(개발 스택) — 러너가 호스트와 **같은 경로**로 마운트해야 한다(bind mount가 호스트 경로여야 하기 때문). 폴더에는 `.env`만 손으로 둔다. 코드는 배포 작업이 `backend/` · `frontend/` · `nginx/` · `scripts/` · `docker-compose.yml`로 복사한다.

```bash
# PC에서 .env.example을 복사해 채운 뒤 서버로(scp는 bash · PowerShell 동일)
cp .env.example .env            # PowerShell: Copy-Item .env.example .env
scp .env <계정>@<server-ip>:/data/home_<계정>/deployments/sop-md-editor/.env
# 서버
chmod 600 /data/home_<계정>/deployments/sop-md-editor/.env
```

`.env`는 git · CI 변수에 넣지 않는다. 채울 칸(값은 서버에서만):

| 칸 | 값 |
|---|---|
| `APP_PORT` | 비어 있는 포트. 7777 · 4444 · 9900 · 9901 · 9910은 `ci/deploy.sh`가 거절한다 |
| `POSTGRES_USER` · `POSTGRES_DB` | 기본 `sop_md_editor` 그대로 둬도 된다 |
| `POSTGRES_PASSWORD` | 강한 임의값, 영문 · 숫자만(`@ : / # ? %`나 `$`가 있으면 DB 주소가 깨진다). 볼륨을 처음 만들 때만 적용되니 첫 배포 전에 확정한다 |
| `AUTH_MODE` | 운영은 `keycloak`(아니면 배포가 거절된다). 개발 스택만 `dev`도 된다 |
| `KEYCLOAK_ISSUER` | `http://<keycloak-host>:8080/realms/ai-portal`(realm 주소까지) |
| `KEYCLOAK_CLIENT_ID` | `sop-md-editor-frontend` — 토큰의 `azp`가 이 값일 때만 받는다. 비면 배포가 거절된다 |
| `KEYCLOAK_AUDIENCE` | 비움(aud 검증 생략) |
| `APP_SYSADMINS` | 시스템 관리자의 Keycloak 로그인 아이디(`preferred_username`), 콤마 구분. 비우면 관리자가 없다 |
| `DEV_USER` | 개발 스택의 dev 모드에서만 — X-Dev-User가 없을 때 쓰는 사용자 |
| `BACKUP_DIR` | 백업 덤프를 둘 호스트 폴더. 비우면 `./backups`(배포 폴더 안이지만 배포가 지우지 않는다). 바꾸려면 **배포 폴더 밖 절대 경로**만(안쪽 · 다른 상대 경로 · `backups`(앞 `./` 없음)는 배포가 거절). 앱 전용 폴더 하나로 — 홈이나 공용 상위 폴더 금지(사이드카가 0755로 바꾼다). 개발 스택은 `./backups`만 |
| `BACKUP_RETENTION_DAYS` | 덤프 보관 일수, 비우면 14 |
| `N8N_HR_URL` | 사내 n8n HR 웹훅 `http://<n8n-host>:5678/webhook/<path>` — sop-archivist 서버 `.env`의 같은 이름 줄을 그대로. 비우면 HR 동기화가 꺼진다(A7) |
| `N8N_HR_TOKEN` | 웹훅의 X-API-Key 시크릿 — sop-archivist와 같은 값 |
| `HR_SYNC_ENABLED` | 밤(06:30 KST) · 로그인 자동 맞추기. 처음에는 비움(false) — A7의 첫 맞추기를 본 뒤 `true` |
| `HR_SYNC_DELETE_CAP_PCT` | 한 번 맞추기가 비활성으로 바꿀 사람 · 지울 부서의 상한(관리 행의 %), 비우면 20, 0 = 끔 |
| `N8N_QUERY_URL` · `EQUIS_EDW_TABLE` | EQUIS 문서 조회 — 사내 n8n 질의 웹훅 `http://<n8n-host>:5678/webhook/<path>`과 표 이름 `<schema>.EQUIS_DOCUMENT`. sop-archivist 서버 `.env`의 같은 이름 줄을 그대로. 하나라도 비거나 꼴이 틀리면 조회가 꺼진다(A11) |
| `EQUIS_DOC_URL_BASE` | EQUIS 문서 링크의 앞 `https://<equis-host>` — 비우면 조회는 되고 링크만 없다 |
| `SMTP_HOST` · `SMTP_PORT` | 사내 SMTP 릴레이 주소와 포트(비우면 25). 주소가 없으면 메일이 꺼진다(A8) |
| `SMTP_SECURITY` | `none`(평문, 비우면) · `starttls`(587 — 접속한 뒤 암호화로 올림) · `tls`(465 — 접속부터 TLS). 서버 인증서와 호스트 이름은 늘 검증한다 |
| `SMTP_CA_FILE` | 릴레이 인증서가 사내 사설 CA 것이면 그 CA의 PEM 경로 `/certs/<파일>`(비우면 시스템 CA만, 있으면 시스템 CA에 더해 그 CA도 믿는다). 파일은 서버 배포 폴더 `certs/`에 손으로 둔다(A8) |
| `SMTP_USERNAME` · `SMTP_PASSWORD` | 릴레이 로그인 — IP 허용 릴레이면 비운다. 사용자만 있고 암호가 비면 메일이 꺼진다. 암호는 서버 `.env`에만 |
| `SMTP_ALLOW_PLAINTEXT_AUTH` | 암호화 안 된 접속(`SMTP_SECURITY=none`)에서 로그인하려면 `true`(비우면 false) — 암호가 망에 그대로 나가니 알고 켤 때만. 아니면 메일이 꺼진다 |
| `MAIL_FROM` | 보내는 주소 `noreply@<mail-domain>` 또는 `이름 <noreply@<mail-domain>>` |
| `MAIL_DOMAIN` | 받는 주소 = `<로그인 id>@<이 도메인>` — sop-archivist 서버 `.env`의 같은 줄과 같은 값 |
| `APP_PUBLIC_URL` | 메일 속 링크의 앞 `http://<server-ip>:<APP_PORT>`(끝 `/` 없이) |
| `REVIEW_DIGEST_MINUTES` | 새 의견 · 답글을 한 통으로 묶는 간격(분), 비우면 30 |
| `AI_ENABLED` | 사내 AI(번역 초안 · 번역 확인)를 켠다. 처음에는 비움(false) — 관리 화면의 시험은 켜야(`true`) 돌아가니, 줄을 넣고 `true`로 배포한 뒤 관리 → 자동 번역의 연결 시험이 `ok`가 되면 쓰기 시작 |
| `AI_BASE_URL` · `AI_API_TOKEN` · `AI_MODEL` | sop-archivist 서버 `.env`의 같은 이름 줄을 그대로(OpenAI 호환 주소 `http://<ai-gateway>/v1`). 토큰이 비면 `Authorization` 헤더를 보내지 않는다. 시크릿은 서버 `.env`에만 |
| `AI_ENDPOINTS` | 모델이나 서버가 둘 이상이면 JSON 배열 — 있으면 위 셋 대신(저쪽이 쓰면 그대로). 부를 차례는 적힌 순서 |
| `AI_TIMEOUT_SECONDS` · `AI_MAX_TOKENS` · `AI_MAX_CONCURRENCY` | 모델 하나에 한 번 부르는 기한(비우면 120초 — 더 크게 적어도 120초다, 요청 전체 상한 240초의 절반까지만) · 답의 상한(비우면 8000 — 생각 토큰이 들어 작으면 빈 답) · 한꺼번에 묻는 수(비우면 2 — 자리가 없으면 차례를 지켜 30초까지 기다리고 그래도 없으면 화면이 10초 뒤 다시 한다) |
| `AI_ALLOW_PUBLIC_ADDRESS` | 비움(false) — 접속한 상대가 **공인 IP**면 글을 보내기 전에 멈춘다(원문이 사내 모델 밖으로 나가지 않게, 관리 화면 문제 이름 `public_address`). 사내 모델이 공인 대역 주소에 있는 곳만 `true`(A9) |

- backend에는 `env_file`이 없다. 새 env는 `settings.py` · `.env.example` · `docker-compose.yml` backend `environment:` 세 곳이 함께 움직인다(`backend/tests/test_deploy_config.py`가 본다).
- 값에 `$`가 들어가면 compose가 변수로 읽으니 `$$`로 쓴다.
- **운영 DB에는 dev 모드를 쓰지 않는다** — `AUTH_MODE=dev`는 `X-Dev-User` 헤더를 믿고 가짜 직원 · 부서를 DB에 넣는다.

## A3. Keycloak public 클라이언트 (realm당 1회)

realm `ai-portal`(다른 사내 앱과 공유)에 이 앱 전용 **public 클라이언트**를 만든다. Keycloak 관리자에게 요청하거나 직접 만든다.

| 항목 | 값 |
|---|---|
| Client ID | `sop-md-editor-frontend` (= `KEYCLOAK_CLIENT_ID`) |
| Client authentication | **Off**(public) |
| Standard flow | On(Authorization Code) |
| PKCE | **필수로 걸지 않는다**(선택) — 앱이 평문 HTTP에서는 `crypto.subtle`이 없어 PKCE를 끈다 |
| Valid redirect URIs | `http://<server-ip>:<APP_PORT>/*` |
| Valid post logout redirect URIs | `http://<server-ip>:<APP_PORT>/*`(설정 화면의 로그아웃이 `<origin>/login`으로 돌아온다 — 없으면 Keycloak의 오류 화면에서 멈춘다) |
| Web origins | `http://<server-ip>:<APP_PORT>`(빼먹으면 로그인 왕복은 되는데 토큰 교환이 CORS로 죽는다) |
| Mappers | 토큰의 `preferred_username`이 로그인 아이디(직원 표의 `login_id`와 같은 값) |

- 콜백과 조용한 갱신(숨은 iframe)이 모두 `<origin>/login`으로 돌아온다 — 와일드카드가 그 주소를 포함한다.
- 앞단(서버 엣지 nginx 등)이 이 앱 앞에 오더라도 `/login` 응답에 `X-Frame-Options` · `frame-ancestors`를 붙이지 않는다(앱 nginx는 붙이지 않는다).
- 포트나 도메인이 늘어나면(`APP_PORT` 변경, HTTPS 도메인) 그 origin을 추가로 등록한다. 개발 스택은 포트가 달라 따로 등록한다.

## A4. GitLab 러너와 CI/CD 변수

러너 두 개를 서버에서 등록한다(sop-archivist 러너와 같은 방식 — 명령은 [`first-deploy.html`](first-deploy.html) 5번). 러너는 서버에 있는 이미지만 쓰므로 `docker:27-cli`와 러너 버전에 맞는 `gitlab-runner-helper`도 A1의 넷과 함께 있어야 한다:

- 태그 `sop-md-editor-test` — 시험 작업용(docker executor, 소켓 없음).
- 태그 `sop-md-editor-deploy` — 배포 작업용. **Protected** 러너, 호스트 Docker 소켓과 **배포 폴더를 호스트와 같은 경로로** 마운트(`<경로>:<경로>`). 이 폴더 마운트가 틀리면 nginx 설정이 마운트되지 않아 proxy가 뜨지 않는다.

GitLab 프로젝트 `Settings → CI/CD → Variables`에 폴더 경로를 둔다(시크릿이 아니라 경로만 — `.env`는 넣지 않는다):

| 변수 | 값 |
|---|---|
| `SOP_MD_DEPLOY_DIR` | 운영 배포 폴더 절대 경로 |
| `SOP_MD_DEV_DEPLOY_DIR` | 개발 스택 배포 폴더 절대 경로 |

`main`과 `dev`를 Protected branch로 둔다. `dev`에 푸시하면 `deploy-dev`가 시험을 기다리지 않고 바로 개발 스택에 배포한다(시험 셋 — 백엔드 · 프런트 · 배포 스크립트 — 은 옆에서 돌아 결과만 알린다). 그래서 `dev`를 처음 푸시하기 전에 개발 배포 폴더의 `.env`와 `SOP_MD_DEV_DEPLOY_DIR`이 있어야 한다. `main`은 시험 셋이 통과한 뒤 `deploy-production`의 ▶를 눌러야 한다. 시험 작업은 저장소 **전체 체크아웃**이어야 한다(`tests/test_invariants.py`가 frontend 문구 표를 읽는다).

## A5. 첫 배포와 확인

1. PC에서 사내 GitLab으로 push → 파이프라인 시험 셋이 초록인지 확인 → `deploy-production` ▶.
2. 배포 작업 로그는 `.env` 값을 찍지 않는다. `[deploy] done`이 보이면 서버에서 확인한다(배포 폴더에서):

```bash
docker compose --project-name sop-md-editor ps        # proxy · frontend · backend · db · db-backup이 Up, db healthy
curl -s http://localhost:<APP_PORT>/api/health; echo   # {"status":"ok"}
curl -s http://localhost:<APP_PORT>/api/auth/mode; echo   # mode keycloak, keycloakClientId sop-md-editor-frontend
```

3. 브라우저에서 `http://<server-ip>:<APP_PORT>/`를 연다 → `/login`으로 가면 로그인 단추 → Keycloak 로그인 → 돌아와 문서 목록이 보이면 된다.
4. `APP_SYSADMINS`에 넣은 계정으로 왼쪽 막대에 관리(Admin) 아이콘이 보이는지 본다.

문제 해결 — 로그인 단추가 비활성이고 "로그인할 수 없습니다"가 보이면 `/api/auth/mode`의 issuer · client id가 비어 있다(`.env` 확인). 로그인 뒤 `No matching state found`나 CORS 오류는 A3의 Web origins · Redirect URIs 누락이다. 배포가 `APP_PORT`나 `AUTH_MODE`로 거절되면 메시지가 어느 칸인지 말해 준다.

배포 스크립트는 `down` · `prune` · `--remove-orphans`를 하지 않는다 — 서버에는 베이스 이미지를 다시 받을 길이 없다. 로컬에서 compose를 한 번 시험할 때는 다른 프로젝트 이름(`-p smde-local`)과 임시 `.env`로 하고, 그 스택만 `down -v`로 지운다.

## A6. 백업 폴더와 첫 덤프

운영 스택에는 `db-backup` 사이드카가 같이 뜬다(매일 06:00 KST, 14일 보관 — 정책 · 확인 · 복구는 [`backup.md`](backup.md)). 처음 세울 때 할 것은 둘이다.

1. **폴더 결정** — 기본 `./backups`(배포 폴더 안)면 `.env`에 아무것도 안 써도 된다. 다른 디스크 · NAS를 쓰려면 `.env`에 `BACKUP_DIR=<배포 폴더 밖 절대 경로>`. 덤프에는 SOP 원문이 모두 들어 있으니 서버 계정만 들어오는 곳에 둔다.
2. **첫 배포 뒤 확인** — `docker compose --project-name sop-md-editor ps db-backup`이 Up이고 `backups/.alive-sop-md-editor`가 5초마다 갱신되는지 본다. 첫 기동의 첫 덤프는 backend 마이그레이션보다 앞서 빈 스키마일 수 있으니 의미 있는 첫 덤프는 다음 06:00 KST 이후다(`backup.md` §2). 서버 밖 사본(`backup.md` §5)과 `.env` 사본은 운영자가 따로 챙긴다.

## A7. HR 동기화 처음 켜기

직원 · 부서 디렉터리(작성자 이름 · 부서 고르기)는 사내 n8n HR 웹훅에서 온다 — sop-archivist와 같은 웹훅 · 같은 env 이름이라 그 서버 `.env`의 `N8N_HR_URL` · `N8N_HR_TOKEN` 줄을 그대로 옮긴다. 자동 맞추기는 사람이 첫 결과를 본 뒤에 켠다.

1. `.env`에 `N8N_HR_URL` · `N8N_HR_TOKEN`을 넣고 `HR_SYNC_ENABLED`는 비우거나 `false` → 배포.
2. 관리자 계정으로 **미리 보기**(관리 → 직원 동기화(Directory sync)의 Preview, API `GET /api/admin/hr-sync/preview`) — 아무것도 쓰지 않는다. 볼 것: `would_abort`가 비었는지, `created`가 전 직원 수(떠난 사람 포함)와 비슷한지, `departments_created`, 원천 오류면 502의 `reason`(`HTTP 401`은 키, `ConnectionRefusedError` · `TimeoutError`는 주소 · 망, `bad_url`은 `N8N_HR_URL` 꼴, `bad_payload`는 응답 꼴이나 16 MiB 상한). 피드가 크면 미리 보기 · 지금 동기화가 몇 분 걸린다(부서 60초 + 직원 180초까지 — 앱 nginx는 `/api/admin/hr-sync`만 250초 기다린다, 앞단 프록시를 두면 그 기한도).
3. **지금 동기화**(Sync now) 한 번(`POST /api/admin/hr-sync`) — 결과의 `aborted_reason`이 비었는지, 기록(`GET /api/admin/hr-sync/runs`)에 success 한 줄. 관리자 지금 동기화는 마지막 시작 뒤 5분 안에는 다시 할 수 없다(409).
4. `.env`에 `HR_SYNC_ENABLED=true` → 다시 배포. 그 뒤로 매일 06:30 KST에 전부 맞추고(같은 서버의 bpm 03:30 · 04:00, sop-archivist 05:00 백업 · 05:30 HR, 이 앱 06:00 백업과 겹치지 않게), keycloak 로그인 때 그 사람만 하루 한 번 맞춘다(그날 전부 맞추기가 성공했으면 HR 행이 있는 사람은 다시 묻지 않는다). 상태(`GET /api/admin/hr-sync`)에 `enabled: true` · `next_run_at`. 배포로 밤 하나를 놓쳤으면(마지막 성공이 24시간보다 오래) 기동 5분 뒤 한 번 따라잡는다.

- **지키는 문** — 응답의 count와 행 수가 다름 · 빈 피드 · 한 번에 비활성(사람)이나 지움(부서)이 관리 행의 `HR_SYNC_DELETE_CAP_PCT`%(기본 20)를 넘음. 하나라도 걸리면 아무것도 바꾸지 않고 기록에 까닭을 남긴다. 조직 개편처럼 정말 많이 바뀌는 날은 미리 보기로 확인한 뒤 `HR_SYNC_DELETE_CAP_PCT=0`으로 배포해 한 번 맞추고 되돌린다.
- **사람은 지우지 않는다** — 피드에서 빠지거나 status가 active가 아니면 비활성(옛 판의 작성자 이름은 남는다), 다시 오면 되살린다. **피드에서 빠진 HR 부서는 지운다** — 그 부서를 가리키던 문서는 dept_code를 그대로 두고 관리 화면의 고아 부서(`GET /api/admin/hr-sync/orphans`)에 보인다. dev 시드 행(개발 스택)은 건드리지 않는다.
- 로그 · 기록에는 수 · loginId · 까닭만 남는다(웹훅 주소 · 키 · 이름 없음). 로컬에서 미리 해 보려면 가짜 웹훅 `backend/scripts/fake_hr_server.py`.

## A8. 메일 처음 켜기

검토 요청 · 의견 묶음 · 마감 전날 알림은 사내 SMTP 릴레이로 나간다(앱이 `smtplib`로 직접 보내고 메일 줄은 DB `mail_outbox`에 남는다). `SMTP_HOST` · `MAIL_FROM` · `MAIL_DOMAIN` · `APP_PUBLIC_URL` 넷이 다 있고 쓸 수 없는 설정이 없어야 켜진다. 하나라도 어긋나면 **앱은 그대로 뜨고** 메일만 꺼진다 — 메일 줄은 `skipped`(`mail_off`)로 남고 보내기 고리는 뜨지 않으며, 관리 화면 Mail 탭 · `GET /api/admin/mail`이 `missing`(비어 있는 env 이름)과 `problems`(채워졌지만 쓸 수 없는 설정의 코드)를 이름만 보인다(값은 안 낸다): `bad_security`(모르는 `SMTP_SECURITY`) · `plaintext_auth_not_allowed`(평문 + 로그인 + 허용 없음) · `password_missing` · `ca_file_unreadable` · `mail_from_invalid`(`MAIL_FROM`이 주소 하나가 아님).

1. **물어 둘 것** — 앱 서버가 릴레이에 닿는지(허용 IP · 인증 여부), 포트와 암호화 방식(평문 25 · STARTTLS 587 · TLS 465), 릴레이 인증서를 낸 CA(사설이면 PEM 파일), 보내는 주소, 로그인 id로 만든 주소(`<id>@<MAIL_DOMAIN>`)를 실제로 받는 도메인인지. `MAIL_DOMAIN`은 sop-archivist 서버 `.env`와 같은 값을 그대로 써도 된다(앞의 `@`는 뗀다).
2. **사설 CA** — 릴레이가 사내 CA 인증서면 PEM 파일을 서버 배포 폴더의 `certs/`에 둔다(컨테이너에 `/certs`로 읽기 전용으로 붙는다). 이 폴더는 코드가 아니라 `.env`와 같은 자리라 배포가 지우지 않고, 저장소는 `certs/`를 무시한다(인증서 · 키를 커밋하지 않는다).
   ```bash
   mkdir -p /data/home_<계정>/deployments/sop-md-editor/certs
   scp <사내CA>.pem <계정>@<server-ip>:/data/home_<계정>/deployments/sop-md-editor/certs/ca.pem   # PowerShell도 같다
   ```
   그리고 `.env`에 `SMTP_CA_FILE=/certs/ca.pem`.
3. **줄 넣기** — 서버 `.env`에 A2 표의 SMTP 줄 · `MAIL_FROM` · `MAIL_DOMAIN` · `APP_PUBLIC_URL`(값은 서버에서만).
4. **배포** — 파이프라인. 배포 로그는 `.env` 값을 찍지 않는다.
5. **시험 메일** — 시스템 관리자 계정으로 관리 → **메일** → `테스트 메일 발송`(`Send a test mail`, `POST /api/admin/mail/test`). 부른 관리자 자신의 주소로 한 통이 쌓이고, 15초 안에 `sent`가 되어야 한다. 메일이 꺼져 있으면 409 `mail_not_configured`이니 `missing` · `problems`부터 본다.
6. **sent 확인** — 받은 편지함에서 메일을 열고 본문 맨 아래 링크가 이 앱을 여는지 본다. 한글 제목이 깨지지 않았는지도 본다. `failed`나 다시 시도 중이면 `last_error`(클래스 이름 + SMTP 코드)가 까닭이다:

   | last_error | 뜻 |
   |---|---|
   | `ConnectionRefusedError` · `TimeoutError` · `gaierror` | 주소 · 포트 · 망(방화벽)이 아니다 / 이름을 못 찾음 |
   | `SSLCertVerificationError` | 릴레이 인증서를 못 믿음 — `SMTP_CA_FILE` · 릴레이 호스트 이름이 인증서와 같은지 |
   | `SSLError` · `SMTPNotSupportedError` | TLS 방식이 안 맞음(`tls` ↔ `starttls`) · 릴레이가 STARTTLS를 안 내놓음 |
   | `SMTPAuthenticationError 535` | 계정 · 암호 |
   | `SMTPSenderRefused 5xx` · `SMTPRecipientsRefused 554` | 보내는 주소 · 앱 서버 IP가 허용되지 않음(예: 554 5.7.1) — 릴레이 쪽 허용을 고친다 |
   | `SMTPRecipientsRefused 550` | 받는 주소가 없음 — 향상 코드가 5.1.x일 때만 바로 `failed`, 아니면 다시 시도 |
   | `SMTPServerDisconnected` · `SMTPDataError 4xx` | 릴레이가 끊거나 임시로 거절 — 다시 시도 |
   | `PlaintextAuthRefused` | 암호화 안 된 접속에서 로그인하려 함(`SMTP_ALLOW_PLAINTEXT_AUTH` 없이) |
   | `expired` · `mail_off` · `bad_address` · `no_address` | 묵은 줄(기본 3일)을 안 보냄 · 메일이 꺼져 있었음 · 로그인 id를 주소로 쓸 수 없음 · 주소 칸이 없음 |

   실패는 1 · 5 · 15 · 60분 뒤 다시 하고 다섯 번째에 `failed`다. 서버가 보낸 글 · 주소는 기록에 남기지 않는다.
7. **설정을 고친 뒤 다시 보내기** — `failed` · `skipped` 줄은 관리 → Mail의 `Send again`(`POST /api/admin/mail/<id>/retry`)으로 다시 쌓는다(시도 0, 기한도 다시 3일). 메일이 꺼져 있으면 409 `mail_not_configured`, 그 상태가 아니면 409 `mail_not_retryable`.

- **무엇이 언제 가나** — ②와 ③은 사람마다 설정 화면에서 끌 수 있다(끈 동안의 것은 다시 켜도 가지 않는다). ①은 늘 간다. "메일이 안 온다"면 그 사람의 설정부터 본다. ① 검토 요청: 차수를 보낼 때(그 차수의 검토자 모두)와 열린 차수에 사람을 더할 때(더한 사람만) 사람마다 한 통, 바로. ② 의견 묶음: 새 의견 · 답글 · 받음 · 거절 · 닫음 · 다시 엶 · 따라 고칠 것은 받는 사람마다 가장 오래된 알림이 `REVIEW_DIGEST_MINUTES`(기본 30분)를 넘기면 쌓인 것 전부를 문서마다 묶어 한 통(고리가 60초마다 본다, 자기 글은 자신에게 안 감, 지운 의견 · 답글은 안 감, 떠난 사람에게는 안 감 — 직원 표에 행이 없는 사람은 떠난 사람이 아니라 간다, 3일 넘게 묵은 알림은 메일을 껐다 켠 것으로 보고 보내지 않고 닫는다, 작성자를 넘기면 안 보낸 알림도 새 작성자에게 간다). ③ 마감 전날: 열린 차수에서 `검토 끝`을 안 누른 검토자에게 마감 전날 09:00 KST에 한 통(그 뒤에 부탁받은 사람은 제외, 서버가 꺼져 있었으면 마감일이 끝나기 전까지 따라잡아 "오늘까지"로 간다). 마감일을 고쳐 새 마감의 알림 때가 이미 지났으면 안 끝낸 검토자에게 "마감이 바뀌었습니다" 한 통이 바로 가고(새 마감일 · 검토자마다 한 번), 때가 아직이면 그때 간다. 제목은 앞이 한국어 뒤가 영어이고 요청 · 마감 메일의 링크는 화면 언어로 열린다. 메일이 꺼져 있으면 아무것도 쌓이지 않고 차수 창이 링크를 직접 알리라고 안내한다.
- 로그에는 id · 종류 · 상태 · 까닭 코드만 남는다 — 주소 · 제목 · 본문 · 암호는 없다. 관리 → 메일의 목록에는 받는 사람의 이름과 부서(직원 표에 없으면 로그인 id), 어느 문서인지까지 보이고 주소 · 본문은 없다. 실패 · 다시 시도는 warning이다.
- **개발 스택(`AUTH_MODE=dev`)에는 SMTP를 넣지 않는다** — dev 모드는 요청 헤더를 믿어 누구나 관리자가 될 수 있다. `ci/deploy.sh`가 `.env`에 `SMTP_HOST`가 있는 dev 스택 배포를 거절한다(Keycloak으로 도는 개발 스택은 된다). 정말 필요하면 GitLab Job 변수 `SMDE_DEV_MAIL=allow`.
- 컨테이너를 끌 때(재배포 · 재시작) 보내는 중인 한 통은 결과를 적고 끝낸다(최대 8초). 보낸 뒤 결과를 적기 전에 프로세스가 죽는 틈은 SMTP로는 피할 수 없어 그 한 통만 다시 갈 수 있다(Message-ID는 줄마다 같아 받는 쪽이 알아본다).
- 로컬에서 미리 해 보려면 가짜 SMTP `backend/scripts/fake_smtp_server.py`(받은 메일이 폴더에 `<n>.eml`로 쌓인다, `--tls starttls|tls`로 암호화 장면, 실행법은 파일 머리).

  ```bash
  cd backend && .venv/bin/python -m scripts.fake_smtp_server --out ./smoke-mail --port 9788
  ```
  ```powershell
  cd backend; .venv\Scripts\python -m scripts.fake_smtp_server --out .\smoke-mail --port 9788
  ```

## A9. AI 켜기

번역 초안 · 번역 점검(6단계)은 사내 AI 모델을 **사람이 누를 때만** 부른다. 모델은 sop-archivist가 쓰는 것과 같은 OpenAI 호환 게이트웨이이고, 앱은 `http.client`로 `POST <AI_BASE_URL>/chat/completions`를 직접 부른다(외부 모델 · SDK · MCP 없음). AI를 켜지 않아도 저장 · 검토 · PDF · 확정은 그대로 돈다.

1. **물어 둘 것** — sop-archivist와 **같은 모델 · 같은 토큰**을 나눠 써도 되는지, 그 GPU에서 이 앱의 동시 수(기본 2)를 더 써도 되는지(저쪽 `AI_MAX_CONCURRENCY`는 4 — 두 앱이 함께 돌면 모델 쪽에는 최대 6이 동시에 간다. 모델이 느려지면 이 앱의 `AI_MAX_CONCURRENCY`를 1로 내린다). 게이트웨이가 https이고 사설 CA면 이 앱에는 CA 칸이 아직 없다(필요하면 알린다).
2. **줄 넣기** — 서버 `.env`에 sop-archivist의 AI 줄을 그대로 옮긴다(값은 서버에서만, 이 문서와 저장소에는 쓰지 않는다):
   ```
   AI_ENABLED=true
   AI_BASE_URL=http://<ai-gateway>/v1
   AI_API_TOKEN=<토큰 — 게이트웨이가 요구할 때만>
   AI_MODEL=<model-name>
   AI_TIMEOUT_SECONDS=120
   AI_MAX_TOKENS=8000
   AI_MAX_CONCURRENCY=2
   ```
   모델이 둘 이상이거나 서버가 둘이면 `AI_BASE_URL` · `AI_API_TOKEN` · `AI_MODEL` 대신 `AI_ENDPOINTS`(JSON 배열 — `name`은 관리 화면에 모델 이름으로 보이고 통계만 복사에도 들어가니 주소 · 호스트 이름을 쓰지 않는다. `[{"name": "main", "base_url": "http://<ai-gateway>/v1", "token": "", "model": "<model-name>", "models": ["<fallback-model>"]}]`, 저쪽에서 쓰는 줄 그대로). 앞의 모델이 먼저 불리고, 답하지 않으면(접속 실패 · 5xx는 1초 뒤 한 번 더, 시간 초과) 다음 모델로 넘어가며 답하지 않은 모델은 5분 동안 맨 뒤로 간다. `AI_MAX_TOKENS`는 생각 토큰이 들어가니 8000 밑으로 내리지 않는다.
3. **배포** — 파이프라인. 요청 하나는 모델 차례와 다시 하기를 다 써도 240초까지(앱 nginx는 `/api/ai/` · `/api/admin/ai/`만 270초 기다린다 — 앞단 프록시를 두면 그 기한도).
4. **시험** — 시스템 관리자 계정으로 관리 → 자동 번역의 **연결 테스트**(`POST /api/admin/ai/test`) — 고정 글 한 번이 모델에 갔다 와 `ok`와 걸린 시간이 보이면 된다. 같은 정보는 `GET /api/admin/ai`에서도 읽는다. 시험이 `ok=false`면 `code`가 까닭이다:

   | code | 뜻 |
   |---|---|
   | `off` | `AI_ENABLED`가 false |
   | `bad_config` | 설정이 틀림 — `GET /api/admin/ai`의 `problems`: `bad_endpoints`(`AI_ENDPOINTS`가 JSON 배열이 아니거나 `name` · `base_url`이 비었거나 칸이 글이 아님) · `bad_url`(http · https 주소가 아님 — 빈칸 · 한글 · 닫히지 않은 `[` · 글자 포트 · 점 둘) · `bad_token`(토큰에 한글 · 빈칸 · 줄바꿈 — 안내 글을 그대로 둔 것 같은 때) · `no_model`(모델 이름이 없음) · `public_address`(주소가 공인 IP이거나, 이름이 공인 IP로 풀렸다 — 사내 모델이 맞으면 `AI_ALLOW_PUBLIC_ADDRESS=true`). **앱은 그대로 뜨고 AI만 꺼진다** — 값은 안 보이고 이름만 보인다 |
   | `unknown_model` | 고른 모델이 설정에 없음 |
   | `busy` | 동시 수 자리가 30초를 기다려도 비지 않음 |
   | `public_address` | 접속한 상대가 공인 IP — 글은 보내지 않았다 |
   | `timeout` | `AI_TIMEOUT_SECONDS` 안에 답이 없음(모델이 느리거나 `AI_MAX_TOKENS`가 너무 큼 — 120초보다 크게 적어도 120초) |
   | `refused` | 접속 실패 · 4xx(`401`이면 토큰) · 5xx — 게이트웨이 주소 · 토큰 · 모델 이름부터 |
   | `bad_reply` | 답은 왔으나 JSON으로 읽을 수 없음(생각만 하고 끝남 · 잘림 — `AI_MAX_TOKENS`를 올린다) |

5. **쓴 수 보기** — 같은 `GET /api/admin/ai`가 모델마다 마지막 성공 · 실패 시각과 코드, 최근 30일의 기능별 호출 수 · 물은 조각 수 · 토큰 · 걸린 시간의 가운데값 · 걸린 까닭별 수를 준다. 글 · 프롬프트 · 답 · 주소 · 토큰은 기록에도 로그에도 없다(`ai_calls`는 30일 뒤 지운다).

- 로컬에서 미리 해 보려면 가짜 AI `backend/scripts/fake_ai_server.py`(OpenAI 호환, 장면 `POST /_mode` — 503 · 느림 · 울타리 · 숫자 빠뜨림 · 잘림). 배선 확인용이라 번역 품질의 근거가 아니다:

  ```bash
  cd backend && .venv/bin/python -m scripts.fake_ai_server --port 9789
  AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake .venv/bin/uvicorn app.main:app --port 8787
  ```
  ```powershell
  cd backend; .venv\Scripts\python -m scripts.fake_ai_server --port 9789
  $env:AI_ENABLED="true"; $env:AI_BASE_URL="http://127.0.0.1:9789/v1"; $env:AI_MODEL="fake"; .venv\Scripts\uvicorn app.main:app --port 8787
  ```

## A10. Word 들여오기 (5단계)

새 문서 창의 `Word에서`는 .docx를 올려 읽는다(파일 25 MiB까지). 새 env는 없다 — 읽기는 backend 안의 격리 자식 프로세스 하나가 한다(동시 1, 60초, 리눅스 `RLIMIT_AS` 1024 MiB).

1. **본문 크기** — 앱 nginx(`nginx/default.conf`)에는 `/api/imports`만 `client_max_body_size 26m` · `proxy_read_timeout 150s`가 이미 있다(`backend/tests/test_deploy_config.py`가 `/api/`와 같은 덩이인지 본다). **그 앞에 서버 엣지 nginx · 로드밸런서를 두면 그쪽에도** `/api/imports`에 같은 두 줄(`client_max_body_size 26m;` · `proxy_read_timeout 150s;`)이 필요하다 — nginx 기본은 1m이라 큰 Word가 앱에 닿기도 전에 끊긴다. 확인은 한도 바로 아래의 빈 파일로 한다(25 MiB를 넘는 파일은 화면이 보내지 않고 스스로 막으니 엣지를 볼 수 없다):
   ```bash
   head -c 25000000 /dev/zero > edge-check.docx
   ```
   ```powershell
   fsutil file createnew edge-check.docx 25000000
   ```
   엣지를 거친 주소의 새 문서 창 → `Word에서`로 이 파일을 읽는다. **"Word 파일(.docx)이 아님"이면 통과**(파일이 backend까지 갔다), "파일 크기 초과"나 답이 오지 않았다는 말이면 엣지가 자르는 것이다. 다 본 뒤 파일을 지운다.
2. **메모리** — backend 컨테이너는 1G(`docker-compose.yml`)이고 자식은 가상 메모리 1024 MiB까지다. 리눅스 컨테이너에서 잰 자식의 최대 가상 메모리(2026-12-23, arm64 · 합성 문서): 보통 문서 39 MiB · 문단 2,480개 64 MiB · `document.xml` 9.5 MB(한도 24 MiB) 169 MiB, 원본 Word 칸의 사본은 226 MiB. 실문서로는 아직 못 쟀다. **배포 뒤 큰 문서 하나를 올리며** 서버에서(배포 폴더가 아니어도 된다 — 읽기만 한다):
   ```bash
   P=sop-md-editor-dev     # 개발 스택. 운영은 sop-md-editor
   C=$(docker ps -q --filter "label=com.docker.compose.project=$P" --filter "label=com.docker.compose.service=backend"); echo "${C:?no backend container}"
   docker stats --no-stream "$C"     # 올리는 동안 몇 번 — MEM USAGE가 1GiB 한도 가까이 가는지
   # 자식의 최대 가상 메모리(VmPeak)와 실제 최대(VmHWM) — 읽는 동안 몇 초만 살아 있어 0.2초마다 1분 훑는다. /proc/1은 앱(uvicorn)이라 뺀다
   docker exec "$C" sh -c 'for i in $(seq 1 300); do grep -H "^\(VmPeak\|VmHWM\)" /proc/[0-9]*/status 2>/dev/null; sleep 0.2; done' | grep -v "^/proc/1/" | sort -u
   ```
   볼 것: `VmPeak`가 1024 MiB(1048576 kB) 아래인지 — 닿으면 자식이 `MemoryError`로 죽고 화면에 `import_too_large`(content) · `import_unreadable`이 뜬다. 그때는 `WORKER_MEMORY_MIB`(`backend/app/word/worker.py`)와 compose `memory`를 함께 올린다. 실문서의 수는 `통계만 복사`(글 · 파일 이름 없음)로 이 저장소에 가져온다.
3. **합성 Word로 한 번** — 로컬 스모크 23~26이 쓰는 파일(`backend/scripts/make_import_samples.py`가 만든 `SYNTHETIC_*.docx`와 SOP의 출력물 `.pdf`)을 개발 스택에 올려 보면 실문서 없이도 배선(올리기 · 그림 바꾸기 · 원본 Word 칸 · 출력물 PDF · 거절 문구)을 본다. 이 파일들은 합성이라 어느 서버에 올려도 된다(DB에는 문서 하나가 남는다 — 개발 스택에서만).

## A11. EQUIS 조회 켜기

문서 번호로 EQUIS의 제목 · 부서 · 버전 · 상태 · 승인일 · 시행일을 읽는다(문서 내용은 읽지 않고, EQUIS에 쓰지도 않는다 — 설계 §15 S5). sop-archivist가 쓰던 n8n 질의 웹훅과 같은 env 이름이라 그 서버 `.env`의 세 줄을 그대로 옮긴다. 켜지 않아도 저장 · 확정 · 발행은 그대로 돈다.

1. **줄 넣기** — 서버 `.env`에(값은 서버에서만):
   ```
   N8N_QUERY_URL=http://<n8n-host>:5678/webhook/<path>
   EQUIS_EDW_TABLE=<schema>.EQUIS_DOCUMENT
   EQUIS_DOC_URL_BASE=https://<equis-host>
   ```
2. **배포** — 파이프라인. 켜지면 5분마다 문서들의 번호를 한 번에 20개까지 하나씩 묻는다. 번호마다 하루에 한 번, 확정하고 승인을 기다리는 문서는 한 시간에 한 번, 실패한 것은 10분 뒤 다시.
3. **시험** — 시스템 관리자 계정으로 관리 → EQUIS 조회의 **연결 테스트**(`POST /api/admin/equis/test`, 본문 `{"number": "<문서 번호>"}` — 번호 칸을 비우면 번호가 있는 가장 새 문서). `ok: true`면 끝이다 — `state`가 `not_found`여도 연결은 된 것이다(그 번호가 EQUIS에 없다). EQUIS에 있는 번호로 한 번은 `found`를 본다. `ok: false`면 `reason`이 까닭이다:

   | reason | 뜻 |
   |---|---|
   | `HTTP 404` · `HTTP 5xx` | 웹훅 경로가 틀렸거나 n8n의 워크플로가 꺼져 있다 · 워크플로가 실패했다 |
   | `ConnectionRefusedError` · `gaierror` · `TimeoutError` | 주소 · 포트 · 망 / 이름을 못 찾음 / 10초 안에 답이 없음 |
   | `not_filtered` | 웹훅이 문서 번호 조건을 걸지 않고 답했다(옛 워크플로) — 그 답으로 "EQUIS 미등록"이라고 하지 않으려고 버린다 |
   | `bad_payload` | 답이 행 목록이 아니거나(워크플로가 오류 글을 준 것 — 표 이름부터 본다), 칸 이름이 다르거나, 4 MiB를 넘었다 |

   켜지지 않으면(503 `equis_not_configured`) `GET /api/admin/equis`의 `missing`(비어 있는 env 이름)과 `problems`를 본다: `bad_query_url`(http · https 주소가 아님) · `bad_table`(`<schema>.<table>` 꼴이 아님) · `bad_doc_url`(이것만이면 조회는 되고 링크만 없다).

- **회사에서 볼 것** — 값은 EQUIS가 아니라 데이터 창고(EDW)의 사본에서 온다. EQUIS에서 바뀐 것이 여기 보이기까지 **이틀쯤 걸릴 수 있다**(사용자 답 2026-12-24) — 화면이 그렇게 알리고, 급하면 발행 창에 날짜를 손으로 넣는다. 검토 중인 문서도 하나 조회해 버전이 어떻게 적히는지(`5.0`인지 `4.1`인지) 본다 — 이 앱은 작성자가 적은 Rev.와 같은 번호만 "진행 중"으로 잇는다.
- 앱이 남기는 로그에는 수와 까닭 코드만 있다 — 웹훅 주소 · 표 이름 · 문서 번호가 없고, 웹훅이 주는 사람 이름 칸은 받는 자리에서 버린다(DB에도 없다).
- 로컬에서 미리 해 보려면 가짜 웹훅 `backend/scripts/fake_equis_server.py`(합성 문서 여섯, 돌리는 중에 장면 바꾸기 `POST /_mode` — 실행법은 파일 머리).
