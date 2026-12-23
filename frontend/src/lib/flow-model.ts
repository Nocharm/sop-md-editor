// 흐름도 그리기 창의 모델(순수) — 상자 더하기 · 화살표에 끼우기 · 칸 옮기기 · 잇기 · 글 · 종류 · 지우기 · 방향 · 자동 배치와 되돌리기 기록.
// 배치 · 선 · 크기는 서버가 정한다(docs/architecture/flowchart-api.md) — 여기서는 사람이 고른 칸만 적고, 자동으로 놓인 칸은 그린 그림에서 읽는다.
// 바뀐 것이 없으면 받은 그래프를 그대로 돌려준다 — 아무것도 달라지지 않는 되돌리기가 남지 않는다.
import type { FlowArrow, FlowBox, FlowDirection, FlowDrawing, FlowGraph, FlowKind } from "./api-flowchart";

export const FLOW_KINDS: readonly FlowKind[] = ["process", "decision", "terminal"]; // 더하기 단추 · 종류 고르기의 차례
export const MAX_FLOW_TEXT_LENGTH = 500; // 글자 — 상자 · 화살표 글 하나의 서버 한도(계약 too_big)

export interface FlowCell {
  row: number;
  col: number;
}

/** 놓을 칸 — isNewRow · isNewCol이면 그 번호 앞에 행 · 열을 새로 끼운다 */
export interface DropSpot extends FlowCell {
  isNewRow: boolean;
  isNewCol: boolean;
}

/** 서버가 그린 그림과 그것을 그린 그래프 */
export interface DrawnFlow {
  graph: FlowGraph;
  drawing: FlowDrawing | null;
}

export type StepDirection = "up" | "down" | "left" | "right";
export type FlowSide = "top" | "right" | "bottom" | "left"; // 상자의 변 — 그쪽의 + 단추

const SIDE_STEPS: Record<FlowSide, FlowCell> = { top: { row: -1, col: 0 }, right: { row: 0, col: 1 }, bottom: { row: 1, col: 0 }, left: { row: 0, col: -1 } };

const STEPS: Record<StepDirection, FlowCell> = {
  up: { row: -1, col: 0 },
  down: { row: 1, col: 0 },
  left: { row: 0, col: -1 },
  right: { row: 0, col: 1 },
};

type Cells = ReadonlyMap<string, FlowCell>;

export function isPinned(graph: FlowGraph): boolean {
  return graph.boxes.some(({ row }) => row !== null);
}

// 배치에 쓰이는 것(차례 · 칸 · 화살표)이 같은가 — 글과 종류만 다르면 앞 그림의 칸이 그대로 맞다
function hasSameLayout(a: FlowGraph, b: FlowGraph): boolean {
  if (a === b) return true;
  return (
    a.direction === b.direction &&
    a.boxes.length === b.boxes.length &&
    a.arrows.length === b.arrows.length &&
    a.boxes.every(({ id, row, col }, index) => id === b.boxes[index].id && row === b.boxes[index].row && col === b.boxes[index].col) &&
    a.arrows.every(({ source, target }, index) => source === b.arrows[index].source && target === b.arrows[index].target)
  );
}

function rankValues(values: readonly number[]): Map<number, number> {
  return new Map([...new Set(values)].sort((a, b) => a - b).map((value, index) => [value, index + 1]));
}

// 빈 행 · 열을 접는다 — 서버도 접어 그리므로 그림은 같고, 원문의 자리 줄에 틈이 남지 않는다
function packCells(cells: Cells): Map<string, FlowCell> {
  const rows = rankValues([...cells.values()].map(({ row }) => row));
  const cols = rankValues([...cells.values()].map(({ col }) => col));
  return new Map([...cells].map(([id, { row, col }]) => [id, { row: rows.get(row) ?? row, col: cols.get(col) ?? col }]));
}

