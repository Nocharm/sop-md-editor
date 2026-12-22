#!/bin/sh
# ci/deploy.sh 가드 시험 — 가짜 .env를 임시 폴더에 만들어 DRY_RUN=1로 돌린다(docker를 부르지 않는다).
# 출처: sop-archivist ci/test-deploy.sh (2026-12-21 줄여서 다시 씀 — docker 가짜 · 상태 파일 없이 가드만)
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEPLOY_SCRIPT="$ROOT/ci/deploy.sh"
TMP="$(cd -P "$(mktemp -d)" && pwd)" # 물리 경로 — 맥의 /var → /private/var 링크가 deploy.sh가 찍는 경로와 어긋나지 않게
trap 'rm -rf "$TMP"' EXIT
SECRET="s3cr3t-pg-value-do-not-print"
passed=0
failed=0
OUT="$TMP/out.txt"
rc=0

check() {
  name="$1"
  shift
  if "$@"; then
    passed=$((passed + 1))
    echo "ok   - $name"
  else
    failed=$((failed + 1))
    echo "FAIL - $name"
    sed 's/^/       | /' "$OUT"
  fi
}

# new_deploy_dir <name> [KEY=VALUE ...] — 배포 폴더를 만들고 .env를 쓴다. 폴더 경로는 DIR에.
new_deploy_dir() {
  name="$1"
  shift
  DIR="$TMP/$name"
  mkdir -p "$DIR"
  : > "$DIR/.env"
  for line in "$@"; do
    printf '%s\n' "$line" >> "$DIR/.env"
  done
  printf 'POSTGRES_PASSWORD=%s\n' "$SECRET" >> "$DIR/.env"
}

run_deploy() {
  rc=0
  DRY_RUN=1 sh "$DEPLOY_SCRIPT" "$@" > "$OUT" 2>&1 || rc=$?
}

rejected_with() {
  [ "$rc" != 0 ] && grep -qF -- "$1" "$OUT"
}

accepted_with() {
  [ "$rc" = 0 ] && grep -qF -- "$1" "$OUT"
}

prints_no_secret() {
  ! grep -qF -- "$SECRET" "$OUT"
}

# expect_reject <이름> <출력에 있어야 할 글> <stack> <폴더>
expect_reject() {
  run_deploy "$3" "$4"
  check "reject: $1" rejected_with "$2"
  check "reject: $1 (no secret printed)" prints_no_secret
}

# --- 인자 -------------------------------------------------------------------
check "deploy script exists" test -f "$DEPLOY_SCRIPT"

run_deploy staging "$TMP"
check "reject: unknown stack" rejected_with "stack must be prod or dev"

run_deploy prod
check "reject: missing deploy folder argument" rejected_with "usage:"

run_deploy prod "$TMP/missing"
check "reject: deploy folder does not exist" rejected_with "deploy folder does not exist"

mkdir -p "$TMP/no-env"
run_deploy prod "$TMP/no-env"
check "reject: no .env in the deploy folder" rejected_with "no .env"

# --- .env 가드 1: APP_PORT --------------------------------------------------
new_deploy_dir port-missing AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
expect_reject "APP_PORT missing" "APP_PORT is not a number" prod "$DIR"

new_deploy_dir port-text APP_PORT=abc AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
expect_reject "APP_PORT not numeric" "APP_PORT is not a number" prod "$DIR"

for port in 7777 4444 9900 9901 9910; do
  new_deploy_dir "port-$port" "APP_PORT=$port" AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
  expect_reject "APP_PORT $port is taken by another stack" "APP_PORT $port is used" prod "$DIR"
done

# --- .env 가드 2: AUTH_MODE · 클라이언트 -----------------------------------------
new_deploy_dir prod-dev-auth APP_PORT=5701 AUTH_MODE=dev KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
expect_reject "prod with AUTH_MODE=dev" "AUTH_MODE is not 'keycloak'" prod "$DIR"

