// sign-out 시험 — 저장된 oidc 사용자를 모두 찾고(키를 마지막 : 로 가름) refresh 토큰을 모두 폐기(RFC 7009 — 함께 · 한 시간 안에): 주소 · 본문, 토큰이 없으면 skipped, 하나라도 실패하면 failed(발견 실패 · 5xx · 시간 넘김).
// 로그아웃 차례: 폐기 → 저장소 지우기 → 아는 Keycloak origin마다 쿠키(모르면 세션 쿠키 전부) — 쿠키는 앞 단계가 실패해도 지우고, 남은 것이 있으면 끝나지 않았다고 알린다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildCookieClears, findStoredOidcUsers, forgetStoredSignIn, revokeRefreshTokens, runSignOut, type CookieClear, type StoredOidcUser } from "../src/sign-out";

const AUTHORITY = "http://10.0.0.6:8080/realms/ai-portal";
const CLIENT_ID = "sop-md-editor-frontend";
const USER_KEY = `user:${AUTHORITY}:${CLIENT_ID}`;
const DISCOVERY_URL = `${AUTHORITY}/.well-known/openid-configuration`;
const REVOKE_URL = `${AUTHORITY}/protocol/openid-connect/revoke`;
const REFRESH = "offline-SECRET-token";
const USER: StoredOidcUser = { authority: AUTHORITY, clientId: CLIENT_ID, refreshToken: REFRESH };
const OTHER_AUTHORITY = "http://10.0.0.7:8080/realms/other";
const OTHER_DISCOVERY_URL = `${OTHER_AUTHORITY}/.well-known/openid-configuration`;
const OTHER_REVOKE_URL = `${OTHER_AUTHORITY}/protocol/openid-connect/revoke`;
const OTHER_USER: StoredOidcUser = { authority: OTHER_AUTHORITY, clientId: CLIENT_ID, refreshToken: "offline-SECRET-other" };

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

/** Keycloak for both realms: discovery names each realm's revocation endpoint, which answers with the given status */
function answerKeycloak(revocationStatus = 200, otherRevocationStatus = 200) {
  return (url: string) => {
    if (url === DISCOVERY_URL) return json(200, { issuer: AUTHORITY, revocation_endpoint: REVOKE_URL });
    if (url === OTHER_DISCOVERY_URL) return json(200, { issuer: OTHER_AUTHORITY, revocation_endpoint: OTHER_REVOKE_URL });
    if (url === REVOKE_URL) return new Response(null, { status: revocationStatus });
    if (url === OTHER_REVOKE_URL) return new Response(null, { status: otherRevocationStatus });
    return new Response(null, { status: 404 });
  };
}

function readPostedToken(call: FetchCall | undefined): string | null {
  return new URLSearchParams(String(call?.init.body)).get("token");
}