/**
 * 상자마다 지금 놓인 칸. 그림이 지금 배치를 그린 것이면 그림의 칸(자동으로 놓인 것까지), 새 그림이 아직 오지 않았으면 사람이 적은 칸, 그것도 없으면 앞 그림의 칸.
 * 방금 더해 아직 그려지지 않은 상자는 빠진다.
 */
function readCells(graph: FlowGraph, drawn: DrawnFlow | null): Map<string, FlowCell> {
  const isCurrent = drawn !== null && hasSameLayout(graph, drawn.graph);
  if (!isCurrent && isPinned(graph)) {
    return packCells(new Map(graph.boxes.flatMap(({ id, row, col }) => (row === null || col === null ? [] : [[id, { row, col }]]))));
  }
  const ids = new Set(graph.boxes.map(({ id }) => id));
  const boxes = drawn?.drawing?.boxes ?? [];
  return packCells(new Map(boxes.filter(({ id }) => ids.has(id)).map(({ id, row, col }) => [id, { row, col }])));
}

function writeCells(graph: FlowGraph, cells: Cells): FlowGraph {
  return { ...graph, boxes: graph.boxes.map((box) => ({ ...box, row: cells.get(box.id)?.row ?? null, col: cells.get(box.id)?.col ?? null })) };
}

function hasSameCells(a: Cells, b: Cells): boolean {
  return a.size === b.size && [...a].every(([id, { row, col }]) => b.get(id)?.row === row && b.get(id)?.col === col);
}

// 상자 하나를 놓는다 — 새 행 · 열이면 뒤엣것을 밀고, 다른 상자가 있는 칸이면 그 상자가 떠난 칸으로 간다(자리 바꾸기)
function placeCell(cells: Cells, id: string, { row, col, isNewRow, isNewCol }: DropSpot): Map<string, FlowCell> {
  const placed = new Map<string, FlowCell>();
  for (const [other, cell] of cells) {
    if (other === id) continue;
    placed.set(other, {
      row: isNewRow && cell.row >= row ? cell.row + 1 : cell.row,
      col: isNewCol && cell.col >= col ? cell.col + 1 : cell.col,
    });
  }
  const from = cells.get(id);
  const occupant = [...placed].find(([, cell]) => cell.row === row && cell.col === col);
  if (occupant && from) placed.set(occupant[0], from);
  placed.set(id, { row, col });
  return packCells(placed);
}

/** 상자를 그 칸으로 — 하나를 옮기면 그려진 칸을 모든 상자에 적는다(자동 배치가 끝난다). 제자리거나 아직 그려지지 않은 상자면 그대로 */
export function moveBox(graph: FlowGraph, drawn: DrawnFlow | null, id: string, spot: DropSpot): FlowGraph {
  const cells = readCells(graph, drawn);
  if (!cells.has(id)) return graph;
  const placed = placeCell(cells, id, spot);
  return hasSameCells(placed, cells) ? graph : writeCells(graph, placed);
}

/** 화살표 키 — 한 칸. 맨 위 · 맨 왼쪽에서 더 나가면 새 행 · 열 */
export function stepBox(graph: FlowGraph, drawn: DrawnFlow | null, id: string, direction: StepDirection): FlowGraph {
  const from = readCells(graph, drawn).get(id);
  if (!from) return graph;
  const row = from.row + STEPS[direction].row;
  const col = from.col + STEPS[direction].col;
  return moveBox(graph, drawn, id, { row: Math.max(row, 1), col: Math.max(col, 1), isNewRow: row < 1, isNewCol: col < 1 });
}

/** 하나라도 자리를 정한 흐름도는 모든 상자의 칸을 적는다(D45) — 더하기만 한 상자도. 적용할 때 부르고, 지금 배치의 그림이 없으면 그대로 */
export function pinDrawnCells(graph: FlowGraph, drawn: DrawnFlow | null): FlowGraph {
  if (!isPinned(graph) || !drawn?.drawing || !hasSameLayout(graph, drawn.graph)) return graph;
  return writeCells(graph, readCells(graph, drawn));
}

