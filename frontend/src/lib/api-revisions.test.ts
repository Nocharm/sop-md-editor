// 판 흐름 · 비교 · 사건 API 시험 — 경로와 본문, 얼림이 막힌 409의 목록 읽기.
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import { compareSources, freezeRevision, listEvents, openNextRevision, publishRevision, readFreezeBlockers, unfreezeRevision } from "./api-revisions";

function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function readCall(fetchMock: ReturnType<typeof stubFetch>): { path: string; method: string; body: unknown } {
  const [path, init] = fetchMock.mock.calls[0];
  return { path: String(path), method: init?.method ?? "GET", body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("revision lifecycle calls", () => {
  it("posts freeze, unfreeze with the reason, publish with the dates and open-next", async () => {
    const fetchMock = stubFetch(200, { id: 7 });
    await freezeRevision(7);
    await unfreezeRevision(7, "typo");
    await publishRevision(7, { approved_on: "2026-12-01", effective_on: "2026-12-15" });
    await openNextRevision(3, "2.0");
    expect(fetchMock.mock.calls.map(([path, init]) => `${init?.method} ${String(path)}`)).toEqual([
      "POST /api/revisions/7/freeze",
      "POST /api/revisions/7/unfreeze",
      "POST /api/revisions/7/publish",
      "POST /api/documents/3/revisions",
    ]);
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual({ reason: "typo" });
    expect(JSON.parse(String(fetchMock.mock.calls[2][1]?.body))).toEqual({ approved_on: "2026-12-01", effective_on: "2026-12-15" });
    expect(JSON.parse(String(fetchMock.mock.calls[3][1]?.body))).toEqual({ rev: "2.0" });
  });
});

describe("compareSources and listEvents", () => {
  it("asks for the language and both sides in the query", async () => {
    const fetchMock = stubFetch(200, { old: { label: "a" }, new: { label: "b" }, blocks: [] });
    await compareSources("ko", "snap-12", "rev-7");
    expect(readCall(fetchMock).path).toBe("/api/compare?lang=ko&old=snap-12&new=rev-7");
  });

  it("reads the events of a revision", async () => {
    const fetchMock = stubFetch(200, []);
    await listEvents(7);
    expect(readCall(fetchMock).path).toBe("/api/revisions/7/events");
  });
});

describe("readFreezeBlockers", () => {
  const issues = [{ lang: "en", code: "freeze_rev", line: 0, args: {} }];

  it("returns the blocking issues of a checks_blocking answer", () => {
    expect(readFreezeBlockers(new ApiError(409, "checks_blocking", { issues }, "x"))).toEqual(issues);
  });

  it("returns null for any other failure", () => {
    expect(readFreezeBlockers(new ApiError(409, "revision_not_draft", {}, "x"))).toBeNull();
    expect(readFreezeBlockers(new Error("x"))).toBeNull();
  });

  it("returns an empty list when the server sent no usable list", () => {
    expect(readFreezeBlockers(new ApiError(409, "checks_blocking", { issues: "oops" }, "x"))).toEqual([]);
  });
});
