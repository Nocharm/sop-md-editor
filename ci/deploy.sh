#!/bin/sh
# 서버 Docker에 배포한다 — GitLab 배포 작업이 부른다. 사용: sh ci/deploy.sh <prod|dev> <배포 폴더>
# 배포 폴더에는 서버에서 한 번 손으로 만든 .env가 있다(docs/deploy/setup-once.md). 코드는 이 스크립트가 그 폴더로 복사해 compose가 거기서 빌드한다
# (러너가 호스트 Docker 소켓을 쓰므로 bind mount 경로가 호스트에 있어야 한다).
# 출처: sop-archivist ci/deploy.sh (2026-12-21 줄여서 다시 씀 — 가드 · 복사 · compose up만, 건강 점검 없음. 2026-12-22 BACKUP_DIR 가드 · 배포 직전 덤프 · 사이드카 다시 만들기를 옮겨 옴, docs/deploy/backup.md)
#
# 하지 않는 것: set -x, .env · `compose config` 출력(값이 시크릿), down · prune · --remove-orphans
# (prune은 서버가 다시 받을 수 없는 베이스 이미지를 지운다). DRY_RUN=1이면 가드만 보고 compose 명령을 찍고 끝낸다.
set -euo pipefail

# 다른 스택이 쓰는 포트 — sop-archivist 7777 · 4444, bpm 9900 · 9901 · 9910
RESERVED_PORTS="7777 4444 9900 9901 9910"

# 운영 배포는 새 코드를 띄우기 전에 db-backup 안에서 덤프 하나를 뜬다(docs/deploy/backup.md). Job 변수 SMDE_PRE_DEPLOY_DUMP=skip이면 건너뛴다:
# 백업 폴더 자체를 고치는 날의 탈출구. 그 밖의 값은 거절한다 — 오타가 조용히 덤프를 끄지 않게.
PRE_DEPLOY_DUMP="${SMDE_PRE_DEPLOY_DUMP:-required}"
# db-backup 컨테이너 안에서 돈다(PG* env와 /backups가 이미 있다). scripts/db-backup.sh를 부르지 않고 여기 적는다:
# 돌고 있는 사이드카는 이전 배포의 스크립트를 들고 있다. 밤 덤프와 같은 이름 꼴 · 폴더라 보존 · 목록 · 복구 절차가 한 덤프로 다룬다.
# 파일 이름만 찍는다. 깨진 덤프는 파일을 남기지 않는다.
PRE_DEPLOY_DUMP_SCRIPT='
umask 022
ts=$(TZ=KST-9 date +%Y%m%d-%H%M%S)
while [ -e "/backups/sop-md-editor_$ts.dump" ]; do
  sleep 1
  ts=$(TZ=KST-9 date +%Y%m%d-%H%M%S)
done
name="sop-md-editor_$ts.dump"
tmp="/backups/$name.pre-deploy.tmp"
if pg_dump -Fc -f "$tmp" && pg_restore --list "$tmp" > /dev/null && mv "$tmp" "/backups/$name"; then
  echo "$name"
else
  rm -f "$tmp"
  exit 1
fi
'

log() {
  printf '[deploy] %s\n' "$*"
}

fail() {
  printf '[deploy] FAILED: %s\n' "$*" >&2
  exit 1
}

[ "$#" -eq 2 ] || fail "usage: sh ci/deploy.sh <prod|dev> <deploy folder>"
STACK="$1"
DEPLOY_DIR="$2"

case "$STACK" in
  prod) PROJECT="sop-md-editor" ;;
  dev) PROJECT="sop-md-editor-dev" ;;
  *) fail "stack must be prod or dev (got '$STACK')." ;;
esac

SRC_DIR="${CI_PROJECT_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"

# .env 한 줄의 값을 일반 dotenv 꼴로 읽는다 — 마지막 대입이 이기고, 앞뒤 공백 · 따옴표 · CR · 끝의 " # 설명"을 뗀다.
# 값은 호출하는 쪽이 비교만 하고 찍지 않는다.
read_env_value() {
  sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=//p" "$DEPLOY_DIR/.env" \
    | tail -n 1 \
    | tr -d '\r' \
    | sed -e 's/[[:space:]]\{1,\}#.*$//' -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' \
          -e 's/^"\(.*\)"$/\1/' -e "s/^'\\(.*\\)'\$/\\1/"
}