/** 자동 배치 — 적은 칸을 모두 지운다 */
export function clearCells(graph: FlowGraph): FlowGraph {
  return isPinned(graph) ? writeCells(graph, new Map()) : graph;
}

/** 방향을 바꾸면 칸도 뒤집는다 — 아래로 가던 것이 오른쪽으로 간다 */
export function setDirection(graph: FlowGraph, direction: FlowDirection): FlowGraph {
  if (graph.direction === direction) return graph;
  return { ...graph, direction, boxes: graph.boxes.map((box) => ({ ...box, row: box.col, col: box.row })) };
}

export function createBox(id: string, kind: FlowKind, text = ""): FlowBox {
  return { id, kind, text, row: null, col: null, link: null };
}

/** 새 흐름도 — 시작 → 처리 → 끝 */
export function createStarterGraph(texts: { start: string; process: string; end: string }): FlowGraph {
  return {
    direction: "TD",
    boxes: [createBox("n1", "terminal", texts.start), createBox("n2", "process", texts.process), createBox("n3", "terminal", texts.end)],
    arrows: [
      { source: "n1", target: "n2", text: "" },
      { source: "n2", target: "n3", text: "" },
    ],
    comments: [],
  };
}

/** 이어지지 않은 상자를 맨 뒤에 — 자리는 서버가 놓는다 */
export function addBox(graph: FlowGraph, box: FlowBox): FlowGraph {
  return { ...graph, boxes: [...graph.boxes, box] };
}

// 새 상자를 그 칸에 — 다른 상자가 있는 칸이면 그 아래에 행을 새로 끼운다(자리를 빼앗거나 겹치지 않게)
function placeNewCell(cells: Cells, id: string, spot: DropSpot): Map<string, FlowCell> {
  const isTaken = !spot.isNewRow && !spot.isNewCol && [...cells.values()].some(({ row, col }) => row === spot.row && col === spot.col);
  return placeCell(cells, id, isTaken ? { row: spot.row + 1, col: spot.col, isNewRow: true, isNewCol: false } : spot);
}

/** 고른 칸에 새 상자를 — 팔레트에서 끌어 놓거나 빈 곳을 두 번 눌렀다. 하나라도 자리를 정하면 모든 상자의 칸을 적는다(D45) */
export function addBoxAt(graph: FlowGraph, drawn: DrawnFlow | null, box: FlowBox, spot: DropSpot): FlowGraph {
  const cells = readCells(graph, drawn);
  const next = addBox(graph, box);
  if (cells.size < graph.boxes.length) return next; // 아직 그려지지 않은 상자가 있어 칸을 모른다 — 자리는 서버가
  return writeCells(next, placeNewCell(cells, box.id, spot));
}

/** 상자에서 끈 선을 빈 곳에 놓았다 — 거기에 새 상자를 만들어 잇는다 */
export function addBranchAt(graph: FlowGraph, drawn: DrawnFlow | null, source: string, box: FlowBox, spot: DropSpot): FlowGraph {
  const cells = readCells(graph, drawn);
  const next: FlowGraph = { ...graph, boxes: insertBoxAfter(graph.boxes, source, box), arrows: [...graph.arrows, { source, target: box.id, text: "" }] };
  if (cells.size < graph.boxes.length) return next;
  return writeCells(next, placeNewCell(cells, box.id, spot));
}

