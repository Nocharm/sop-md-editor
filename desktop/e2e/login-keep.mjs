// Mac-only check of the desktop app's login keep against a local Keycloak: first login, relaunch after the SSO session ended, sign-out, browser path unchanged.
// Needs: e2e/keycloak-setup.sh (short SSO session), backend (AUTH_MODE=keycloak) and frontend at APP_ORIGIN, desktop built (npm run build),
// playwright-core in frontend/ (npm i --no-save playwright-core) and system Chrome. Never point it at a real Keycloak.
// Run: APP_ORIGIN=http://<mac-lan-ip>:3797 KC_URL=http://<mac-lan-ip>:8080 node desktop/e2e/login-keep.mjs   (SHOTS=1 keeps pictures)
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const DESKTOP_DIR = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const REPO_ROOT = resolve(DESKTOP_DIR, "..");
const { _electron: electron, chromium } = createRequire(join(REPO_ROOT, "frontend", "package.json"))("playwright-core");
const ELECTRON_BIN = createRequire(join(DESKTOP_DIR, "package.json"))("electron");

const APP_ORIGIN = requireEnv("APP_ORIGIN").replace(/\/$/, "");
const KC_URL = requireEnv("KC_URL").replace(/\/$/, "");
const KC_CONTAINER = process.env.KC_CONTAINER ?? "smde-kc-e2e";
const REALM = "ai-portal";
const CLIENT_ID = "sop-md-editor-frontend";
const TEST_USER = "qa.member";
const OUT_DIR = resolve(process.env.OUT_DIR ?? join(REPO_ROOT, ".dev", "desktop-e2e"));
const SHOT_DIR = join(OUT_DIR, "shots");
const SHOTS = process.env.SHOTS === "1";
const SSO_MAX_MS = 120_000; // keycloak-setup.sh ssoSessionMaxLifespan — the relaunch waits past it so only the offline token can get in
const ACCESS_TOKEN_MS = 75_000; // keycloak-setup.sh accessTokenLifespan — a live page renews 60 s before expiry, so the checks below leave the page to let it expire
const TIMEOUT_MS = 30_000;
const AUTH_PATH = "/realms/" + REALM + "/protocol/openid-connect/auth";
const TOKEN_PATH = "/realms/" + REALM + "/protocol/openid-connect/token";
const USER_PASSWORD = readFileSync(join(OUT_DIR, "kc-user-password"), "utf8").trim();
const ADMIN_PASSWORD = readFileSync(join(OUT_DIR, "kc-admin-password"), "utf8").trim();
const USER_DATA = mkdtempSync(join(tmpdir(), "smde-desktop-e2e-"));
const STORE_FILE = join(USER_DATA, "auth-store.bin");

function requireEnv(name) {
  const value = process.env[name];
  if (!value) throw new Error("set " + name);
  return value;
}

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

