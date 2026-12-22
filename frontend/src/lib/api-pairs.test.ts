// 짝 API 시험 — 짝 줄의 질의(from · to · line), 짝 행 경로, 한 언어 판의 409.
import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "./api";
import { getPairLine, getPairs } from "./api-pairs";

function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function readCallKey(fetchMock: ReturnType<typeof stubFetch>): string {
  const [path, init] = fetchMock.mock.calls[0];
  return `${init?.method ?? "GET"} ${String(path)}`;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("getPairLine", () => {
  it("asks for the partner line with both languages and the line in the query", async () => {
    const fetchMock = stubFetch(200, { line: 7, found: true });
    await expect(getPairLine(7, "ko", "en", 5)).resolves.toEqual({ line: 7, found: true });
    expect(readCallKey(fetchMock)).toBe("GET /api/revisions/7/pair-line?from=ko&to=en&line=5");
  });
});

describe("getPairs", () => {
  it("reads the pair rows of a revision", async () => {
    const rows = [
      { block_id: "front-matter", en: { line: 0, html: "<table></table>" }, ko: { line: 0, html: "<table></table>" }, issues: [] },
      { block_id: "b-p001", en: { line: 9, html: "<p>a</p>" }, ko: null, issues: [{ lang: "ko", code: "pair_missing", severity: "block", line: 8, args: { lang: "en" } }] },
    ];
    const fetchMock = stubFetch(200, { rows });
    await expect(getPairs(7)).resolves.toEqual({ rows });
    expect(readCallKey(fetchMock)).toBe("GET /api/revisions/7/pairs");
  });

  it("gives the server's reason when the revision has one language", async () => {
    stubFetch(409, { detail: { code: "pairs_need_two_langs" } });
    const error: unknown = await getPairs(7).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status: 409, code: "pairs_need_two_langs" });
  });
});
