// AI API 시험 — 계약(docs/architecture/ai-api.md)의 길 · 본문, 모델을 부르는 길은 끊을 수 있고, 거절의 까닭이 온다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { checkBatch, draftBatch, getAiState, setPairCheckDismissed, settleDrafts } from "./api-ai";

function stubFetch(status = 200, body: unknown = {}) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return () => {
    const [path, init] = fetchMock.mock.calls[0];
    return { key: `${init?.method ?? "GET"} ${String(path)}`, body: init?.body ? (JSON.parse(String(init.body)) as unknown) : null, signal: init?.signal ?? null };
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the AI API", () => {
  it("asks what is left", async () => {
    const read = stubFetch();
    await getAiState(7);
    expect(read()).toMatchObject({ key: "GET /api/ai/revisions/7", body: null });
  });

  it("sends one batch of drafts with the name of the run, and can be cut", async () => {
    const read = stubFetch();
    const { signal } = new AbortController();
    await draftBatch(7, { lang: "en", block_ids: ["b-1", "b-2"], run: "run-1" }, signal);
    expect(read()).toEqual({ key: "POST /api/ai/revisions/7/draft", body: { lang: "en", block_ids: ["b-1", "b-2"], run: "run-1" }, signal });
  });

  it("sends one batch of pairs to check, and can be cut", async () => {
    const read = stubFetch();
    const { signal } = new AbortController();
    await checkBatch(7, ["b-1"], signal);
    expect(read()).toEqual({ key: "POST /api/ai/revisions/7/check", body: { block_ids: ["b-1"] }, signal });
  });

  it("marks a check as no problem", async () => {
    const read = stubFetch();
    await setPairCheckDismissed(31, true);
    expect(read()).toMatchObject({ key: "PATCH /api/ai/pair-checks/31", body: { dismissed: true } });
  });

  it("confirms drafts with the hashes of both texts that were on the screen — null where the other language has none", async () => {
    const read = stubFetch();
    const blocks = [{ block_id: "b-1", hash: "abc", partner_hash: "def" }, { block_id: "b-2", hash: "abc", partner_hash: null }];
    await settleDrafts(7, "en", "confirm", blocks);
    expect(read()).toMatchObject({ key: "POST /api/revisions/7/sources/en/drafts", body: { action: "confirm", blocks } });
  });

  it("gives the reason the model did not answer", async () => {
    stubFetch(503, { detail: { code: "ai_unavailable", reason: "refused" } });
    await expect(draftBatch(7, { lang: "en", block_ids: ["b-1"], run: "r" }, new AbortController().signal)).rejects.toMatchObject({
      status: 503,
      code: "ai_unavailable",
      context: { reason: "refused" },
    });
  });
});
