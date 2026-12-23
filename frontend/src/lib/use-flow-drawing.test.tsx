// 흐름도 그림 받기 시험 — 이어 고치면 마지막 것만 청하고, 늦게 온 앞 답은 버리고, 실패하면 앞 그림을 둔 채 까닭을 내고 부르면 다시 청하며, 그린 그래프로 되돌아오면 다시 청하지 않는다.
import { act, useLayoutEffect, useState } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { json, stubApi } from "@/test-utils/dom-harness";
import { drawGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";

import { ApiError } from "./api";
import type { FlowDrawing, FlowGraph } from "./api-flowchart";
import { updateBox } from "./flow-model";
import { DRAW_DELAY_MS, useFlowDrawing, type FlowDrawingState } from "./use-flow-drawing";

const START = makeSampleGraph();
const typeText = (text: string): FlowGraph => updateBox(START, "n1", { text });

let root: Root;
let sent: { text: string; signal: AbortSignal | null | undefined; answer: (response: Response) => void }[];
let state: FlowDrawingState;
let show: (graph: FlowGraph) => void;
let isTyping = true; // 글을 치는 중 — 거짓이면 상자 · 화살표를 고친 것

function Host({ initial }: { initial: FlowDrawing | null }) {
  const [graph, setGraph] = useState(START);
  const drawing = useFlowDrawing(graph, initial && { drawing: initial, issues: [] }, isTyping);
  useLayoutEffect(() => {
    show = setGraph;
    state = drawing;
  }, [drawing]);
  return null;
}

async function mount(initial: FlowDrawing | null) {
  await act(async () => {
    root = createRoot(document.createElement("div"));
    root.render(<Host initial={initial} />);
  });
}

async function edit(graph: FlowGraph) {
  await act(async () => show(graph));
}

async function pass(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

async function answer(index: number, response: Response) {
  await act(async () => sent[index].answer(response));
}

const readText = () => state.drawn?.drawing?.boxes[0].lines[0].v;
const drawnAnswer = (graph: FlowGraph) => json(200, { drawing: drawGraph(graph), issues: [] });

beforeEach(() => {
  isTyping = true;
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true);
  vi.useFakeTimers();
  sent = [];
  stubApi({
    "POST /api/dialect/flowcharts/draw": (init) =>
      new Promise<Response>((resolve) => sent.push({ text: JSON.parse(String(init?.body)).graph.boxes[0].text, signal: init?.signal, answer: resolve })),
  });
});

afterEach(async () => {
  await act(async () => root.unmount());
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("useFlowDrawing", () => {
  it("shows the drawing it was given without asking, and asks at once when there is none", async () => {
    await mount(drawGraph(START));
    await pass(DRAW_DELAY_MS);
    expect([sent.length, state.isPending, readText()]).toEqual([0, false, "시작"]);
    await act(async () => root.unmount());

    await mount(null);
    expect([state.drawn, state.isPending]).toEqual([null, true]);
    await pass(0);
    await answer(0, drawnAnswer(START));
    expect([state.isPending, readText()]).toEqual([false, "시작"]);
  });

  it("asks once the edits have been quiet, only for the last one, and keeps the old drawing until then", async () => {
    await mount(drawGraph(START));
    await edit(typeText("시"));
    await pass(DRAW_DELAY_MS - 1);
    await edit(typeText("시작함"));
    await pass(DRAW_DELAY_MS - 1);
    expect(sent).toEqual([]);
    expect([state.isPending, readText()]).toEqual([true, "시작"]);
    await pass(1);
    expect(sent.map(({ text }) => text)).toEqual(["시작함"]);
    await answer(0, drawnAnswer(typeText("시작함")));
    expect([state.isPending, readText()]).toEqual([false, "시작함"]);
  });

  it("asks at once for a box or an arrow that was added", async () => {
    await mount(drawGraph(START));
    isTyping = false;
    await edit(typeText("새 상자"));
    await pass(0);
    expect(sent.map(({ text }) => text)).toEqual(["새 상자"]);
  });

  it("cuts the request of an older edit and drops its late answer", async () => {
    await mount(drawGraph(START));
    await edit(typeText("하나"));
    await pass(DRAW_DELAY_MS);
    await edit(typeText("둘"));
    expect(sent[0].signal?.aborted).toBe(true);
    await pass(DRAW_DELAY_MS);
    await answer(1, drawnAnswer(typeText("둘")));
    await answer(0, drawnAnswer(typeText("하나")));
    expect(readText()).toBe("둘");
  });

  it("keeps the last drawing and says why when the new one cannot be drawn", async () => {
    await mount(drawGraph(START));
    await edit(typeText("큰 것"));
    await pass(DRAW_DELAY_MS);
    await answer(0, json(422, { detail: { code: "flowchart_invalid", reason: "too_big" } }));
    expect(readText()).toBe("시작");
    expect(state.isPending).toBe(false);
    expect(state.error).toBeInstanceOf(ApiError);

    await edit(START); // 되돌리면 이미 그린 그래프다
    await pass(DRAW_DELAY_MS);
    expect([sent.length, state.error, state.isPending]).toEqual([1, null, false]);
  });

  it("asks again for a drawing that did not come, only when told to", async () => {
    await mount(null);
    await pass(0);
    await answer(0, json(503, {}));
    await pass(DRAW_DELAY_MS * 4);
    expect([sent.length, state.isPending, state.drawn]).toEqual([1, false, null]);
    expect(state.error).toBeInstanceOf(ApiError);

    await act(async () => state.retry());
    expect([state.isPending, state.error]).toEqual([true, null]);
    await pass(0);
    await answer(1, drawnAnswer(START));
    expect([state.isPending, readText()]).toEqual([false, "시작"]);
  });

  it("asks again for a chart that failed before, once another one was drawn", async () => {
    const failing = typeText("끊김");
    await mount(drawGraph(START));
    await edit(failing);
    await pass(DRAW_DELAY_MS);
    await answer(0, json(503, {}));
    await edit(typeText("됨"));
    await pass(DRAW_DELAY_MS);
    await answer(1, drawnAnswer(typeText("됨")));

    await edit(failing); // 되돌리기로 돌아왔다
    expect(state.error).toBeNull();
    await pass(DRAW_DELAY_MS);
    expect(sent.map(({ text }) => text)).toEqual(["끊김", "됨", "끊김"]);
  });
});
