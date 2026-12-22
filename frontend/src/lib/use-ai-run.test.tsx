// 돌리기 실행 시험 — 둘씩 보내고 답마다 다음 것, 자리가 없으면 10초 뒤 같은 묶음, 멈추거나 떠나면 끊고 서버가 넣던 것이 있음을 알림, 도는 동안 또 눌러도 하나.
import { act, StrictMode, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { installDomHarness, renderUi, settle } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";

import { BUSY_RETRY_MS, buildDraftPlan, type AiRun, type AiRunPlan } from "./ai-run-model";
import { ApiError } from "./api";
import type { AiRunResult, BlockFailure } from "./api-ai";
import { startAiRun, useAiRun, type AiRunControls } from "./use-ai-run";

installDomHarness();

const BUSY = new ApiError(503, "ai_busy", {}, "busy");
const SILENT = new ApiError(503, "ai_unavailable", { reason: "timeout" }, "no answer");
const BATCHES = [["b-1"], ["b-2"], ["b-3"], ["b-4"]];

interface Sent {
  blockIds: string[];
  runId: string;
  signal: AbortSignal;
  resolve: (result: AiRunResult) => void;
  reject: (error: unknown) => void;
}

function plan(batches = BATCHES): AiRunPlan {
  const made = buildDraftPlan(makeAiState(batches), "en");
  if (!made) throw new Error("nothing to draft");
  return made;
}

function result(left: string[][], failed: BlockFailure[] = []): AiRunResult {
  return { rows: [], failed, state: makeAiState(left) };
}

/** 보낸 것을 모으고, 끊으면 브라우저처럼 AbortError로 끝낸다 */
function collectSends() {
  const sent: Sent[] = [];
  const send = vi.fn((_: unknown, blockIds: string[], runId: string, signal: AbortSignal) => {
    return new Promise<AiRunResult>((resolve, reject) => {
      signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      sent.push({ blockIds, runId, signal, resolve, reject });
    });
  });
  return { sent, send, listSent: () => sent.map(({ blockIds }) => blockIds) };
}

const flush = () => vi.advanceTimersByTimeAsync(0);

describe("startAiRun", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  function start(batches = BATCHES) {
    const runs: AiRun[] = [];
    const { sent, send, listSent } = collectSends();
    const onAnswer = vi.fn();
    const onCut = vi.fn();
    const onEnd = vi.fn();
    const controller = startAiRun(plan(batches), [], { send, onAnswer, onCut, onEnd, onChange: (run) => runs.push(run) });
    return { controller, sent, listSent, onAnswer, onCut, onEnd, readRun: () => runs[runs.length - 1] };
  }

  it("sends two, then one more for each answer, all under one run name of at most 40 characters", async () => {
    const { sent, listSent, onAnswer, onEnd, readRun } = start();
    expect(listSent()).toEqual([["b-1"], ["b-2"]]);
    const answered = result([["b-1"], ["b-3"], ["b-4"]]);
    sent[1].resolve(answered);
    await flush();
    expect(onAnswer).toHaveBeenLastCalledWith(answered);
    expect(listSent()).toEqual([["b-1"], ["b-2"], ["b-3"]]);
    sent[0].resolve(result([["b-3"], ["b-4"]]));
    sent[2].resolve(result([["b-4"]]));
    await flush();
    expect(listSent()).toEqual(BATCHES);
    expect(onEnd).not.toHaveBeenCalled();
    sent[3].resolve(result([]));
    await flush();
    expect(readRun().status).toBe("done");
    expect(onEnd).toHaveBeenCalledOnce();
    expect(new Set(sent.map(({ runId }) => runId)).size).toBe(1);
    expect(sent[0].runId.length).toBeLessThanOrEqual(40);
  });

  it("sends the same batch again ten seconds after the server had no room", async () => {
    const { sent, listSent, onEnd } = start([["b-1"], ["b-2"]]);
    sent[0].reject(BUSY);
    await flush();
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_MS - 1);
    expect(listSent()).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(listSent()).toEqual([["b-1"], ["b-2"], ["b-1"]]);
    expect(onEnd).not.toHaveBeenCalled();
  });

  it("asks nothing more once the model does not answer — a batch that was resting stays unsent", async () => {
    const { sent, listSent, onCut, onEnd, readRun } = start();
    sent[0].reject(BUSY);
    await flush();
    sent[1].reject(SILENT);
    await flush();
    expect(readRun()).toMatchObject({ status: "failed", error: SILENT });
    expect(onEnd).toHaveBeenCalledOnce();
    expect(onCut).not.toHaveBeenCalled(); // 서버가 하지 않았다고 답했다
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_MS * 2);
    expect(listSent()).toHaveLength(2);
    expect(onEnd).toHaveBeenCalledOnce();
  });

  it("says when an answer was lost, because the server may still put that batch in", async () => {
    const { sent, onCut, readRun } = start();
    sent[0].reject(new ApiError(0, null, {}, "down"));
    await flush();
    expect(onCut).toHaveBeenCalledExactlyOnceWith({ kind: "draft", lang: "en" });
    expect(readRun()).toMatchObject({ status: "running", waiting: [] });
  });

  it("cuts what is on its way when it is stopped", async () => {
    const { controller, sent, onAnswer, onCut, onEnd, readRun } = start();
    controller.stop();
    expect(sent.map(({ signal }) => signal.aborted)).toEqual([true, true]);
    await flush();
    expect(onCut).toHaveBeenCalledOnce();
    expect(onEnd).toHaveBeenCalledOnce();
    expect(onCut.mock.invocationCallOrder[0]).toBeLessThan(onEnd.mock.invocationCallOrder[0]); // 다시 읽기가 그 틈을 기다리게
    expect(onAnswer).not.toHaveBeenCalled();
    expect(readRun()).toMatchObject({ status: "stopped", error: null }); // 끊은 것은 까닭이 아니다
    controller.stop();
    controller.dispose();
    expect([onCut.mock.calls.length, onEnd.mock.calls.length]).toEqual([1, 1]);
  });

  it("throws away an answer that comes after it was stopped — the page reads it again instead", async () => {
    const resolves: ((result: AiRunResult) => void)[] = [];
    const runs: AiRun[] = [];
    const onAnswer = vi.fn();
    const onEnd = vi.fn();
    const send = vi.fn(() => new Promise<AiRunResult>((resolve) => resolves.push(resolve))); // 끊어도 답이 오는 길 — 이미 다 받은 답
    const controller = startAiRun(plan(), [], { send, onAnswer, onCut: vi.fn(), onEnd, onChange: (run) => runs.push(run) });
    controller.stop();
    resolves.forEach((resolve) => resolve(result([])));
    await flush();
    expect(onAnswer).not.toHaveBeenCalled();
    expect(onEnd).toHaveBeenCalledOnce();
    expect(send).toHaveBeenCalledTimes(2);
    expect(runs[runs.length - 1].status).toBe("stopped");
  });

  it("cuts nothing and forgets the resting batch when it is stopped while waiting for room", async () => {
    const { controller, sent, onCut, onEnd } = start([["b-1"]]);
    sent[0].reject(BUSY);
    await flush();
    controller.stop();
    expect(onEnd).toHaveBeenCalledOnce();
    expect(onCut).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_MS);
    expect(sent).toHaveLength(1);
  });

  it("cuts when the page is left, without asking it to read again", async () => {
    const { controller, sent, onCut, onEnd } = start();
    controller.dispose();
    expect(sent[0].signal.aborted).toBe(true);
    await vi.advanceTimersByTimeAsync(BUSY_RETRY_MS);
    expect(onCut).toHaveBeenCalledOnce();
    expect(onEnd).not.toHaveBeenCalled();
    expect(sent).toHaveLength(2);
  });
});

