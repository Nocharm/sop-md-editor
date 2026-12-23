// 흐름도 견본 — 그래프와, 서버 그림을 흉내 낸 그림 값(칸마다 같은 크기의 상자, 화살표는 가운데를 잇는 곧은 선). 자리의 뜻(칸 · 빈 행과 열 접기 · 자리 없는 상자는 맨 아래)만 서버와 같다. 시험 파일에서만 부른다.
import type { FlowArrow, FlowBox, FlowDrawing, FlowGraph, FlowKind } from "@/lib/api-flowchart";
import type { DrawnFlow } from "@/lib/flow-model";

export const CELL_WIDTH = 88;
export const CELL_HEIGHT = 22;
export const COLUMN_STEP = 114; // 상자 폭 + 열 사이 26
export const ROW_STEP = 40; // 상자 높이 + 행 사이 18
const MARGIN = 2;

export function makeBox(id: string, extra: Partial<FlowBox> = {}): FlowBox {
  return { id, kind: "process", text: id, row: null, col: null, link: null, ...extra };
}

export function makeArrow(source: string, target: string, text = ""): FlowArrow {
  return { source, target, text };
}

export function makeGraph(boxes: readonly FlowBox[], arrows: readonly FlowArrow[] = [], extra: Partial<FlowGraph> = {}): FlowGraph {
  return { direction: "TD", boxes: [...boxes], arrows: [...arrows], comments: [], ...extra };
}

function findCells(graph: FlowGraph): Map<string, { row: number; col: number }> {
  const cells = new Map(graph.boxes.flatMap(({ id, row, col }) => (row === null || col === null ? [] : [[id, { row, col }] as const])));
  let last = Math.max(0, ...[...cells.values()].map(({ row }) => row));
  for (const { id } of graph.boxes) if (!cells.has(id)) cells.set(id, { row: (last += 1), col: 1 });
  const rank = (values: number[]) => new Map([...new Set(values)].sort((a, b) => a - b).map((value, index) => [value, index + 1]));
  const rows = rank([...cells.values()].map(({ row }) => row));
  const cols = rank([...cells.values()].map(({ col }) => col));
  return new Map([...cells].map(([id, { row, col }]) => [id, { row: rows.get(row) ?? 0, col: cols.get(col) ?? 0 }]));
}

export function drawGraph(graph: FlowGraph): FlowDrawing | null {
  if (graph.boxes.length === 0) return null;
  const cells = findCells(graph);
  const boxes = graph.boxes.map(({ id, kind, text, link }) => {
    const { row, col } = cells.get(id) ?? { row: 1, col: 1 };
    const x = MARGIN + (col - 1) * COLUMN_STEP;
    const y = MARGIN + (row - 1) * ROW_STEP;
    const [right, top] = [x + CELL_WIDTH - 2, y + 2];
    const mark = link === null ? [] : ([[[right - 5, top + 5], [right, top]], [[right - 3, top], [right, top], [right, top + 3]]] as [number, number][][]);
    return { id, kind, row, col, x, y, w: CELL_WIDTH, h: CELL_HEIGHT, lines: [{ v: text, x: x + CELL_WIDTH / 2, y: y + 14 }], link, mark };
  });
  const centers = new Map(boxes.map(({ id, x, y }) => [id, [x + CELL_WIDTH / 2, y + CELL_HEIGHT / 2] as [number, number]]));
  const arrows = graph.arrows.map(({ source, target, text }) => {
    const [from, to] = [centers.get(source) ?? [0, 0], centers.get(target) ?? [0, 0]];
    return {
      points: [from, to] as [number, number][],
      head: [to, to, to] as [number, number][],
      label: text ? { x: from[0] + 2, y: from[1] + 12, w: 24, h: 12, lines: [{ v: text, x: from[0] + 3, y: from[1] + 21 }] } : null,
    };
  });
  const rowCount = Math.max(...boxes.map(({ row }) => row));
  const colCount = Math.max(...boxes.map(({ col }) => col));
  return {
    w: MARGIN * 2 + colCount * COLUMN_STEP - (COLUMN_STEP - CELL_WIDTH),
    h: MARGIN * 2 + rowCount * ROW_STEP - (ROW_STEP - CELL_HEIGHT),
    size: 9,
    boxes,
    arrows,
    rows: Array.from({ length: rowCount }, (_, index) => [MARGIN + index * ROW_STEP, MARGIN + index * ROW_STEP + CELL_HEIGHT]),
    cols: Array.from({ length: colCount }, (_, index) => [MARGIN + index * COLUMN_STEP, MARGIN + index * COLUMN_STEP + CELL_WIDTH]),
  };
}

export function makeDrawn(graph: FlowGraph): DrawnFlow {
  return { graph, drawing: drawGraph(graph) };
}

/** 시작 → 기준에 맞나? → 예: 끝 · 아니오: 격리 — 자리는 자동 */
export function makeSampleGraph(): FlowGraph {
  const kinds: Record<string, FlowKind> = { n1: "terminal", n2: "decision", n3: "terminal", n4: "process" };
  const texts: Record<string, string> = { n1: "시작", n2: "기준에 맞나?", n3: "끝", n4: "격리" };
  return makeGraph(
    Object.keys(kinds).map((id) => makeBox(id, { kind: kinds[id], text: texts[id] })),
    [makeArrow("n1", "n2"), makeArrow("n2", "n3", "예"), makeArrow("n2", "n4", "아니오")],
  );
}