function kcadm(...args) {
  return execFileSync("docker", ["exec", KC_CONTAINER, "/opt/keycloak/bin/kcadm.sh", ...args], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

function loginAdmin() {
  kcadm("config", "credentials", "--server", "http://localhost:8080", "--realm", "master", "--user", "admin", "--password", ADMIN_PASSWORD);
}

function offlineSessionCount() {
  loginAdmin();
  const [client] = JSON.parse(kcadm("get", "clients", "-r", REALM, "-q", "clientId=" + CLIENT_ID, "--fields", "id"));
  return JSON.parse(kcadm("get", "clients/" + client.id + "/offline-session-count", "-r", REALM)).count;
}

// a clean slate: offline tokens left by an earlier run would make the counts below meaningless
function revokeOfflineSessions() {
  loginAdmin();
  const [user] = JSON.parse(kcadm("get", "users", "-r", REALM, "-q", "username=" + TEST_USER, "--fields", "id"));
  try {
    kcadm("delete", "users/" + user.id + "/consents/" + CLIENT_ID, "-r", REALM);
  } catch {
    // 404: nothing to revoke
  }
  assert(offlineSessionCount() === 0, "offline sessions from an earlier run are still alive");
}

async function shoot(page, label) {
  if (!SHOTS || page.isClosed()) return;
  mkdirSync(SHOT_DIR, { recursive: true });
  await page.screenshot({ path: join(SHOT_DIR, label + ".png") });
}

async function setWindowSize(app, width, height) {
  await app.evaluate(({ BrowserWindow }, size) => BrowserWindow.getAllWindows()[0]?.setContentSize(size.width, size.height), { width, height });
}

// the store must hold ciphertext only: no JWT, no token field names, no user name
function checkStoreFile(expectEntries) {
  if (!expectEntries) {
    if (!existsSync(STORE_FILE)) return "absent";
  }
  assert(existsSync(STORE_FILE), "the encrypted store file was not written: " + STORE_FILE);
  const text = readFileSync(STORE_FILE).toString("latin1");
  for (const needle of ["eyJ", "refresh_token", "access_token", "id_token", TEST_USER]) {
    assert(!text.includes(needle), "the store file holds plaintext: " + needle);
  }
  return readFileSync(STORE_FILE).length + " bytes";
}

async function launchApp(extraEnv = {}) {
  const app = await electron.launch({
    executablePath: ELECTRON_BIN,
    // --use-mock-keychain: macOS would otherwise ask for the login keychain; Windows uses DPAPI without a prompt
    args: [DESKTOP_DIR, "--use-mock-keychain"],
    env: { ...process.env, SMDE_SERVER_URL: APP_ORIGIN, SMDE_DESKTOP_USER_DATA: USER_DATA, ...extraEnv },
    timeout: TIMEOUT_MS,
  });
  const child = app.process(); // kept now: Playwright forgets it once the app is closed
  launched.push({ app, child });
  const requests = [];
  const paths = [];
  for (const stream of [app.process().stdout, app.process().stderr]) stream?.on("data", (chunk) => mainLog.push(String(chunk)));
  app.context().on("request", (request) => requests.push({ url: request.url(), post: request.postData() ?? "" }));
  const page = await app.firstWindow();
  page.setDefaultTimeout(TIMEOUT_MS);
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) paths.push(frame.url());
  });
  return { app, page, requests, paths };
}

async function signInOnKeycloak(page) {
  await page.waitForURL((url) => url.href.startsWith(KC_URL + AUTH_PATH));
  assert((await page.evaluate(() => typeof window.smdeDesktop)) === "undefined", "the bridge is visible on the Keycloak page");
  await page.locator("#username").fill(TEST_USER);
  await page.locator("#password").fill(USER_PASSWORD);
  await shoot(page, "app-2-keycloak-form");
  await page.locator("#kc-login").click();
  await page.waitForURL((url) => url.href.startsWith(APP_ORIGIN) && !url.pathname.startsWith("/login"));
  await page.getByTestId("new-doc-open").waitFor();
}

function findAuthRequest(requests) {
  const found = requests.map((request) => new URL(request.url)).find((url) => url.href.startsWith(KC_URL + AUTH_PATH));
  assert(found, "no authorization request was seen");
  return found.searchParams;
}

function hasRefreshGrant(requests) {
  return requests.some((request) => request.url.startsWith(KC_URL + TOKEN_PATH) && /grant_type=refresh_token/.test(request.post));
}

async function signOutFromMenu(app) {
  await app.evaluate(({ Menu }) => {
    const item = Menu.getApplicationMenu()?.getMenuItemById("sign-out");
    if (!item || !item.visible) throw new Error("no visible sign-out menu item");
    item.click();
  });
}

const results = [];
const launched = []; // every app started here, closed in main's finally so a failed check cannot leave a window behind
const mainLog = []; // the app's own log lines (class names and statuses only, never tokens) — printed when a check fails
function ok(label, detail = "") {
  results.push(label);
  console.log("ok " + results.length + " " + label + (detail ? " — " + detail : ""));
}

