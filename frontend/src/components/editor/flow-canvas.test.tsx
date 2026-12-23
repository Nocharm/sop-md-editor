// 흐름도 그림 칸 시험 — 진짜 React Flow를 jsdom에 띄워, 서버 그림이 그대로 놓이는지와 글쇠 · 누름이 칸 단위의 부탁으로 나가는지 본다.
// 크기는 jsdom이 재지 못해 칸을 700 × 600으로 못 박는다. 끌기와 변에서 잇기는 사건의 자리로 계산되므로 여기서도 보지만, 진짜 마우스 · 확대 · 모양은 브라우저 스모크의 몫이다.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { FlowPoint } from "@/lib/api-flowchart";
import { findCenter } from "@/lib/flow-geometry";
import { deleteBox, updateArrow, updateBox, type DrawnFlow } from "@/lib/flow-model";
import { findTestId, hasTestId, installDomHarness, renderUi, settle } from "@/test-utils/dom-harness";
import { makeBox, makeDrawn, makeGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";

import { FlowCanvas, type FlowCanvasHandle, type FlowCanvasProps } from "./flow-canvas";

installDomHarness();

const GRAPH = makeSampleGraph();
const DRAWN: DrawnFlow = makeDrawn(GRAPH);

let handle: FlowCanvasHandle | null = null;
let update: (patch: Partial<FlowCanvasProps>) => void = () => undefined;

async function mountCanvas(initial: Partial<FlowCanvasProps> = {}) {
  const calls = {
    onSelectBox: vi.fn(),
    onSelectArrow: vi.fn(),
    onMove: vi.fn(() => true),
    onStep: vi.fn(),
    onConnect: vi.fn(),
    onDeleteBox: vi.fn(),
    onDeleteArrow: vi.fn(),
    onWrite: vi.fn(),
    onTypeBox: vi.fn(),
    onChangeKind: vi.fn(),
    onLink: vi.fn(),
    onAddBeside: vi.fn(),
    onAddAt: vi.fn(),
    onConnectNew: vi.fn(),
    onRewire: vi.fn(),
    onTypeArrow: vi.fn(),
    onInsertOnArrow: vi.fn(),
  };
  function Host() {
    const [patch, setPatch] = useState<Partial<FlowCanvasProps>>(initial);
    update = (next) => setPatch((current) => ({ ...current, ...next }));
    return (
      <FlowCanvas
        handleRef={(next) => {
          handle = next;
        }}
        graph={GRAPH}
        drawn={DRAWN}
        isPending={false}
        boxId={null}
        arrowIndex={null}
        answers={["예", "아니오"]}
        issues={[]}
        writingId={null}
        {...calls}
        {...patch}
      />
    );
  }
  await renderUi(<Host />);
  return calls;
}

async function press(target: Element, key: string, extra: KeyboardEventInit = {}): Promise<boolean> {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...extra });
  await act(async () => target.dispatchEvent(event));
  return event.defaultPrevented;
}

async function click(target: Element) {
  await act(async () => target.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true })));
}

const PANE = { width: 700, height: 600 };

/** 그림의 자리(pt) → 화면(px) — 지금 보기의 자리와 배율로 */
function toScreen([x, y]: FlowPoint) {
  const transform = document.querySelector<HTMLElement>(".react-flow__viewport")?.style.transform ?? "";
  const [left, top, zoom] = (transform.match(/-?[\d.]+/g) ?? []).map(Number);
  return { clientX: x * zoom + left, clientY: y * zoom + top };
}

declare const jsdom: { window: Window }; // vitest의 jsdom 환경이 내놓는 것 — window는 갈아 끼운 것이라 사건의 view로 받지 않는다

// d3-drag는 사건의 view(창)에서 움직임을 듣는다 — 문서에 쏘면 그 창까지 올라간다
async function fireMouse(target: EventTarget, type: string, at: FlowPoint) {
  await act(async () => target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: jsdom.window, button: 0, ...toScreen(at) })));
}

const START_MOVE = 6; // 끌기로 치는 거리를 넘기는 첫 움직임 — React Flow는 여기부터 상자를 옮긴다

/** 상자를 끈다 — 가운데가 그 자리에 오게. release가 거짓이면 쥔 채로 */
async function dragBox(id: string, [x, y]: FlowPoint, release = true) {
  const from = findCenter(DRAWN.drawing?.boxes.find((box) => box.id === id) ?? { x: 0, y: 0, w: 0, h: 0 });
  const to: FlowPoint = [x + START_MOVE, y];
  await fireMouse(findTestId(`flow-box-${id}`), "mousedown", from);
  await fireMouse(document, "mousemove", [from[0] + START_MOVE, from[1]]);
  await fireMouse(document, "mousemove", to);
  if (release) await fireMouse(document, "mouseup", to);
}

