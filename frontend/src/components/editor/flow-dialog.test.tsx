// 흐름도 그리기 창 시험 — 오른쪽 칸만으로 그리기, 글 · 종류 · 화살표 고치기, 옮긴 칸, 창 안 되돌리기, 읽지 못한 줄, 적용(서버가 쓴 글 그대로)과 적용 실패(까닭마다 복사 · 다시 로그인), 닫기 앞의 물음, 남긴 그림을 이어서 그리기 · 버리기.
// 그림 칸은 대역이다(jsdom은 크기를 재지 못한다) — 끌어 놓기 · 변에서 잇기는 그 처리기를 불러 갈음한다.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { FlowGraph, ParseFlowchartOut } from "@/lib/api-flowchart";
import type { Issue } from "@/lib/api-preview";
import { updateArrow, updateBox } from "@/lib/flow-model";
import { MESSAGES } from "@/lib/i18n-messages";
import type { FlowOrigin, KeptFlow } from "@/lib/kept-flow";
import { NO_PLACES, type LinkPlaces } from "@/lib/link-model";
import { DRAW_DELAY_MS } from "@/lib/use-flow-drawing";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { readFlowCanvas } from "@/test-utils/flow-canvas-stub";
import { drawGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";

import { FlowDialog } from "./flow-dialog";

vi.mock("./flow-canvas", () => import("@/test-utils/flow-canvas-stub"));

installDomHarness();

const DRAW = "POST /api/dialect/flowcharts/draw";
const FORMAT = "POST /api/dialect/flowcharts/format";
const TOO_BIG = () => json(422, { detail: { code: "flowchart_invalid", reason: "too_big" } });
const BLOCK = "```mermaid\nflowchart TD\n    n1 --> n2\n```"; // 고치던 블록의 줄
const WRITTEN = "```mermaid\n(the server wrote this)\n```";
const ORIGIN = { id: "b-flow", markdown: BLOCK };
const NEW_ORIGIN = { id: null, markdown: null };
const PLACES: LinkPlaces = {
  targets: [
    { id: "b-wash", kind: "step", label: "5.3.2", text: "세척액 순환", line: 4 },
    { id: "b-tabl", kind: "table", label: "", text: "표 1. 조건", line: 9 },
  ],
  ids: new Set(["b-wash", "b-tabl", "b-para"]),
};

type Routes = Parameters<typeof stubApi>[0];

function readBodies(fetchMock: ReturnType<typeof stubApi>, key: string): { graph: FlowGraph; markdown?: string | null }[] {
  return fetchMock.mock.calls.filter(([input, init]) => `${init?.method} ${String(input)}` === key).map(([, init]) => JSON.parse(String(init?.body)));
}

async function waitForDrawing() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, DRAW_DELAY_MS + 30));
  });
  await settle();
}

interface MountOptions {
  graph?: FlowGraph; // 없으면 새 흐름도
  issues?: Issue[];
  onApply?: (markdown: string) => boolean;
  lang?: "ko" | "en";
  kept?: KeptFlow | null;
  canKeep?: boolean; // 거짓이면 이 탭의 저장소가 막혔다
  onSignIn?: (() => boolean) | null;
}

async function mountDialog({ graph, issues = [], onApply = () => true, lang = "ko", kept = null, canKeep = true, onSignIn = null }: MountOptions = {}, routes: Routes = {}) {
  const fetchMock = stubApi({
    [DRAW]: (init) => json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }),
    [FORMAT]: () => json(200, { markdown: WRITTEN }),
    ...routes,
  });
  const parsed: ParseFlowchartOut | null = graph ? { graph, drawing: drawGraph(graph), issues } : null;
  const handlers = { onApply: vi.fn(onApply), onClose: vi.fn(), onListPlaces: vi.fn() };
  const store: { kept: KeptFlow | null } = { kept };
  const keeper = {
    keep: vi.fn((flow: KeptFlow) => {
      if (canKeep) store.kept = flow;
      return canKeep;
    }),
    drop: vi.fn((origin: FlowOrigin) => {
      if (store.kept?.origin.id === origin.id && store.kept.origin.markdown === origin.markdown) store.kept = null;
    }),
  };
  await renderUi(<FlowDialog lang={lang} source={parsed && { ...ORIGIN, parsed }} kept={kept} keeper={keeper} places={PLACES} onSignIn={onSignIn} {...handlers} />);
  await settle(); // 그림 칸 받기(next/dynamic)와 새 흐름도의 첫 그림 — 첫 그림은 기다리지 않고 청한다
  return { fetchMock, handlers, store };
}

/** 화살표마다 "앞 글>뒤 글 화살표 글" */
function readArrows({ boxes, arrows }: FlowGraph = readFlowCanvas().graph): string[] {
  const name = (id: string) => boxes.find((box) => box.id === id)?.text || id;
  return arrows.map(({ source, target, text }) => `${name(source)}>${name(target)}${text ? ` ${text}` : ""}`);
}

function readPlaces(): string[] {
  return readFlowCanvas().graph.boxes.map(({ id, row, col }) => (row === null ? id : `${id}:${row},${col}`));
}

async function choose(id: string, value: string) {
  const select = findTestId<HTMLSelectElement>(id);
  await act(async () => {
    select.value = value;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await settle();
}

/** 창이 받아 처리했으면 참, 브라우저에 맡겼으면 거짓 */
async function pressUndo(target: Element, extra: KeyboardEventInit = {}): Promise<boolean> {
  const event = new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true, ...extra });
  await act(async () => {
    target.dispatchEvent(event);
  });
  return event.defaultPrevented;
}

