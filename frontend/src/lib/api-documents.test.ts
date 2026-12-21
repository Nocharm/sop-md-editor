// 문서 API 시험 — 목록 찾기의 질의 문자열.
import { afterEach, describe, expect, it, vi } from "vitest";

import { listDocuments } from "./api-documents";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("listDocuments", () => {
  it("sends the filters in the query without relying on URLSearchParams.size", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("[]", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    // 오래된 브라우저처럼 size가 없다 — size로 판단하면 질의를 조용히 버린다
    vi.spyOn(URLSearchParams.prototype, "size", "get").mockReturnValue(undefined as unknown as number);

    await listDocuments({ q: "a b", kind: "sop" });
    await listDocuments();

    expect(fetchMock.mock.calls.map(([path]) => String(path))).toEqual(["/api/documents?q=a+b&kind=sop", "/api/documents"]);
  });
});
