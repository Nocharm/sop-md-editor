// 표 격자 창의 격자 — 칸 글 · 병합 · 나누기 · 행열 넣기 · 지우기(순수). 꼴은 backend GridOut(app/checks/router.py) 그대로, 칸 이름도 snake_case.
// 파이프 표로 쓰기와 꼴 검사(validate_grid)는 서버가 한다 — 여기서는 서버가 받는 꼴(머리 줄 하나 · 머리와 몸을 잇는 병합 없음 · 병합은 직사각형)을 지키며 고친다.
import type { Text } from "@codemirror/state";

import type { BlockInfo } from "./api-preview";

export type CellAlign = "" | "left" | "center" | "right";

export interface GridCell {
  text: string; // 이스케이프를 푼 글 — 줄바꿈은 "\n"(서버가 쓸 때 <br>로)
  colspan: number;
  rowspan: number;
  covered: boolean; // 다른 칸의 병합에 덮인 칸 — 글은 덮은 칸(owner)에만
}

export interface TableGrid {
  aligns: CellAlign[];
  header_rows: number;
  rows: GridCell[][];
  weights: number[] | null; // 열마다 폭의 비율 — null이면 내용에 맞춘다. 열을 더하거나 지우면 어느 열의 것인지 알 수 없어 다시 자동이다
}

export interface Cell {
  row: number;
  col: number;
}

export const MAX_GRID_ROWS = 1_000; // backend MAX_GRID_ROWS — 넘으면 /tables/format이 422
export const MAX_GRID_COLUMNS = 100; // backend MAX_GRID_COLUMNS
const HEADER_ROWS = 1; // 파이프 표의 머리 줄 수 — 서버 validate_grid가 다른 값을 거절한다

/** owner 칸 하나가 차지하는 직사각형 — 고침은 이것들을 옮기고 늘리고 줄인 뒤 격자로 다시 짠다 */
interface Span {
  row: number;
  col: number;
  rowspan: number;
  colspan: number;
  text: string;
}

function createCell(text = ""): GridCell {
  return { text, colspan: 1, rowspan: 1, covered: false };
}

function createCoveredCell(): GridCell {
  return { text: "", colspan: 1, rowspan: 1, covered: true };
}

export function createGrid(rows: number, cols: number): TableGrid {
  return {
    aligns: Array.from({ length: cols }, (): CellAlign => ""),
    header_rows: HEADER_ROWS,
    rows: Array.from({ length: rows }, () => Array.from({ length: cols }, () => createCell())),
    weights: null,
  };
}

function readSpans(grid: TableGrid): Span[] {
  const spans: Span[] = [];
  grid.rows.forEach((row, r) =>
    row.forEach((cell, c) => {
      if (!cell.covered) spans.push({ row: r, col: c, rowspan: Math.max(1, cell.rowspan), colspan: Math.max(1, cell.colspan), text: cell.text });
    }),
  );
  return spans;
}

function containsCell(span: Span, row: number, col: number): boolean {
  return row >= span.row && row < span.row + span.rowspan && col >= span.col && col < span.col + span.colspan;
}

function overlaps(a: Span, b: Span): boolean {
  return a.row < b.row + b.rowspan && b.row < a.row + a.rowspan && a.col < b.col + b.colspan && b.col < a.col + a.colspan;
}

function isWithin(inner: Span, outer: Span): boolean {
  return (
    inner.row >= outer.row &&
    inner.row + inner.rowspan <= outer.row + outer.rowspan &&
    inner.col >= outer.col &&
    inner.col + inner.colspan <= outer.col + outer.colspan
  );
}

// 머리 줄과 몸을 잇는 병합은 서버가 거절한다 — 머리 몫과 몸 몫으로 가르고 글은 머리 쪽에 둔다
function splitAtHeader(span: Span): Span[] {
  if (span.row >= HEADER_ROWS || span.row + span.rowspan <= HEADER_ROWS) return [span];
  const headPart = HEADER_ROWS - span.row;
  return [
    { ...span, rowspan: headPart },
    { ...span, row: HEADER_ROWS, rowspan: span.rowspan - headPart, text: "" },
  ];
}

