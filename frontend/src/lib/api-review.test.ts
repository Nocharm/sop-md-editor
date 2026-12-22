// 검토 API 시험 — 함수마다 보내는 방법 · 길 · 본문이 계약(docs/architecture/review-api.md)과 같은지. 편집 화면(차수 · 받기)의 것도 여기서 지킨다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { searchEmployees } from "./api-documents";
import * as review from "./api-review";

afterEach(() => {
  vi.unstubAllGlobals();
});

const ANCHOR: review.AnchorInput = { block_id: "b-aaaa", quote: "0.5%", prefix: "칭량은 ", suffix: " 이내", start: 4 };
const THREAD: review.CreateThreadInput = { lang: "ko", kind: "suggestion", anchor: ANCHOR, suggestion_text: "0.3%", body: "" };
const ROUND: review.CreateRoundInput = { reviewers: ["qc.lee"], due_on: "2026-12-30", message: "봐 주세요", send: true };

describe("review API calls", () => {
  it.each<[string, () => Promise<unknown>, string, unknown?]>([
    ["overview", () => review.getReviewOverview(5), "GET /api/revisions/5/review"],
    ["new round", () => review.createRound(5, ROUND), "POST /api/revisions/5/review/rounds", ROUND],
    ["change a round", () => review.updateRound(31, { due_on: "2026-12-31" }), "PATCH /api/review/rounds/31", { due_on: "2026-12-31" }],
    ["send", () => review.sendRound(31), "POST /api/review/rounds/31/send"],
    ["close", () => review.closeRound(31), "POST /api/review/rounds/31/close"],
    ["discard", () => review.discardRound(31), "DELETE /api/review/rounds/31"],
    ["finish", () => review.setRoundDone(31, true), "POST /api/review/rounds/31/done", { done: true }],
    ["comments of one language", () => review.listThreads(5, "en"), "GET /api/revisions/5/review/threads?lang=en"],
    ["comments of every language", () => review.listThreads(5), "GET /api/revisions/5/review/threads"],
    ["new comment", () => review.createThread(5, THREAD), "POST /api/revisions/5/review/threads", THREAD],
    ["reply", () => review.addMessage(7, "네"), "POST /api/review/threads/7/messages", { body: "네" }],
    ["edit", () => review.updateMessage(70, { body: "고침", suggestion_text: "" }), "PATCH /api/review/messages/70", { body: "고침", suggestion_text: "" }],
    ["delete", () => review.deleteMessage(70), "DELETE /api/review/messages/70"],
    ["accept", () => review.acceptThread(7, 12, " 0.3% "), "POST /api/review/threads/7/accept", { version: 12, suggestion_text: " 0.3% " }], // 본 그대로 — 다듬으면 서버의 것과 달라 거절된다
    ["undo accept", () => review.unacceptThread(7, 13), "POST /api/review/threads/7/unaccept", { version: 13 }],
    ["reject", () => review.rejectThread(7), "POST /api/review/threads/7/reject", {}],
    ["reject with a reason", () => review.rejectThread(7, "이미 고침"), "POST /api/review/threads/7/reject", { body: "이미 고침" }],
    ["mark applied", () => review.resolveThread(7, { applied: true, body: "" }), "POST /api/review/threads/7/resolve", { applied: true }],
    ["close with a reason", () => review.resolveThread(7, { applied: false, body: "그대로 둠" }), "POST /api/review/threads/7/resolve", { applied: false, body: "그대로 둠" }],
    ["reopen", () => review.reopenThread(7), "POST /api/review/threads/7/reopen"],
    ["my requests", () => review.listAssigned(), "GET /api/review/assigned"],
    ["people of a department", () => searchEmployees("", { deptCode: "QA 1", limit: 200 }), "GET /api/directory/employees?q=&dept_code=QA+1&limit=200"],
    ["people by name", () => searchEmployees("이 서준"), "GET /api/directory/employees?q=%EC%9D%B4+%EC%84%9C%EC%A4%80"],
  ])("%s", async (_, call, key, body) => {
    const fetchMock = vi.fn<typeof fetch>(async (_input, init) => new Response(init?.method === "DELETE" ? null : "{}", { status: init?.method === "DELETE" ? 204 : 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await call();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [input, init] = fetchMock.mock.calls[0];
    expect(`${init?.method ?? "GET"} ${String(input)}`).toBe(key);
    expect(init?.body === undefined ? undefined : JSON.parse(String(init.body))).toEqual(body);
  });
});