describe("FlowDialog — a new flowchart", () => {
  it("starts from start, process and end in the language of the source, ready to write the step", async () => {
    window.localStorage.setItem("smde.lang", "en"); // 화면은 영어여도 원문이 한국어면 한국어로
    await mountDialog();
    expect(findTestId("flow-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["flow.title-new"]);
    expect(readArrows()).toEqual(["시작>처리", "처리>끝"]);
    expect(findTestId<HTMLTextAreaElement>("flow-box-text").value).toBe("처리");
    expect(document.activeElement).toBe(findTestId("flow-box-text"));
  });

  it("can be drawn from the right side alone — three boxes, connected", async () => {
    const { fetchMock, handlers } = await mountDialog();
    await changeValue("flow-box-text", "칭량한다");
    await clickTestId("flow-next-box"); // 처리와 끝 사이에
    expect(document.activeElement).toBe(findTestId("flow-box-text"));
    await changeValue("flow-box-text", "기준에 맞나?");
    await clickTestId("flow-box-kind-decision");
    await clickTestId("flow-next-box"); // 판단에서는 새 갈래로
    await changeValue("flow-box-text", "다시 칭량한다");
    await choose("flow-connect-target", "n2");
    await clickTestId("flow-connect");
    expect(document.activeElement).toBe(findTestId("flow-arrow-text-0"));
    expect(readArrows()).toEqual(["시작>칭량한다", "칭량한다>기준에 맞나?", "기준에 맞나?>끝", "기준에 맞나?>다시 칭량한다", "다시 칭량한다>칭량한다"]);

    await clickTestId("flow-apply");
    const [body] = readBodies(fetchMock, FORMAT);
    expect(body.markdown).toBeNull();
    expect(body.graph.boxes.map(({ id, kind, text, row }) => [id, kind, text, row])).toEqual([
      ["n1", "terminal", "시작", null],
      ["n2", "process", "칭량한다", null],
      ["n4", "decision", "기준에 맞나?", null],
      ["n5", "process", "다시 칭량한다", null],
      ["n3", "terminal", "끝", null],
    ]);
    expect(handlers.onApply.mock.calls).toEqual([[WRITTEN]]);
  });

  it("asks for the drawing once the typing is quiet", async () => {
    const { fetchMock } = await mountDialog();
    expect(listCalls(fetchMock)).toEqual([DRAW]);
    await changeValue("flow-box-text", "칭");
    await changeValue("flow-box-text", "칭량");
    expect(readTestId("flow-box-n2")).toBe("처리"); // 새 그림이 올 때까지 앞 그림
    await waitForDrawing();
    expect(readBodies(fetchMock, DRAW).map(({ graph }) => graph.boxes[1].text)).toEqual(["처리", "칭량"]);
    expect(readTestId("flow-box-n2")).toBe("칭량");
  });
});

describe("FlowDialog — editing", () => {
  it("lists the boxes and the direction while nothing is chosen, and opens one from the list", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    expect(hasTestId("flow-box-text")).toBe(false);
    expect([...findTestId("flow-box-list").querySelectorAll("button")].map((button) => button.dataset.testid)).toEqual(["n1", "n2", "n3", "n4"].map((id) => `flow-box-list-${id}`));
    await choose("flow-direction", "LR");
    expect(readFlowCanvas().graph.direction).toBe("LR");
    await clickTestId("flow-box-list-n4");
    expect(findTestId<HTMLTextAreaElement>("flow-box-text").value).toBe("격리");
    expect(readFlowCanvas().boxId).toBe("n4");
  });

  it("edits the arrows out of the chosen box — text, target, a box in between, delete", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n2");
    await changeValue("flow-arrow-text-0", "적합");
    await choose("flow-arrow-target-1", "n1");
    expect(readArrows()).toEqual(["시작>기준에 맞나?", "기준에 맞나?>끝 적합", "기준에 맞나?>시작 아니오"]);
    await clickTestId("flow-arrow-insert-0");
    await changeValue("flow-box-text", "라벨");
    expect(readArrows()).toEqual(["시작>기준에 맞나?", "기준에 맞나?>라벨 적합", "라벨>끝", "기준에 맞나?>시작 아니오"]);
    await clickTestId("flow-box-n2");
    await clickTestId("flow-arrow-delete-1");
    expect(readArrows()).toEqual(["시작>기준에 맞나?", "기준에 맞나?>라벨 적합", "라벨>끝"]);
    expect(hasTestId("flow-arrow-1")).toBe(false);
  });

  it("marks the arrow chosen in the drawing", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await act(async () => readFlowCanvas().onSelectArrow(2));
    expect(findTestId("flow-arrow-1").getAttribute("aria-current")).toBe("true");
    expect(findTestId("flow-arrow-0").getAttribute("aria-current")).toBeNull();
  });

  it("adds a box of its own from the tools, and connects it from the drawing", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-decision");
    expect(readFlowCanvas().graph.boxes.at(-1)).toMatchObject({ id: "n5", kind: "decision", text: "" });
    expect(readArrows()).toHaveLength(3);
    await changeValue("flow-box-text", "다시?");
    await act(async () => readFlowCanvas().onConnect("n4", "n5"));
    expect(readFlowCanvas().boxId).toBe("n4");
    await act(async () => readFlowCanvas().onConnect("n5", "n1"));
    expect(readArrows().slice(3)).toEqual(["격리>다시?", "다시?>시작"]);
    expect(readFlowCanvas()).toMatchObject({ boxId: "n5", arrowIndex: 4 }); // 고른 화살표 곁에 답 도구가 뜬다
  });

  it("deletes a box with its arrows and shows the whole chart again", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n4");
    await clickTestId("flow-box-delete");
    expect(readArrows()).toEqual(["시작>기준에 맞나?", "기준에 맞나?>끝 예"]);
    expect(hasTestId("flow-box-n4")).toBe(false); // 새 그림을 기다리지 않는다
    expect(hasTestId("flow-box-list")).toBe(true);
    expect(document.activeElement).toBe(findTestId("flow-canvas"));
  });

  it("goes back to the chosen box in the drawing with Shift+Tab from the top of the right side", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-list-n2");
    const back = (id: string) =>
      act(async () => {
        findTestId(id).dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true }));
      });
    await back("flow-box-text");
    expect(document.activeElement).toBe(findTestId("flow-box-text"));
    await back("flow-box-kind-process");
    expect(document.activeElement).toBe(findTestId("flow-box-n2"));
  });

  it("shows a line break in an arrow's text as a space, and leaves it in the chart until it is edited", async () => {
    await mountDialog({ graph: updateArrow(makeSampleGraph(), 1, { text: "예\n적합" }) });
    await clickTestId("flow-box-n2");
    expect(findTestId<HTMLInputElement>("flow-arrow-text-0").value).toBe("예 적합");
    expect(readFlowCanvas().graph.arrows[1].text).toBe("예\n적합");
    await changeValue("flow-arrow-text-0", "예 부적합");
    expect(readFlowCanvas().graph.arrows[1].text).toBe("예 부적합");
  });
});