describe("useAiRun", () => {
  async function mount() {
    const { sent, send, listSent } = collectSends();
    const onCut = vi.fn();
    const onEnd = vi.fn();
    let current: AiRunControls | null = null;
    let close = () => undefined as void;
    function Worker() {
      current = useAiRun({ send, onAnswer: () => undefined, onCut, onEnd });
      return null;
    }
    function Page() {
      const [isOpen, setIsOpen] = useState(true);
      close = () => setIsOpen(false);
      return isOpen ? <Worker /> : null;
    }
    await renderUi(
      <StrictMode>
        <Page />
      </StrictMode>,
    );
    const read = () => current as unknown as AiRunControls;
    return { sent, listSent, onCut, onEnd, read, start: (batches: string[][]) => act(async () => read().start(plan(batches))), leave: () => act(async () => close()) };
  }

  async function answer(run: () => void) {
    await act(async () => run());
    await settle();
  }

  it("runs one at a time — a second press sends nothing, and the next run has a name of its own", async () => {
    const { sent, listSent, onEnd, read, start } = await mount();
    await start([["b-1"], ["b-2"]]);
    await start([["b-1"], ["b-2"]]);
    expect(listSent()).toEqual([["b-1"], ["b-2"]]);
    await answer(() => sent.forEach(({ resolve }) => resolve(result([]))));
    expect(read().run?.status).toBe("done");
    expect(onEnd).toHaveBeenCalledOnce();
    await start([["b-3"]]);
    expect(listSent()).toEqual([["b-1"], ["b-2"], ["b-3"]]);
    expect(sent[2].runId).not.toBe(sent[0].runId);
  });

  it("carries what could not be made over to the next run", async () => {
    const { sent, read, start } = await mount();
    await start([["b-1", "b-2"]]);
    await answer(() =>
      sent[0].resolve(
        result([["b-1", "b-2"]], [
          { block_id: "b-1", reason: "language" },
          { block_id: "b-2", reason: "empty" },
        ]),
      ),
    );
    await start([["b-2"]]);
    expect(read().run?.failed).toEqual([{ block_id: "b-1", reason: "language", lang: "en" }]);
  });

  it("cuts what is on its way when the page goes away", async () => {
    const { sent, onCut, onEnd, start, leave } = await mount();
    await start(BATCHES);
    await leave();
    expect(sent.map(({ signal }) => signal.aborted)).toEqual([true, true]);
    await settle();
    expect(sent).toHaveLength(2);
    expect(onCut).toHaveBeenCalledOnce();
    expect(onEnd).not.toHaveBeenCalled();
  });
});