async function runFirstLogin() {
  const first = await launchApp();
  await first.page.getByTestId("login-keycloak").waitFor();
  await setWindowSize(first.app, 1600, 1000);
  await shoot(first.page, "app-1-login-card-1600");
  await setWindowSize(first.app, 1080, 760);
  await shoot(first.page, "app-1-login-card-1080");
  await setWindowSize(first.app, 1600, 1000);
  await first.page.getByTestId("login-keycloak").click();
  await signInOnKeycloak(first.page);
  const loggedInAt = Date.now();
  const params = findAuthRequest(first.requests);
  assert((params.get("scope") ?? "").split(" ").includes("offline_access"), "the app did not ask for offline_access: " + params.get("scope"));
  assert(params.get("code_challenge") && params.get("code_challenge_method") === "S256", "the app login has no PKCE challenge");
  const context = await first.page.evaluate(() => ({ secure: window.isSecureContext, subtle: Boolean(globalThis.crypto?.subtle), bridge: typeof window.smdeDesktop, session: Object.keys(sessionStorage).filter((key) => key.startsWith("oidc.user:")).length }));
  assert(context.secure && context.subtle, "the server page is not a secure context in the app: " + JSON.stringify(context));
  assert(context.bridge === "object", "the bridge is missing on the server page");
  assert(context.session === 0, "the app also kept the user in sessionStorage");
  await shoot(first.page, "app-3-documents-1600");
  await setWindowSize(first.app, 1080, 760);
  await shoot(first.page, "app-3-documents-1080");
  const store = checkStoreFile(true);
  const sessions = offlineSessionCount();
  assert(sessions === 1, "Keycloak should hold one offline session after the app login, found " + sessions);
  await first.app.close();
  ok("first login in the app window", "PKCE S256, scope offline_access, secure context, store " + store + ", 1 offline session");
  return loggedInAt;
}

async function runBrowserPath() {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  const context = await browser.newContext({ viewport: { width: 1600, height: 1000 } });
  context.setDefaultTimeout(TIMEOUT_MS);
  const requests = [];
  context.on("request", (request) => requests.push({ url: request.url(), post: request.postData() ?? "" }));
  const page = await context.newPage();
  const paths = [];
  page.on("framenavigated", (frame) => {
    if (frame === page.mainFrame()) paths.push(frame.url());
  });
  await page.goto(APP_ORIGIN + "/");
  await page.getByTestId("login-keycloak").click();
  await page.waitForURL((url) => url.href.startsWith(KC_URL + AUTH_PATH));
  await page.locator("#username").fill(TEST_USER);
  await page.locator("#password").fill(USER_PASSWORD);
  await page.locator("#kc-login").click();
  await page.getByTestId("new-doc-open").waitFor();
  const loggedInAt = Date.now();
  const params = findAuthRequest(requests);
  assert(!(params.get("scope") ?? "").includes("offline_access"), "the browser asked for offline_access");
  const seen = await page.evaluate(() => ({ bridge: typeof window.smdeDesktop, session: Object.keys(sessionStorage).filter((key) => key.startsWith("oidc.user:")).length }));
  assert(seen.bridge === "undefined" && seen.session === 1, "the browser path changed: " + JSON.stringify(seen));
  const other = await context.newPage();
  await other.goto(APP_ORIGIN + "/");
  await other.getByTestId("login-keycloak").waitFor();
  await other.close();
  ok("browser path unchanged", "no offline_access, user in sessionStorage, a new tab asks to sign in");
  // W6 generic part: leave the page (no renew timer runs), come back after the access token expired, the stored refresh token renews once
  await page.goto("about:blank");
  await sleep(ACCESS_TOKEN_MS + 5_000);
  const before = requests.length;
  const pathsBefore = paths.length;
  await page.goto(APP_ORIGIN + "/");
  await page.getByTestId("new-doc-open").waitFor();
  assert(hasRefreshGrant(requests.slice(before)), "coming back did not renew with the refresh token");
  assert(!paths.slice(pathsBefore).some((url) => url.startsWith(APP_ORIGIN) && new URL(url).pathname.startsWith("/login")), "the login card showed before the renew");
  await page.goto("about:blank");
  ok("browser: back after the access token expired renews without the login card");
  return { browser, page, loggedInAt };
}