function readCenter(id: string): FlowPoint {
  const [, x, y] = /translate\((.+)px,(.+)px\)/.exec(findTestId(`flow-box-${id}`).style.transform) ?? [];
  return [Math.round(Number(x) + 44), Math.round(Number(y) + 11)];
}

beforeEach(() => {
  handle = null;
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(PANE.width);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(PANE.height);
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, PANE.width, PANE.height));
  Object.defineProperty(document, "elementFromPoint", { value: () => null, configurable: true }); // jsdom에 없다 — 손 밑의 점 대신 가까운 점으로 찾는다
});

describe("FlowCanvas — what the server drew", () => {
  it("puts every box where it was drawn, with its lines of text and its place", async () => {
    await mountCanvas();
    const box = findTestId("flow-box-n2");
    const drawn = DRAWN.drawing?.boxes[1];
    expect(box.style.transform).toBe(`translate(${drawn?.x}px,${drawn?.y}px)`);
    expect(box.style.width).toBe("88px");
    expect(box.style.visibility).toBe("visible");
    expect(box.dataset).toMatchObject({ kind: "decision", row: "2", col: "1" });
    expect(box.getAttribute("aria-label")).toBe("Decision: 기준에 맞나?, row 2, column 1");
    const text = box.querySelector("text");
    expect([text?.textContent, text?.getAttribute("x"), text?.getAttribute("y")]).toEqual(["기준에 맞나?", "44", "14"]); // 상자 안의 자리로
    expect(findTestId("flow-box-n1").querySelector("rect")?.getAttribute("rx")).toBe("11");
  });

  it("draws the lines of the server under the boxes and the answers over them", async () => {
    await mountCanvas({ arrowIndex: 1 });
    const line = findTestId("flow-line-1");
    const [from, to] = DRAWN.drawing?.arrows[1].points ?? [];
    expect(line.querySelector("path")?.getAttribute("d")).toBe(`M${from.join(" ")}L${to.join(" ")}`);
    expect(line.closest("svg")?.style.zIndex).toBe("-1");
    expect(line.dataset.picked).toBe("");
    const answers = [...findTestId("flow-canvas").querySelectorAll('.react-flow__viewport-portal svg:last-of-type text')].map((text) => text.textContent);
    expect(answers).toEqual(["예", "아니오"]);
  });

  it("takes a deleted box and its lines away before the new drawing comes, and keeps a line whose text was edited", async () => {
    await mountCanvas();
    await act(async () => update({ graph: deleteBox(updateArrow(GRAPH, 1, { text: "네" }), "n4"), isPending: true }));
    expect(hasTestId("flow-box-n4")).toBe(false);
    expect(hasTestId("flow-line-2")).toBe(false);
    await act(async () => update({ graph: updateArrow(GRAPH, 1, { text: "네" }) }));
    expect(hasTestId("flow-line-1")).toBe(true);
  });

  it("says so when there is no box, and while the first drawing is on its way", async () => {
    await mountCanvas({ graph: { ...GRAPH, boxes: [], arrows: [] }, drawn: { graph: GRAPH, drawing: null } });
    expect(findTestId("flow-canvas-note").textContent).toBe("There are no boxes. Drag one here from the left.");
    await act(async () => update({ graph: GRAPH, drawn: null, isPending: true }));
    expect(findTestId("flow-canvas-note").textContent).toBe("Drawing…");
    await act(async () => update({ drawn: DRAWN, isPending: false }));
    expect(hasTestId("flow-canvas-note")).toBe(false);
    expect(hasTestId("flow-box-n1")).toBe(true);
  });
});

