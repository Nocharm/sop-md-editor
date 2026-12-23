// 표 격자 시험 — 병합 · 나누기 · 행열 넣기 · 지우기가 서버 격자 꼴(GridOut)을 지키는지, 커서 아래 표 찾기.
import { Text } from "@codemirror/state";
import { describe, expect, it } from "vitest";

import type { BlockInfo } from "./api-preview";
import {
  createGrid,
  deleteColumn,
  deleteRow,
  findBlockRange,
  insertColumn,
  insertRow,
  mergeCells,
  setCellText,
  splitCell,
  type Cell,
  type TableGrid,
} from "./table-grid-model";

const c = (row: number, col: number): Cell => ({ row, col });

/** 줄마다 칸 — 덮인 칸 "^", 빈 칸 "_", 병합은 글[줄x열] */
function readShape(grid: TableGrid): string[] {
  return grid.rows.map((row) =>
    row
      .map((cell) => {
        if (cell.covered) return "^";
        const span = cell.rowspan > 1 || cell.colspan > 1 ? `[${cell.rowspan}x${cell.colspan}]` : "";
        return (cell.text || "_") + span;
      })
      .join(" "),
  );
}

function fill(grid: TableGrid): TableGrid {
  let filled = grid;
  grid.rows.forEach((row, r) => row.forEach((_, col) => (filled = setCellText(filled, c(r, col), `${r}${col}`))));
  return filled;
}

describe("createGrid", () => {
  it("makes one header row and empty cells", () => {
    expect(createGrid(2, 3)).toEqual({
      aligns: ["", "", ""],
      header_rows: 1,
      rows: Array.from({ length: 2 }, () => Array.from({ length: 3 }, () => ({ text: "", colspan: 1, rowspan: 1, covered: false }))),
      weights: null,
    });
  });
});

describe("the widths of the columns", () => {
  const typed: TableGrid = { ...createGrid(3, 2), weights: [3, 12] };

  it("stay while cells and rows are edited", () => {
    const merged = mergeCells(typed, c(1, 0), c(2, 0))!;
    const edited = [setCellText(typed, c(1, 1), "x"), merged, splitCell(merged, c(1, 0)), insertRow(typed, 1, "after"), deleteRow(typed, 1)];
    expect(edited.map(({ weights }) => weights)).toEqual(edited.map(() => [3, 12]));
  });

  it("are automatic again once a column is added or taken away", () => {
    expect([insertColumn(typed, 0, "after"), deleteColumn(typed, 1), deleteColumn(insertColumn(typed, 0, "before"), 2)].map(({ weights }) => weights)).toEqual([null, null, null]);
    expect(deleteColumn({ ...createGrid(2, 1), weights: [7] }, 0).weights).toEqual([7]); // 마지막 열은 지워지지 않는다
  });
});

describe("mergeCells", () => {
  it("refuses a merge that cuts another merge", () => {
    // 브리프의 c(0, 0)–c(1, 1)은 머리 줄과 몸을 합쳐 서버(validate_grid)가 거절한다 — 같은 뜻을 몸 줄에서 본다
    const g = mergeCells(createGrid(3, 3), c(1, 0), c(2, 1))!;
    expect(mergeCells(g, c(2, 1), c(2, 2))).toBeNull();
  });

  it("refuses a merge across the header line", () => {
    expect(mergeCells(createGrid(3, 3), c(0, 0), c(1, 1))).toBeNull();
  });

  it("merges a rectangle into its top-left cell and keeps every text", () => {
    const merged = mergeCells(fill(createGrid(3, 3)), c(2, 2), c(1, 1))!;
    expect(readShape(merged)).toEqual(["00 01 02", "10 11\n12\n21\n22[2x2] ^", "20 ^ ^"]);
  });

  it("takes a rectangle that holds a whole merge", () => {
    const inner = mergeCells(createGrid(3, 3), c(1, 0), c(2, 0))!;
    expect(readShape(mergeCells(inner, c(1, 0), c(2, 1))!)).toEqual(["_ _ _", "_[2x2] ^ _", "^ ^ _"]);
  });
});

describe("splitCell", () => {
  it("splits a merged cell back into cells and keeps the text in the first", () => {
    const merged = mergeCells(setCellText(createGrid(3, 2), c(1, 0), "x"), c(1, 0), c(2, 1))!;
    expect(readShape(splitCell(merged, c(2, 1)))).toEqual(["_ _", "x _", "_ _"]);
  });
});

