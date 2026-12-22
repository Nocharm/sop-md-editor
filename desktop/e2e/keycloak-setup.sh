#!/usr/bin/env bash
# Local Keycloak for the desktop login-keep check (Mac only): realm ai-portal, public client, one synthetic user, short SSO session.
# Usage: KC_HOST_URL=http://<mac-lan-ip>:8080 desktop/e2e/keycloak-setup.sh http://<mac-lan-ip>:3797
# Passwords are made here and kept only in files under OUT_DIR (default .dev/desktop-e2e, git-ignored). Remove with: docker rm -f smde-kc-e2e
set -euo pipefail

APP_ORIGIN="${1:?usage: keycloak-setup.sh <app origin, e.g. http://10.0.0.5:3797>}"
KC_HOST_URL="${KC_HOST_URL:?set KC_HOST_URL to the Keycloak URL the app and the backend use, e.g. http://10.0.0.5:8080}"
NAME="${KC_CONTAINER:-smde-kc-e2e}"
IMAGE="${KC_IMAGE:-quay.io/keycloak/keycloak:26.8.4}"
OUT_DIR="${OUT_DIR:-.dev/desktop-e2e}"
REALM=ai-portal
CLIENT_ID=sop-md-editor-frontend
TEST_USER=qa.member

mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"
umask 077
ADMIN_PASSWORD="$(openssl rand -hex 16)"
USER_PASSWORD="$(openssl rand -hex 12)"
printf '%s' "$ADMIN_PASSWORD" > "$OUT_DIR/kc-admin-password"
printf '%s' "$USER_PASSWORD" > "$OUT_DIR/kc-user-password"

if docker container inspect "$NAME" >/dev/null 2>&1; then
  echo "container $NAME already exists - remove it first: docker rm -f $NAME" >&2
  exit 1
fi
# start-dev: plain HTTP and a file database inside the container, enough for a throwaway check.
# KC_HOSTNAME fixes the issuer so the browser, the app and the backend all see the same iss.
docker run -d --name "$NAME" -p 8080:8080 \
  -e KC_BOOTSTRAP_ADMIN_USERNAME=admin -e KC_BOOTSTRAP_ADMIN_PASSWORD="$ADMIN_PASSWORD" \
  -e KC_HOSTNAME="$KC_HOST_URL" \
  "$IMAGE" start-dev >/dev/null

for _ in $(seq 1 90); do
  if curl -sf "http://localhost:8080/realms/master/.well-known/openid-configuration" >/dev/null; then break; fi
  sleep 2
done
curl -sf "http://localhost:8080/realms/master/.well-known/openid-configuration" >/dev/null || { echo "keycloak did not come up" >&2; exit 1; }

kc() { docker exec "$NAME" /opt/keycloak/bin/kcadm.sh "$@"; }
kc config credentials --server http://localhost:8080 --realm master --user admin --password "$ADMIN_PASSWORD" >/dev/null

# Short lifetimes on purpose: the access token dies in 75 s and the SSO session in 120 s, so a relaunch after
# that only gets in through the offline token (offline session idle stays at the 30-day default).
kc create realms -s realm="$REALM" -s enabled=true \
  -s accessTokenLifespan=75 -s ssoSessionIdleTimeout=120 -s ssoSessionMaxLifespan=120 >/dev/null

kc create clients -r "$REALM" -s clientId="$CLIENT_ID" -s publicClient=true -s standardFlowEnabled=true \
  -s implicitFlowEnabled=false -s directAccessGrantsEnabled=false \
  -s "redirectUris=[\"$APP_ORIGIN/*\"]" -s "webOrigins=[\"$APP_ORIGIN\"]" \
  -s "attributes={\"post.logout.redirect.uris\":\"$APP_ORIGIN/*\"}" >/dev/null

kc create users -r "$REALM" -s username="$TEST_USER" -s enabled=true -s email="$TEST_USER@example.test" \
  -s emailVerified=true -s firstName=QA -s lastName=Member >/dev/null
kc set-password -r "$REALM" --username "$TEST_USER" --new-password "$USER_PASSWORD"

echo "keycloak ready: $KC_HOST_URL/realms/$REALM (client $CLIENT_ID, user $TEST_USER, passwords in $OUT_DIR)"