describe("FlowCanvas — without a mouse", () => {
  it("has every box in the Tab order, in the order they are written, and chooses the one with the focus", async () => {
    const calls = await mountCanvas();
    const boxes = [...findTestId("flow-canvas").querySelectorAll<HTMLElement>(".react-flow__node")];
    expect(boxes.map(({ dataset, tabIndex }) => [dataset.testid, tabIndex])).toEqual(["n1", "n2", "n3", "n4"].map((id) => [`flow-box-${id}`, 0]));
    await act(async () => findTestId("flow-box-n3").focus());
    expect(calls.onSelectBox.mock.calls).toEqual([["n3"]]);
  });

  it("moves with the arrow keys, edits with Enter and deletes with Delete or Backspace", async () => {
    const calls = await mountCanvas({ boxId: "n4" });
    const box = findTestId("flow-box-n4");
    for (const key of ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]) expect(await press(box, key), key).toBe(true);
    expect(calls.onStep.mock.calls).toEqual([["n4", "up"], ["n4", "down"], ["n4", "left"], ["n4", "right"]]);
    await press(box, "Enter");
    await press(box, "F2");
    await press(box, "Delete");
    await press(box, "Backspace");
    expect(calls.onWrite.mock.calls).toEqual([["n4"], ["n4"]]);
    expect(calls.onDeleteBox.mock.calls).toEqual([["n4"], ["n4"]]);
    expect(await press(box, "ArrowUp", { ctrlKey: true })).toBe(false);
    expect(await press(box, "a")).toBe(false);
  });

  it("deletes the chosen line only from the drawing itself, not from its zoom buttons", async () => {
    const calls = await mountCanvas({ boxId: "n2", arrowIndex: 2 });
    await press(findTestId("flow-zoom-in"), "Delete");
    expect(calls.onDeleteArrow).not.toHaveBeenCalled();
    await press(findTestId("flow-canvas"), "Delete");
    expect(calls.onDeleteArrow.mock.calls).toEqual([[2]]);
  });

  it("gives the focus to a box or to the drawing when asked", async () => {
    await mountCanvas();
    await act(async () => handle?.focusBox("n2"));
    expect(document.activeElement).toBe(findTestId("flow-box-n2"));
    await act(async () => handle?.focusPane());
    expect(document.activeElement).toBe(findTestId("flow-canvas"));
  });
});

describe("FlowCanvas — the view", () => {
  const readView = () => document.querySelector<HTMLElement>(".react-flow__viewport")?.style.transform;

  it("goes to a chosen box that is out of sight, and stays put for one that is in sight", async () => {
    const boxes = Array.from({ length: 30 }, (_, index) => makeBox(`b${index}`, { row: index + 1, col: 1 }));
    const graph = makeGraph(boxes);
    await mountCanvas({ graph, drawn: makeDrawn(graph) });
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 10)); // React Flow는 한 박자 뒤에 보기를 내준다
    });
    const start = readView();
    await act(async () => update({ boxId: "b2" }));
    expect(readView()).toBe(start);
    await act(async () => update({ boxId: "b29" }));
    await settle();
    const { clientY } = toScreen(findCenter(makeDrawn(graph).drawing?.boxes[29] ?? { x: 0, y: 0, w: 0, h: 0 }));
    expect(readView()).not.toBe(start);
    expect(clientY).toBeGreaterThan(0);
    expect(clientY).toBeLessThan(PANE.height);
  });
});

describe("FlowCanvas — dragging", () => {
  // 견본의 칸: 행 가운데 13 · 53 · 93 · 133, 첫 열 가운데 46, 둘째 열이 생기면 160
  it("asks for the cell a box is dropped in, and for a new row between two", async () => {
    const calls = await mountCanvas();
    await dragBox("n4", [160, 53]);
    await dragBox("n4", [46, 73]);
    expect(calls.onMove.mock.calls).toEqual([
      ["n4", { row: 2, col: 2, isNewRow: false, isNewCol: true }],
      ["n4", { row: 3, col: 1, isNewRow: true, isNewCol: false }],
    ]);
    expect(calls.onStep).not.toHaveBeenCalled();
  });

  it("follows the hand with straight lines and shows where the box will go", async () => {
    await mountCanvas();
    const lineTo = () => findTestId("flow-line-2").querySelector("path")?.getAttribute("d");
    const drawn = lineTo();
    await dragBox("n4", [160, 53], false);
    expect(readCenter("n4")).toEqual([160, 53]);
    expect(lineTo()).not.toBe(drawn);
    expect(findTestId("flow-line-1").querySelector("path")?.getAttribute("d")).toBe(`M46 53L46 93`); // 이어지지 않은 선은 그대로
    expect(hasTestId("flow-drop-mark")).toBe(true);
    await fireMouse(document, "mouseup", [160 + START_MOVE, 53]);
    expect(hasTestId("flow-drop-mark")).toBe(false);
  });

  it("leaves a dropped box where it is until the new drawing comes, then goes by the drawing", async () => {
    await mountCanvas({ onMove: () => { update({ isPending: true }); return true; } });
    await dragBox("n4", [170, 60]);
    expect(readCenter("n4")).toEqual([170, 60]);
    const next = { ...GRAPH, boxes: GRAPH.boxes.map((box, index) => ({ ...box, row: index === 3 ? 2 : index + 1, col: index === 3 ? 2 : 1 })) };
    await act(async () => update({ graph: next, drawn: makeDrawn(next), isPending: false }));
    expect(readCenter("n4")).toEqual([160, 53]);
  });

  it("puts a box back at once when it was dropped where it was, or when the new drawing failed", async () => {
    await mountCanvas({ onMove: () => false });
    await dragBox("n4", [50, 130]);
    expect(readCenter("n4")).toEqual([46, 133]);
    await act(async () => update({ onMove: () => { update({ isPending: true }); return true; } }));
    await dragBox("n4", [160, 53]);
    await act(async () => update({ isPending: false })); // 그리지 못했다 — 앞 그림이 그대로다
    expect(readCenter("n4")).toEqual([46, 133]);
  });
});