describe("FlowDialog — moving", () => {
  it("writes every cell once a box is dropped elsewhere, and none after the automatic layout", async () => {
    const { fetchMock } = await mountDialog({ graph: makeSampleGraph() });
    expect(findTestId<HTMLButtonElement>("flow-auto-layout").disabled).toBe(true);
    let isMoved = false;
    await act(async () => {
      isMoved = readFlowCanvas().onMove("n4", { row: 2, col: 2, isNewRow: false, isNewCol: false });
    });
    expect(isMoved).toBe(true);
    expect(readPlaces()).toEqual(["n1:1,1", "n2:2,1", "n3:3,1", "n4:2,2"]);
    await waitForDrawing();
    expect(findTestId("flow-box-n4").dataset).toMatchObject({ row: "2", col: "2" });

    await clickTestId("flow-auto-layout");
    expect(readPlaces()).toEqual(["n1", "n2", "n3", "n4"]);
    await clickTestId("flow-undo");
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)[0].graph.boxes.map(({ row, col }) => [row, col])).toEqual([[1, 1], [2, 1], [3, 1], [2, 2]]);
  });

  it("tells the drawing when a box was dropped where it was", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    expect(readFlowCanvas().onMove("n1", { row: 1, col: 1, isNewRow: false, isNewCol: false })).toBe(false);
    expect(findTestId<HTMLButtonElement>("flow-undo").disabled).toBe(true);
  });

  it("moves with the arrow keys and says where the box went once it is drawn", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await act(async () => readFlowCanvas().onStep("n4", "right"));
    await act(async () => readFlowCanvas().onStep("n4", "up"));
    await waitForDrawing();
    expect(readPlaces()).toEqual(["n1:1,1", "n2:2,1", "n3:3,1", "n4:3,2"]);
    expect(findTestId("flow-dialog").querySelector('[role="status"]')?.textContent).toBe("Moved to row 3, column 2");
  });

  it("writes the cell of a box that was only added to a chart someone laid out", async () => {
    const { fetchMock } = await mountDialog({ graph: makeSampleGraph() });
    await act(async () => readFlowCanvas().onMove("n4", { row: 2, col: 2, isNewRow: false, isNewCol: false }));
    await clickTestId("flow-add-process");
    await waitForDrawing();
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)[0].graph.boxes.at(-1)).toMatchObject({ id: "n5", row: 4, col: 1 });
  });
});

