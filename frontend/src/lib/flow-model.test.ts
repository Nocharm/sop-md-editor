// 흐름도 모델 시험 — 칸 옮기기(가까운 칸 · 새 행과 열 · 자리 바꾸기) · 끼우기 · 다음 상자 · 잇기 · 고치기 · 지우기 · 방향 · 자동 배치, 새 그림이 오기 전의 고침, 되돌리기 기록과 새 상자 번호.
import { describe, expect, it } from "vitest";

import { makeArrow, makeBox, makeDrawn, makeGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";

import type { FlowGraph } from "./api-flowchart";
import {
  addBox,
  addBoxAt,
  addBoxBeside,
  addBranchAt,
  addNextBox,
  clearCells,
  connectBoxes,
  countEnds,
  createBox,
  createBoxId,
  createHistory,
  createStarterGraph,
  deleteArrow,
  deleteBox,
  endTyping,
  findArrowIndex,
  insertBoxOnArrow,
  isPinned,
  listOutgoing,
  matchDrawnArrow,
  moveBox,
  pinDrawnCells,
  recordEdit,
  redoEdit,
  rewireArrow,
  setDirection,
  stepBox,
  undoEdit,
  updateArrow,
  updateBox,
  type DropSpot,
} from "./flow-model";

/** 상자마다 "id:행,열" — 자리가 없으면 "id" */
function readPlaces(graph: FlowGraph): string[] {
  return graph.boxes.map(({ id, row, col }) => (row === null ? id : `${id}:${row},${col}`));
}

function readArrows(graph: FlowGraph): string[] {
  return graph.arrows.map(({ source, target, text }) => `${source}>${target}${text ? ` ${text}` : ""}`);
}

const cell = (row: number, col: number): DropSpot => ({ row, col, isNewRow: false, isNewCol: false });
const newRow = (row: number, col: number): DropSpot => ({ row, col, isNewRow: true, isNewCol: false });
const newCol = (row: number, col: number): DropSpot => ({ row, col, isNewRow: false, isNewCol: true });

/** 자동 배치 세 상자 한 줄 — 그림의 칸은 1,1 · 2,1 · 3,1 */
const CHAIN = makeGraph([makeBox("a"), makeBox("b"), makeBox("c")], [makeArrow("a", "b"), makeArrow("b", "c")]);

describe("createStarterGraph", () => {
  it("starts with start, process and end, connected and laid out by the server", () => {
    const graph = createStarterGraph({ start: "시작", process: "처리", end: "끝" });
    expect(graph.boxes.map(({ id, kind, text }) => [id, kind, text])).toEqual([
      ["n1", "terminal", "시작"],
      ["n2", "process", "처리"],
      ["n3", "terminal", "끝"],
    ]);
    expect(readArrows(graph)).toEqual(["n1>n2", "n2>n3"]);
    expect(isPinned(graph)).toBe(false);
  });
});

describe("moveBox", () => {
  it("writes the drawn cell of every box once one is moved, so nothing else shifts", () => {
    expect(readPlaces(moveBox(CHAIN, makeDrawn(CHAIN), "c", cell(1, 2)))).toEqual(["a:1,1", "b:2,1", "c:1,2"]);
  });

  it("swaps the two boxes when one is dropped on the other", () => {
    expect(readPlaces(moveBox(CHAIN, makeDrawn(CHAIN), "a", cell(3, 1)))).toEqual(["a:3,1", "b:2,1", "c:1,1"]);
  });

  it("opens a new row between two rows and closes the row it left", () => {
    expect(readPlaces(moveBox(CHAIN, makeDrawn(CHAIN), "c", newRow(2, 1)))).toEqual(["a:1,1", "b:3,1", "c:2,1"]);
  });

  it("opens a new column on either side", () => {
    const drawn = makeDrawn(CHAIN);
    expect(readPlaces(moveBox(CHAIN, drawn, "b", newCol(2, 2)))).toEqual(["a:1,1", "b:2,2", "c:3,1"]);
    expect(readPlaces(moveBox(CHAIN, drawn, "b", newCol(2, 1)))).toEqual(["a:1,2", "b:2,1", "c:3,2"]);
  });

  it("changes nothing when the box stays where it is, so an automatic layout stays automatic", () => {
    const drawn = makeDrawn(CHAIN);
    expect(moveBox(CHAIN, drawn, "b", cell(2, 1))).toBe(CHAIN);
    expect(moveBox(CHAIN, drawn, "b", newRow(2, 1))).toBe(CHAIN); // 제 행 바로 위에 낀 새 행 — 비운 행이 접혀 그대로다
    expect(moveBox(CHAIN, drawn, "none", cell(1, 1))).toBe(CHAIN);
  });

  it("leaves no gap in the cells it writes", () => {
    const gappy = makeGraph([makeBox("a", { row: 1, col: 1 }), makeBox("b", { row: 4, col: 1 }), makeBox("c", { row: 9, col: 5 })]);
    expect(readPlaces(moveBox(gappy, makeDrawn(gappy), "b", cell(2, 2)))).toEqual(["a:1,1", "b:2,2", "c:3,2"]);
  });

  it("keeps an earlier move when the next one comes before the new drawing", () => {
    const drawn = makeDrawn(CHAIN); // 아직 처음 그림
    const once = moveBox(CHAIN, drawn, "c", cell(1, 2));
    expect(readPlaces(moveBox(once, drawn, "b", cell(1, 1)))).toEqual(["a:2,1", "b:1,1", "c:1,2"]);
  });

  it("uses the drawn cells while only a text has changed since the drawing", () => {
    const typed = updateBox(CHAIN, "a", { text: "글" });
    expect(readPlaces(moveBox(typed, makeDrawn(CHAIN), "c", cell(1, 2)))).toEqual(["a:1,1", "b:2,1", "c:1,2"]);
  });

  it("leaves a box that is not drawn yet to the server and cannot move it", () => {
    const added = addBox(CHAIN, createBox("d", "process"));
    const drawn = makeDrawn(CHAIN);
    expect(moveBox(added, drawn, "d", cell(1, 2))).toBe(added);
    expect(readPlaces(moveBox(added, drawn, "c", cell(1, 2)))).toEqual(["a:1,1", "b:2,1", "c:1,2", "d"]);
  });
});

describe("stepBox", () => {
  it("moves one cell, swapping with a box that is there", () => {
    const drawn = makeDrawn(CHAIN);
    expect(readPlaces(stepBox(CHAIN, drawn, "b", "right"))).toEqual(["a:1,1", "b:2,2", "c:3,1"]);
    expect(readPlaces(stepBox(CHAIN, drawn, "b", "up"))).toEqual(["a:2,1", "b:1,1", "c:3,1"]);
  });

  it("opens a new row or column past the first one, unless the box is alone there", () => {
    const drawn = makeDrawn(CHAIN);
    expect(stepBox(CHAIN, drawn, "a", "up")).toBe(CHAIN);
    expect(readPlaces(stepBox(CHAIN, drawn, "b", "left"))).toEqual(["a:1,2", "b:2,1", "c:3,2"]);
    const wide = makeGraph([makeBox("a", { row: 1, col: 1 }), makeBox("b", { row: 1, col: 2 })]);
    expect(readPlaces(stepBox(wide, makeDrawn(wide), "b", "up"))).toEqual(["a:2,1", "b:1,2"]);
  });

  it("steps again before the new drawing has come", () => {
    const drawn = makeDrawn(CHAIN);
    const once = stepBox(CHAIN, drawn, "c", "right");
    expect(readPlaces(stepBox(once, drawn, "c", "up"))).toEqual(["a:1,1", "b:2,1", "c:2,2"]);
  });
});

describe("pinDrawnCells", () => {
  it("writes the cell of a box that was only added to a chart someone laid out", () => {
    const pinned = addBox(moveBox(CHAIN, makeDrawn(CHAIN), "c", cell(1, 2)), createBox("d", "process"));
    expect(readPlaces(pinned)).toEqual(["a:1,1", "b:2,1", "c:1,2", "d"]);
    expect(readPlaces(pinDrawnCells(pinned, makeDrawn(pinned)))).toEqual(["a:1,1", "b:2,1", "c:1,2", "d:3,1"]);
  });

  it("leaves an automatic chart automatic, and does not guess before the drawing has come", () => {
    expect(pinDrawnCells(CHAIN, makeDrawn(CHAIN))).toBe(CHAIN);
    const pinned = addBox(moveBox(CHAIN, makeDrawn(CHAIN), "c", cell(1, 2)), createBox("d", "process"));
    expect(pinDrawnCells(pinned, makeDrawn(CHAIN))).toBe(pinned);
  });
});

describe("setDirection · clearCells", () => {
  it("turns the cells with the direction", () => {
    const pinned = moveBox(CHAIN, makeDrawn(CHAIN), "c", cell(1, 2));
    const turned = setDirection(pinned, "LR");
    expect(turned.direction).toBe("LR");
    expect(readPlaces(turned)).toEqual(["a:1,1", "b:1,2", "c:2,1"]);
    expect(setDirection(turned, "LR")).toBe(turned);
    expect(readPlaces(setDirection(CHAIN, "LR"))).toEqual(["a", "b", "c"]);
  });

  it("goes back to the automatic layout", () => {
    expect(readPlaces(clearCells(moveBox(CHAIN, makeDrawn(CHAIN), "c", cell(1, 2))))).toEqual(["a", "b", "c"]);
    expect(clearCells(CHAIN)).toBe(CHAIN);
  });
});

describe("insertBoxOnArrow", () => {
  const box = createBox("n9", "process");

  it("puts the box into the arrow, keeping the answer beside the decision", () => {
    const graph = insertBoxOnArrow(makeSampleGraph(), null, 1, box);
    expect(readArrows(graph)).toEqual(["n1>n2", "n2>n9 예", "n9>n3", "n2>n4 아니오"]);
    expect(graph.boxes.map(({ id }) => id)).toEqual(["n1", "n2", "n9", "n3", "n4"]);
  });

  it("makes room in a chart someone laid out — a row in a column, a column in a row", () => {
    const pinned = makeGraph(
      [makeBox("a", { row: 1, col: 1 }), makeBox("b", { row: 2, col: 1 }), makeBox("c", { row: 1, col: 2 })],
      [makeArrow("a", "b"), makeArrow("a", "c"), makeArrow("b", "a")],
    );
    const drawn = makeDrawn(pinned);
    expect(readPlaces(insertBoxOnArrow(pinned, drawn, 0, box))).toEqual(["a:1,1", "n9:2,1", "b:3,1", "c:1,2"]);
    expect(readPlaces(insertBoxOnArrow(pinned, drawn, 1, box))).toEqual(["a:1,1", "n9:1,2", "b:2,1", "c:1,3"]);
    expect(readPlaces(insertBoxOnArrow(pinned, drawn, 2, box))).toEqual(["a:1,1", "b:3,1", "n9:2,1", "c:1,2"]);
  });

  it("uses a free cell between the two when there is one, and leaves the rest to the server", () => {
    const loose = makeGraph([makeBox("a", { row: 1, col: 1 }), makeBox("b", { row: 3, col: 1 }), makeBox("c", { row: 2, col: 2 })], [makeArrow("a", "b"), makeArrow("a", "c")]);
    const drawn = makeDrawn(loose);
    expect(readPlaces(insertBoxOnArrow(loose, drawn, 0, box))).toEqual(["a:1,1", "n9:2,1", "b:3,1", "c:2,2"]);
    expect(readPlaces(insertBoxOnArrow(loose, drawn, 1, box))).toEqual(["a:1,1", "n9", "b:3,1", "c:2,2"]);
  });
});

describe("addNextBox", () => {
  const box = createBox("n9", "process");

  it("goes between a step and what follows it", () => {
    expect(readArrows(addNextBox(CHAIN, null, "a", box))).toEqual(["a>n9", "n9>b", "b>c"]);
  });

  it("starts a new branch from a decision, and an arrow from a box that leads nowhere", () => {
    expect(readArrows(addNextBox(makeSampleGraph(), null, "n2", box))).toEqual(["n1>n2", "n2>n3 예", "n2>n4 아니오", "n2>n9"]);
    expect(readArrows(addNextBox(CHAIN, null, "c", box))).toEqual(["a>b", "b>c", "c>n9"]);
  });
});

describe("connecting and editing", () => {
  it("connects two boxes once, and never a box to itself", () => {
    const connected = connectBoxes(CHAIN, "a", "c");
    expect(readArrows(connected)).toEqual(["a>b", "b>c", "a>c"]);
    expect(connectBoxes(connected, "a", "c")).toBe(connected);
    expect(connectBoxes(CHAIN, "a", "a")).toBe(CHAIN);
    expect(findArrowIndex(connected, "a", "c")).toBe(2);
    expect(findArrowIndex(connected, "c", "a")).toBeNull();
  });

  it("allows a second arrow between the same two when the first has its own answer", () => {
    expect(readArrows(connectBoxes(makeSampleGraph(), "n2", "n3"))).toEqual(["n1>n2", "n2>n3 예", "n2>n4 아니오", "n2>n3"]);
  });

  it("changes a box and an arrow, and hands the same chart back when nothing changed", () => {
    const graph = updateArrow(updateBox(CHAIN, "b", { kind: "decision", text: "맞나?" }), 1, { target: "a", text: "아니오" });
    expect(graph.boxes[1]).toMatchObject({ id: "b", kind: "decision", text: "맞나?" });
    expect(readArrows(graph)).toEqual(["a>b", "b>a 아니오"]);
    expect(updateBox(CHAIN, "b", { kind: "process" })).toBe(CHAIN);
    const linked = updateBox(CHAIN, "b", { link: "b-wash" });
    expect(linked.boxes.map(({ link }) => link)).toEqual([null, "b-wash", null]);
    expect(updateBox(linked, "b", { link: "b-wash" })).toBe(linked);
    expect(updateBox(linked, "b", { link: null })).toEqual(CHAIN);
    expect(updateArrow(CHAIN, 0, { text: "" })).toBe(CHAIN);
  });

  it("deletes a box with the arrows that touch it, and an arrow alone", () => {
    const graph = deleteBox(CHAIN, "b");
    expect([graph.boxes.map(({ id }) => id), readArrows(graph)]).toEqual([["a", "c"], []]);
    expect(readArrows(deleteArrow(CHAIN, 0))).toEqual(["b>c"]);
  });

  it("lists the arrows out of a box with their places", () => {
    expect(listOutgoing(makeSampleGraph(), "n2").map(({ arrow, index }) => [index, arrow.target])).toEqual([[1, "n3"], [2, "n4"]]);
  });
});

describe("matchDrawnArrow", () => {
  it("finds the drawn arrows in the chart edited since", () => {
    const graph = makeSampleGraph();
    expect(matchDrawnArrow(updateArrow(graph, 1, { text: "네" }), graph, 1)).toBe(1); // 글만 고쳤다
    const shorter = deleteArrow(graph, 0);
    expect([0, 1, 2].map((index) => matchDrawnArrow(shorter, graph, index))).toEqual([null, 0, 1]);
    expect(matchDrawnArrow(updateArrow(graph, 1, { target: "n1" }), graph, 1)).toBeNull();
  });
});

describe("history", () => {
  const start = createHistory(CHAIN);

  it("goes back and forward one edit at a time", () => {
    const once = recordEdit(start, connectBoxes(CHAIN, "a", "c"));
    const twice = recordEdit(once, deleteBox(once.present, "b"));
    const back = undoEdit(undoEdit(twice));
    expect(back.present).toBe(CHAIN);
    expect(undoEdit(back)).toBe(back);
    expect(redoEdit(redoEdit(back)).present).toBe(twice.present);
    expect(redoEdit(twice)).toBe(twice);
  });

  it("takes text typed into one field back in one step, and forgets what was undone after a new edit", () => {
    const typed = ["ㄱ", "가", "가나"].reduce((history, text) => recordEdit(history, updateBox(history.present, "a", { text }), "text:a"), start);
    expect(typed.past).toHaveLength(1);
    const other = recordEdit(typed, updateBox(typed.present, "b", { text: "다" }), "text:b");
    expect(undoEdit(other).present.boxes[0].text).toBe("가나");
    expect(undoEdit(undoEdit(other)).present).toBe(CHAIN);
    const branched = recordEdit(undoEdit(typed), deleteArrow(CHAIN, 0));
    expect(branched.future).toEqual([]);
  });

  it("takes back separately what was typed after a break", () => {
    const first = recordEdit(start, updateBox(CHAIN, "a", { text: "가" }), "text:a");
    const second = recordEdit(endTyping(first), updateBox(first.present, "a", { text: "가나" }), "text:a");
    expect(undoEdit(second).present.boxes[0].text).toBe("가");
    expect(endTyping(start)).toBe(start);
  });

  it("keeps nothing of typing that was taken back to the text before it", () => {
    const added = recordEdit(start, addBox(CHAIN, makeBox("n1")));
    const typed = recordEdit(added, updateBox(added.present, "n1", { text: "라" }), "text:n1");
    const restored = recordEdit(typed, updateBox(typed.present, "n1", { text: added.present.boxes[3].text }), "text:n1");
    expect(restored.present).toBe(added.present);
    expect(restored.mergeKey).toBeNull();
    expect(undoEdit(restored).present).toBe(CHAIN); // 다음 되돌리기는 상자를 더한 것으로 간다
  });

  it("records nothing for an edit that changed nothing", () => {
    expect(recordEdit(start, CHAIN)).toBe(start);
  });
});

describe("createBoxId", () => {
  it("does not reuse the number of a box the source still has, when going on with a drawing that dropped it", () => {
    const opened = makeGraph([makeBox("n1"), makeBox("n2"), makeBox("n3")]);
    expect(createBoxId(createHistory(deleteBox(opened, "n3")), opened)).toBe("n4");
  });

  it("counts on from the highest number", () => {
    const numbered = makeGraph([makeBox("n2"), makeBox("n11"), makeBox("step-40")]);
    expect(createBoxId(createHistory(CHAIN), CHAIN)).toBe("n1");
    expect(createBoxId(createHistory(numbered), numbered)).toBe("n12");
  });

  it("does not reuse the number of a box deleted in this window", () => {
    const graph = makeGraph([makeBox("n1"), makeBox("n2")]);
    expect(createBoxId(recordEdit(createHistory(graph), deleteBox(graph, "n2")), graph)).toBe("n3");
    expect(createBoxId(undoEdit(recordEdit(createHistory(graph), addBox(graph, makeBox("n3")))), graph)).toBe("n4"); // 다시 하기로 돌아올 수 있다
  });
});

describe("boxes made on the drawing", () => {
  const drawn = makeDrawn(CHAIN);
  const box = createBox("x", "process");

  it("puts a new box in the cell it was dropped in, and writes every cell from then on", () => {
    expect(readPlaces(addBoxAt(CHAIN, drawn, box, cell(2, 2)))).toEqual(["a:1,1", "b:2,1", "c:3,1", "x:2,2"]);
    expect(readPlaces(addBoxAt(CHAIN, drawn, box, newRow(2, 1)))).toEqual(["a:1,1", "b:3,1", "c:4,1", "x:2,1"]);
  });

  it("makes a row below a cell that is taken — no box loses its place", () => {
    expect(readPlaces(addBoxAt(CHAIN, drawn, box, cell(2, 1)))).toEqual(["a:1,1", "b:2,1", "c:4,1", "x:3,1"]);
  });

  it("leaves the place to the server while a box is not drawn yet, and takes the first box", () => {
    expect(readPlaces(addBoxAt(addBox(CHAIN, createBox("y", "process")), drawn, box, cell(2, 2)))).toEqual(["a", "b", "c", "y", "x"]);
    expect(readPlaces(addBoxAt(makeGraph([]), null, box, cell(1, 1)))).toEqual(["x:1,1"]);
  });

  it("connects a box made at the end of a dragged line, and writes it after the one it came from", () => {
    const next = addBranchAt(CHAIN, drawn, "a", box, cell(1, 2));
    expect([readPlaces(next), readArrows(next).at(-1)]).toEqual([["a:1,1", "x:1,2", "b:2,1", "c:3,1"], "a>x"]);
  });

  it("goes on with the flow on the side the flow goes, and branches off on the others", () => {
    expect(readArrows(addBoxBeside(CHAIN, drawn, "a", "bottom", box))).toEqual(readArrows(addNextBox(CHAIN, drawn, "a", box)));
    const right = addBoxBeside(CHAIN, drawn, "b", "right", box);
    expect([readPlaces(right), readArrows(right).at(-1)]).toEqual([["a:1,1", "b:2,1", "x:2,2", "c:3,1"], "b>x"]);
    expect(readPlaces(addBoxBeside(CHAIN, drawn, "b", "left", box))).toEqual(["a:1,2", "b:2,2", "x:2,1", "c:3,2"]); // 왼쪽 끝이면 열을 새로 끼운다
    expect(readPlaces(addBoxBeside(CHAIN, drawn, "b", "top", box))).toEqual(["a:1,1", "b:3,1", "x:2,1", "c:4,1"]); // 위 칸이 찼다
  });
});

describe("rewireArrow", () => {
  it("moves one end of an arrow and keeps its text", () => {
    const sample = makeSampleGraph(); // n1>n2 · n2>n3 예 · n2>n4 아니오
    expect(readArrows(rewireArrow(sample, 1, "target", "n1"))).toEqual(["n1>n2", "n2>n1 예", "n2>n4 아니오"]);
    expect(readArrows(rewireArrow(sample, 2, "source", "n3"))).toEqual(["n1>n2", "n2>n3 예", "n3>n4 아니오"]);
  });

  it("changes nothing for the same box, for itself, for a box that is gone or for a double", () => {
    const sample = connectBoxes(makeSampleGraph(), "n1", "n4");
    expect(rewireArrow(sample, 0, "target", "n2")).toBe(sample);
    expect(rewireArrow(sample, 0, "target", "n1")).toBe(sample);
    expect(rewireArrow(sample, 0, "target", "n9")).toBe(sample);
    expect(rewireArrow(sample, 0, "target", "n4")).toBe(sample);
  });
});

describe("countEnds", () => {
  it("counts the start/end boxes nothing enters, and the ones nothing leaves", () => {
    expect(countEnds(makeSampleGraph())).toEqual({ starts: 1, ends: 1 });
    expect(countEnds(addBox(makeSampleGraph(), createBox("n5", "terminal")))).toEqual({ starts: 1, ends: 1 }); // 이어지지 않은 것은 어느 쪽도 아니다
  });
});
