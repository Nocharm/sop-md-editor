---
paths:
  - "docker-compose.yml"
  - ".gitlab-ci.yml"
  - "ci/**"
  - "nginx/**"
  - "scripts/**"
  - "*/Dockerfile"
  - ".env.example"
  - "docs/deploy/**"
  - "backend/tests/test_deploy_config.py"
---

# 배포 · 서버 제약

서버는 sop-archivist와 같은 사내 서버다. 아래를 어기면 로컬은 초록인데 서버에서 깨진다. 새 의존성 · 평문 HTTP처럼 코드에 걸리는 것은 루트 `CLAUDE.md`에 있다.

| 제약 | 반영 |
|---|---|
| 배포는 사내 GitLab 파이프라인만 | 서버에서 직접 compose 하지 않는다. 사내 GitLab push는 사용자가 PC에서 한다 — `dev`는 푸시하면 자동 배포(시험을 기다리지 않음), `main`은 시험 통과 뒤 ▶. `.env`는 서버 배포 폴더에만. `set -x` · `.env`/`compose config` 출력 · `down` · `prune` · `--remove-orphans` 금지 |
| 쓰인 포트 · 프로젝트 이름 | 7777 · 4444(sop-archivist), 9900 · 9901 · 9910(bpm) — `ci/deploy.sh`가 `.env` `APP_PORT`가 이 다섯이면 거절한다. 이 앱의 `APP_PORT`는 서버 `.env`에서 정한다(`docs/deploy/setup-once.md`). compose 프로젝트 이름은 운영 `sop-md-editor` · 개발 스택 `sop-md-editor-dev`(`-p`로 늘 명시), 로컬 compose 시험은 `-p smde-local` + 임시 `.env`(포트 4787) |
| 서버는 Docker Hub 차단 | 베이스 이미지는 같은 태그만 — `python:3.11-slim` · `node:24.22.1-alpine` · `nginx:1.27-alpine` · `postgres:16-alpine`. 태그를 바꾸면 linux/amd64 tar를 서버에 새로 들여야 한다(`docker save` → scp → `docker load`, sop-archivist `docs/deploy/deploy.md` §0) |
| Dockerfile에 `# syntax=` 금지 | 그 지시어는 빌드마다 `docker/dockerfile` 이미지를 레지스트리에서 찾는다 — prune으로 사본이 지워지면 빌드가 죽는다(bpm에서 겪었다). 내장 프런트엔드로도 여러 단계 빌드와 `RUN --mount=type=cache`가 된다 |
| 컨테이너 | 운영 의존성만 깔고 root가 아닌 사용자로 돌린다. 설정은 compose `environment`가 기준이고 Dockerfile `ENV`는 폴백이다 |
| Alembic, 단일 워커 | 기동 때 `upgrade head` — `--workers` 금지 |
| 백업 사이드카 `db-backup` | `postgres:16-alpine`(db와 같은 이미지)이 `scripts/db-backup.sh`를 돌려 매일 06:00 KST 덤프(14일) — 같은 서버 05:00 · 05:30 작업과 비킨 시각. 운영 배포는 직전에 덤프 하나(못 뜨면 멈춤, 탈출구 `SMDE_PRE_DEPLOY_DUMP=skip`), `BACKUP_DIR`은 `./backups` 아니면 배포 폴더 밖 절대 경로(`docs/deploy/backup.md`). 개발 스택은 사이드카 없음 |
| 로그인은 Keycloak realm `ai-portal` | 이 앱의 public 클라이언트를 새로 만든다(주소 · 클라이언트 id는 `.env`). 다른 앱 클라이언트에 발급된 토큰은 거절(azp 대조) |
| 줄바꿈 | `.gitattributes` `* text=auto eol=lf`(ps1 · bat · cmd만 CRLF) |