/** 병합들로 격자를 다시 짠다 — 병합이 덮지 않은 자리는 빈 칸 */
function buildGrid({ aligns, weights }: Pick<TableGrid, "aligns" | "weights">, rowCount: number, spans: readonly Span[]): TableGrid {
  const cols = aligns.length;
  const rows: (GridCell | null)[][] = Array.from({ length: rowCount }, () => Array.from({ length: cols }, () => null));
  for (const span of spans.flatMap(splitAtHeader)) {
    const rowspan = Math.min(span.rowspan, rowCount - span.row);
    const colspan = Math.min(span.colspan, cols - span.col);
    if (rowspan < 1 || colspan < 1 || rows[span.row][span.col] !== null) continue;
    for (let r = 0; r < rowspan; r += 1) {
      for (let c = 0; c < colspan; c += 1) {
        rows[span.row + r][span.col + c] = r === 0 && c === 0 ? { text: span.text, colspan, rowspan, covered: false } : createCoveredCell();
      }
    }
  }
  return { aligns, header_rows: HEADER_ROWS, rows: rows.map((row) => row.map((cell) => cell ?? createCell())), weights };
}

function isInGrid(grid: TableGrid, cell: Cell): boolean {
  return cell.row >= 0 && cell.row < grid.rows.length && cell.col >= 0 && cell.col < grid.aligns.length;
}

function clampIndex(index: number, size: number): number {
  return Math.min(Math.max(index, 0), size);
}

/** 고른 직사각형을 왼쪽 위 칸 하나로 — 다른 병합을 자르거나 머리 줄과 몸을 이으면 null. 칸 글은 읽는 차례로 줄을 바꿔 잇는다 */
export function mergeCells(grid: TableGrid, from: Cell, to: Cell): TableGrid | null {
  if (!isInGrid(grid, from) || !isInGrid(grid, to)) return null;
  const top = Math.min(from.row, to.row);
  const bottom = Math.max(from.row, to.row);
  if (top < HEADER_ROWS && bottom >= HEADER_ROWS) return null;
  const left = Math.min(from.col, to.col);
  const area: Span = { row: top, col: left, rowspan: bottom - top + 1, colspan: Math.max(from.col, to.col) - left + 1, text: "" };
  const inside: Span[] = [];
  const outside: Span[] = [];
  for (const span of readSpans(grid)) {
    if (!overlaps(span, area)) outside.push(span);
    else if (isWithin(span, area)) inside.push(span);
    else return null;
  }
  const text = inside
    .map((span) => span.text)
    .filter((piece) => piece !== "")
    .join("\n");
  return buildGrid(grid, grid.rows.length, [...outside, { ...area, text }]);
}

/** 병합을 풀어 칸마다 따로 — 글은 왼쪽 위 칸에 남는다 */
export function splitCell(grid: TableGrid, at: Cell): TableGrid {
  const spans = readSpans(grid);
  const target = spans.find((span) => containsCell(span, at.row, at.col));
  if (!target || (target.rowspan === 1 && target.colspan === 1)) return grid;
  return buildGrid(grid, grid.rows.length, [...spans.filter((span) => span !== target), { ...target, rowspan: 1, colspan: 1 }]);
}

/** 병합을 가로지르면 그 병합이 한 줄 늘어난다 */
export function insertRow(grid: TableGrid, at: number, where: "before" | "after"): TableGrid {
  if (grid.rows.length >= MAX_GRID_ROWS) return grid;
  const index = clampIndex(where === "before" ? at : at + 1, grid.rows.length);
  const spans = readSpans(grid).map((span) => {
    if (span.row >= index) return { ...span, row: span.row + 1 };
    if (span.row + span.rowspan > index) return { ...span, rowspan: span.rowspan + 1 };
    return span;
  });
  return buildGrid(grid, grid.rows.length + 1, spans);
}