/** The store as sign-out sees it: its entries, and a clear that says whether the file is gone */
function createStore(entries: Array<[string, string]>, events: string[] = [], isCleared = true) {
  return {
    entries: vi.fn(async () => entries),
    clear: vi.fn(async () => {
      events.push("clear");
      return isCleared;
    }),
  };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("findStoredOidcUsers", () => {
  it("splits the key at its last colon — the authority has colons of its own", () => {
    expect(findStoredOidcUsers([[USER_KEY, storeUser({ refresh_token: REFRESH })]])).toEqual([USER]);
  });

  it("finds the user among other entries and reads a missing or broken token as null", () => {
    expect(findStoredOidcUsers([["oidc.state", "x"], [USER_KEY, storeUser({})]])).toEqual([{ ...USER, refreshToken: null }]);
    expect(findStoredOidcUsers([[USER_KEY, "{broken"]])).toEqual([{ ...USER, refreshToken: null }]);
    expect(findStoredOidcUsers([[USER_KEY, storeUser({ refresh_token: 5 })]])).toEqual([{ ...USER, refreshToken: null }]);
    expect(findStoredOidcUsers([[USER_KEY, storeUser({ refresh_token: "" })]])).toEqual([{ ...USER, refreshToken: null }]);
  });

  it("finds every stored user, not only the first", () => {
    const entries: Array<[string, string]> = [
      [USER_KEY, storeUser({ refresh_token: REFRESH })],
      ["oidc.state", "x"],
      [`user:${AUTHORITY}:other-client`, storeUser({})],
      [`user:${OTHER_AUTHORITY}:${CLIENT_ID}`, storeUser({ refresh_token: OTHER_USER.refreshToken })],
    ];
    expect(findStoredOidcUsers(entries)).toEqual([USER, { authority: AUTHORITY, clientId: "other-client", refreshToken: null }, OTHER_USER]);
  });

  it("finds nothing without a user key of the oidc-client-ts shape", () => {
    expect(findStoredOidcUsers([])).toEqual([]);
    expect(findStoredOidcUsers([["oidc.state", storeUser({ refresh_token: REFRESH })]])).toEqual([]);
    expect(findStoredOidcUsers([[`user:${AUTHORITY}`, "{}"]])).toEqual([]); // no client part: the last colon is the port's
    expect(findStoredOidcUsers([[`user:${AUTHORITY}:`, "{}"]])).toEqual([]);
    expect(findStoredOidcUsers([["user:not-a-url:client", "{}"]])).toEqual([]);
    expect(findStoredOidcUsers([["user:file:///C:/x:client", "{}"]])).toEqual([]);
  });
});

describe("revokeRefreshTokens", () => {
  it("skips, sending nothing, when no user has a refresh token", async () => {
    const { fetchFn } = createFetch(answerKeycloak());
    expect(await revokeRefreshTokens([], fetchFn)).toBe("skipped");
    expect(await revokeRefreshTokens([{ ...USER, refreshToken: null }], fetchFn)).toBe("skipped");
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("finds the revocation endpoint and posts the token there as a form", async () => {
    const { calls, fetchFn } = createFetch(answerKeycloak());
    expect(await revokeRefreshTokens([USER], fetchFn)).toBe("revoked");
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
    await revokeRefreshTokens([{ ...USER, authority: `${AUTHORITY}/` }], fetchFn);
    expect(calls[0]?.url).toBe(DISCOVERY_URL);
  });

  it("revokes every user that has a refresh token, all at once under one time budget", async () => {
    const events: string[] = [];
    const answer = answerKeycloak();
    const { calls, fetchFn } = createFetch(async (url) => {
      events.push(`start ${url}`);
      await new Promise((resolve) => setTimeout(resolve, 10));
      events.push(`end ${url}`);
      return answer(url);
    });
    expect(await revokeRefreshTokens([USER, { ...USER, clientId: "no-token", refreshToken: null }, OTHER_USER], fetchFn)).toBe("revoked");
    expect(calls.filter((call) => call.init.method === "POST").map(readPostedToken).sort()).toEqual([REFRESH, OTHER_USER.refreshToken].sort());
    // In parallel: the second discovery is asked before the first one has answered
    expect(events.indexOf(`start ${OTHER_DISCOVERY_URL}`)).toBeLessThan(events.indexOf(`end ${DISCOVERY_URL}`));
    expect(new Set(calls.map((call) => call.init.signal)).size).toBe(1);
  });

  it("fails when one of them fails, after trying them all", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { calls, fetchFn } = createFetch(answerKeycloak(200, 500));
    expect(await revokeRefreshTokens([USER, OTHER_USER], fetchFn)).toBe("failed");
    expect(calls.filter((call) => call.init.method === "POST").map((call) => call.url).sort()).toEqual([OTHER_REVOKE_URL, REVOKE_URL].sort());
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
      expect(await revokeRefreshTokens([USER], fetchFn)).toBe("failed");
      expect(calls).toHaveLength(1);
    }
  });

  it("fails when the revocation endpoint refuses or breaks", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    for (const status of [400, 401, 500, 503]) {
      const { fetchFn } = createFetch(answerKeycloak(status));
      expect(await revokeRefreshTokens([USER], fetchFn), String(status)).toBe("failed");
    }
  });

  it("fails when Keycloak does not answer in time, all users together", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { fetchFn } = createFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(init.signal?.reason));
        }),
    );
    const started = Date.now();
    expect(await revokeRefreshTokens([USER, OTHER_USER], fetchFn, 30)).toBe("failed");
    expect(Date.now() - started).toBeLessThan(2000);
  });

  it("logs status codes and class names, never the token", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    await revokeRefreshTokens([USER], createFetch(answerKeycloak(500)).fetchFn);
    await revokeRefreshTokens([USER], createFetch(() => Promise.reject(new TypeError(`bad ${REFRESH}`))).fetchFn);
    const logged = JSON.stringify(warn.mock.calls);
    expect(logged).toContain("500");
    expect(logged).toContain("TypeError");
    expect(logged).not.toContain("SECRET");
  });
});