new_deploy_dir prod-no-auth APP_PORT=5701 KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
expect_reject "prod with AUTH_MODE unset" "AUTH_MODE is not 'keycloak'" prod "$DIR"

new_deploy_dir prod-no-client APP_PORT=5701 AUTH_MODE=keycloak
expect_reject "prod without KEYCLOAK_CLIENT_ID" "KEYCLOAK_CLIENT_ID is empty" prod "$DIR"

new_deploy_dir dev-bad-auth APP_PORT=5702 AUTH_MODE=ldap
expect_reject "dev with an unknown AUTH_MODE" "AUTH_MODE must be 'dev' or 'keycloak'" dev "$DIR"

new_deploy_dir dev-keycloak-no-client APP_PORT=5702 AUTH_MODE=keycloak
expect_reject "dev keycloak without KEYCLOAK_CLIENT_ID" "KEYCLOAK_CLIENT_ID is empty" dev "$DIR"

# --- .env 가드 3: BACKUP_DIR -------------------------------------------------------
new_deploy_dir backup-inside APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
echo "BACKUP_DIR=$DIR/backups-copy" >> "$DIR/.env"
expect_reject "BACKUP_DIR inside the deploy folder" "BACKUP_DIR points inside the deploy folder" prod "$DIR"

new_deploy_dir backup-relative APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=./dumps
expect_reject "BACKUP_DIR is another relative path" "relative path other than ./backups" prod "$DIR"

new_deploy_dir backup-dev-abs APP_PORT=5702 AUTH_MODE=dev BACKUP_DIR=/srv/smde-backups
expect_reject "dev stack with an absolute BACKUP_DIR" "BACKUP_DIR must stay ./backups on the dev stack" dev "$DIR"

new_deploy_dir backup-prod-abs APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=/srv/smde-backups/
run_deploy prod "$DIR"
check "accept: prod with an absolute BACKUP_DIR outside the deploy folder" accepted_with "BACKUP_DIR: absolute path outside"

new_deploy_dir backup-default APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=./backups
run_deploy prod "$DIR"
check "accept: BACKUP_DIR=./backups (default)" accepted_with "BACKUP_DIR: default (./backups)"

new_deploy_dir backup-dev-default APP_PORT=5702 AUTH_MODE=dev
run_deploy dev "$DIR"
check "accept: dev stack with the default BACKUP_DIR" accepted_with "BACKUP_DIR: default (./backups)"

new_deploy_dir backup-bare-name APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=backups
expect_reject "BACKUP_DIR=backups (compose reads it as a named volume)" "relative path other than ./backups" prod "$DIR"

new_deploy_dir backup-bare-slash APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=backups/
expect_reject "BACKUP_DIR=backups/ (named volume)" "relative path other than ./backups" prod "$DIR"

new_deploy_dir backup-dot-slash APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend BACKUP_DIR=./backups/
run_deploy prod "$DIR"
check "accept: BACKUP_DIR=./backups/" accepted_with "BACKUP_DIR: default (./backups)"

new_deploy_dir backup-symlink APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
mkdir -p "$DIR/inner"
ln -s "$DIR/inner" "$TMP/backup-link"
echo "BACKUP_DIR=$TMP/backup-link" >> "$DIR/.env"
expect_reject "BACKUP_DIR is a symlink into the deploy folder" "BACKUP_DIR points inside the deploy folder" prod "$DIR"

# --- 개발 스택(헤더를 믿는 AUTH_MODE=dev)에서 회사 SMTP 막기 ---------------------------------------
new_deploy_dir dev-smtp APP_PORT=5702 AUTH_MODE=dev SMTP_HOST=relay.test
expect_reject "dev-auth stack with SMTP_HOST" "SMTP_HOST is set on a dev-auth stack" dev "$DIR"

new_deploy_dir dev-smtp-quoted APP_PORT=5702 AUTH_MODE=dev 'SMTP_HOST="relay.test"  # note'
expect_reject "dev-auth stack with a quoted SMTP_HOST" "SMTP_HOST is set on a dev-auth stack" dev "$DIR"

