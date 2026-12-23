// 흐름도 그림 칸의 자리 셈(순수) — 끌어 놓은 자리 → 놓을 칸과 그 표시, 끄는 동안의 곧은 선, 창을 열 때와 고른 상자가 밖에 있을 때의 보기.
// 상자 · 선의 자리는 서버가 준 그림 값(FlowDrawing) 그대로다 — 여기 셈은 손이 닿는 동안에만 쓴다. 길이는 그림 값의 단위(pt), 칸은 1부터.
import type { FlowDrawing, FlowDrawnArrow, FlowKind, FlowPoint, FlowRect } from "./api-flowchart";
import type { DropSpot, FlowSide } from "./flow-model";

const EDGE_SHARE = 0.25; // 두 행(열) 사이 틈에서 양 끝의 이만큼은 가까운 칸으로, 가운데만 새 행(열)로 — 늘리면 새 행을 끼우기 어렵고 줄이면 옆으로 끌다 새 행이 생긴다
const OUTER_SLACK = 6; // pt — 맨 끝 행 · 열 밖으로 이만큼까지는 그 칸
const NEW_MARK_WIDTH = 2; // pt — 새 행 · 열이 끼는 자리를 보이는 선의 굵기
const NEW_BAND_GAP = 26; // pt — 맨 끝에 새로 생길 열 · 행을 미리 보이는 거리(서버의 열 사이와 비슷하게)
const HEAD_LENGTH = 5.5; // pt — 서버 화살촉(draw.py HEAD_LENGTH · HEAD_HALF)과 같은 크기, 끄는 동안의 선에만
const HEAD_HALF = 2.8;

export const MIN_ZOOM = 0.3;
export const MAX_ZOOM = 3;
export const START_ZOOM = 1.4; // 미리보기와 같은 배율(svg.py SCALE — 본문 14px ↔ 10pt)
const SMALLEST_START_ZOOM = 0.9; // 큰 그림도 글이 읽히게 — 이보다 작아야 다 들어오면 위 · 왼쪽부터 보인다
const VIEW_MARGIN = 28; // px — 그림과 칸 가장자리 사이
const VIEW_TOP = 72; // px — 처음 보기의 위쪽. 맨 위 상자를 골랐을 때 그 위의 도구가 칸 밖으로 나가지 않게
export const TOOLS_OFFSET = 34; // px — 상자와 그 곁의 도구 사이(그 틈에 +가 있다)
const TOOLS_WIDTH = 200; // px — 도구 줄(flow-box-tools)의 폭. 단추 여섯(28px)과 가름줄 · 여백
const TOOLS_HEIGHT = 38;
const TOOLS_SIDES: readonly FlowSide[] = ["top", "right", "left", "bottom"]; // 먼저 볼 쪽부터

export interface FlowViewport {
  x: number;
  y: number;
  zoom: number;
}

export interface PaneSize {
  width: number;
  height: number;
}

interface Band {
  index: number; // 1부터
  isNew: boolean;
}

function findBand(bands: readonly FlowPoint[], at: number): Band {
  const inside = bands.findIndex(([, end]) => at <= end); // 이 줄이거나 이 줄 바로 앞 틈
  if (inside === -1) {
    const last = bands.at(-1);
    const isNew = last !== undefined && at > last[1] + OUTER_SLACK;
    return { index: Math.max(bands.length, 1) + Number(isNew), isNew };
  }
  const [start] = bands[inside];
  if (at >= start) return { index: inside + 1, isNew: false };
  if (inside === 0) return { index: 1, isNew: at < start - OUTER_SLACK };
  const previousEnd = bands[inside - 1][1];
  const share = (at - previousEnd) / (start - previousEnd);
  if (share < EDGE_SHARE) return { index: inside, isNew: false };
  return { index: inside + 1, isNew: share <= 1 - EDGE_SHARE };
}

/** 상자 가운데를 놓은 자리 → 가까운 칸, 행 · 열 사이나 맨 끝 밖이면 새 행 · 열 */
export function findDropSpot({ rows, cols }: FlowDrawing, [x, y]: FlowPoint): DropSpot {
  const row = findBand(rows, y);
  const col = findBand(cols, x);
  return { row: row.index, col: col.index, isNewRow: row.isNew, isNewCol: col.isNew };
}