describe("FlowDialog — a link of a box", () => {
  const readLink = (id: string) => readFlowCanvas().graph.boxes.find((box) => box.id === id)?.link;

  it("is chosen from the same window as in the text, shows where it goes, and is one step to undo", async () => {
    const { handlers } = await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n4");
    expect(readTestId("flow-box-link")).toBe(MESSAGES.en["insert.link"]);
    await clickTestId("flow-box-link");
    expect(handlers.onListPlaces).toHaveBeenCalledTimes(1); // 방금 쓴 문단에도 표지가 붙게
    await clickTestId("doc-link-option-b-wash");
    expect(hasTestId("doc-link-picker")).toBe(false);
    expect([readLink("n4"), readTestId("flow-box-link")]).toEqual(["b-wash", "5.3.2 세척액 순환"]);
    expect(document.activeElement).toBe(findTestId("flow-box-link"));

    await clickTestId("flow-undo");
    expect([readLink("n4"), readTestId("flow-box-link")]).toEqual([null, MESSAGES.en["insert.link"]]);
    await clickTestId("flow-redo");
    expect(readLink("n4")).toBe("b-wash");
  });

  it("can be chosen from the tools over the box, changed, and taken off", async () => {
    const { fetchMock } = await mountDialog({ graph: updateBox(makeSampleGraph(), "n4", { link: "b-tabl" }) });
    await clickTestId("flow-box-n4");
    expect(readTestId("flow-box-link")).toBe("표 1. 조건");
    await act(async () => readFlowCanvas().onLink("n4"));
    await clickTestId("doc-link-option-b-wash");
    expect(readTestId("flow-box-link")).toBe("5.3.2 세척액 순환");
    await clickTestId("flow-box-link-remove");
    expect(readLink("n4")).toBeNull();
    expect(document.activeElement).toBe(findTestId("flow-box-link"));
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)[0].graph.boxes.find(({ id }) => id === "n4")?.link).toBeNull();
  });

  it("tells a link to an ordinary paragraph from one that leads nowhere", async () => {
    const graph = updateBox(updateBox(makeSampleGraph(), "n1", { link: "b-para" }), "n4", { link: "b-gone" });
    await mountDialog({ graph });
    await clickTestId("flow-box-n1");
    expect(readTestId("flow-box-link")).toBe(MESSAGES.en["doc-link.paragraph"]);
    await clickTestId("flow-box-n4");
    expect(readTestId("flow-box-link")).toBe(MESSAGES.en["doc-link.missing"]);
    expect(findTestId("flow-box-link").querySelector(".text-danger")).not.toBeNull();
  });

  it("keeps the drawing and its history to itself while the places are searched", async () => {
    const { handlers } = await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n4");
    await clickTestId("flow-box-kind-decision");
    await clickTestId("flow-box-link");
    expect(await pressUndo(findTestId("doc-link-search"))).toBe(false); // 찾기 칸의 되돌리기
    expect(readFlowCanvas().graph.boxes.find(({ id }) => id === "n4")?.kind).toBe("decision");
    await act(async () => findTestId("doc-link-picker").dispatchEvent(new Event("cancel", { cancelable: true })));
    await settle();
    expect(hasTestId("doc-link-picker")).toBe(false);
    expect([hasTestId("flow-dialog"), hasTestId("flow-unsaved"), handlers.onClose.mock.calls.length]).toEqual([true, false, 0]); // 안쪽 창의 Esc는 그 창만 닫는다
  });
});

describe("FlowDialog — undo", () => {
  it("takes edits back and forward, the typing of one field in one step", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n4");
    await changeValue("flow-box-text", "격");
    await changeValue("flow-box-text", "격리한다");
    await clickTestId("flow-box-kind-terminal");
    await clickTestId("flow-undo");
    expect(readFlowCanvas().graph.boxes[3]).toMatchObject({ kind: "process", text: "격리한다" });
    await clickTestId("flow-undo");
    expect(readFlowCanvas().graph.boxes[3]).toMatchObject({ kind: "process", text: "격리" });
    expect(findTestId<HTMLButtonElement>("flow-undo").disabled).toBe(true);
    await clickTestId("flow-redo");
    expect(readFlowCanvas().graph.boxes[3].text).toBe("격리한다");
  });

  it("follows Ctrl+Z and Ctrl+Shift+Z anywhere in the window", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-box-n4");
    await clickTestId("flow-box-kind-decision");
    await pressUndo(findTestId("flow-apply"));
    expect(readFlowCanvas().graph.boxes[3].kind).toBe("process");
    await pressUndo(findTestId("flow-box-n1"), { key: "Z", shiftKey: true });
    expect(readFlowCanvas().graph.boxes[3].kind).toBe("decision");
  });

  it("leaves text typed into a field to that field, but takes back a box that was only just added", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-process"); // 포커스가 새 상자의 글 칸에 있다
    await changeValue("flow-box-text", "라벨");
    expect(await pressUndo(findTestId("flow-box-text"))).toBe(false); // 브라우저가 그 칸에서 되돌린다
    expect(readFlowCanvas().graph.boxes.at(-1)?.text).toBe("라벨");

    await clickTestId("flow-add-process");
    expect(await pressUndo(findTestId("flow-box-text"))).toBe(true);
    expect(readFlowCanvas().graph.boxes.map(({ text }) => text).slice(3)).toEqual(["격리", "라벨"]);
  });

  it("goes on to the edit before once the typing was taken back in the field, and leaves redoing it to the field", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-process");
    await changeValue("flow-box-text", "라벨");
    await changeValue("flow-box-text", ""); // 브라우저가 되돌린 글도 이렇게 온다
    expect(await pressUndo(findTestId("flow-box-text"), { key: "Z", shiftKey: true })).toBe(false);
    expect(await pressUndo(findTestId("flow-box-text"))).toBe(true);
    expect(readFlowCanvas().graph.boxes).toHaveLength(4);
    expect(hasTestId("flow-box-text")).toBe(false);
  });

  it("shows the whole chart when the chosen box is undone away", async () => {
    await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-process");
    expect(hasTestId("flow-box-text")).toBe(true);
    await clickTestId("flow-undo");
    expect(hasTestId("flow-box-list")).toBe(true);
  });
});