/** 상자 곁의 + — 흐름이 가는 쪽이면 다음 상자(addNextBox), 다른 쪽이면 그쪽 칸에 새 갈래로. 그 칸이 찼으면 행 · 열을 새로 끼운다 */
export function addBoxBeside(graph: FlowGraph, drawn: DrawnFlow | null, id: string, side: FlowSide, box: FlowBox): FlowGraph {
  if (side === (graph.direction === "TD" ? "bottom" : "right")) return addNextBox(graph, drawn, id, box);
  const cells = readCells(graph, drawn);
  const from = cells.get(id);
  const step = SIDE_STEPS[side];
  const [row, col] = [(from?.row ?? 0) + step.row, (from?.col ?? 0) + step.col];
  const isFree = row >= 1 && col >= 1 && ![...cells.values()].some((cell) => cell.row === row && cell.col === col);
  // 뒤로(위 · 왼쪽) 끼우면 이 상자의 자리에 새 행 · 열이 생기고 이 상자가 밀린다
  const [newRow, newCol] = [step.row < 0 ? row + 1 : row, step.col < 0 ? col + 1 : col];
  return addBranchAt(graph, drawn, id, box, isFree ? { row, col, isNewRow: false, isNewCol: false } : { row: newRow, col: newCol, isNewRow: step.row !== 0, isNewCol: step.col !== 0 });
}

// 적힌 차례도 앞 상자 바로 뒤로 — 원문을 위에서 읽을 때 흐름대로 읽힌다
function insertBoxAfter(boxes: readonly FlowBox[], id: string, box: FlowBox): FlowBox[] {
  const at = boxes.findIndex((other) => other.id === id) + 1;
  return [...boxes.slice(0, at), box, ...boxes.slice(at)];
}

// 같은 열(행)에 나란한 둘 사이의 칸 — 바로 옆이 비었으면 그 칸, 아니면 행(열)을 새로 끼운다. 나란하지 않으면 null(서버가 앞 상자 곁에서 찾는다)
function findSpotBetween(cells: Cells, source: FlowCell, target: FlowCell): DropSpot | null {
  const axis = source.col === target.col ? "row" : source.row === target.row ? "col" : null;
  if (axis === null || source[axis] === target[axis]) return null;
  const isAhead = target[axis] > source[axis];
  const next = { ...source, [axis]: source[axis] + (isAhead ? 1 : -1) };
  const isFree = ![...cells.values()].some(({ row, col }) => row === next.row && col === next.col);
  if (isFree) return { ...next, isNewRow: false, isNewCol: false };
  // 되돌아가는(위 · 왼쪽) 화살표면 앞 상자 자리에 새 행 · 열을 끼워 앞 상자를 민다
  return { ...(isAhead ? next : source), isNewRow: axis === "row", isNewCol: axis === "col" };
}

/** 화살표 사이에 끼운다 — 글은 앞 토막에(판단의 답은 판단 곁에 있다). 사람이 자리를 정한 흐름도면 사이에 자리를 낸다 */
export function insertBoxOnArrow(graph: FlowGraph, drawn: DrawnFlow | null, index: number, box: FlowBox): FlowGraph {
  const arrow = graph.arrows[index];
  if (!arrow) return graph;
  const next: FlowGraph = {
    ...graph,
    boxes: insertBoxAfter(graph.boxes, arrow.source, box),
    arrows: [...graph.arrows.slice(0, index), { ...arrow, target: box.id }, { source: box.id, target: arrow.target, text: "" }, ...graph.arrows.slice(index + 1)],
  };
  if (!isPinned(graph)) return next;
  const cells = readCells(graph, drawn);
  const source = cells.get(arrow.source);
  const target = cells.get(arrow.target);
  const spot = source && target ? findSpotBetween(cells, source, target) : null;
  return spot ? writeCells(next, placeCell(cells, box.id, spot)) : next;
}

/**
 * 그린 화살표 → 지금 그래프의 자리(새 그림을 기다리는 동안 낡은 그림을 누르거나 지운 선이 남지 않게). 손대지 않은 화살표는 같은 객체이고,
 * 글만 고친 것은 자리와 두 끝이 같다. 지웠거나 다른 곳으로 옮긴 것은 null.
 */
export function matchDrawnArrow(graph: FlowGraph, drawnGraph: FlowGraph, drawnIndex: number): number | null {
  const drawn = drawnGraph.arrows[drawnIndex];
  const kept = graph.arrows.indexOf(drawn);
  if (kept !== -1) return kept;
  const here = graph.arrows[drawnIndex];
  const isRetyped = graph.arrows.length === drawnGraph.arrows.length && here?.source === drawn.source && here.target === drawn.target;
  return isRetyped ? drawnIndex : null;
}