// after the browser SSO session ended the refresh token is dead: one login card, without the failed-sign-in line
async function runBrowserAfterSso(state) {
  try {
    const waitMs = state.loggedInAt + SSO_MAX_MS + 10_000 - Date.now();
    if (waitMs > 0) await sleep(waitMs);
    await state.page.goto(APP_ORIGIN + "/");
    await state.page.getByTestId("login-card").waitFor();
    await state.page.getByTestId("login-keycloak").waitFor();
    await sleep(1_000);
    assert((await state.page.getByTestId("login-error").count()) === 0, "the login card shows the failed-sign-in line after a dead stored session");
    const left = await state.page.evaluate(() => Object.keys(sessionStorage).filter((key) => key.startsWith("oidc.user:")).length);
    assert(left === 0, "the dead stored user was not removed");
    ok("browser: a dead stored session shows the login card once, without an error line");
  } finally {
    await state.browser.close();
  }
}

async function runRelaunch(loggedInAt) {
  const waitMs = loggedInAt + SSO_MAX_MS + 10_000 - Date.now();
  if (waitMs > 0) {
    console.log("  waiting " + Math.round(waitMs / 1000) + " s for the SSO session to end");
    await sleep(waitMs);
  }
  const second = await launchApp();
  await second.page.getByTestId("new-doc-open").waitFor();
  assert(hasRefreshGrant(second.requests), "the relaunch did not use the stored refresh (offline) token");
  assert(!second.paths.some((url) => new URL(url).pathname.startsWith("/login")), "the login card showed before the renew: " + second.paths.join(" "));
  assert(!second.requests.some((request) => request.url.startsWith(KC_URL + AUTH_PATH)), "the relaunch went to the Keycloak login");
  checkStoreFile(true);
  ok("relaunch after the SSO session ended opens the documents without signing in");
  return second;
}

async function runSignOut(second) {
  await signOutFromMenu(second.app);
  await second.page.getByTestId("login-keycloak").waitFor();
  const stored = checkStoreFile(false);
  assert(offlineSessionCount() === 0, "the offline session is still alive after sign-out");
  // sign in again (a live SSO session now), then sign out at once: the next login must show the form again (cookies cleared)
  await second.page.getByTestId("login-keycloak").click();
  await signInOnKeycloak(second.page);
  await signOutFromMenu(second.app);
  await second.page.getByTestId("login-keycloak").waitFor();
  await second.page.getByTestId("login-keycloak").click();
  await second.page.waitForURL((url) => url.href.startsWith(KC_URL + AUTH_PATH));
  await second.page.locator("#username").waitFor();
  assert(offlineSessionCount() === 0, "an offline session is left after the second sign-out");
  await second.app.close();
  ok("sign-out revokes the offline token, empties the store and clears the Keycloak cookies", "store " + stored);
}

async function runLocalPages() {
  const offline = await launchApp({ SMDE_SERVER_URL: "http://127.0.0.1:9" });
  await offline.page.waitForURL((url) => url.protocol === "file:");
  await setWindowSize(offline.app, 1080, 760);
  await shoot(offline.page, "app-5-offline-1080");
  await offline.app.close();
  ok("an unreachable server shows the local offline page");
}

async function main() {
  console.log("user data " + USER_DATA);
  try {
    revokeOfflineSessions();
    const loggedInAt = await runFirstLogin();
    const browserState = await runBrowserPath();
    const second = await runRelaunch(loggedInAt);
    await runSignOut(second);
    await runLocalPages();
    await runBrowserAfterSso(browserState);
    console.log("all " + results.length + " checks passed");
  } catch (error) {
    console.log("FAIL after " + results.length + " checks: " + (error instanceof Error ? error.message : String(error)));
    console.log("app log tail:\n" + mainLog.join("").split("\n").slice(-40).join("\n"));
    process.exitCode = 1;
  } finally {
    for (const { app, child } of launched) {
      if (child.exitCode !== null || child.signalCode !== null) continue;
      await Promise.race([app.close(), sleep(10_000)]).catch(() => undefined);
      if (child.exitCode === null && child.signalCode === null) child.kill();
    }
    rmSync(USER_DATA, { recursive: true, force: true });
  }
}

await main();
