// 카드의 부탁을 API로 옮기기 시험 — 부탁마다 부르는 길과 본문, 지워진 의견은 null, 원문을 쓰는 부탁은 여기로 오지 않는다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeThread } from "@/test-utils/review-fixtures";

import type { ThreadRequest } from "./review-model";
import { sendThreadRequest } from "./thread-requests";

const THREAD = makeThread(7);

function stubAnswer(body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(async () => Response.json(body));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("sendThreadRequest", () => {
  it.each<[string, ThreadRequest, string, unknown]>([
    ["a reply", { type: "reply", body: "네" }, "POST /api/review/threads/7/messages", { body: "네" }],
    ["an edited comment", { type: "edit", messageId: 70, body: "고침", suggestionText: null }, "PATCH /api/review/messages/70", { body: "고침" }],
    ["an edited suggestion", { type: "edit", messageId: 70, body: "", suggestionText: "" }, "PATCH /api/review/messages/70", { body: "", suggestion_text: "" }],
    ["a rejection with its reason", { type: "reject", body: "이미 고침" }, "POST /api/review/threads/7/reject", { body: "이미 고침" }],
    ["marking it applied", { type: "resolve", applied: true, body: "" }, "POST /api/review/threads/7/resolve", { applied: true }],
    ["opening it again", { type: "reopen" }, "POST /api/review/threads/7/reopen", undefined],
  ])("sends %s and gives the thread the server answered", async (_, request, key, body) => {
    const answer = makeThread(7, { state: "resolved" });
    const fetchMock = stubAnswer(answer);
    await expect(sendThreadRequest(THREAD, request)).resolves.toEqual(answer);
    const [input, init] = fetchMock.mock.calls[0];
    expect(`${init?.method} ${String(input)}`).toBe(key);
    expect(init?.body === undefined ? undefined : JSON.parse(String(init.body))).toEqual(body);
  });

  it("gives null when deleting the first message took the whole comment", async () => {
    stubAnswer({ thread: null });
    await expect(sendThreadRequest(THREAD, { type: "delete", messageId: 70 })).resolves.toBeNull();
  });

  it.each(["accept", "unaccept"] as const)("refuses %s — that writes the source and goes through the editor", async (type) => {
    const fetchMock = stubAnswer(THREAD);
    await expect(sendThreadRequest(THREAD, { type })).rejects.toThrow("writes the source");
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
