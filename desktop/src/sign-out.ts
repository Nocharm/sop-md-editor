// Sign-out of the app menu (W13): find every stored oidc-client-ts user and revoke their refresh tokens at Keycloak (RFC 7009), clear the store whatever the answer, then the Keycloak cookies — and say when the PC may still keep the sign-in. Pure: no electron import (main hands in net.fetch, the store and session.clearStorageData).
import { readErrorName } from "./error-name";
import { parseHttpUrl } from "./navigation";

export interface StoredOidcUser {
  authority: string;
  clientId: string;
  refreshToken: string | null;
}

export type RevokeResult = "revoked" | "skipped" | "failed";

export type FetchLike = (url: string, init: RequestInit) => Promise<Response>;

const USER_KEY_PREFIX = "user:"; // oidc-client-ts keeps the user under user:<authority>:<client_id> in a custom userStore
const REVOKE_TIMEOUT_MS = 5000; // ms for discovery and revocation of all users together — sign-out goes on without an answer

function readRefreshToken(value: string): string | null {
  let user: unknown;
  try {
    user = JSON.parse(value);
  } catch (error) {
    console.warn("stored user unreadable", { error: readErrorName(error) });
    return null;
  }
  if (typeof user !== "object" || user === null || !("refresh_token" in user)) return null;
  return typeof user.refresh_token === "string" && user.refresh_token !== "" ? user.refresh_token : null;
}

/** One user per user:<authority>:<client_id> key — a store can hold several (another client, another realm), and each one's token must go */
export function findStoredOidcUsers(entries: ReadonlyArray<readonly [string, string]>): StoredOidcUser[] {
  const users: StoredOidcUser[] = [];
  for (const [key, value] of entries) {
    if (!key.startsWith(USER_KEY_PREFIX)) continue;
    const rest = key.slice(USER_KEY_PREFIX.length);
    const split = rest.lastIndexOf(":"); // the authority has colons of its own (scheme, port); the client id has none
    const authority = rest.slice(0, split);
    const clientId = rest.slice(split + 1);
    // A "/" after the last colon means the key had no client part and the split fell on the port
    if (split <= 0 || clientId === "" || clientId.includes("/") || parseHttpUrl(authority) === null) continue;
    users.push({ authority, clientId, refreshToken: readRefreshToken(value) });
  }
  return users;
}

/** Where oidc-client-ts reads the metadata of an authority */
function buildDiscoveryUrl(authority: string): string {
  return `${authority.endsWith("/") ? authority : `${authority}/`}.well-known/openid-configuration`;
}

function readRevocationEndpoint(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("revocation_endpoint" in body) || typeof body.revocation_endpoint !== "string") return null;
  return parseHttpUrl(body.revocation_endpoint) === null ? null : body.revocation_endpoint;
}

/** true when Keycloak took the token back; every failure is logged by step and status or class name only */
async function revokeOne(user: StoredOidcUser, refreshToken: string, fetchFn: FetchLike, signal: AbortSignal): Promise<boolean> {
  try {
    const discovery = await fetchFn(buildDiscoveryUrl(user.authority), { signal, redirect: "error", cache: "no-store" });
    if (!discovery.ok) {
      console.warn("token revocation failed", { step: "discovery", status: discovery.status });
      return false;
    }
    const endpoint = readRevocationEndpoint(await discovery.json());
    if (endpoint === null) {
      console.warn("token revocation failed", { step: "discovery", error: "no revocation endpoint" });
      return false;
    }
    const answer = await fetchFn(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ token: refreshToken, token_type_hint: "refresh_token", client_id: user.clientId }).toString(),
      signal,
      redirect: "error", // a redirected POST would carry the token to wherever it points
      cache: "no-store",
    });
    if (!answer.ok) {
      console.warn("token revocation failed", { step: "revocation", status: answer.status });
      return false;
    }
    return true;
  } catch (error) {
    console.warn("token revocation failed", { error: readErrorName(error) });
    return false;
  }
}

/** Every user with a refresh token at once, under one time budget: revoked only when all of them were, skipped when none had a token */
export async function revokeRefreshTokens(users: readonly StoredOidcUser[], fetchFn: FetchLike, timeoutMs = REVOKE_TIMEOUT_MS): Promise<RevokeResult> {
  const revocable = users.flatMap((user) => (user.refreshToken === null ? [] : [{ user, refreshToken: user.refreshToken }]));
  if (revocable.length === 0) return "skipped";
  const signal = AbortSignal.timeout(timeoutMs); // shared — a slow realm must not stretch sign-out past the budget
  const answers = await Promise.all(revocable.map(({ user, refreshToken }) => revokeOne(user, refreshToken, fetchFn, signal)));
  return answers.every(Boolean) ? "revoked" : "failed";
}