describe("forgetStoredSignIn", () => {
  const ENTRIES: Array<[string, string]> = [
    [USER_KEY, storeUser({ refresh_token: REFRESH })],
    [`user:${OTHER_AUTHORITY}:${CLIENT_ID}`, storeUser({ refresh_token: OTHER_USER.refreshToken })],
  ];

  it("revokes every stored token, then clears the store", async () => {
    const events: string[] = [];
    const answer = answerKeycloak();
    const { fetchFn } = createFetch((url, init) => {
      if (init.method === "POST") events.push(`revoke ${readPostedToken({ url, init })}`);
      return answer(url);
    });
    const store = createStore(ENTRIES, events);
    expect(await forgetStoredSignIn(store, fetchFn)).toEqual({ users: [USER, OTHER_USER], revocation: "revoked", isCleared: true });
    expect(events.slice(0, 2).sort()).toEqual([`revoke ${REFRESH}`, `revoke ${OTHER_USER.refreshToken}`].sort());
    expect(events[2]).toBe("clear");
  });

  it("clears the store whatever Keycloak answers", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const store = createStore(ENTRIES);
    const result = await forgetStoredSignIn(store, createFetch(() => Promise.reject(new TypeError("fetch failed"))).fetchFn);
    expect(result.revocation).toBe("failed");
    expect(store.clear).toHaveBeenCalledTimes(1);
  });

  it("says when the store could not be cleared", async () => {
    const store = createStore([], [], false);
    expect(await forgetStoredSignIn(store, createFetch(answerKeycloak()).fetchFn)).toEqual({ users: [], revocation: "skipped", isCleared: false });
  });
});

describe("buildCookieClears", () => {
  it("clears the cookies of the Keycloak origin the server named and of each stored user's authority, once each", () => {
    expect(buildCookieClears("http://10.0.0.6:8080", [USER, OTHER_USER, { ...USER, clientId: "other-client" }])).toEqual([
      { origin: "http://10.0.0.6:8080", storages: ["cookies"] },
      { origin: "http://10.0.0.7:8080", storages: ["cookies"] },
    ]);
  });

  it("reads the Keycloak origin from the stored users when the server never named it", () => {
    expect(buildCookieClears(null, [OTHER_USER])).toEqual([{ origin: "http://10.0.0.7:8080", storages: ["cookies"] }]);
  });

  it("clears every cookie of the session when it knows no Keycloak origin — the session is this app's alone", () => {
    expect(buildCookieClears(null, [])).toEqual([{ storages: ["cookies"] }]);
  });
});