export interface OutgoingArrow {
  arrow: FlowArrow;
  index: number; // graph.arrows의 자리
}

export function listOutgoing(graph: FlowGraph, id: string): OutgoingArrow[] {
  return graph.arrows.map((arrow, index) => ({ arrow, index })).filter(({ arrow }) => arrow.source === id);
}

/** 다음 상자 — 나가는 화살표가 하나뿐인 처리 · 시작/끝 상자면 그 사이에, 판단이거나 나가는 것이 없으면 새 화살표로 잇는다 */
export function addNextBox(graph: FlowGraph, drawn: DrawnFlow | null, id: string, box: FlowBox): FlowGraph {
  const outgoing = listOutgoing(graph, id);
  const isDecision = graph.boxes.some((other) => other.id === id && other.kind === "decision");
  if (!isDecision && outgoing.length === 1) return insertBoxOnArrow(graph, drawn, outgoing[0].index, box);
  return { ...graph, boxes: insertBoxAfter(graph.boxes, id, box), arrows: [...graph.arrows, { source: id, target: box.id, text: "" }] };
}

/** 잇기 — 자기 자신과는 잇지 않고, 같은 둘 사이에 글 없는 화살표가 이미 있으면 그대로(겹쳐 그려져 둘인 줄 모른다) */
export function connectBoxes(graph: FlowGraph, source: string, target: string): FlowGraph {
  const isDouble = graph.arrows.some((arrow) => arrow.source === source && arrow.target === target && arrow.text.trim() === "");
  if (source === target || isDouble) return graph;
  return { ...graph, arrows: [...graph.arrows, { source, target, text: "" }] };
}

/** 두 상자를 잇는 화살표의 자리 — 여럿이면 마지막 것, 없으면 null */
export function findArrowIndex(graph: FlowGraph, source: string, target: string): number | null {
  const index = graph.arrows.findLastIndex((arrow) => arrow.source === source && arrow.target === target);
  return index === -1 ? null : index;
}

/** 고칠 수 있는 상자의 것 — link는 가리킨 블록의 표지, null이면 링크를 뗀다 */
export type BoxPatch = Partial<Pick<FlowBox, "kind" | "text" | "link">>;

export function updateBox(graph: FlowGraph, id: string, patch: BoxPatch): FlowGraph {
  const before = graph.boxes.find((box) => box.id === id);
  if (!before) return graph;
  const after = { ...before, ...patch };
  if (after.kind === before.kind && after.text === before.text && after.link === before.link) return graph;
  return { ...graph, boxes: graph.boxes.map((box) => (box === before ? after : box)) };
}

export function updateArrow(graph: FlowGraph, index: number, patch: Partial<Pick<FlowArrow, "target" | "text">>): FlowGraph {
  const before = graph.arrows[index];
  if (!before) return graph;
  const after = { ...before, ...patch };
  if (after.target === before.target && after.text === before.text) return graph;
  return { ...graph, arrows: graph.arrows.map((arrow, at) => (at === index ? after : arrow)) };
}

/** 선 끝을 다른 상자로 — 자기 자신이나, 글 없는 같은 화살표가 이미 있는 둘로는 옮기지 않는다 */
export function rewireArrow(graph: FlowGraph, index: number, end: "source" | "target", id: string): FlowGraph {
  const before = graph.arrows[index];
  if (!before || before[end] === id || !graph.boxes.some((box) => box.id === id)) return graph;
  const after = { ...before, [end]: id };
  const isDouble = after.text.trim() === "" && graph.arrows.some((arrow, at) => at !== index && arrow.source === after.source && arrow.target === after.target && arrow.text.trim() === "");
  if (after.source === after.target || isDouble) return graph;
  return { ...graph, arrows: graph.arrows.map((arrow, at) => (at === index ? after : arrow)) };
}

