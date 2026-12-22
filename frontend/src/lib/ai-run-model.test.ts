// AI 한 번 돌리기 시험(순수) — 묶음은 둘씩 · 한 번만, 남은 수는 서버의 것, 자리가 없으면 그 묶음만 쉬고, 답하지 않으면 더 보내지 않고, 다른 탭이 끝낸 것은 보내지 않는다.
import { describe, expect, it } from "vitest";

import { makeAiState } from "@/test-utils/pair-fixtures";

import {
  acceptAnswer,
  acceptRefusal,
  buildCheckPlan,
  buildDraftPlan,
  countDone,
  createRun,
  describeAiError,
  isWaitingForRoom,
  listWorkingBlocks,
  stopRun,
  takeBatches,
  wakeBatch,
  type AiRun,
  type AiRunPlan,
} from "./ai-run-model";
import { ApiError } from "./api";

const BUSY = new ApiError(503, "ai_busy", {}, "busy");
const SILENT = new ApiError(503, "ai_unavailable", { reason: "timeout" }, "no answer");
const BATCHES = [["b-1", "b-2"], ["b-3"], ["b-4"], ["b-5"]];

function planAll(batches = BATCHES): AiRunPlan {
  const plan = buildDraftPlan(makeAiState(batches), "en");
  if (!plan) throw new Error("nothing to draft");
  return plan;
}

function start(plan = planAll()): { run: AiRun; sent: string[][] } {
  const { run, batches } = takeBatches(createRun(plan));
  return { run, sent: batches.map(({ blockIds }) => blockIds) };
}

/** 그 묶음의 답을 받고 다음 것을 집는다 */
function answer(run: AiRun, batchId: number, left: string[][], failed: Parameters<typeof acceptAnswer>[2]["failed"] = []) {
  const { run: next, batches } = takeBatches(acceptAnswer(run, batchId, { failed, state: makeAiState(left) }));
  return { run: next, sent: batches.map(({ blockIds }) => blockIds) };
}