describe("FlowCanvas — connecting", () => {
  async function connect(id: string, side: string, from: FlowPoint, to: FlowPoint) {
    await fireMouse(findTestId(`flow-handle-${id}-${side}`), "mousedown", from);
    await fireMouse(document, "mousemove", [from[0] + START_MOVE, from[1]]);
    await fireMouse(document, "mousemove", to);
    await fireMouse(document, "mouseup", to);
  }

  it("connects to the box under the hand — on a dot or anywhere inside it", async () => {
    const calls = await mountCanvas();
    await connect("n4", "right", [90, 133], [46, 2]); // n1의 위쪽 점
    await connect("n4", "right", [90, 133], [70, 97]); // n3의 안쪽
    expect(calls.onConnect.mock.calls).toEqual([["n4", "n1"], ["n4", "n3"]]);
    expect(calls.onMove).not.toHaveBeenCalled();
  });

  it("makes a new box where it is dropped on the empty ground, and nothing on the box it came from", async () => {
    const calls = await mountCanvas();
    await connect("n4", "right", [90, 133], [400, 133]);
    await connect("n4", "right", [90, 133], [50, 133]);
    expect(calls.onConnect).not.toHaveBeenCalled();
    expect(calls.onConnectNew.mock.calls).toEqual([["n4", { row: 4, col: 2, isNewRow: false, isNewCol: true }]]);
  });

  it("adds a box on the side whose + is clicked — but has none where an arrow comes in or leaves with its answer", async () => {
    const calls = await mountCanvas({ boxId: "n4" });
    await click(findTestId("flow-handle-n4-right"));
    expect(calls.onAddBeside.mock.calls).toEqual([["n4", "right"]]);
    expect(calls.onSelectBox).not.toHaveBeenCalled(); // 상자를 고르는 누름이 아니다
    expect([hasTestId("flow-handle-n1-bottom"), hasTestId("flow-handle-n1-top")]).toEqual([true, true]);
    const entered = [...document.querySelectorAll('[data-testid^="flow-handle-n2-"]')].length;
    expect(entered).toBeLessThan(4);
  });
});

describe("FlowCanvas — writing on the drawing", () => {
  function type(field: Element, value: string) {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field) as object, "value")?.set?.call(field, value);
    return act(async () => field.dispatchEvent(new Event("input", { bubbles: true })));
  }

  it("has the text of the box ready to write over, and is done with Enter — the box keeps the focus", async () => {
    const calls = await mountCanvas({ boxId: "n4", writingId: "n4" });
    const writer = findTestId<HTMLTextAreaElement>("flow-box-writer");
    expect([document.activeElement, writer.value]).toEqual([writer, "격리"]);
    await type(writer, "격리 보관");
    expect(calls.onTypeBox.mock.calls).toEqual([["n4", "격리 보관"]]);
    expect(await press(writer, "ArrowUp")).toBe(false); // 글 안에서 움직이는 글쇠다 — 상자를 옮기지 않는다
    expect(await press(writer, "Enter", { shiftKey: true })).toBe(false);
    expect(calls.onWrite).not.toHaveBeenCalled();
    await press(writer, "Enter");
    expect(calls.onWrite.mock.calls).toEqual([[null]]);
    expect(document.activeElement).toBe(findTestId("flow-box-n4"));
  });

  it("gives back the first text with Escape, without closing the window", async () => {
    const calls = await mountCanvas({ boxId: "n4", writingId: "n4" });
    const writer = findTestId<HTMLTextAreaElement>("flow-box-writer");
    await type(writer, "다른 글");
    expect(await press(writer, "Escape")).toBe(true);
    expect(calls.onTypeBox.mock.calls.at(-1)).toEqual(["n4", "격리"]);
    expect(calls.onWrite.mock.calls).toEqual([[null]]);
  });

  it("offers the answers on an arrow out of a decision, and takes any other text", async () => {
    const calls = await mountCanvas({ boxId: "n2", arrowIndex: 1 });
    expect(findTestId("flow-answer-0").getAttribute("aria-pressed")).toBe("true");
    expect(hasTestId("flow-box-tools")).toBe(false); // 화살표를 골랐으면 상자의 도구는 거둔다
    await click(findTestId("flow-answer-1"));
    await type(findTestId("flow-arrow-tools-text"), "조건부");
    expect(calls.onTypeArrow.mock.calls).toEqual([[1, "아니오"], [1, "조건부"]]);
    await click(findTestId("flow-arrow-tools-insert"));
    await click(findTestId("flow-arrow-tools-delete"));
    expect([calls.onInsertOnArrow.mock.calls, calls.onDeleteArrow.mock.calls]).toEqual([[[1]], [[1]]]);
    await act(async () => update({ boxId: "n1", arrowIndex: 0 }));
    expect(hasTestId("flow-answer-0")).toBe(false); // 처리 · 시작에서 나가는 화살표에는 답이 없다
  });
});

