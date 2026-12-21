#!/bin/sh
# 서버 Docker에 배포한다 — GitLab 배포 작업이 부른다. 사용: sh ci/deploy.sh <prod|dev> <배포 폴더>
# 배포 폴더에는 서버에서 한 번 손으로 만든 .env가 있다(docs/deploy/setup-once.md). 코드는 이 스크립트가 그 폴더로 복사해 compose가 거기서 빌드한다
# (러너가 호스트 Docker 소켓을 쓰므로 bind mount 경로가 호스트에 있어야 한다).
# 출처: sop-archivist ci/deploy.sh (2026-12-21 줄여서 다시 씀 — 가드 · 복사 · compose up만, 백업 덤프 · 건강 점검 없음)
#
# 하지 않는 것: set -x, .env · `compose config` 출력(값이 시크릿), down · prune · --remove-orphans
# (prune은 서버가 다시 받을 수 없는 베이스 이미지를 지운다). DRY_RUN=1이면 가드만 보고 compose 명령을 찍고 끝낸다.
set -euo pipefail

# 다른 스택이 쓰는 포트 — sop-archivist 7777 · 4444, bpm 9900 · 9901 · 9910
RESERVED_PORTS="7777 4444 9900 9901 9910"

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
  log ".env checked: APP_PORT ok, AUTH_MODE $auth_mode"
}

# 모든 docker 호출은 빈 환경으로 — compose는 프로세스 환경이 .env보다 앞서고, GitLab은 모든 CI 변수를 작업에 내보낸다
run_compose() {
  env -i PATH="$PATH" HOME="${HOME:-/root}" docker compose --project-name "$PROJECT" --env-file "$DEPLOY_DIR/.env" "$@"
}

copy_sources() {
  # 코드 폴더만 지우고 다시 복사한다(.env와 배포 폴더의 다른 것은 그대로). 남은 옛 파일이 이미지에 구워지지 않게.
  for item in backend frontend nginx docker-compose.yml; do
    rm -rf "${DEPLOY_DIR:?}/$item"
    cp -R "$SRC_DIR/$item" "$DEPLOY_DIR/$item"
  done
}

check_deploy_dir
check_env_file

if [ "${DRY_RUN:-}" = "1" ]; then
  log "DRY_RUN: docker compose --project-name $PROJECT --env-file $DEPLOY_DIR/.env up -d --build"
  log "DRY_RUN: docker compose --project-name $PROJECT --env-file $DEPLOY_DIR/.env restart proxy"
  exit 0
fi

log "copying sources into the deploy folder"
copy_sources
cd "$DEPLOY_DIR"
log "compose up ($PROJECT)"
run_compose up -d --build
# nginx는 upstream 호스트 이름을 시작할 때 한 번만 풀어서, backend만 다시 만들어지면 새 IP를 못 찾고 /api가 502를 낸다
run_compose restart proxy
log "done: $PROJECT. Check http://<server-ip>:<APP_PORT>/api/health"