/** 지운 줄을 덮던 병합은 한 줄 준다 — owner 줄이면 다음 줄이 owner를 이어받고 글도 따라간다. 마지막 한 줄은 지우지 않는다 */
export function deleteRow(grid: TableGrid, at: number): TableGrid {
  if (grid.rows.length <= 1 || at < 0 || at >= grid.rows.length) return grid;
  const spans = readSpans(grid).flatMap((span) => {
    if (span.row > at) return [{ ...span, row: span.row - 1 }];
    if (span.row + span.rowspan <= at) return [span];
    return span.rowspan > 1 ? [{ ...span, rowspan: span.rowspan - 1 }] : [];
  });
  return buildGrid(grid, grid.rows.length - 1, spans);
}

/** 열도 줄과 같은 규칙 — 새 열의 맞춤은 기본(""), 표의 폭은 다시 자동 */
export function insertColumn(grid: TableGrid, at: number, where: "before" | "after"): TableGrid {
  if (grid.aligns.length >= MAX_GRID_COLUMNS) return grid;
  const index = clampIndex(where === "before" ? at : at + 1, grid.aligns.length);
  const spans = readSpans(grid).map((span) => {
    if (span.col >= index) return { ...span, col: span.col + 1 };
    if (span.col + span.colspan > index) return { ...span, colspan: span.colspan + 1 };
    return span;
  });
  const aligns: CellAlign[] = [...grid.aligns.slice(0, index), "", ...grid.aligns.slice(index)];
  return buildGrid({ aligns, weights: null }, grid.rows.length, spans);
}

export function deleteColumn(grid: TableGrid, at: number): TableGrid {
  if (grid.aligns.length <= 1 || at < 0 || at >= grid.aligns.length) return grid;
  const spans = readSpans(grid).flatMap((span) => {
    if (span.col > at) return [{ ...span, col: span.col - 1 }];
    if (span.col + span.colspan <= at) return [span];
    return span.colspan > 1 ? [{ ...span, colspan: span.colspan - 1 }] : [];
  });
  return buildGrid({ aligns: grid.aligns.filter((_, col) => col !== at), weights: null }, grid.rows.length, spans);
}

/** 덮인 칸에 쓰면 덮은 칸(owner)의 글이 바뀐다 */
export function setCellText(grid: TableGrid, at: Cell, text: string): TableGrid {
  const owner = readSpans(grid).find((span) => containsCell(span, at.row, at.col));
  if (!owner) return grid;
  return {
    ...grid,
    rows: grid.rows.map((row, r) => (r === owner.row ? row.map((cell, c) => (c === owner.col ? { ...cell, text } : cell)) : row)),
  };
}

/** 블록 하나의 줄(지금 글) — 줄째라 양 끝은 줄 머리 · 줄 끝이다 */
export interface BlockRange {
  id: string | null; // 표지 — 아직 저장되지 않은 블록은 null
  from: number;
  to: number;
}

/**
 * 그 자리를 품은 표 · 울타리(흐름도)의 줄 범위(지금 글) — 블록 자리는 보인 미리보기의 blocks(서버 판정)이고, findLinePos가 그 뒤 친 글만큼 줄을 옮긴다.
 * 줄째라 목록 · 인용 머리가 함께 들고, 블록 위 표지 줄은 범위 밖이라 그대로 남는다.
 */
export function findBlockRange(
  blocks: readonly BlockInfo[],
  kind: BlockInfo["kind"],
  pos: number,
  findLinePos: (line: number) => number | null,
  doc: Text,
): BlockRange | null {
  for (const block of blocks) {
    if (block.kind !== kind || block.line_end <= block.line_start) continue;
    const from = findLinePos(block.line_start);
    const lastLine = findLinePos(block.line_end - 1);
    if (from === null || lastLine === null) continue;
    const to = doc.lineAt(lastLine).to;
    if (from <= pos && pos <= to) return { id: block.id, from, to };
  }
  return null;
}
