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

# --- 배포 직전 덤프 · 개발 스택은 사이드카 없이 ---------------------------------------
new_deploy_dir dump-bad-value APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
rc=0
SMDE_PRE_DEPLOY_DUMP=yes DRY_RUN=0 sh "$DEPLOY_SCRIPT" prod "$DIR" > "$OUT" 2>&1 || rc=$?
check "reject: SMDE_PRE_DEPLOY_DUMP other than skip" rejected_with "SMDE_PRE_DEPLOY_DUMP must be 'skip' or unset"
check "reject: bad dump value leaves the folder without code" test ! -e "$DIR/docker-compose.yml"

new_deploy_dir dev-no-sidecar APP_PORT=5702 AUTH_MODE=dev
run_deploy dev "$DIR"
check "accept: dev DRY_RUN brings up the four services" accepted_with "up -d --build proxy frontend backend db"
check "accept: dev DRY_RUN never names db-backup" sh -c "! grep -qF db-backup '$OUT'"

new_deploy_dir prod-sidecar APP_PORT=5701 AUTH_MODE=keycloak KEYCLOAK_CLIENT_ID=sop-md-editor-frontend
run_deploy prod "$DIR"
check "accept: prod DRY_RUN plans the pre-deploy dump and the sidecar recreate" sh -c "grep -qF 'pre-deploy dump in db-backup' '$OUT' && grep -qF 'force-recreate db-backup' '$OUT'"
check "accept: prod DRY_RUN brings up every service" sh -c "grep -qE 'up -d --build$' '$OUT'"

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