function measureBand(bands: readonly FlowPoint[], index: number, isNew: boolean): FlowPoint {
  const before = bands[index - 2];
  const here = bands[index - 1];
  if (!isNew && here) return here;
  if (before && here) {
    const middle = (before[1] + here[0]) / 2;
    return [middle - NEW_MARK_WIDTH / 2, middle + NEW_MARK_WIDTH / 2];
  }
  // 맨 끝 — 새로 생길 칸을 옆 칸 크기로 보인다
  if (before) return [before[1] + NEW_BAND_GAP, before[1] + NEW_BAND_GAP + (before[1] - before[0])];
  if (here) return [here[0] - NEW_BAND_GAP - (here[1] - here[0]), here[0] - NEW_BAND_GAP];
  return [0, 0];
}

/** 놓일 자리의 표시 — 칸이면 그 칸, 사이면 끼어들 선 */
export function measureDropMark({ rows, cols }: FlowDrawing, { row, col, isNewRow, isNewCol }: DropSpot): FlowRect {
  const [top, bottom] = measureBand(rows, row, isNewRow);
  const [left, right] = measureBand(cols, col, isNewCol);
  return { x: left, y: top, w: right - left, h: bottom - top };
}

export function hasPoint({ x, y, w, h }: FlowRect, [px, py]: FlowPoint): boolean {
  return px >= x && px <= x + w && py >= y && py <= y + h;
}

export function findCenter({ x, y, w, h }: FlowRect): FlowPoint {
  return [x + w / 2, y + h / 2];
}

type BoxShape = FlowRect & { kind: FlowKind };

// 상자 가운데에서 그쪽으로 나가다 테두리와 만나는 자리
function findBorderPoint(box: BoxShape, [toX, toY]: FlowPoint): FlowPoint {
  const [x, y] = findCenter(box);
  const [dx, dy] = [toX - x, toY - y];
  const [across, along] = [Math.abs(dx) / (box.w / 2), Math.abs(dy) / (box.h / 2)];
  const reach = box.kind === "decision" ? across + along : Math.max(across, along); // 마름모는 |x| + |y| = 1, 네모는 큰 쪽이 1
  return reach === 0 ? [x, y] : [x + dx / reach, y + dy / reach];
}

/** 끄는 동안 이어진 선 — 두 상자를 곧게 잇는다(놓으면 서버가 준 꺾은선과 글로 바뀐다). 겹쳐 있으면 null */
export function buildStraightArrow(source: BoxShape, target: BoxShape): FlowDrawnArrow | null {
  const start = findBorderPoint(source, findCenter(target));
  const tip = findBorderPoint(target, findCenter(source));
  const length = Math.hypot(tip[0] - start[0], tip[1] - start[1]);
  const isOverlapping = hasPoint(source, tip) || hasPoint(target, start);
  if (isOverlapping || length <= HEAD_LENGTH) return null;
  const [ux, uy] = [(tip[0] - start[0]) / length, (tip[1] - start[1]) / length];
  const base: FlowPoint = [tip[0] - ux * HEAD_LENGTH, tip[1] - uy * HEAD_LENGTH];
  return {
    points: [start, base],
    head: [tip, [base[0] - uy * HEAD_HALF, base[1] + ux * HEAD_HALF], [base[0] + uy * HEAD_HALF, base[1] - ux * HEAD_HALF]],
    label: null,
  };
}

/** 화살표의 가운데 — 글이 있으면 그 글, 없으면 꺾은선 길이의 반. 고른 화살표의 도구를 여기에 띄운다 */
export function findArrowMiddle({ points, label }: FlowDrawnArrow): FlowPoint {
  if (label) return findCenter(label);
  const legs = points.slice(1).map((point, index) => ({ from: points[index], to: point, length: Math.hypot(point[0] - points[index][0], point[1] - points[index][1]) }));
  let left = legs.reduce((sum, { length }) => sum + length, 0) / 2;
  for (const { from, to, length } of legs) {
    if (length >= left && length > 0) return [from[0] + ((to[0] - from[0]) * left) / length, from[1] + ((to[1] - from[1]) * left) / length];
    left -= length;
  }
  return points.at(0) ?? [0, 0];
}