describe("FlowDialog — lines that were not read", () => {
  const issue = (line: number, text: string): Issue => ({ code: "flowchart_syntax", severity: "block", line, args: { text }, block_id: null, fix: [] });

  it("lists them before they are lost", async () => {
    await mountDialog({ graph: makeSampleGraph(), issues: [issue(3, "subgraph QA"), issue(7, "click n1 callback")] });
    expect(readTestId("flow-lost-lines")).toContain(MESSAGES.en["flow.lost-lines"]);
    expect([...findTestId("flow-lost-lines").querySelectorAll("li")].map((line) => line.textContent)).toEqual(["subgraph QA", "click n1 callback"]);
  });

  it("says that everything is replaced when no box was read", async () => {
    const empty: FlowGraph = { direction: "TD", boxes: [], arrows: [], comments: [] };
    await mountDialog({ graph: empty, issues: [issue(1, "sequenceDiagram"), { ...issue(0, ""), code: "flowchart_empty", args: {} }] });
    expect(readTestId("flow-lost-lines")).toContain(MESSAGES.en["flow.lost-all"]);
    expect(findTestId<HTMLButtonElement>("flow-apply").disabled).toBe(true); // 상자 없는 흐름도는 얼리지 못한다
  });

  it("says nothing when every line was read", async () => {
    await mountDialog({ graph: makeSampleGraph(), issues: [{ ...issue(3, ""), code: "flowchart_branch", severity: "warn", args: { box: "x" } }] });
    expect(hasTestId("flow-lost-lines")).toBe(false);
  });
});

