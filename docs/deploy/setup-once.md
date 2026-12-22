# 처음 한 번 — 서버 배포 준비

서버에 이 앱(sop-md-editor)을 **처음 세울 때 한 번만** 하는 일. 이후 배포는 GitLab 파이프라인이 `ci/deploy.sh`로 한다 — 서버에서 `git clone`이나 `docker compose up`을 손으로 치지 않는다. 같은 서버에 sop-archivist(7777 · 4444)와 bpm(9900 · 9901 · 9910)이 있다.

> 서버 명령은 bash(리눅스) 기준이다. 실서버 IP · 사내 호스트명 · 계정은 이 문서에 쓰지 않는다 — `<server-ip>` · `<keycloak-host>` · `<계정>`을 실제 값으로 바꿔 읽는다. 실값과 시크릿은 서버의 `.env`에만 둔다.

| 순서 | 할 일 | 절 |
|---|---|---|
| ① | 서버 전제 — Docker · Compose, 베이스 이미지 4개, 빈 포트 | A1 |
| ② | 배포 폴더와 `.env` | A2 |
| ③ | Keycloak 클라이언트 `sop-md-editor-frontend` | A3 |
| ④ | GitLab 러너 연결과 CI/CD 변수 | A4 |
| ⑤ | 첫 배포와 확인 | A5 |
| ⑥ | 백업 폴더 · 첫 덤프 확인 | A6 |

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
| Valid post logout redirect URIs | `http://<server-ip>:<APP_PORT>/*` |
| Web origins | `http://<server-ip>:<APP_PORT>`(빼먹으면 로그인 왕복은 되는데 토큰 교환이 CORS로 죽는다) |
| Mappers | 토큰의 `preferred_username`이 로그인 아이디(직원 표의 `login_id`와 같은 값) |

- 콜백과 조용한 갱신(숨은 iframe)이 모두 `<origin>/login`으로 돌아온다 — 와일드카드가 그 주소를 포함한다.
- 앞단(서버 엣지 nginx 등)이 이 앱 앞에 오더라도 `/login` 응답에 `X-Frame-Options` · `frame-ancestors`를 붙이지 않는다(앱 nginx는 붙이지 않는다).
- 포트나 도메인이 늘어나면(`APP_PORT` 변경, HTTPS 도메인) 그 origin을 추가로 등록한다. 개발 스택은 포트가 달라 따로 등록한다.

## A4. GitLab 러너와 CI/CD 변수

러너 두 개를 서버에서 등록한다(sop-archivist 러너와 같은 방식 — 그 절차는 sop-archivist `docs/deploy/gitlab-runner.md`):

- 태그 `sop-md-editor-test` — 시험 작업용(docker executor, 소켓 없음).
- 태그 `sop-md-editor-deploy` — 배포 작업용. **Protected** 러너, 호스트 Docker 소켓과 **배포 폴더를 호스트와 같은 경로로** 마운트(`<경로>:<경로>`). 이 폴더 마운트가 틀리면 nginx 설정이 마운트되지 않아 proxy가 뜨지 않는다.

GitLab 프로젝트 `Settings → CI/CD → Variables`에 폴더 경로를 둔다(시크릿이 아니라 경로만 — `.env`는 넣지 않는다):

| 변수 | 값 |
|---|---|
| `SOP_MD_DEPLOY_DIR` | 운영 배포 폴더 절대 경로 |
| `SOP_MD_DEV_DEPLOY_DIR` | 개발 스택 배포 폴더 절대 경로 |

`main`과 `dev`를 Protected branch로 둔다. 파이프라인은 시험 셋(백엔드 · 프런트 · 배포 스크립트)이 자동으로 돌고, `deploy-dev`(dev 브랜치) · `deploy-production`(main)은 ▶를 눌러야 한다. 시험 작업은 저장소 **전체 체크아웃**이어야 한다(`tests/test_invariants.py`가 frontend 문구 표를 읽는다).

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
