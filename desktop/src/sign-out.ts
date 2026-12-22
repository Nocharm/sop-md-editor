// Sign-out of the app menu (W13): find the stored oidc-client-ts user and revoke its refresh token at Keycloak (RFC 7009) — main then clears the store and the Keycloak cookies whatever the answer. Pure: no electron import (main hands in net.fetch).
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
const REVOKE_TIMEOUT_MS = 5000; // ms for discovery and revocation together — sign-out goes on without an answer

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

export function findStoredOidcUser(entries: ReadonlyArray<readonly [string, string]>): StoredOidcUser | null {
  for (const [key, value] of entries) {
    if (!key.startsWith(USER_KEY_PREFIX)) continue;
    const rest = key.slice(USER_KEY_PREFIX.length);
    const split = rest.lastIndexOf(":"); // the authority has colons of its own (scheme, port); the client id has none
    const authority = rest.slice(0, split);
    const clientId = rest.slice(split + 1);
    // A "/" after the last colon means the key had no client part and the split fell on the port
    if (split <= 0 || clientId === "" || clientId.includes("/") || parseHttpUrl(authority) === null) continue;
    return { authority, clientId, refreshToken: readRefreshToken(value) };
  }
  return null;
}

/** Where oidc-client-ts reads the metadata of an authority */
function buildDiscoveryUrl(authority: string): string {
  return `${authority.endsWith("/") ? authority : `${authority}/`}.well-known/openid-configuration`;
}

function readRevocationEndpoint(body: unknown): string | null {
  if (typeof body !== "object" || body === null || !("revocation_endpoint" in body) || typeof body.revocation_endpoint !== "string") return null;
  return parseHttpUrl(body.revocation_endpoint) === null ? null : body.revocation_endpoint;
}

export async function revokeRefreshToken(user: StoredOidcUser, fetchFn: FetchLike, timeoutMs = REVOKE_TIMEOUT_MS): Promise<RevokeResult> {
  if (user.refreshToken === null) return "skipped";
  const signal = AbortSignal.timeout(timeoutMs);
  try {
    const discovery = await fetchFn(buildDiscoveryUrl(user.authority), { signal, redirect: "error", cache: "no-store" });
    if (!discovery.ok) {
      console.warn("token revocation failed", { step: "discovery", status: discovery.status });
      return "failed";
    }
    const endpoint = readRevocationEndpoint(await discovery.json());
    if (endpoint === null) {
      console.warn("token revocation failed", { step: "discovery", error: "no revocation endpoint" });
      return "failed";
    }
    const answer = await fetchFn(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ token: user.refreshToken, token_type_hint: "refresh_token", client_id: user.clientId }).toString(),
      signal,
      redirect: "error", // a redirected POST would carry the token to wherever it points
      cache: "no-store",
    });
    if (!answer.ok) {
      console.warn("token revocation failed", { step: "revocation", status: answer.status });
      return "failed";
    }
    return "revoked";
  } catch (error) {
    console.warn("token revocation failed", { error: readErrorName(error) });
    return "failed";
  }
}