describe("FlowDialog — applying", () => {
  function stubCopy() {
    const copied: { text: string; isInDialog: boolean }[] = [];
    Object.defineProperty(document, "execCommand", {
      configurable: true,
      value: () => {
        const area = document.querySelector<HTMLTextAreaElement>("textarea[readonly]");
        copied.push({ text: area?.value ?? "", isInDialog: area?.closest("dialog") !== null });
        return true;
      },
    });
    return copied;
  }

  it("sends the block it came from and hands on what the server wrote, as it is", async () => {
    const { fetchMock, handlers } = await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)).toEqual([{ graph: makeSampleGraph(), markdown: BLOCK }]);
    expect(handlers.onApply.mock.calls).toEqual([[WRITTEN]]);
    expect(hasTestId("flow-error")).toBe(false);
  });

  it("keeps the window and offers the text when the source could not take it", async () => {
    const copied = stubCopy();
    await mountDialog({ graph: makeSampleGraph(), onApply: () => false });
    await clickTestId("flow-apply");
    expect(readTestId("flow-error")).toBe(MESSAGES.en["flow.not-applied"]);
    expect(readTestId("flow-copy")).toBe(MESSAGES.en["flow.copy"]);
    await clickTestId("flow-copy");
    expect(copied).toEqual([{ text: WRITTEN, isInDialog: true }]); // 창 밖은 inert라 평문 HTTP의 복사가 먹지 않는다
    await clickTestId("flow-box-n1");
    await changeValue("flow-box-text", "처음");
    expect(hasTestId("flow-error")).toBe(false); // 고치면 지난 까닭은 거둔다
  });

  it("writes a fence of its own to copy when the block is not a flowchart any more", async () => {
    const copied = stubCopy();
    const { fetchMock, handlers } = await mountDialog(
      { graph: makeSampleGraph() },
      { [FORMAT]: (init) => (JSON.parse(String(init?.body)).markdown === null ? json(200, { markdown: WRITTEN }) : json(422, { detail: { code: "not_a_flowchart" } })) },
    );
    await clickTestId("flow-apply");
    expect(readTestId("flow-error")).toBe(`Could not write the flowchart — ${MESSAGES.en["rule.not_a_flowchart"]}`);
    expect(readBodies(fetchMock, FORMAT).map(({ markdown }) => markdown)).toEqual([BLOCK, null]);
    await clickTestId("flow-copy");
    expect(copied.map(({ text }) => text)).toEqual([WRITTEN]);
    expect(handlers.onApply).not.toHaveBeenCalled();
  });

  it("does not write a chart too large to draw — it could not be opened again — and keeps the last drawing", async () => {
    await mountDialog({ graph: makeSampleGraph() }, { [DRAW]: TOO_BIG });
    await clickTestId("flow-add-process");
    await waitForDrawing();
    expect(readTestId("flow-error")).toBe(MESSAGES.en["flow.too-big"]);
    expect(findTestId<HTMLButtonElement>("flow-apply").disabled).toBe(true);
    expect(hasTestId("flow-draw-again")).toBe(false); // 같은 그래프는 다시 청해도 같은 답이다
    expect(hasTestId("flow-box-n1")).toBe(true);
    await clickTestId("flow-undo");
    expect(hasTestId("flow-error")).toBe(false);
    expect(findTestId<HTMLButtonElement>("flow-apply").disabled).toBe(false);
  });

  it("draws before it writes, so a chart too large does not slip in while its drawing is on the way", async () => {
    const { fetchMock, handlers } = await mountDialog({ graph: makeSampleGraph() }, { [DRAW]: TOO_BIG });
    await clickTestId("flow-add-process");
    await clickTestId("flow-apply"); // 그림을 청하기도 전에
    expect(listCalls(fetchMock)).toEqual([DRAW]);
    expect(readTestId("flow-error")).toBe(MESSAGES.en["flow.too-big"]);
    expect(handlers.onApply).not.toHaveBeenCalled();
  });

  it("writes the cells of the chart as it is now, not of the last drawing", async () => {
    const graph = makeSampleGraph();
    const placed = { ...graph, boxes: graph.boxes.map((box, index) => ({ ...box, row: index + 1, col: 1 })) };
    const { fetchMock } = await mountDialog({ graph: placed });
    await clickTestId("flow-add-process");
    await clickTestId("flow-apply");
    expect(listCalls(fetchMock)).toEqual([DRAW, FORMAT]);
    expect(readBodies(fetchMock, FORMAT)[0].graph.boxes.map(({ row }) => row)).not.toContain(null);
  });

  it("draws again when asked — also when the very first drawing did not come", async () => {
    let isUp = false;
    await mountDialog({}, { [DRAW]: (init) => (isUp ? json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }) : json(503, {})) });
    expect(readTestId("flow-error")).toBe(`The drawing did not come — ${MESSAGES.en["status.503"]}`);
    expect(hasTestId("flow-box-n1")).toBe(false);
    isUp = true;
    await clickTestId("flow-draw-again");
    expect(hasTestId("flow-error")).toBe(false);
    expect(hasTestId("flow-box-n1")).toBe(true);
  });

  it.each([
    ["the sign-in ended", () => json(401, { detail: "missing bearer token" }), MESSAGES.en["status.401"]],
    ["the server failed", () => json(503, {}), MESSAGES.en["status.503"]],
    [
      "the connection broke",
      () => {
        throw new TypeError("Failed to fetch");
      },
      MESSAGES.en["error.network"],
    ],
  ])("keeps the window and gives the boxes and arrows as text when %s", async (_name, refuse, reason) => {
    const copied = stubCopy();
    const { handlers, store } = await mountDialog({ graph: makeSampleGraph() }, { [FORMAT]: refuse });
    await clickTestId("flow-box-n4");
    await changeValue("flow-box-text", "20분 동안 그린 것");
    await waitForDrawing();
    await clickTestId("flow-apply");
    expect(readTestId("flow-error")).toBe(`Could not write the flowchart — ${reason}`);
    expect(readTestId("flow-copy")).toBe(MESSAGES.en["flow.copy-outline"]); // 원문에 붙여도 흐름도가 되지 않는 글이다
    await clickTestId("flow-copy");
    expect(copied).toEqual([
      {
        text: ["1. Start/end: 시작", "   → 2. 기준에 맞나?", "2. Decision: 기준에 맞나?", "   → 3. 끝 (예)", "   → 4. 20분 동안 그린 것 (아니오)", "3. Start/end: 끝", "4. Process: 20분 동안 그린 것"].join("\n"),
        isInDialog: true,
      },
    ]);
    expect(handlers.onApply).not.toHaveBeenCalled();
    expect(store.kept?.graph.boxes[3].text).toBe("20분 동안 그린 것");
    expect(hasTestId("flow-signin")).toBe(false); // 로그인이 없는 dev 모드
  });

  it("cannot be edited or undone while the server writes the text", async () => {
    let answer: (response: Response) => void = () => undefined;
    const { handlers } = await mountDialog({ graph: makeSampleGraph(), onApply: () => false }, { [FORMAT]: () => new Promise<Response>((resolve) => (answer = resolve)) });
    await clickTestId("flow-add-process");
    await clickTestId("flow-apply");
    expect(findTestId("flow-canvas").closest("[inert]")).not.toBeNull();
    expect(await pressUndo(document.body)).toBe(true); // 브라우저에도 맡기지 않는다
    expect(readFlowCanvas().graph.boxes).toHaveLength(5);
    await act(async () => answer(json(200, { markdown: WRITTEN })));
    await settle();
    expect(handlers.onApply.mock.calls).toEqual([[WRITTEN]]);
    expect(findTestId("flow-canvas").closest("[inert]")).toBeNull();
  });

  it("does not write into the source when the answer comes after the window was left", async () => {
    let answer: (response: Response) => void = () => undefined;
    const { handlers } = await mountDialog({ graph: makeSampleGraph() }, { [FORMAT]: () => new Promise<Response>((resolve) => (answer = resolve)) });
    await clickTestId("flow-apply");
    await clickTestId("flow-cancel");
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
    await act(async () => answer(json(200, { markdown: WRITTEN })));
    await settle();
    expect(handlers.onApply).not.toHaveBeenCalled();
  });
});

