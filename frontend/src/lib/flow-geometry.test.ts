// 흐름도 자리 셈 시험 — 놓은 자리 → 칸 · 새 행과 열, 놓일 자리의 표시, 끄는 동안의 곧은 선, 여는 때와 고른 상자가 밖일 때의 보기.
import { describe, expect, it } from "vitest";

import { CELL_HEIGHT, CELL_WIDTH, COLUMN_STEP, drawGraph, makeBox, makeGraph, ROW_STEP } from "@/test-utils/flow-fixtures";

import type { FlowDrawing, FlowPoint } from "./api-flowchart";
import { buildStraightArrow, computeRevealView, computeStartView, findArrowMiddle, findCenter, findDropSpot, findToolsSide, hasPoint, measureDropMark } from "./flow-geometry";

/** 두 행 두 열 — 칸 (1,1) · (2,2)에 상자. 행 2~24 · 42~64, 열 2~90 · 116~204 */
function drawTwoByTwo(): FlowDrawing {
  const drawing = drawGraph(makeGraph([makeBox("a", { row: 1, col: 1 }), makeBox("b", { row: 2, col: 2 })]));
  if (!drawing) throw new Error("the sample was not drawn");
  return drawing;
}

const DRAWING = drawTwoByTwo();
const [FIRST_X, FIRST_Y] = findCenter(DRAWING.boxes[0]);

function readSpot(point: FlowPoint): string {
  const { row, col, isNewRow, isNewCol } = findDropSpot(DRAWING, point);
  return `${row}${isNewRow ? "+" : ""},${col}${isNewCol ? "+" : ""}`;
}

describe("findDropSpot", () => {
  it("takes the cell the box is dropped in", () => {
    expect(readSpot([FIRST_X, FIRST_Y])).toBe("1,1");
    expect(readSpot([FIRST_X + COLUMN_STEP, FIRST_Y])).toBe("1,2");
    expect(readSpot([FIRST_X, FIRST_Y + ROW_STEP])).toBe("2,1");
  });

  it("opens a row or a column only in the middle of a gap — near a row it is that row", () => {
    expect(readSpot([FIRST_X, 33])).toBe("2+,1"); // 행 사이 24~42의 가운데
    expect(readSpot([FIRST_X, 26])).toBe("1,1");
    expect(readSpot([FIRST_X, 40])).toBe("2,1");
    expect(readSpot([103, FIRST_Y])).toBe("1,2+"); // 열 사이 90~116의 가운데
  });

  it("opens one past the edge, however far the box is dropped", () => {
    expect(readSpot([FIRST_X, 900])).toBe("3+,1");
    expect(readSpot([FIRST_X, -300])).toBe("1+,1");
    expect(readSpot([5000, FIRST_Y])).toBe("1,3+");
    expect(readSpot([FIRST_X, 66])).toBe("2,1"); // 가장자리에서 조금 벗어난 것은 그 칸
  });
});

describe("measureDropMark", () => {
  it("marks the cell, and a thin line where a row opens between two", () => {
    expect(measureDropMark(DRAWING, findDropSpot(DRAWING, [FIRST_X + COLUMN_STEP, FIRST_Y]))).toEqual({ x: 116, y: 2, w: CELL_WIDTH, h: CELL_HEIGHT });
    expect(measureDropMark(DRAWING, findDropSpot(DRAWING, [FIRST_X, 33]))).toEqual({ x: 2, y: 32, w: CELL_WIDTH, h: 2 });
  });

  it("marks a whole cell past the edge", () => {
    const right = measureDropMark(DRAWING, findDropSpot(DRAWING, [500, FIRST_Y]));
    expect(right.x).toBeGreaterThan(204);
    expect(right.w).toBe(CELL_WIDTH);
    expect(measureDropMark(DRAWING, findDropSpot(DRAWING, [FIRST_X, -300])).y).toBeLessThan(0);
  });
});

