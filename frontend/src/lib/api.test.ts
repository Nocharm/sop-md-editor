// api 단위 시험 — apiFetch의 인증 헤더 · 오류 본문 해석 · 204 · Blob 이름 · describeApiError를 fetch 스텁으로 확인한다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch, apiFetchBlob, describeApiError, setTokenRenewer, setTokenSource } from "./api";
import { MESSAGES } from "./i18n-messages";

function mockFetch(status: number, body?: unknown, headers: Record<string, string> = {}) {
  const fetchMock = vi.fn<typeof fetch>(async () =>
    status === 204
      ? new Response(null, { status })
      : new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function lastRequest(fetchMock: ReturnType<typeof mockFetch>): { url: string; headers: Headers } {
  const call = fetchMock.mock.calls.at(-1);
  if (!call) throw new Error("fetch was not called");
  return { url: String(call[0]), headers: new Headers(call[1]?.headers) };
}

const translate = (key: string, args?: Record<string, string | number>) => {
  const text = MESSAGES.en[key];
  if (text === undefined) return key;
  return Object.entries(args ?? {}).reduce((acc, [name, value]) => acc.replaceAll(`{${name}}`, String(value)), text);
};

beforeEach(() => {
  window.localStorage.clear();
  setTokenSource(null);
  setTokenRenewer(null);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("apiFetch", () => {
  it("sends the dev user and reads rule codes", async () => {
    const fetchMock = mockFetch(409, { detail: { code: "version_conflict", current_version: 2 } });
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 409, code: "version_conflict", context: { current_version: 2 } });
    expect(lastRequest(fetchMock).headers.get("X-Dev-User")).toBe("dev.admin");
  });

  it("returns undefined for 204", async () => {
    mockFetch(204);
    await expect(apiFetch("/api/x", { method: "DELETE" })).resolves.toBeUndefined();
  });

  it("returns parsed JSON and sets a JSON content type only for string bodies", async () => {
    const fetchMock = mockFetch(200, { ok: true });
    await expect(apiFetch<{ ok: boolean }>("/api/x", { method: "POST", body: JSON.stringify({ a: 1 }) })).resolves.toEqual({ ok: true });
    expect(lastRequest(fetchMock).headers.get("Content-Type")).toBe("application/json");
    await apiFetch("/api/x", { method: "POST", body: new FormData() });
    expect(lastRequest(fetchMock).headers.get("Content-Type")).toBeNull();
  });

  it("uses the token source when set", async () => {
    const fetchMock = mockFetch(200, {});
    setTokenSource(async () => "tok-1");
    await apiFetch("/api/x");
    const { headers } = lastRequest(fetchMock);
    expect(headers.get("Authorization")).toBe("Bearer tok-1");
    expect(headers.get("X-Dev-User")).toBeNull();
  });

  it("sends no dev header when a token source answers null", async () => {
    const fetchMock = mockFetch(200, {});
    setTokenSource(async () => null);
    await apiFetch("/api/x");
    const { headers } = lastRequest(fetchMock);
    expect(headers.get("Authorization")).toBeNull();
    expect(headers.get("X-Dev-User")).toBeNull();
  });

  it("reads a string detail as no code", async () => {
    mockFetch(403, { detail: "Not authenticated" });
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 403, code: null, context: {} });
  });

  it("reads a 422 validation array as no code", async () => {
    mockFetch(422, { detail: [{ type: "missing", loc: ["body", "title"], msg: "Field required" }] });
    const error = await apiFetch("/api/x").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 422, code: null });
    expect((error as ApiError).message).toContain("Field required");
  });

  it("turns a network failure into status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 0, code: null });
  });

  it("does not wrap an abort", async () => {
    const abort = new DOMException("aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abort));
    await expect(apiFetch("/api/x")).rejects.toBe(abort);
  });
});

describe("apiFetch headers", () => {
  it("keeps the caller's headers whatever shape they come in, without a duplicate content type", async () => {
    const fetchMock = mockFetch(200, {});
    await apiFetch("/api/x", { method: "POST", body: "{}", headers: new Headers({ "content-type": "text/plain", "X-Trace": "1" }) });
    let { headers } = lastRequest(fetchMock);
    expect(headers.get("Content-Type")).toBe("text/plain");
    expect(headers.get("X-Trace")).toBe("1");
    expect(headers.get("X-Dev-User")).toBe("dev.admin");

    await apiFetch("/api/x", { method: "POST", body: "{}", headers: [["x-trace", "2"], ["content-type", "application/merge-patch+json"]] });
    ({ headers } = lastRequest(fetchMock));
    expect(headers.get("X-Trace")).toBe("2");
    expect(headers.get("Content-Type")).toBe("application/merge-patch+json");
  });

  it("does not overwrite a dev user the caller set", async () => {
    const fetchMock = mockFetch(200, {});
    await apiFetch("/api/x", { headers: { "X-Dev-User": "qa.member" } });
    expect(lastRequest(fetchMock).headers.get("X-Dev-User")).toBe("qa.member");
  });
});