new_deploy_dir dev-smtp-empty APP_PORT=5702 AUTH_MODE=dev SMTP_HOST=
run_deploy dev "$DIR"
check "accept: dev-auth stack with an empty SMTP_HOST" accepted_with "--project-name sop-md-editor-dev"

new_deploy_dir dev-smtp-allowed APP_PORT=5702 AUTH_MODE=dev SMTP_HOST=relay.test
SMDE_DEV_MAIL=allow
export SMDE_DEV_MAIL
run_deploy dev "$DIR"
check "accept: dev-auth stack with SMTP_HOST when SMDE_DEV_MAIL=allow" accepted_with "--project-name sop-md-editor-dev"
SMDE_DEV_MAIL=yes
run_deploy dev "$DIR"
check "reject: SMDE_DEV_MAIL other than allow" rejected_with "SMDE_DEV_MAIL must be 'allow' or unset"
unset SMDE_DEV_MAIL

new_deploy_dir dev-keycloak-smtp APP_PORT=5702 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend SMTP_HOST=relay.test
run_deploy dev "$DIR"
check "accept: a dev stack on Keycloak may set SMTP_HOST" accepted_with "--project-name sop-md-editor-dev"

new_deploy_dir prod-smtp APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend SMTP_HOST=relay.test
run_deploy prod "$DIR"
check "accept: prod with SMTP_HOST" accepted_with "--project-name sop-md-editor "

# --- 배포 직전 덤프 · 개발 스택은 사이드카 없이 ---------------------------------------
new_deploy_dir dump-bad-value APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
rc=0
SMDE_PRE_DEPLOY_DUMP=yes DRY_RUN=0 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
check "reject: SMDE_PRE_DEPLOY_DUMP other than skip" rejected_with "SMDE_PRE_DEPLOY_DUMP must be 'skip' or unset"
check "reject: bad dump value leaves the folder without code" test ! -e "$DIR/docker-compose.yml"

new_deploy_dir dump-bad-value-dry APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
rc=0
SMDE_PRE_DEPLOY_DUMP=yes DRY_RUN=1 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
check "reject: bad SMDE_PRE_DEPLOY_DUMP also in DRY_RUN" rejected_with "SMDE_PRE_DEPLOY_DUMP must be 'skip' or unset"

new_deploy_dir dev-no-sidecar APP_PORT=5702 AUTH_MODE=dev
run_deploy dev "$DIR"
check "accept: dev DRY_RUN brings up the four services" accepted_with "up -d --build proxy frontend backend db"
check "accept: dev DRY_RUN never names db-backup" sh -c "! grep -qF db-backup '$OUT'"

new_deploy_dir prod-sidecar APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
run_deploy prod "$DIR"
check "accept: prod DRY_RUN plans the pre-deploy dump and the sidecar recreate" sh -c "grep -qF 'pre-deploy dump in db-backup' '$OUT' && grep -qF 'force-recreate db-backup' '$OUT'"
check "accept: prod DRY_RUN brings up every service" sh -c "grep -qE 'up -d --build$' '$OUT'"