function clamp(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high);
}

/** 창을 열 때의 보기 — 가로는 가운데, 세로는 위부터(상자를 더하면 아래로 자란다). 다 들어오지 않으면 왼쪽 위부터 */
export function computeStartView({ w, h }: Pick<FlowDrawing, "w" | "h">, pane: PaneSize): FlowViewport {
  const [roomX, roomY] = [pane.width - 2 * VIEW_MARGIN, pane.height - VIEW_TOP - VIEW_MARGIN];
  const zoom = clamp(Math.min(roomX / w, roomY / h), SMALLEST_START_ZOOM, START_ZOOM);
  return { x: w * zoom < roomX ? (pane.width - w * zoom) / 2 : VIEW_MARGIN, y: VIEW_TOP, zoom };
}

function computeShift(start: number, end: number, size: number): number {
  if (start < VIEW_MARGIN) return VIEW_MARGIN - start;
  return Math.min(size - VIEW_MARGIN - end, 0);
}

/** 상자가 칸 밖에 있을 때 옮길 보기 — 가운데가 보이면 null(누른 상자가 손 밑에서 움직이지 않게) */
export function computeRevealView(view: FlowViewport, pane: PaneSize, box: FlowRect): FlowViewport | null {
  const left = box.x * view.zoom + view.x;
  const top = box.y * view.zoom + view.y;
  const [width, height] = [box.w * view.zoom, box.h * view.zoom];
  if (hasPoint({ x: 0, y: 0, w: pane.width, h: pane.height }, [left + width / 2, top + height / 2])) return null;
  return { ...view, x: view.x + computeShift(left, left + width, pane.width), y: view.y + computeShift(top, top + height, pane.height) };
}

/** 고른 상자의 도구가 설 쪽 — 다른 상자도 화살표 글도 덮지 않고 칸 안에 다 들어가는 첫 쪽. 없으면 글은 덮어도 상자는 덮지 않는 쪽(덮인 상자는 누를 수 없다), 그것도 없으면 위(자리가 없으면 아래). 도구는
 * 확대되지 않으니 화면의 px로 잰다 */
export function findToolsSide(box: FlowRect, others: readonly FlowRect[], labels: readonly FlowRect[], view: FlowViewport, pane: PaneSize): FlowSide {
  const toScreen = ({ x, y, w, h }: FlowRect): FlowRect => ({ x: x * view.zoom + view.x, y: y * view.zoom + view.y, w: w * view.zoom, h: h * view.zoom });
  const { x, y, w, h } = toScreen(box);
  const [middleX, middleY] = [x + w / 2 - TOOLS_WIDTH / 2, y + h / 2 - TOOLS_HEIGHT / 2];
  const corners: Record<FlowSide, FlowPoint> = {
    top: [middleX, y - TOOLS_OFFSET - TOOLS_HEIGHT],
    right: [x + w + TOOLS_OFFSET, middleY],
    bottom: [middleX, y + h + TOOLS_OFFSET],
    left: [x - TOOLS_OFFSET - TOOLS_WIDTH, middleY],
  };
  const isFree = (side: FlowSide, walls: readonly FlowRect[]) => {
    const [left, top] = corners[side];
    if (left < 0 || top < 0 || left + TOOLS_WIDTH > pane.width || top + TOOLS_HEIGHT > pane.height) return false;
    return !walls.some((wall) => left < wall.x + wall.w && wall.x < left + TOOLS_WIDTH && top < wall.y + wall.h && wall.y < top + TOOLS_HEIGHT);
  };
  const [boxes, texts] = [others.map(toScreen), labels.map(toScreen)];
  return TOOLS_SIDES.find((side) => isFree(side, [...boxes, ...texts])) ?? TOOLS_SIDES.find((side) => isFree(side, boxes)) ?? (corners.top[1] < 0 ? "bottom" : "top");
}
