// 미리보기 제어기 단위 시험 — 진짜 EditorView(jsdom) 위에서 기다림 · 옛 요청 끊기 · 늦은 옛 답 버리기 · 보낸 뒤 친 글 위로 고침 옮기기.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PreviewOut } from "./api-preview";
import { PREVIEW_DELAY_MS, startPreview, type PreviewStatus } from "./use-preview";

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

function makePreview(html: string, checks: PreviewOut["checks"] = []): PreviewOut {
  return { html, checks, numbers: [], targets: [], guides: [], tables: [], texts: [], blocks: [] };
}

function setUp(doc = "가\n") {
  const parent = document.createElement("div");
  document.body.append(parent);
  const view = new EditorView({ parent, state: EditorState.create({ doc }) });
  const requests: { source: string; signal: AbortSignal; answer: Deferred<PreviewOut> }[] = [];
  const statuses: PreviewStatus[] = [];
  const controller = startPreview({
    view,
    request: (source, signal) => {
      const answer = defer<PreviewOut>();
      requests.push({ source, signal, answer });
      return answer.promise;
    },
    onStatus: (status) => statuses.push(status),
  });
  return {
    view,
    requests,
    controller,
    type: (from: number, insert: string) => view.dispatch({ changes: { from, insert } }),
    status: () => statuses.at(-1),
  };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("startPreview", () => {
  it("asks at once, then again once typing has been quiet for the delay", async () => {
    const editor = setUp();
    expect(editor.requests.map((request) => request.source)).toEqual(["가\n"]);
    editor.requests[0].answer.resolve(makePreview("<p>가</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toEqual({ result: makePreview("<p>가</p>"), pending: false, error: null });

    editor.type(1, "!");
    expect(editor.status()?.pending).toBe(true);
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS - 1);
    editor.type(2, "!");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS - 1);
    expect(editor.requests).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1);
    expect(editor.requests.map((request) => request.source)).toEqual(["가\n", "가!!\n"]);
  });

  it("cuts the old request when a new one goes out and drops a late old answer", async () => {
    const editor = setUp();
    editor.type(1, "!");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    expect(editor.requests).toHaveLength(2);
    expect(editor.requests[0].signal.aborted).toBe(true);
    expect(editor.requests[1].signal.aborted).toBe(false);

    editor.requests[0].answer.resolve(makePreview("<p>old</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()?.result ?? null).toBeNull(); // 아직 아무 답도 보이지 않았다
    editor.requests[1].answer.resolve(makePreview("<p>new</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toEqual({ result: makePreview("<p>new</p>"), pending: false, error: null });
  });

  it("keeps the shown preview and reports the failure, then clears it on the next answer", async () => {
    const editor = setUp();
    editor.requests[0].answer.resolve(makePreview("<p>a</p>"));
    await vi.advanceTimersByTimeAsync(0);
    editor.type(0, "x");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    const failure = new Error("offline");
    editor.requests[1].answer.reject(failure);
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toEqual({ result: makePreview("<p>a</p>"), pending: false, error: failure });

    editor.type(0, "y");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    editor.requests[2].answer.resolve(makePreview("<p>b</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(editor.status()).toEqual({ result: makePreview("<p>b</p>"), pending: false, error: null });
  });

  it("moves a check fix over text typed after the preview was sent and drops a fix that touches it", async () => {
    const editor = setUp("ab cd\n");
    editor.type(0, "ZZ");
    editor.requests[0].answer.resolve(makePreview("<p>ab cd</p>"));
    await vi.advanceTimersByTimeAsync(0);
    editor.type(editor.view.state.doc.length, "end");

    expect(editor.controller.mapEdits([{ start: 3, end: 5, text: "CD" }])).toEqual([{ from: 5, to: 7, insert: "CD" }]);
    expect(editor.controller.mapEdits([{ start: 1, end: 2, text: "B" }])).toEqual([{ from: 3, to: 4, insert: "B" }]);
    expect(editor.controller.mapEdits([{ start: 0, end: 2, text: "AB" }])).toEqual([]);
    expect(editor.controller.mapEdits([{ start: 6, end: 6, text: "!" }])).toEqual([]);
  });

  it("finds a character of the shown preview in the text as it is now, and back", async () => {
    const editor = setUp("# 가나\n");
    editor.requests[0].answer.resolve({ ...makePreview("<h1>가나</h1>"), texts: [{ line: 0, length: 2, spans: [[0, 2, 2, 4]] }] });
    await vi.advanceTimersByTimeAsync(0);
    editor.type(0, "앞 줄\n");
    expect(editor.controller.findTextPos({ line: 0, offset: 1, length: 2 })).toBe(7);
    expect(editor.controller.findSpotAt(7)).toEqual({ line: 0, offset: 1, length: 2 });
  });

  it("finds a line of the shown preview in the text as it is now", async () => {
    const editor = setUp("a\nb\nc\n");
    editor.requests[0].answer.resolve(makePreview("<p>a</p>"));
    await vi.advanceTimersByTimeAsync(0);
    editor.type(0, "new\n");
    expect(editor.controller.findLinePos(1)).toBe(6);
    expect(editor.controller.findLinePos(99)).toBe(10);
  });

  it("reads a line of the shown preview as it is now, beside what was sent", async () => {
    const editor = setUp("a\n|---|\nc\n");
    editor.requests[0].answer.resolve(makePreview("<p>a</p>"));
    await vi.advanceTimersByTimeAsync(0);
    editor.type(2, "\n"); // 줄 머리의 Enter — 새 빈 줄이 아니라 밀려난 줄이다
    expect(editor.controller.readLine(1)).toEqual({ line: 2, from: 3, to: 8, text: "|---|", sentText: "|---|" });
    const tracker = editor.controller.trackEdits();
    editor.type(8, "-|");
    expect(editor.controller.readLine(1)).toEqual({ line: 2, from: 3, to: 10, text: "|---|-|", sentText: "|---|" });
    expect(tracker.readLine(2)).toEqual({ line: 2, from: 3, to: 10, text: "|---|-|", sentText: "|---|" });
    tracker.stop();
  });

  it("has nothing to map before the first preview arrives", () => {
    const editor = setUp();
    expect(editor.controller.mapEdits([{ start: 0, end: 1, text: "x" }])).toEqual([]);
    expect(editor.controller.findLinePos(0)).toBeNull();
    expect(editor.controller.readLine(0)).toBeNull();
  });

  it("tracks the text of another request (a table or a flowchart window) until it is stopped", () => {
    const editor = setUp("1 a\n3 b\n");
    const tracker = editor.controller.trackEdits();
    expect(tracker.source).toBe("1 a\n3 b\n");
    editor.type(0, "> ");
    expect(tracker.mapRange(4, 7)).toEqual({ from: 6, to: 9 });
    tracker.stop();
  });

  it("stops asking and cuts the request on stop", async () => {
    const editor = setUp();
    editor.controller.stop();
    expect(editor.requests[0].signal.aborted).toBe(true);
    editor.type(0, "x");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS * 2);
    expect(editor.requests).toHaveLength(1);
  });
});

describe("waitForShown", () => {
  /** 기다린 끝 — 아직이면 "waiting" */
  function watch(promise: Promise<boolean>) {
    let end: unknown = "waiting";
    promise.then(
      (isShown) => (end = isShown),
      (error: unknown) => (end = error),
    );
    return () => end;
  }

  it("waits for the first preview, through typing that asks again, and is over at once after it", async () => {
    const editor = setUp();
    const readEnd = watch(editor.controller.waitForShown());
    editor.type(1, "!");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    expect(readEnd()).toBe("waiting");
    editor.requests[1].answer.resolve(makePreview("<p>가!</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(readEnd()).toBe(true);
    expect(await editor.controller.waitForShown()).toBe(true);
    expect(editor.requests).toHaveLength(2);
  });

  it("gives the reason when the first preview does not come, and asks again the next time", async () => {
    const editor = setUp();
    const failure = new Error("offline");
    const readEnd = watch(editor.controller.waitForShown());
    editor.requests[0].answer.reject(failure);
    await vi.advanceTimersByTimeAsync(0);
    expect(readEnd()).toBe(failure);

    const readNextEnd = watch(editor.controller.waitForShown());
    expect(editor.requests).toHaveLength(2);
    editor.requests[1].answer.resolve(makePreview("<p>가</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(readNextEnd()).toBe(true);
  });

  it("waits on when the request that failed is followed by one for text typed since", async () => {
    const editor = setUp();
    const readEnd = watch(editor.controller.waitForShown());
    editor.type(1, "!");
    editor.requests[0].answer.reject(new Error("offline"));
    await vi.advanceTimersByTimeAsync(0);
    expect(readEnd()).toBe("waiting");
    await vi.advanceTimersByTimeAsync(PREVIEW_DELAY_MS);
    editor.requests[1].answer.resolve(makePreview("<p>가!</p>"));
    await vi.advanceTimersByTimeAsync(0);
    expect(readEnd()).toBe(true);
  });

  it("is over without a preview when the editor goes away", async () => {
    const editor = setUp();
    const readEnd = watch(editor.controller.waitForShown());
    editor.controller.stop();
    await vi.advanceTimersByTimeAsync(0);
    expect(readEnd()).toBe(false);
    expect(await editor.controller.waitForShown()).toBe(false);
  });
});