# --- docker 가지: 가짜 docker를 PATH 앞에 두고 진짜 배포를 돌린다 ---------------------------------
# 가짜는 env -i 뒤에서 불려 시험의 환경을 못 보므로 제어 폴더 경로를 스크립트에 박는다. 플래그 파일로 대답을 바꾼다.
CTL="$TMP/ctl"
FAKEBIN="$TMP/fakebin"
FAKESRC="$TMP/fakesrc"
mkdir -p "$CTL" "$FAKEBIN" "$FAKESRC/backend" "$FAKESRC/frontend" "$FAKESRC/nginx" "$FAKESRC/scripts"
echo "services: {}" > "$FAKESRC/docker-compose.yml"
echo "# new" > "$FAKESRC/scripts/db-backup.sh"
{
  echo '#!/bin/sh'
  echo "CTL='$CTL'"
  cat << 'FAKE'
printf '%s\n' "$*" >> "$CTL/calls.log"
case "$1" in
  volume)
    if [ -f "$CTL/volume-fail" ]; then echo "fake volume ls failure" >&2; exit 1; fi
    if [ -f "$CTL/has-volume" ]; then echo "sop-md-editor_pgdata"; fi
    exit 0 ;;
  ps)
    if [ -f "$CTL/no-sidecar" ]; then exit 0; fi
    echo "sidecar-0123"; exit 0 ;;
  exec)
    if [ -f "$CTL/dump-fail" ]; then echo "pg_dump: error: No space left on device" >&2; exit 1; fi
    if [ -f "$CTL/dump-answer" ]; then cat "$CTL/dump-answer"; exit 0; fi
    echo "sop-md-editor_20261222-140000.dump"; exit 0 ;;
  compose) exit 0 ;;
esac
exit 0
FAKE
} > "$FAKEBIN/docker"
chmod +x "$FAKEBIN/docker"