describe("apiFetch 401 renewal", () => {
  // 호출 차례마다 다른 상태를 주는 fetch — Response 본문은 한 번만 읽히므로 매번 새로 만든다
  function mockFetchSequence(statuses: number[]) {
    let call = 0;
    const fetchMock = vi.fn<typeof fetch>(async () => {
      const status = statuses[Math.min(call, statuses.length - 1)];
      call += 1;
      return new Response(JSON.stringify({ ok: status === 200 }), { status });
    });
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("renews silently on 401 and retries once with the new token", async () => {
    const fetchMock = mockFetchSequence([401, 200]);
    setTokenSource(async () => "old");
    const renew = vi.fn(async () => "new");
    setTokenRenewer(renew);
    await expect(apiFetch("/api/x")).resolves.toEqual({ ok: true });
    expect(renew).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("Authorization")).toBe("Bearer old");
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get("Authorization")).toBe("Bearer new");
  });

  it("retries only once — a second 401 is the answer", async () => {
    const fetchMock = mockFetchSequence([401, 401, 200]);
    setTokenSource(async () => "old");
    setTokenRenewer(async () => "new");
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("gives the 401 when the renewal fails or returns no token", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    setTokenSource(async () => "old");
    for (const renewer of [async () => null, async () => Promise.reject(new Error("login_required"))]) {
      const fetchMock = mockFetchSequence([401, 200]);
      setTokenRenewer(renewer);
      await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 401 });
      expect(fetchMock).toHaveBeenCalledTimes(1);
    }
  });

  it("logs only the error name when the renewal throws — never the token", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    mockFetchSequence([401]);
    setTokenSource(async () => "secret-token");
    class ErrorResponse extends Error {
      override name = "ErrorResponse";
    }
    setTokenRenewer(async () => Promise.reject(new ErrorResponse("login_required secret-token")));
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 401 });
    expect(warn).toHaveBeenCalledTimes(1);
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("renew"), { error: "ErrorResponse" });
    expect(JSON.stringify(warn.mock.calls)).not.toContain("secret-token");
  });

  it("does not renew without a token source (dev mode) or on other statuses", async () => {
    const renew = vi.fn(async () => "new");
    setTokenRenewer(renew);
    const devFetch = mockFetchSequence([401, 200]);
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 401 });
    expect(devFetch).toHaveBeenCalledTimes(1);

    setTokenSource(async () => "old");
    mockFetchSequence([403, 200]);
    await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 403 });
    expect(renew).not.toHaveBeenCalled();
  });

  it("shares one renewal between requests that fail together", async () => {
    mockFetchSequence([401, 401, 200, 200]);
    setTokenSource(async () => "old");
    const renew = vi.fn(async () => "new");
    setTokenRenewer(renew);
    await Promise.all([apiFetch("/api/a"), apiFetch("/api/b")]);
    expect(renew).toHaveBeenCalledTimes(1);
  });

  it("also renews for file downloads", async () => {
    const fetchMock = mockFetchSequence([401, 200]);
    setTokenSource(async () => "old");
    setTokenRenewer(async () => "new");
    await apiFetchBlob("/api/x");
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe("apiFetchBlob", () => {
  it("reads the UTF-8 file name from Content-Disposition", async () => {
    mockFetch(200, "pdf", { "Content-Disposition": "attachment; filename=\"a.pdf\"; filename*=UTF-8''%EB%AC%B8%EC%84%9C.pdf" });
    const { blob, fileName } = await apiFetchBlob("/api/x");
    expect(fileName).toBe("문서.pdf");
    expect(blob.size).toBe(3);
  });

  it("falls back to the plain filename and then null", async () => {
    mockFetch(200, "x", { "Content-Disposition": "attachment; filename=\"plain.pdf\"" });
    expect((await apiFetchBlob("/api/x")).fileName).toBe("plain.pdf");
    mockFetch(200, "x");
    expect((await apiFetchBlob("/api/x")).fileName).toBeNull();
  });

  it("throws ApiError on failure", async () => {
    mockFetch(404, { detail: { code: "document_not_found" } });
    await expect(apiFetchBlob("/api/x")).rejects.toMatchObject({ status: 404, code: "document_not_found" });
  });
});

describe("describeApiError", () => {
  it("prefers the rule.<code> text and fills context", () => {
    const error = new ApiError(409, "version_conflict", { current_version: 2 }, "x");
    expect(describeApiError(error, translate)).toBe("Someone saved a newer version (2). Reload and try again.");
  });

  it("falls back to the status text, then the network text", () => {
    expect(describeApiError(new ApiError(403, "no_such_rule", {}, "x"), translate)).toBe(MESSAGES.en["status.403"]);
    expect(describeApiError(new ApiError(0, null, {}, "x"), translate)).toBe(MESSAGES.en["error.network"]);
    expect(describeApiError(new Error("boom"), translate)).toBe(MESSAGES.en["error.network"]);
  });

  it("prefers the rule.<code>.<reason> text when the server sends a reason that has one", () => {
    const unsafe = new ApiError(422, "image_invalid", { reason: "svg_unsafe" }, "x");
    expect(describeApiError(unsafe, translate)).toBe("This SVG has a script, an event attribute or a link to another file. Save it as a plain drawing and upload it again.");
    const other = new ApiError(422, "image_invalid", { reason: "no_such_reason" }, "x");
    expect(describeApiError(other, translate)).toBe(MESSAGES.en["rule.image_invalid"]);
  });

  it("uses the generic text for an unknown status", () => {
    expect(describeApiError(new ApiError(418, null, {}, "x"), translate)).toBe(MESSAGES.en["error.generic"]);
  });
});