/** The store as sign-out sees it — auth-store's AuthStore fits */
export interface SignInStore {
  entries(): Promise<Array<[string, string]>>;
  /** false when the file may still hold the sign-in */
  clear(): Promise<boolean>;
}

export interface ForgottenSignIn {
  /** The users that were stored — sign-out clears the cookies of their Keycloak origins too */
  users: StoredOidcUser[];
  revocation: RevokeResult;
  /** false when the file may still hold the sign-in */
  isCleared: boolean;
}

/** Revoke every stored refresh token, then clear the store whatever Keycloak answered — sign-out and a new server address share this path. Never throws */
export async function forgetStoredSignIn(store: SignInStore, fetchFn: FetchLike, timeoutMs = REVOKE_TIMEOUT_MS): Promise<ForgottenSignIn> {
  let users: StoredOidcUser[] = [];
  let revocation: RevokeResult = "failed";
  try {
    users = findStoredOidcUsers(await store.entries());
    revocation = await revokeRefreshTokens(users, fetchFn, timeoutMs);
  } catch (error) {
    console.warn("token revocation failed", { error: readErrorName(error) });
  }
  // The PC side is cleared whatever Keycloak answered — a shared PC must not keep a 30-day token
  let isCleared = false;
  try {
    isCleared = await store.clear();
  } catch (error) {
    console.error("auth store: not cleared", { error: readErrorName(error) });
  }
  return { users, revocation, isCleared };
}

/** One session.clearStorageData call of sign-out: the cookies of one origin (of every origin when origin is absent), or the server origin's service workers and cache storage */
export interface CookieClear {
  origin?: string;
  storages: ["cookies"] | ["serviceworkers", "cachestorage"];
}

/** W7: the web app registers no service worker, but one planted on the plain-HTTP LAN would outlive the sign-out and read the next sign-in through the bridge */
function buildServerClears(serverOrigin: string | null): CookieClear[] {
  return serverOrigin === null ? [] : [{ origin: serverOrigin, storages: ["serviceworkers", "cachestorage"] }];
}

/** The cookies of every Keycloak origin sign-out knows of — the one /api/auth/mode named and each stored user's authority — or, knowing none, all of them: the default session is this app's alone */
export function buildCookieClears(authOrigin: string | null, users: readonly StoredOidcUser[]): CookieClear[] {
  const origins = new Set<string>();
  if (authOrigin !== null) origins.add(authOrigin);
  for (const user of users) {
    const url = parseHttpUrl(user.authority);
    if (url !== null) origins.add(url.origin);
  }
  if (origins.size === 0) return [{ storages: ["cookies"] }];
  return [...origins].map((origin) => ({ origin, storages: ["cookies"] }));
}

export interface SignOutDeps {
  store: SignInStore;
  fetchFn: FetchLike;
  /** The Keycloak origin /api/auth/mode named — null when that answer never came */
  authOrigin: string | null;
  /** The server this app opens — its service workers and cache storage are cleared too */
  serverOrigin: string | null;
  clearStorageData(options: CookieClear): Promise<void>;
  /** The session's HTTP cache — a poisoned cached file must not outlive the sign-out either */
  clearCache(): Promise<void>;
  timeoutMs?: number;
}

export interface SignOutResult {
  revocation: RevokeResult;
  /** false when this PC may still keep the sign-in (the store's file or a Keycloak cookie) — the person is told */
  isComplete: boolean;
}

/** Each clear in its own try: one origin that fails must not keep the others' session cookies */
async function clearCookies(clearStorageData: SignOutDeps["clearStorageData"], clears: readonly CookieClear[]): Promise<boolean> {
  let isCleared = true;
  for (const options of clears) {
    try {
      await clearStorageData(options);
    } catch (error) {
      console.error("sign-out: storage not cleared", { storages: options.storages.join(","), error: readErrorName(error) }); // not the origin: addresses stay out of the log
      isCleared = false;
    }
  }
  return isCleared;
}

/** W13 in order — revoke, clear the store, clear the Keycloak cookies. The cookies are a step of their own: a failed revocation or store must not leave the Keycloak session behind. Never throws */
export async function runSignOut(deps: SignOutDeps): Promise<SignOutResult> {
  const forgotten = await forgetStoredSignIn(deps.store, deps.fetchFn, deps.timeoutMs);
  const areCookiesCleared = await clearCookies(deps.clearStorageData, [...buildCookieClears(deps.authOrigin, forgotten.users), ...buildServerClears(deps.serverOrigin)]);
  try {
    await deps.clearCache();
  } catch (error) {
    console.warn("sign-out: cache not cleared", { error: readErrorName(error) }); // the sign-in is not in it — not a reason to warn the person
  }
  return { revocation: forgotten.revocation, isComplete: forgotten.isCleared && areCookiesCleared };
}