# run_real <flag ...> — 제어 폴더를 비우고 플래그를 세운 뒤(DIR은 new_deploy_dir가 만든 폴더) 진짜 배포를 돌린다
run_real() {
  rm -f "$CTL"/*
  for flag in "$@"; do : > "$CTL/$flag"; done
  rc=0
  PATH="$FAKEBIN:$PATH" CI_PROJECT_DIR="$FAKESRC" DRY_RUN=0 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
}
called() { grep -qE -- "$1" "$CTL/calls.log" 2>/dev/null; }
not_called() { ! called "$1"; }
ENV_OK="APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend"

# shellcheck disable=SC2086
new_deploy_dir docker-first $ENV_OK
run_real
check "first deploy (no pgdata volume): succeeds and skips the dump" accepted_with "pre-deploy dump: skipped (first deploy"
check "first deploy: no exec, no recreate (up creates the sidecar)" sh -c "! grep -qE 'exec|force-recreate' '$CTL/calls.log'"
check "first deploy: compose up ran" called "compose .*up -d --build"

# shellcheck disable=SC2086
new_deploy_dir docker-volume-no-sidecar $ENV_OK
run_real has-volume no-sidecar
check "volume kept but sidecar not running: fails" rejected_with "db-backup container is not running"
check "volume kept but sidecar not running: nothing changed" sh -c "! grep -q '^compose' '$CTL/calls.log' && test ! -e '$DIR/docker-compose.yml'"

# shellcheck disable=SC2086
new_deploy_dir docker-volume-list-fails $ENV_OK
run_real has-volume volume-fail
check "volume list failure: fails before touching anything" rejected_with "cannot list volumes"

# shellcheck disable=SC2086
new_deploy_dir docker-exec-fails $ENV_OK
run_real has-volume dump-fail
check "dump exec failure: fails, nothing copied" sh -c "grep -qF 'pg_dump or its verify failed' '$OUT' && test ! -e '$DIR/docker-compose.yml' && ! grep -q '^compose' '$CTL/calls.log'"
check "dump exec failure: exits non-zero" test "$rc" != 0

# shellcheck disable=SC2086
new_deploy_dir docker-bad-answer $ENV_OK
rm -f "$CTL"/*; : > "$CTL/has-volume"; echo "oops not a dump name" > "$CTL/dump-answer"
rc=0
PATH="$FAKEBIN:$PATH" CI_PROJECT_DIR="$FAKESRC" DRY_RUN=0 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
check "unexpected dump answer: fails" rejected_with "unexpected answer from db-backup"

# shellcheck disable=SC2086
new_deploy_dir docker-good $ENV_OK
mkdir -p "$DIR/scripts"
cp "$FAKESRC/scripts/db-backup.sh" "$DIR/scripts/db-backup.sh"
mkdir -p "$DIR/certs"
echo "CA" > "$DIR/certs/ca.pem"
run_real has-volume
check "deploy keeps the certs/ folder next to .env (SMTP CA)" sh -c "test \"\$(cat '$DIR/certs/ca.pem')\" = CA"
check "good dump answer: logs the dump name" accepted_with "pre-deploy dump: sop-md-editor_20261222-140000.dump"
check "script checksum unchanged: no recreate" not_called "force-recreate"
check "good dump: restart proxy after up" called "restart proxy"

# shellcheck disable=SC2086
new_deploy_dir docker-changed $ENV_OK
mkdir -p "$DIR/scripts"
echo "# old" > "$DIR/scripts/db-backup.sh"
run_real has-volume
check "script checksum changed: recreates db-backup" called "up -d --force-recreate db-backup"

# shellcheck disable=SC2086
new_deploy_dir docker-skip $ENV_OK
run_real has-volume
rm -f "$CTL"/*
rc=0
SMDE_PRE_DEPLOY_DUMP=skip PATH="$FAKEBIN:$PATH" CI_PROJECT_DIR="$FAKESRC" DRY_RUN=0 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
check "SMDE_PRE_DEPLOY_DUMP=skip: logs SKIPPED and never asks docker about the dump" sh -c "grep -qF SKIPPED '$OUT' && ! grep -qE 'volume|exec' '$CTL/calls.log'"

# --- 배포 폴더가 체크아웃과 겹침 ------------------------------------------------
run_deploy prod "$ROOT"
check "reject: deploy folder is the checkout" rejected_with "is the job checkout"

# --- 통과하는 경우 ------------------------------------------------------------
new_deploy_dir ok-prod APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend "KEYCLOAK_ISSUER=http://keycloak.test/realms/r  # note"
run_deploy prod "$DIR"
check "accept: prod with a valid .env" accepted_with "--project-name sop-md-editor --env-file $DIR/.env up -d --build"
check "accept: prod prints no secret" prints_no_secret
check "accept: DRY_RUN leaves the folder without code" test ! -e "$DIR/docker-compose.yml"

new_deploy_dir ok-dev-keycloak APP_PORT=5702 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
run_deploy dev "$DIR"
check "accept: dev uses its own compose project" accepted_with "--project-name sop-md-editor-dev --env-file"

new_deploy_dir ok-dev-dev APP_PORT=5702 AUTH_MODE=dev DEV_USER=dev.admin
run_deploy dev "$DIR"
check "accept: dev stack may run AUTH_MODE=dev" accepted_with "--project-name sop-md-editor-dev"

new_deploy_dir ok-quoted "APP_PORT='5701'" 'AUTH_MODE="keycloak"' "KEYCLOAK_CLIENT_ID = sop-md-editor-frontend"
run_deploy prod "$DIR"
check "accept: quotes, spaces and last assignment win" accepted_with "--project-name sop-md-editor "

# --- 스크립트 자체: 금지된 명령이 코드에 없다 -----------------------------------------
code_has() {
  grep -v '^[[:space:]]*#' "$DEPLOY_SCRIPT" | grep -qE "$1"
}
check "script never uses set -x" sh -c "! grep -v '^[[:space:]]*#' '$DEPLOY_SCRIPT' | grep -qE 'set[[:space:]]+-[a-z]*x'"
check "script never runs down, prune or --remove-orphans" sh -c "! grep -v '^[[:space:]]*#' '$DEPLOY_SCRIPT' | grep -qE '(compose|docker)[^|;]* (down|prune)( |$)|remove-orphans|system prune'"
check "script never prints the compose config" sh -c "! grep -v '^[[:space:]]*#' '$DEPLOY_SCRIPT' | grep -qE 'compose[^|;]* config'"
check "script runs docker with an empty environment" code_has 'env -i PATH='
check "script has no external pull" sh -c "! grep -v '^[[:space:]]*#' '$DEPLOY_SCRIPT' | grep -qE 'docker (pull|login)|compose[^|;]* pull'"

echo
echo "passed: $passed, failed: $failed"
[ "$failed" = 0 ]