resolve_dir() {
  (cd -P "$1" && pwd)
}

is_same_or_inside() {
  case "$1" in
    "$2" | "$2"/*) return 0 ;;
  esac
  return 1
}

check_deploy_dir() {
  [ -d "$DEPLOY_DIR" ] || fail "deploy folder does not exist: $DEPLOY_DIR (docs/deploy/setup-once.md)."
  deploy_real="$(resolve_dir "$DEPLOY_DIR")"
  src_real="$(resolve_dir "$SRC_DIR")"
  # 같은 폴더면 복사가 자기 자신을 덮고, 안쪽이면 지우고 다시 복사하는 단계가 체크아웃을 지운다
  if is_same_or_inside "$deploy_real" "$src_real"; then
    fail "deploy folder is the job checkout or inside it. Point it at the mounted deploy folder."
  fi
  if is_same_or_inside "$src_real" "$deploy_real"; then
    fail "the job checkout is inside the deploy folder; copying would delete it."
  fi
  DEPLOY_DIR="$deploy_real"
  [ -f "$DEPLOY_DIR/.env" ] || fail "no .env in the deploy folder. Copy it there once by hand (docs/deploy/setup-once.md)."
}

check_env_file() {
  app_port="$(read_env_value APP_PORT)"
  case "$app_port" in
    "" | *[!0-9]*) fail ".env APP_PORT is not a number." ;;
  esac
  case " $RESERVED_PORTS " in
    *" $app_port "*) fail ".env APP_PORT $app_port is used by another stack on the server ($RESERVED_PORTS)." ;;
  esac

  auth_mode="$(read_env_value AUTH_MODE)"
  if [ "$STACK" = "prod" ]; then
    [ "$auth_mode" = "keycloak" ] \
      || fail ".env AUTH_MODE is not 'keycloak'. dev mode trusts a request header (docs/deploy/setup-once.md)."
  else
    case "$auth_mode" in
      keycloak | dev) ;;
      *) fail ".env AUTH_MODE must be 'dev' or 'keycloak' on the dev stack." ;;
    esac
  fi
  if [ "$auth_mode" = "keycloak" ] && [ -z "$(read_env_value KEYCLOAK_CLIENT_ID)" ]; then
    fail ".env KEYCLOAK_CLIENT_ID is empty. The backend rejects every token without it."
  fi

  # 배포는 코드 폴더만 지우고 다시 복사한다. ./backups는 그 목록에 없어 남지만, 배포 폴더 안의 다른 경로는 안 그렇다.
  backup_dir="$(read_env_value BACKUP_DIR)"
  case "$backup_dir" in
    # "backups"(./ 없음)는 받지 않는다 — compose 짧은 꼴은 ., /, ~로 시작하지 않는 출처를 이름 있는 볼륨으로 읽어, 덤프 · 복사 뒤 up이 실패한다
    "" | "./backups" | "./backups/") log ".env BACKUP_DIR: default (./backups)" ;;
    /*)
      backup_trimmed="${backup_dir%/}"
      # 심볼릭 링크로 배포 폴더 안을 가리키는 길도 막으려고 있는 폴더는 실제 경로로 푼 뒤 비교한다
      if [ -d "$backup_trimmed" ]; then
        backup_trimmed="$(resolve_dir "$backup_trimmed")"
      fi
      if [ -z "$backup_trimmed" ] || is_same_or_inside "$backup_trimmed" "$DEPLOY_DIR"; then
        fail ".env BACKUP_DIR points inside the deploy folder; a deploy could delete it. Use ./backups or a path outside."
      fi
      log ".env BACKUP_DIR: absolute path outside the deploy folder"
      ;;
    *) fail ".env BACKUP_DIR is a relative path other than ./backups; a deploy could delete it. Use ./backups or an absolute path outside." ;;
  esac
  # 개발 backend는 BACKUP_DIR을 읽기 전용으로 붙여 관리자에게 덤프를 내주고, 개발 스택은 X-Dev-User 헤더를 믿는다(AUTH_MODE=dev).
  # 개발 .env가 운영 덤프 폴더를 가리키면 그대로 새 나가므로, 사이드카 없는 개발 스택은 빈 기본 폴더만 쓴다.
  if [ "$STACK" = "dev" ]; then
    case "$backup_dir" in
      "" | "./backups" | "./backups/") ;;
      *) fail ".env BACKUP_DIR must stay ./backups on the dev stack; its backend serves the dumps in that folder." ;;
    esac
  fi
  # 개발 스택은 X-Dev-User 헤더를 믿는다(AUTH_MODE=dev) — SMTP_HOST가 있으면 헤더 하나로 회사 메일 서버에서 메일을 보내게 되므로
  # 알고 켤 때(Job 변수 SMDE_DEV_MAIL=allow)만 받는다. 값은 읽기만 하고 찍지 않는다
  case "${SMDE_DEV_MAIL:-}" in
    "" | allow) ;;
    *) fail "SMDE_DEV_MAIL must be 'allow' or unset." ;;
  esac
  if [ "$STACK" = "dev" ] && [ "$auth_mode" = "dev" ] && [ -n "$(read_env_value SMTP_HOST)" ] && [ "${SMDE_DEV_MAIL:-}" != "allow" ]; then
    fail ".env SMTP_HOST is set on a dev-auth stack; its backend trusts a request header and would send company mail. Remove SMTP_HOST or set the job variable SMDE_DEV_MAIL=allow."
  fi
  # 오타가 조용히 덤프를 끄지 않게 — docker를 부르기 전에, DRY_RUN에서도 같은 검사
  case "$PRE_DEPLOY_DUMP" in
    required | skip) ;;
    *) fail "SMDE_PRE_DEPLOY_DUMP must be 'skip' or unset." ;;
  esac
  log ".env checked: APP_PORT ok, AUTH_MODE $auth_mode"
}

# 모든 docker 호출은 빈 환경으로 — compose는 프로세스 환경이 .env보다 앞서고, GitLab은 모든 CI 변수를 작업에 내보낸다
run_compose() {
  env -i PATH="$PATH" HOME="${HOME:-/root}" docker compose --project-name "$PROJECT" --env-file "$DEPLOY_DIR/.env" "$@"
}

run_docker() {
  env -i PATH="$PATH" HOME="${HOME:-/root}" docker "$@"
}

# 이 스택의 실행 중인 서비스 컨테이너 id를 compose 라벨로 찾는다 — 복사 전이라 배포 폴더에 옛 compose 파일(첫 배포면 없음)뿐이어서 compose 명령 대신 쓴다.
# 파이프를 쓰지 않아 docker ps 실패가 호출한 쪽에 닿는다.
list_service_containers() {
  run_docker ps -q --filter "status=running" --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$1"
}

# 배포가 backend를 다시 띄우면 backend가 기동 때 스키마를 올린다(Alembic). 코드를 되돌려도 스키마는 내려가지 않아 되돌릴 길은 그 전의 덤프뿐인데,
# 밤 덤프는 몇 시간 묵었을 수 있다. 덤프가 없으면 배포하지 않는다 — 잃을 것이 없는 곳(개발 스택 · 첫 배포)만 빼고.
# 복사 앞에서 부른다: 덤프가 실패하면 폴더 · 컨테이너를 그대로 둔 채 멈춘다. dump_name에 파일 이름(없으면 none)을 둔다.
dump_before_deploy() {
  dump_name="none"
  if [ "$STACK" != "prod" ]; then
    return 0 # 개발 스택은 버려도 되는 자료이고 사이드카가 없다
  fi
  if [ "$PRE_DEPLOY_DUMP" = "skip" ]; then
    log "pre-deploy dump: SKIPPED by SMDE_PRE_DEPLOY_DUMP=skip - this deploy has no fresh dump to roll back to"
    return 0
  fi
  # 첫 배포 = 이 프로젝트의 pgdata 볼륨이 없을 때만. db 컨테이너가 없어도(down · container prune) 볼륨이 남았으면 자료가 있다 —
  # 그때 첫 배포로 보면 Alembic이 스키마를 올리기 전 덤프를 건너뛴다
  pgdata_volumes="$(run_docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.volume=pgdata")" \
    || fail "pre-deploy dump: cannot list volumes. Nothing was changed."
  if [ -z "$pgdata_volumes" ]; then
    log "pre-deploy dump: skipped (first deploy, no database volume yet)"
    return 0
  fi
  sidecars="$(list_service_containers db-backup)" || fail "pre-deploy dump: cannot list containers. Nothing was changed."
  sidecar="$(printf '%s\n' "$sidecars" | head -n 1)"
  [ -n "$sidecar" ] \
    || fail "pre-deploy dump: the db-backup container is not running, so no dump can be taken. Nothing was changed (docs/deploy/backup.md)."
  log "pre-deploy dump: running pg_dump in db-backup (the app stays up)"
  dump_name="$(run_docker exec "$sidecar" sh -c "$PRE_DEPLOY_DUMP_SCRIPT")" \
    || fail "pre-deploy dump: pg_dump or its verify failed (disk full? database down?). Nothing was changed (docs/deploy/backup.md)."
  case "$dump_name" in
    sop-md-editor_[0-9]*-[0-9]*.dump) ;;
    *) fail "pre-deploy dump: unexpected answer from db-backup. Nothing was changed." ;;
  esac
  log "pre-deploy dump: $dump_name"
}

checksum_of() {
  if [ -f "$1" ]; then cksum < "$1"; else echo "absent"; fi
}

copy_sources() {
  # 코드 폴더만 지우고 다시 복사한다(.env · certs/ · backups/ 등 배포 폴더의 다른 것은 그대로). 남은 옛 파일이 이미지에 구워지지 않게.
  for item in backend frontend nginx scripts docker-compose.yml; do
    rm -rf "${DEPLOY_DIR:?}/$item"
    cp -R "$SRC_DIR/$item" "$DEPLOY_DIR/$item"
  done
}

check_deploy_dir
check_env_file

if [ "$STACK" = "prod" ]; then
  # 개발 스택은 버려도 되는 자료라 사이드카 없이 띄운다(위 BACKUP_DIR 가드도 ./backups만 받는다)
  UP_SERVICES=""
else
  UP_SERVICES="proxy frontend backend db"
fi

if [ "${DRY_RUN:-}" = "1" ]; then
  [ "$STACK" = "prod" ] && log "DRY_RUN: pre-deploy dump in db-backup (SMDE_PRE_DEPLOY_DUMP=$PRE_DEPLOY_DUMP)"
  log "DRY_RUN: docker compose --project-name $PROJECT --env-file $DEPLOY_DIR/.env up -d --build${UP_SERVICES:+ $UP_SERVICES}"
  [ "$STACK" = "prod" ] && log "DRY_RUN: docker compose --project-name $PROJECT --env-file $DEPLOY_DIR/.env up -d --force-recreate db-backup (when scripts/db-backup.sh changed)"
  log "DRY_RUN: docker compose --project-name $PROJECT --env-file $DEPLOY_DIR/.env restart proxy"
  exit 0
fi

# 복사 앞: 덤프가 실패하면 폴더 · 컨테이너를 그대로 둔 채 여기서 멈춘다
dump_before_deploy
backup_script_before="$(checksum_of "$DEPLOY_DIR/scripts/db-backup.sh")"
log "copying sources into the deploy folder"
copy_sources
cd "$DEPLOY_DIR"
log "compose up ($PROJECT)"
# UP_SERVICES는 비어 있거나 서비스 이름뿐이라 단어로 나뉘어야 한다
# shellcheck disable=SC2086
run_compose up -d --build $UP_SERVICES
if [ "$STACK" = "prod" ] && [ "$backup_script_before" != "absent" ] && [ "$backup_script_before" != "$(checksum_of scripts/db-backup.sh)" ]; then
  # 스크립트는 bind mount라 up만으로는 옛 고리가 계속 돈다 — 바뀌었을 때만 다시 만든다(첫 배포는 앞 파일이 없고, up이 새 파일로 처음 만든다)
  log "db-backup.sh changed: recreating db-backup"
  run_compose up -d --force-recreate db-backup
fi
# nginx는 upstream 호스트 이름을 시작할 때 한 번만 풀어서, backend만 다시 만들어지면 새 IP를 못 찾고 /api가 502를 낸다
run_compose restart proxy
log "done: $PROJECT. Check http://<server-ip>:<APP_PORT>/api/health"