describe("buildStraightArrow", () => {
  const source = { kind: "process" as const, x: 0, y: 0, w: 80, h: 20 };

  it("runs from border to border and ends in a head", () => {
    const arrow = buildStraightArrow(source, { ...source, y: 100 });
    expect(arrow?.points[0]).toEqual([40, 20]);
    expect(arrow?.head[0]).toEqual([40, 100]);
    expect(arrow?.points[1]).toEqual([40, 94.5]);
  });

  it("stops at the slanted side of a decision", () => {
    const decision = { kind: "decision" as const, x: 200, y: -30, w: 80, h: 80 };
    expect(buildStraightArrow(source, decision)?.head[0]).toEqual([200, 10]); // 왼쪽 꼭짓점
    const [tipX, tipY] = buildStraightArrow({ ...source, x: 0, y: -240, w: 480 }, { ...decision, x: 300, y: 0 })?.head[0] ?? [0, 0];
    expect(Math.abs(tipX - 340) / 40 + Math.abs(tipY - 40) / 40).toBeCloseTo(1);
  });

  it("draws nothing while the two boxes overlap", () => {
    expect(buildStraightArrow(source, { ...source, x: 10, y: 5 })).toBeNull();
    expect(buildStraightArrow(source, source)).toBeNull();
  });
});

describe("views", () => {
  const pane = { width: 700, height: 600 };

  it("starts at the preview's size, centred across and from the top down", () => {
    const view = computeStartView({ w: 200, h: 300 }, pane);
    expect(view.zoom).toBe(1.4);
    expect(view.x).toBe((700 - 280) / 2);
    expect(view.y).toBe(72); // 맨 위 상자의 도구가 보일 만큼
  });

  it("shrinks a big chart to fit, but not below a readable size — then from its top left", () => {
    expect(computeStartView({ w: 640, h: 300 }, pane).zoom).toBeCloseTo((700 - 56) / 640);
    const tall = computeStartView({ w: 200, h: 3000 }, pane);
    expect(tall.zoom).toBe(0.9);
    expect(tall.y).toBe(72);
    expect(computeStartView({ w: 3000, h: 300 }, pane).x).toBe(28);
  });

  it("moves the view only for a box whose middle is out of sight", () => {
    const view = { x: 0, y: 0, zoom: 1 };
    expect(computeRevealView(view, pane, { x: 100, y: 590, w: 88, h: 18 })).toBeNull(); // 가운데는 보인다 — 누른 상자가 손 밑에서 움직이지 않는다
    const down = computeRevealView(view, pane, { x: 100, y: 800, w: 88, h: 22 });
    expect(down).toEqual({ x: 0, y: 600 - 28 - 822, zoom: 1 });
    expect(computeRevealView({ ...view, x: -500 }, pane, { x: 10, y: 10, w: 88, h: 22 })).toEqual({ x: 18, y: 18, zoom: 1 });
  });

  it("finds the middle of an arrow — its text, or half way along the line", () => {
    const line = { points: [[0, 0], [10, 0], [10, 30]] as [number, number][], head: [], label: null };
    expect(findArrowMiddle(line)).toEqual([10, 10]);
    expect(findArrowMiddle({ ...line, label: { x: 2, y: 4, w: 20, h: 10, lines: [] } })).toEqual([12, 9]);
  });

  it("puts the tools of the picked box where they cover no other box", () => {
    const view = { x: 0, y: 0, zoom: 1 };
    const box = { x: 300, y: 200, w: 88, h: 22 };
    const [above, below, right, left] = [{ ...box, y: 140 }, { ...box, y: 260 }, { ...box, x: 460 }, { ...box, x: 140 }];
    const findSide = (...others: (typeof box)[]) => findToolsSide(box, others, [], view, pane);
    expect([findSide(), findSide(below), findSide(above, below), findSide(above, below, right)]).toEqual(["top", "top", "right", "left"]);
    expect(findSide(above, right, left)).toBe("bottom");
    expect(findSide(above, below, right, left)).toBe("top"); // 덮지 않을 쪽이 없다
    const answer = { x: 400, y: 205, w: 30, h: 12 }; // 오른쪽으로 나가는 화살표의 글
    expect([findToolsSide(box, [above, below], [answer], view, pane), findToolsSide(box, [above, below, left], [answer], view, pane)]).toEqual(["left", "right"]); // 글은 되도록, 상자는 꼭 덮지 않는다
    expect(findToolsSide({ ...box, y: 40 }, [], [], view, pane)).toBe("right"); // 위에 자리가 없다
    expect(findToolsSide({ ...box, x: 600, y: 200 }, [{ ...above, x: 600 }], [], view, pane)).toBe("left"); // 오른쪽은 칸 밖
    expect(findToolsSide(box, [above], [], { ...view, zoom: 2 }, { width: 2000, height: 2000 })).toBe("top"); // 확대하면 사이가 벌어져 도구가 들어간다
  });

  it("knows whether a point is on a box", () => {
    expect([hasPoint(DRAWING.boxes[0], [2, 2]), hasPoint(DRAWING.boxes[0], [91, 10])]).toEqual([true, false]);
  });
});