describe("a run", () => {
  it("sends two batches at a time and each batch once", () => {
    const first = start();
    expect(first.sent).toEqual([["b-1", "b-2"], ["b-3"]]);
    expect(takeBatches(first.run).batches).toEqual([]);
    const second = answer(first.run, 1, [["b-1", "b-2"], ["b-4"], ["b-5"]]);
    expect(second.sent).toEqual([["b-4"]]);
    const third = answer(second.run, 0, [["b-4"], ["b-5"]]);
    expect(third.sent).toEqual([["b-5"]]);
    const fourth = answer(third.run, 2, [["b-5"]]);
    expect(fourth).toMatchObject({ sent: [], run: { status: "running" } });
    expect(answer(fourth.run, 3, []).run).toMatchObject({ status: "done", waiting: [], sent: [] });
  });

  it("takes how far it is from what the server says is left, failures included", () => {
    const { run } = start();
    expect(countDone(run)).toBe(0);
    const { run: next } = answer(run, 0, [["b-2"], ["b-3"], ["b-4"], ["b-5"]], [{ block_id: "b-2", reason: "language" }]);
    expect({ done: countDone(next), total: next.total }).toEqual({ done: 1, total: 5 });
    expect(next.failed).toEqual([{ block_id: "b-2", reason: "language", lang: "en" }]);
  });

  it("ends full when the last two answers come in the wrong order", () => {
    const { run } = start(planAll([["b-1"], ["b-2"]]));
    const newer = answer(run, 1, []).run; // 나중에 센 답이 먼저 왔다
    const { run: last } = answer(newer, 0, [["b-2"]]);
    expect(last.status).toBe("done");
    expect(countDone(last)).toBe(2);
  });

  it("does not send a failed block again although the server still counts it", () => {
    const { run } = start(planAll([["b-1"], ["b-2"], ["b-3"]]));
    const { sent, run: next } = answer(run, 0, [["b-1", "b-2"], ["b-3"]], [{ block_id: "b-1", reason: "empty" }]);
    expect(sent).toEqual([["b-3"]]);
    const { run: third } = answer(next, 1, [["b-1", "b-3"]]);
    const { run: last, sent: more } = answer(third, 2, [["b-1"]]);
    expect(more).toEqual([]);
    expect(last.status).toBe("done");
    expect(countDone(last)).toBe(2);
  });

  it("rests only the batch that found no room, and sends that same batch first afterwards", () => {
    const { run } = start();
    const { run: busy, batches } = takeBatches(acceptRefusal(run, 0, BUSY));
    expect(batches).toEqual([]); // 쉬는 묶음도 한 자리다 — 서버가 바쁠 때 더 보내지 않는다
    expect(isWaitingForRoom(busy)).toBe(false);
    const { run: resting, sent } = answer(busy, 1, [["b-1", "b-2"], ["b-4"], ["b-5"]]);
    expect(sent).toEqual([["b-4"]]);
    const allBusy = takeBatches(acceptRefusal(resting, 2, BUSY)).run;
    expect(isWaitingForRoom(allBusy)).toBe(true);
    expect(allBusy.status).toBe("running");
    expect(takeBatches(wakeBatch(allBusy, 0)).batches).toEqual([{ id: 0, blockIds: ["b-1", "b-2"] }]);
  });

  it("sends nothing more when the model does not answer, but still takes the answer that is on its way", () => {
    const { run } = start();
    const { run: failing, batches } = takeBatches(acceptRefusal(run, 0, SILENT));
    expect(batches).toEqual([]);
    expect(failing).toMatchObject({ status: "running", waiting: [], error: SILENT });
    const { run: over } = answer(failing, 1, [["b-1", "b-2"], ["b-4"], ["b-5"]]);
    expect(over).toMatchObject({ status: "failed", error: SILENT });
    expect(countDone(over)).toBe(1);
  });

  it("keeps the first reason, and does not rest once it is over", () => {
    const { run } = start();
    const failing = acceptRefusal(run, 0, SILENT);
    expect(acceptRefusal(failing, 1, BUSY)).toMatchObject({ status: "failed", error: SILENT, resting: [] });
    const resting = acceptRefusal(run, 0, BUSY);
    expect(acceptRefusal(resting, 1, SILENT)).toMatchObject({ status: "failed", resting: [], error: SILENT });
  });

  it("skips what another tab finished in the meantime", () => {
    const { run } = start(planAll([["b-1"], ["b-2"], ["b-3", "b-4"], ["b-5"]]));
    const { sent, run: next } = answer(run, 0, [["b-2"], ["b-4"]]);
    expect(sent).toEqual([["b-4"]]);
    expect(answer(next, 1, [["b-4"]]).sent).toEqual([]); // b-5도 끝났다
  });

  it("does not throw batches away when the list is shorter than the count, or when the language is gone", () => {
    const { run } = start();
    const short = { ...makeAiState([]), drafts: [{ lang: "en" as const, blocks: 3, batches: [] }] };
    expect(acceptAnswer(run, 0, { failed: [], state: short }).waiting).toHaveLength(2);
    const gone = acceptAnswer(run, 0, { failed: [], state: { ...makeAiState([]), drafts: [] } });
    expect(gone.waiting).toHaveLength(2);
    expect(gone.left).toBe(5);
  });

  it("stops at once and never beyond what it was asked to do", () => {
    const { run } = start();
    const stopped = stopRun(run);
    expect(stopped).toMatchObject({ status: "stopped", waiting: [], sent: [], resting: [] });
    expect(takeBatches(stopped).batches).toEqual([]);
    const done = answer(start(planAll([["b-1"]])).run, 0, []).run;
    expect(stopRun(done).status).toBe("done");
  });

  it("counts one block of many as one", () => {
    const plan = buildDraftPlan(makeAiState(BATCHES), "en", "b-3");
    if (!plan) throw new Error("no plan");
    const { run, sent } = start(plan);
    expect(sent).toEqual([["b-3"]]);
    expect(run.total).toBe(1);
    expect(countDone(answer(run, 0, [["b-1", "b-2"], ["b-4"], ["b-5"]]).run)).toBe(1);
    expect(countDone(answer(run, 0, []).run)).toBe(1); // 다른 탭이 나머지를 끝냈어도 하나는 하나다
  });

  it("keeps earlier failures until that block is tried again", () => {
    const earlier = [
      { block_id: "b-1", reason: "empty" as const, lang: "en" as const },
      { block_id: "b-9", reason: "long" as const, lang: "en" as const },
      { block_id: "b-1", reason: "same" as const, lang: "ko" as const },
    ];
    expect(createRun(planAll(), earlier).failed).toEqual([earlier[1], earlier[2]]);
  });

  it("knows which blocks are being worked on", () => {
    const { run } = start();
    expect(listWorkingBlocks(acceptRefusal(run, 0, BUSY)).sort()).toEqual(["b-1", "b-2", "b-3"]);
  });
});