/** 시작 · 끝 상자의 수 — 화살표가 들어오지 않는 시작/끝 상자가 시작, 나가지 않는 것이 끝이다 */
export function countEnds(graph: FlowGraph): { starts: number; ends: number } {
  const terminals = graph.boxes.filter(({ kind }) => kind === "terminal");
  const [sources, targets] = [new Set(graph.arrows.map(({ source }) => source)), new Set(graph.arrows.map(({ target }) => target))];
  return {
    starts: terminals.filter(({ id }) => sources.has(id) && !targets.has(id)).length,
    ends: terminals.filter(({ id }) => targets.has(id) && !sources.has(id)).length,
  };
}

export function deleteArrow(graph: FlowGraph, index: number): FlowGraph {
  return { ...graph, arrows: graph.arrows.filter((_, at) => at !== index) };
}

/** 상자와 그 상자에 닿은 화살표를 함께 — 앞뒤를 저절로 잇지 않는다(그리지 않은 화살표가 생기지 않게) */
export function deleteBox(graph: FlowGraph, id: string): FlowGraph {
  return { ...graph, boxes: graph.boxes.filter((box) => box.id !== id), arrows: graph.arrows.filter(({ source, target }) => source !== id && target !== id) };
}

/** 창 안의 되돌리기 기록 */
export interface FlowHistory {
  past: readonly FlowGraph[];
  present: FlowGraph;
  future: readonly FlowGraph[];
  mergeKey: string | null; // 마지막 고침이 한 칸에 친 글이면 그 칸 — 이어 치는 동안은 한 번에 되돌린다
}

export function createHistory(graph: FlowGraph): FlowHistory {
  return { past: [], present: graph, future: [], mergeKey: null };
}

/** 이어 친 글(mergeKey가 같음)은 앞 고침에 붙인다. 그 칸에서 다 되돌려 치기 전 글이 됐으면 고친 것이 없다 — 닫을 때 묻지 않고, 다음 되돌리기는 그 앞의 고침으로 간다 */
export function recordEdit(history: FlowHistory, next: FlowGraph, mergeKey: string | null = null): FlowHistory {
  if (next === history.present) return history;
  if (mergeKey === null || mergeKey !== history.mergeKey) return { past: [...history.past, history.present], present: next, future: [], mergeKey };
  const before = history.past.at(-1);
  if (before && JSON.stringify(before) === JSON.stringify(next)) return { past: history.past.slice(0, -1), present: before, future: [], mergeKey: null };
  return { past: history.past, present: next, future: [], mergeKey };
}

/** 이어 친 글을 여기서 끊는다 — 다음에 친 글은 따로 되돌린다 */
export function endTyping(history: FlowHistory): FlowHistory {
  return history.mergeKey === null ? history : { ...history, mergeKey: null };
}

export function undoEdit(history: FlowHistory): FlowHistory {
  const previous = history.past.at(-1);
  if (!previous) return history;
  return { past: history.past.slice(0, -1), present: previous, future: [history.present, ...history.future], mergeKey: null };
}

export function redoEdit(history: FlowHistory): FlowHistory {
  const [next, ...future] = history.future;
  if (!next) return history;
  return { past: [...history.past, history.present], present: next, future, mergeKey: null };
}

/** 새 상자 id — n1, n2 …에서 가장 큰 번호 + 1. 이 창에서 지운 상자 · 원문의 흐름도(opened)에 있던 상자의 번호도 다시 쓰지 않는다 — 다른 언어에 남은 옛 상자의 글과 짝이 되지 않게 */
export function createBoxId(history: FlowHistory, opened: FlowGraph): string {
  const ids = new Set([opened, ...history.past, history.present, ...history.future].flatMap(({ boxes }) => boxes.map(({ id }) => id)));
  let number = Math.max(0, ...[...ids].map((id) => Number(/^n(\d{1,9})$/.exec(id)?.[1] ?? 0))) + 1;
  while (ids.has(`n${number}`)) number += 1;
  return `n${number}`;
}