describe("FlowCanvas — a link of a box", () => {
  const LINKED = updateBox(GRAPH, "n4", { link: "b-wash" });

  it("has a button for it among the tools of the picked box, pressed when there is one", async () => {
    const calls = await mountCanvas({ graph: LINKED, drawn: makeDrawn(LINKED), boxId: "n1" });
    expect(findTestId("flow-tool-link").getAttribute("aria-pressed")).toBe("false");
    await click(findTestId("flow-tool-link"));
    expect(calls.onLink.mock.calls).toEqual([["n1"]]);
    await act(async () => update({ boxId: "n4" }));
    expect(findTestId("flow-tool-link").getAttribute("aria-pressed")).toBe("true");
  });

  it("draws the mark of the server inside the linked box only", async () => {
    await mountCanvas({ graph: LINKED, drawn: makeDrawn(LINKED) });
    expect(findTestId("flow-link-mark-n4").getAttribute("d")).toBe("M81 7L86 2M83 2L86 2L86 5"); // 상자 안의 자리로
    expect(hasTestId("flow-link-mark-n1")).toBe(false);
  });
});

describe("FlowCanvas — what is missing", () => {
  it("counts the ends and takes the person to the box the server found", async () => {
    const issue = { code: "flowchart_unlinked", severity: "warn" as const, line: 0, args: { box: "격리", id: "n4" }, block_id: null, fix: [] };
    const calls = await mountCanvas({ issues: [issue] });
    expect(["starts", "ends", "branch", "unlinked"].map((key) => findTestId(`flow-check-${key}`).dataset.ok)).toEqual(["true", "true", "true", "false"]);
    expect(hasTestId("flow-check-empty")).toBe(false);
    await click(findTestId("flow-check-unlinked").querySelector("button") as Element);
    expect(calls.onSelectBox.mock.calls).toEqual([["n4"]]);
  });
});

describe("FlowCanvas — clicking", () => {
  it("chooses a box or a line, nothing on the empty ground, and edits on a double click", async () => {
    const calls = await mountCanvas();
    await click(findTestId("flow-box-n1"));
    await click(findTestId("flow-line-2").querySelector("path") as SVGPathElement);
    await click(findTestId("flow-canvas").querySelector(".react-flow__pane") as Element);
    expect(calls.onSelectBox.mock.calls).toEqual([["n1"], [null]]);
    expect(calls.onSelectArrow.mock.calls).toEqual([[2]]);
    await act(async () => findTestId("flow-box-n1").dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
    expect(calls.onWrite.mock.calls).toEqual([["n1"]]);
  });

  it("makes a box where the empty ground is clicked twice", async () => {
    const calls = await mountCanvas();
    const ground = findTestId("flow-canvas").querySelector(".react-flow__pane") as Element;
    await act(async () => ground.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 2, ...toScreen([300, 93]) })));
    expect(calls.onAddAt.mock.calls).toEqual([["process", { row: 3, col: 2, isNewRow: false, isNewCol: true }]]);
  });

  it("has a + to connect from on each free side of a box", async () => {
    await mountCanvas();
    for (const side of ["top", "right", "bottom", "left"]) expect(hasTestId(`flow-handle-n1-${side}`), side).toBe(true); // 시작 상자로는 아무것도 들어오지 않는다
  });
});