describe("insertRow · deleteRow", () => {
  it("grows a row span when inserting inside it", () => {
    const merged = mergeCells(setCellText(createGrid(4, 2), c(1, 0), "x"), c(1, 0), c(2, 0))!;
    expect(readShape(insertRow(merged, 1, "after"))).toEqual(["_ _", "x[3x1] _", "^ _", "^ _", "_ _"]);
  });

  it("moves a merge down when inserting above it", () => {
    const merged = mergeCells(createGrid(3, 2), c(1, 0), c(2, 0))!;
    expect(readShape(insertRow(merged, 1, "before"))).toEqual(["_ _", "_ _", "_[2x1] _", "^ _"]);
  });

  it("hands the owner on when its row is deleted", () => {
    const merged = mergeCells(setCellText(createGrid(4, 2), c(1, 0), "x"), c(1, 0), c(3, 0))!;
    expect(readShape(deleteRow(merged, 1))).toEqual(["_ _", "x[2x1] _", "^ _"]);
  });

  it("shrinks a merge when one of its covered rows is deleted", () => {
    const merged = mergeCells(createGrid(4, 2), c(1, 0), c(3, 1))!;
    expect(readShape(deleteRow(merged, 2))).toEqual(["_ _", "_[2x2] ^", "^ ^"]);
  });

  it("keeps the header a single row when the header row is deleted", () => {
    const merged = mergeCells(setCellText(createGrid(4, 2), c(1, 0), "x"), c(1, 0), c(3, 0))!;
    expect(readShape(deleteRow(merged, 0))).toEqual(["x _", "_[2x1] _", "^ _"]);
  });

  it("does not delete the last row", () => {
    const one = createGrid(1, 2);
    expect(deleteRow(one, 0)).toEqual(one);
  });
});

describe("insertColumn · deleteColumn", () => {
  it("grows a column span when inserting inside it and adds an alignment", () => {
    const merged = mergeCells(createGrid(2, 3), c(0, 0), c(0, 1))!;
    const grown = insertColumn({ ...merged, aligns: ["left", "", "right"] }, 0, "after");
    expect(readShape(grown)).toEqual(["_[1x3] ^ ^ _", "_ _ _ _"]);
    expect(grown.aligns).toEqual(["left", "", "", "right"]);
  });

  it("hands the owner on when its column is deleted", () => {
    const merged = mergeCells(setCellText(createGrid(2, 3), c(1, 0), "x"), c(1, 0), c(1, 2))!;
    const shrunk = deleteColumn(merged, 0);
    expect(readShape(shrunk)).toEqual(["_ _", "x[1x2] ^"]);
    expect(shrunk.aligns).toEqual(["", ""]);
  });

  it("does not delete the last column", () => {
    const one = createGrid(2, 1);
    expect(deleteColumn(one, 0)).toEqual(one);
  });
});

describe("setCellText", () => {
  it("writes a covered cell's text into the cell that covers it", () => {
    const merged = mergeCells(createGrid(3, 2), c(1, 0), c(2, 0))!;
    expect(readShape(setCellText(merged, c(2, 0), "y"))).toEqual(["_ _", "y[2x1] _", "^ _"]);
  });
});

describe("findBlockRange", () => {
  const blocks: BlockInfo[] = [
    { id: null, kind: "paragraph", line_start: 0, line_end: 1 },
    { id: "b-tabl", kind: "table", line_start: 3, line_end: 5 },
  ];

  it("finds the lines of the table under the cursor in the current text", () => {
    const doc = Text.of(["a", "", "{#b-tabl}", "| x |", "| --- |", "b"]);
    const findLinePos = (line: number) => doc.line(line + 1).from;
    const from = doc.line(4).from;
    expect(findBlockRange(blocks, "table", from + 2, findLinePos, doc)).toEqual({ id: "b-tabl", from, to: doc.line(5).to });
    expect(findBlockRange(blocks, "table", 0, findLinePos, doc)).toBeNull();
  });

  it("tells a flowchart from a table beside it, and takes whole lines with the head of the list they are in", () => {
    const doc = Text.of(["1. step", "", "   ```mermaid", "   flowchart TD", "   ```", "| x |", "| --- |"]);
    const both: BlockInfo[] = [
      { id: null, kind: "fence", line_start: 2, line_end: 5 },
      { id: null, kind: "table", line_start: 5, line_end: 7 },
    ];
    const findLinePos = (line: number) => doc.line(line + 1).from;
    const inFence = doc.line(4).to;
    expect(findBlockRange(both, "fence", inFence, findLinePos, doc)).toEqual({ id: null, from: doc.line(3).from, to: doc.line(5).to });
    expect(findBlockRange(both, "table", inFence, findLinePos, doc)).toBeNull();
    expect(findBlockRange(both, "fence", doc.line(6).from, findLinePos, doc)).toBeNull();
  });

  it("follows text typed since the preview through findLinePos", () => {
    const doc = Text.of(["typed", "a", "", "{#b-tabl}", "| x |", "| --- |"]);
    const findLinePos = (line: number) => doc.line(line + 2).from; // 미리보기 뒤 맨 위에 한 줄을 쳤다
    expect(findBlockRange(blocks, "table", doc.line(6).to, findLinePos, doc)).toEqual({ id: "b-tabl", from: doc.line(5).from, to: doc.line(6).to });
  });
});