describe("runSignOut", () => {
  const noCache = async (): Promise<void> => undefined;

  const ENTRIES: Array<[string, string]> = [
    [USER_KEY, storeUser({ refresh_token: REFRESH })],
    [`user:${OTHER_AUTHORITY}:${CLIENT_ID}`, storeUser({ refresh_token: OTHER_USER.refreshToken })],
  ];

  function createCookieJar(failingOrigins: string[] = []) {
    const cleared: CookieClear[] = [];
    const clearStorageData = vi.fn(async (options: CookieClear) => {
      if (options.origin !== undefined && failingOrigins.includes(options.origin)) throw new TypeError("cookie store busy");
      cleared.push(options);
    });
    return { cleared, clearStorageData };
  }

  it("revokes every token, clears the store, then the cookies of every Keycloak origin it knows", async () => {
    const events: string[] = [];
    const answer = answerKeycloak();
    const { fetchFn } = createFetch((url, init) => {
      if (init.method === "POST") events.push("revoke");
      return answer(url);
    });
    const store = createStore(ENTRIES, events);
    const jar = createCookieJar();
    jar.clearStorageData.mockImplementation(async (options) => {
      events.push("cookies");
      jar.cleared.push(options);
    });
    expect(await runSignOut({ serverOrigin: null, clearCache: noCache,  store, fetchFn, authOrigin: "http://10.0.0.6:8080", clearStorageData: jar.clearStorageData })).toEqual({ revocation: "revoked", isComplete: true });
    expect(events).toEqual(["revoke", "revoke", "clear", "cookies", "cookies"]);
    expect(jar.cleared.map((options) => options.origin)).toEqual(["http://10.0.0.6:8080", "http://10.0.0.7:8080"]);
  });

  it("also clears the server origin's service workers, cache storage and the HTTP cache", async () => {
    const jar = createCookieJar();
    const clearCache = vi.fn(async () => undefined);
    const result = await runSignOut({ store: createStore(ENTRIES), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: "http://10.0.0.6:8080", serverOrigin: "http://10.0.0.5:3787", clearStorageData: jar.clearStorageData, clearCache });
    expect(jar.cleared).toContainEqual({ origin: "http://10.0.0.5:3787", storages: ["serviceworkers", "cachestorage"] });
    expect(clearCache).toHaveBeenCalledTimes(1);
    expect(result.isComplete).toBe(true);
  });

  it("says the sign-out did not finish when the server origin's service workers could not be cleared", async () => {
    const jar = createCookieJar(["http://10.0.0.5:3787"]);
    const result = await runSignOut({ store: createStore(ENTRIES), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: "http://10.0.0.6:8080", serverOrigin: "http://10.0.0.5:3787", clearStorageData: jar.clearStorageData, clearCache: async () => undefined });
    expect(result.isComplete).toBe(false);
  });

  it("clears the Keycloak cookies of the stored users when /api/auth/mode never answered", async () => {
    const jar = createCookieJar();
    await runSignOut({ serverOrigin: null, clearCache: noCache,  store: createStore(ENTRIES), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: null, clearStorageData: jar.clearStorageData });
    expect(jar.cleared).toEqual([
      { origin: "http://10.0.0.6:8080", storages: ["cookies"] },
      { origin: "http://10.0.0.7:8080", storages: ["cookies"] },
    ]);
  });

  it("clears every cookie when it knows no Keycloak origin at all", async () => {
    const jar = createCookieJar();
    expect(await runSignOut({ serverOrigin: null, clearCache: noCache,  store: createStore([]), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: null, clearStorageData: jar.clearStorageData })).toEqual({ revocation: "skipped", isComplete: true });
    expect(jar.cleared).toEqual([{ storages: ["cookies"] }]);
  });

  it("still clears the cookies when revocation and the store fail, and says sign-out is not complete", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const store = {
      entries: vi.fn(async (): Promise<Array<[string, string]>> => Promise.reject(new TypeError("refresh-SECRET unreadable"))),
      clear: vi.fn(async (): Promise<boolean> => Promise.reject(new TypeError("refresh-SECRET not cleared"))),
    };
    const jar = createCookieJar();
    expect(await runSignOut({ serverOrigin: null, clearCache: noCache,  store, fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: "http://10.0.0.6:8080", clearStorageData: jar.clearStorageData })).toEqual({ revocation: "failed", isComplete: false });
    expect(store.clear).toHaveBeenCalledTimes(1);
    expect(jar.cleared).toEqual([{ origin: "http://10.0.0.6:8080", storages: ["cookies"] }]);
    expect(JSON.stringify([...warn.mock.calls, ...error.mock.calls])).not.toContain("SECRET");
  });

  it("says sign-out is not complete when the store could not be cleared", async () => {
    const result = await runSignOut({ serverOrigin: null, clearCache: noCache,  store: createStore(ENTRIES, [], false), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: null, clearStorageData: createCookieJar().clearStorageData });
    expect(result).toEqual({ revocation: "revoked", isComplete: false });
  });

  it("goes on with the other origins when one cannot be cleared, and says sign-out is not complete", async () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => {});
    const jar = createCookieJar(["http://10.0.0.6:8080"]);
    const result = await runSignOut({ serverOrigin: null, clearCache: noCache,  store: createStore(ENTRIES), fetchFn: createFetch(answerKeycloak()).fetchFn, authOrigin: "http://10.0.0.6:8080", clearStorageData: jar.clearStorageData });
    expect(result.isComplete).toBe(false);
    expect(jar.cleared.map((options) => options.origin)).toEqual(["http://10.0.0.7:8080"]);
    const logged = JSON.stringify(error.mock.calls);
    expect(logged).toContain("TypeError");
    expect(logged).not.toContain("10.0.0");
  });
});