describe("plans", () => {
  it("has nothing to do for a language the person cannot write, or with no block left", () => {
    expect(buildDraftPlan(makeAiState(BATCHES), "ko")).toBeNull();
    expect(buildDraftPlan(makeAiState([]), "en")).toBeNull();
  });

  it("runs the translation check the same way, counting pairs nobody has checked", () => {
    const state = { ...makeAiState([]), check: { seen: 10, suspects: 0, unseen: 4, skipped: {}, batches: [["b-1", "b-2"], ["b-3"], ["b-4"]] } };
    const plan = buildCheckPlan(state);
    if (!plan) throw new Error("no plan");
    expect(plan.total).toBe(4);
    const { run } = takeBatches(createRun(plan));
    const next = acceptAnswer(run, 0, { failed: [], state: { ...state, check: { seen: 12, suspects: 1, unseen: 2, skipped: {}, batches: [["b-3"], ["b-4"]] } } });
    expect(countDone(next)).toBe(2);
    expect(buildCheckPlan(makeAiState([]))).toBeNull();
  });
});

describe("describeAiError", () => {
  const t = (key: string, args?: Record<string, string | number>) => (args ? `${key} ${JSON.stringify(args)}` : key);

  it("tells a refusal from an answer that never came", () => {
    expect(describeAiError(SILENT, t)).toContain("rule.ai_unavailable.timeout");
    expect(describeAiError(new ApiError(403, "not_author", {}, "no"), t, "pairs.ai.confirm-failed")).toContain("rule.not_author");
    expect(describeAiError(new ApiError(0, null, {}, "down"), t, "pairs.ai.confirm-failed")).toBe("pairs.ai.answer-lost");
    expect(describeAiError(new ApiError(504, null, {}, "gateway"), t)).toBe("pairs.ai.answer-lost");
  });
});

describe("the check run counts by what the server says is unseen", () => {
  it("ends by the server's number, also when the person cannot send the pairs themselves", () => {
    const state = { ...makeAiState([]), check: { seen: 1, suspects: 0, unseen: 3, skipped: {}, batches: [["b-1"], ["b-2"]] } };
    const plan = buildCheckPlan(state);
    if (!plan) throw new Error("no plan");
    expect([plan.total, plan.left]).toEqual([2, 3]);
    const { run } = takeBatches(createRun(plan));
    const next = acceptAnswer(run, 0, { failed: [], state: { ...state, check: { ...state.check, unseen: 2, batches: [["b-2"]] } } });
    expect(next.left).toBe(2);
    expect(buildCheckPlan({ ...state, can_check: false, check: { ...state.check, batches: [] } })).toBeNull(); // 안 본 짝이 있어도 물을 수 없으면 일감이 없다
  });
});