describe("FlowDialog — the sign-in ended", () => {
  const SIGNED_OUT = () => json(401, { detail: "missing bearer token" });

  it("goes to sign in from inside the window, with the drawing kept", async () => {
    const onSignIn = vi.fn(() => true);
    const { store } = await mountDialog({ graph: makeSampleGraph(), onSignIn }, { [FORMAT]: SIGNED_OUT });
    await clickTestId("flow-add-process");
    await waitForDrawing();
    await clickTestId("flow-apply");
    expect(readTestId("flow-signin-note")).toBe(MESSAGES.en["flow.signin-keeps"]);
    await clickTestId("flow-signin");
    expect(onSignIn).toHaveBeenCalledTimes(1);
    expect(store.kept).toEqual({ origin: ORIGIN, graph: readFlowCanvas().graph });
  });

  it("offers it as soon as a drawing is refused, but not for other failures", async () => {
    let answer = SIGNED_OUT;
    await mountDialog({ graph: makeSampleGraph(), onSignIn: () => true }, { [DRAW]: () => answer() });
    await clickTestId("flow-add-process");
    await waitForDrawing();
    expect(hasTestId("flow-signin")).toBe(true);
    answer = () => json(503, {});
    await clickTestId("flow-draw-again");
    await waitForDrawing();
    expect(readTestId("flow-error")).toContain(MESSAGES.en["status.503"]);
    expect(hasTestId("flow-signin")).toBe(false);
  });

  it("does not leave when the tab could not keep the drawing", async () => {
    const onSignIn = vi.fn(() => true);
    await mountDialog({ graph: makeSampleGraph(), onSignIn, canKeep: false }, { [FORMAT]: SIGNED_OUT });
    await clickTestId("flow-add-process");
    await waitForDrawing();
    await clickTestId("flow-apply");
    await clickTestId("flow-signin");
    expect(onSignIn).not.toHaveBeenCalled();
    expect(readTestId("flow-signin-note")).toBe(MESSAGES.en["editor.auth.keep-failed"]);
    expect(hasTestId("flow-copy")).toBe(true);
  });
});

describe("FlowDialog — what stays in the tab", () => {
  it("is the drawing as it is now, and nothing once it was taken back, applied or thrown away", async () => {
    const { store } = await mountDialog({ graph: makeSampleGraph() });
    expect(store.kept).toBeNull();
    await clickTestId("flow-add-process");
    await changeValue("flow-box-text", "라벨");
    expect(store.kept).toEqual({ origin: ORIGIN, graph: readFlowCanvas().graph });
    await clickTestId("flow-undo");
    await clickTestId("flow-undo");
    expect(store.kept).toBeNull();

    await clickTestId("flow-redo");
    expect(store.kept?.graph.boxes).toHaveLength(5);
    await clickTestId("flow-cancel");
    expect(store.kept).not.toBeNull();
    await clickTestId("flow-leave");
    expect(store.kept).toBeNull();
  });

  it("goes once the source took it, and not before", async () => {
    let isTaken = false;
    const { store } = await mountDialog({ onApply: () => isTaken });
    await changeValue("flow-box-text", "칭량한다");
    expect(store.kept?.origin).toEqual(NEW_ORIGIN);
    await clickTestId("flow-apply");
    expect(store.kept).not.toBeNull();
    isTaken = true;
    await clickTestId("flow-apply");
    expect(store.kept).toBeNull();
  });

  it("stays when the screen was left before the server answered", async () => {
    let answer: (response: Response) => void = () => undefined;
    stubApi({ [DRAW]: (init) => json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }), [FORMAT]: () => new Promise<Response>((resolve) => (answer = resolve)) });
    const onApply = vi.fn(() => true);
    const drop = vi.fn();
    function Screen() {
      const [isHere, setIsHere] = useState(true);
      return (
        <>
          <button type="button" data-testid="go-elsewhere" onClick={() => setIsHere(false)} />
          {isHere ? <FlowDialog lang="ko" source={null} kept={null} keeper={{ keep: () => true, drop }} places={NO_PLACES} onListPlaces={() => undefined} onSignIn={null} onApply={onApply} onClose={() => undefined} /> : null}
        </>
      );
    }
    await renderUi(<Screen />);
    await settle();
    await changeValue("flow-box-text", "칭량한다");
    await clickTestId("flow-apply");
    await clickTestId("go-elsewhere");
    await act(async () => answer(json(200, { markdown: WRITTEN })));
    await settle();
    expect(onApply).not.toHaveBeenCalled();
    expect(drop).not.toHaveBeenCalled();
  });
});

