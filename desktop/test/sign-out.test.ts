// sign-out 시험 — 저장된 oidc 사용자 찾기(키를 마지막 : 로 가름)와 refresh 토큰 폐기(RFC 7009): 주소 · 본문, 토큰이 없으면 skipped, 발견 실패 · 5xx · 시간 넘김은 failed.
import { afterEach, describe, expect, it, vi } from "vitest";

import { findStoredOidcUser, revokeRefreshToken, type StoredOidcUser } from "../src/sign-out";

const AUTHORITY = "http://10.0.0.6:8080/realms/ai-portal";
const CLIENT_ID = "sop-md-editor-frontend";
const USER_KEY = `user:${AUTHORITY}:${CLIENT_ID}`;
const DISCOVERY_URL = `${AUTHORITY}/.well-known/openid-configuration`;
const REVOKE_URL = `${AUTHORITY}/protocol/openid-connect/revoke`;
const REFRESH = "offline-SECRET-token";
const USER: StoredOidcUser = { authority: AUTHORITY, clientId: CLIENT_ID, refreshToken: REFRESH };

function storeUser(fields: Record<string, unknown>): string {
  return JSON.stringify({ access_token: "access-SECRET", token_type: "Bearer", profile: { sub: "u1" }, ...fields });
}

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

interface FetchCall {
  url: string;
  init: RequestInit;
}

function createFetch(answer: (url: string, init: RequestInit) => Response | Promise<Response>) {
  const calls: FetchCall[] = [];
  const fetchFn = vi.fn(async (url: string, init: RequestInit) => {
    calls.push({ url, init });
    return answer(url, init);
  });
  return { calls, fetchFn };
}

function answerKeycloak(revocationStatus = 200) {
  return (url: string) => {
    if (url === DISCOVERY_URL) return json(200, { issuer: AUTHORITY, revocation_endpoint: REVOKE_URL });
    if (url === REVOKE_URL) return new Response(null, { status: revocationStatus });
    return new Response(null, { status: 404 });
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("findStoredOidcUser", () => {
  it("splits the key at its last colon — the authority has colons of its own", () => {
    expect(findStoredOidcUser([[USER_KEY, storeUser({ refresh_token: REFRESH })]])).toEqual(USER);
  });

  it("finds the user among other entries and reads a missing or broken token as null", () => {
    expect(findStoredOidcUser([["oidc.state", "x"], [USER_KEY, storeUser({})]])).toEqual({ ...USER, refreshToken: null });
    expect(findStoredOidcUser([[USER_KEY, "{broken"]])).toEqual({ ...USER, refreshToken: null });
    expect(findStoredOidcUser([[USER_KEY, storeUser({ refresh_token: 5 })]])).toEqual({ ...USER, refreshToken: null });
    expect(findStoredOidcUser([[USER_KEY, storeUser({ refresh_token: "" })]])).toEqual({ ...USER, refreshToken: null });
  });

  it("finds nothing without a user key of the oidc-client-ts shape", () => {
    expect(findStoredOidcUser([])).toBeNull();
    expect(findStoredOidcUser([["oidc.state", storeUser({ refresh_token: REFRESH })]])).toBeNull();
    expect(findStoredOidcUser([[`user:${AUTHORITY}`, "{}"]])).toBeNull(); // no client part: the last colon is the port's
    expect(findStoredOidcUser([[`user:${AUTHORITY}:`, "{}"]])).toBeNull();
    expect(findStoredOidcUser([["user:not-a-url:client", "{}"]])).toBeNull();
    expect(findStoredOidcUser([["user:file:///C:/x:client", "{}"]])).toBeNull();
  });
});

describe("revokeRefreshToken", () => {
  it("skips, sending nothing, when there is no refresh token", async () => {
    const { fetchFn } = createFetch(answerKeycloak());
    expect(await revokeRefreshToken({ ...USER, refreshToken: null }, fetchFn)).toBe("skipped");
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("finds the revocation endpoint and posts the token there as a form", async () => {
    const { calls, fetchFn } = createFetch(answerKeycloak());
    expect(await revokeRefreshToken(USER, fetchFn)).toBe("revoked");
    expect(calls.map((call) => call.url)).toEqual([DISCOVERY_URL, REVOKE_URL]);
    const post = calls[1]?.init;
    expect(post?.method).toBe("POST");
    expect(new Headers(post?.headers).get("content-type")).toBe("application/x-www-form-urlencoded");
    expect(Object.fromEntries(new URLSearchParams(String(post?.body)))).toEqual({
      token: REFRESH,
      token_type_hint: "refresh_token",
      client_id: CLIENT_ID,
    });
    expect(post?.redirect).toBe("error"); // the token is not re-sent to wherever a redirect points
  });

  it("reads the discovery document under an authority written with a trailing slash too", async () => {
    const { calls, fetchFn } = createFetch(answerKeycloak());
    await revokeRefreshToken({ ...USER, authority: `${AUTHORITY}/` }, fetchFn);
    expect(calls[0]?.url).toBe(DISCOVERY_URL);
  });

  it("fails when the discovery document cannot be read or names no endpoint", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const answers: Array<() => Response | Promise<Response>> = [
      () => new Response(null, { status: 503 }),
      () => new Response(null, { status: 404 }),
      () => new Response("<html>", { status: 200 }),
      () => json(200, { issuer: AUTHORITY }),
      () => json(200, { revocation_endpoint: "javascript:alert(1)" }),
      () => Promise.reject(new TypeError("fetch failed")),
    ];
    for (const answer of answers) {
      const { calls, fetchFn } = createFetch(answer);
      expect(await revokeRefreshToken(USER, fetchFn)).toBe("failed");
      expect(calls).toHaveLength(1);
    }
  });

  it("fails when the revocation endpoint refuses or breaks", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const status of [400, 401, 500, 503]) {
      const { fetchFn } = createFetch(answerKeycloak(status));
      expect(await revokeRefreshToken(USER, fetchFn), String(status)).toBe("failed");
    }
  });

  it("fails when Keycloak does not answer in time", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { fetchFn } = createFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(init.signal?.reason));
        }),
    );
    const started = Date.now();
    expect(await revokeRefreshToken(USER, fetchFn, 30)).toBe("failed");
    expect(Date.now() - started).toBeLessThan(2000);
  });

  it("logs status codes and class names, never the token", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    await revokeRefreshToken(USER, createFetch(answerKeycloak(500)).fetchFn);
    await revokeRefreshToken(USER, createFetch(() => Promise.reject(new TypeError(`bad ${REFRESH}`))).fetchFn);
    const logged = JSON.stringify(warn.mock.calls);
    expect(logged).toContain("500");
    expect(logged).toContain("TypeError");
    expect(logged).not.toContain("SECRET");
  });
});