describe("FlowDialog — going on with a drawing", () => {
  const drawnBefore = (): FlowGraph => updateBox(makeSampleGraph(), "n4", { text: "격리하고 알린다" });
  const makeKept = (origin: FlowOrigin = ORIGIN): KeptFlow => ({ origin, graph: drawnBefore() });
  const isInert = (id: string) => findTestId(id).closest("[inert]") !== null;

  it("asks first, with the flowchart as it is in the source behind", async () => {
    const { store, handlers } = await mountDialog({ graph: makeSampleGraph(), kept: makeKept() });
    expect(findTestId("flow-kept").dataset.kind).toBe("same");
    expect(readTestId("flow-kept")).toContain(MESSAGES.en["flow.kept.same"]);
    expect(document.activeElement).toBe(findTestId("flow-kept-resume"));
    expect(readFlowCanvas().graph).toEqual(makeSampleGraph());
    expect([isInert("flow-canvas"), isInert("flow-add-process"), findTestId<HTMLButtonElement>("flow-apply").disabled]).toEqual([true, true, true]);
    expect(await pressUndo(document.body)).toBe(true);

    await clickTestId("flow-cancel"); // 정하지 않고 닫는다 — 다음에 또 묻는다
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
    expect(store.kept).toEqual(makeKept());
  });

  it("goes on where it was left, and forgets it once applied", async () => {
    const { fetchMock, handlers, store } = await mountDialog({ graph: makeSampleGraph(), kept: makeKept() });
    await clickTestId("flow-kept-resume");
    expect(hasTestId("flow-kept")).toBe(false);
    expect(readFlowCanvas().graph).toEqual(drawnBefore());
    expect(isInert("flow-canvas")).toBe(false);
    expect(findTestId<HTMLButtonElement>("flow-undo").disabled).toBe(true); // 원문의 것으로 되돌아가지는 않는다
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)).toEqual([{ graph: drawnBefore(), markdown: BLOCK }]);
    expect(handlers.onApply.mock.calls).toEqual([[WRITTEN]]);
    expect(store.kept).toBeNull();
  });

  it("asks before it is closed, although nothing was drawn since", async () => {
    const { handlers } = await mountDialog({ graph: makeSampleGraph(), kept: makeKept() });
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-cancel");
    expect(hasTestId("flow-unsaved")).toBe(true);
    expect(handlers.onClose).not.toHaveBeenCalled();
  });

  it("throws it away when told to, and starts from the source", async () => {
    const { store } = await mountDialog({ graph: makeSampleGraph(), kept: makeKept() });
    await clickTestId("flow-kept-discard");
    expect(store.kept).toBeNull();
    expect(readFlowCanvas().graph).toEqual(makeSampleGraph());
    expect(isInert("flow-canvas")).toBe(false);
  });

  it("starts a new flowchart over with the text ready to write when the old one is thrown away", async () => {
    await mountDialog({ kept: { origin: NEW_ORIGIN, graph: drawnBefore() } });
    expect(findTestId("flow-kept").dataset.kind).toBe("same");
    await clickTestId("flow-kept-discard");
    expect(document.activeElement).toBe(findTestId("flow-box-text"));
    expect(readArrows()).toEqual(["시작>처리", "처리>끝"]);
  });

  it("tells when the source changed meanwhile, and replaces it only after asking", async () => {
    const before = { ...ORIGIN, markdown: "```mermaid\nflowchart TD\n    n1\n```" };
    const { fetchMock, handlers, store } = await mountDialog({ graph: makeSampleGraph(), kept: makeKept(before) });
    expect(findTestId("flow-kept").dataset.kind).toBe("changed");
    expect(readTestId("flow-kept")).toContain(MESSAGES.en["flow.kept.changed"]);
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-add-process");
    expect(store.kept?.origin).toEqual(before); // 또 떠났다 와도 바뀐 것으로 안다
    await clickTestId("flow-apply");
    expect(readTestId("flow-overwrite")).toBe(MESSAGES.en["flow.overwrite"]);
    expect(document.activeElement).toBe(findTestId("flow-overwrite-stay"));
    await clickTestId("flow-overwrite-stay");
    expect(listCalls(fetchMock)).not.toContain(FORMAT);
    await clickTestId("flow-apply");
    await clickTestId("flow-overwrite-apply");
    expect(readBodies(fetchMock, FORMAT)[0].markdown).toBe(BLOCK); // 지금 원문의 줄에 쓴다
    expect(handlers.onApply).toHaveBeenCalledTimes(1);
    expect(store.kept).toBeNull();
  });

  it("puts it in as a new one when its flowchart is gone from the source", async () => {
    const { fetchMock, store } = await mountDialog({ kept: makeKept() });
    expect(findTestId("flow-kept").dataset.kind).toBe("gone");
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-apply");
    expect(readBodies(fetchMock, FORMAT)).toEqual([{ graph: drawnBefore(), markdown: null }]);
    expect(store.kept).toBeNull();
  });

  it("does not give a new box the number of one the source still has", async () => {
    const graph = makeSampleGraph();
    await mountDialog({ graph, kept: { origin: ORIGIN, graph: { ...graph, boxes: graph.boxes.slice(0, 3), arrows: graph.arrows.slice(0, 2) } } });
    await clickTestId("flow-kept-resume");
    await clickTestId("flow-add-process");
    expect(readFlowCanvas().graph.boxes.map(({ id }) => id)).toEqual(["n1", "n2", "n3", "n5"]);
  });
});

describe("FlowDialog — closing", () => {
  async function pressEscape() {
    await act(async () => {
      findTestId("flow-dialog").dispatchEvent(new Event("cancel", { cancelable: true }));
    });
  }

  it("closes at once when nothing was changed, or everything was undone", async () => {
    const { handlers } = await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-process");
    await clickTestId("flow-undo");
    await clickTestId("flow-box-n4");
    await changeValue("flow-box-text", "격리한다");
    await changeValue("flow-box-text", "격리"); // 친 것을 그 칸에서 되돌렸다
    await pressEscape();
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("asks once after a change, and again after drawing on", async () => {
    const { handlers } = await mountDialog({ graph: makeSampleGraph() });
    await clickTestId("flow-add-process");
    await clickTestId("flow-cancel");
    expect(readTestId("flow-unsaved")).toBe(MESSAGES.en["flow.unsaved"]);
    await clickTestId("flow-stay");
    expect(hasTestId("flow-unsaved")).toBe(false);
    await pressEscape();
    await changeValue("flow-box-text", "더 그린다"); // 물음을 두고 이어 그렸다
    expect(hasTestId("flow-unsaved")).toBe(false);
    await pressEscape();
    expect(handlers.onClose).not.toHaveBeenCalled();
    await pressEscape(); // 물은 뒤 또 닫으려 하면 닫는다
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("discards when told to, and warns before the page itself is left", async () => {
    const leave = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    const { handlers } = await mountDialog({ graph: makeSampleGraph() });
    expect(leave()).toBe(false);
    await clickTestId("flow-add-process");
    expect(leave()).toBe(true);
    await clickTestId("flow-cancel");
    await clickTestId("flow-leave");
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });
});
