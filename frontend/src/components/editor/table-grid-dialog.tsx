// 표 격자 창 — 커서 아래 표를 서버가 격자로 읽어 오면(/tables/parse) 칸 글 · 병합 · 나누기 · 행열 넣기 · 지우기로 고치고, 서버가 파이프 표로 써(/tables/format)
// 부르는 쪽이 그 줄 범위를 한 번에 바꾼다. 표 밖이면 줄 · 열 수를 골라 새 표. 목록 · 인용 · 상자 안 표처럼 서버가 받지 않는 표는 글로 고치라고 알린다.
"use client";

import { useState, type FormEvent, type MouseEvent } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { ApiError, describeApiError } from "@/lib/api";
import { formatTables, parseTable, type Issue } from "@/lib/api-preview";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";
import {
  createGrid,
  deleteColumn,
  deleteRow,
  insertColumn,
  insertRow,
  MAX_GRID_COLUMNS,
  MAX_GRID_ROWS,
  mergeCells,
  setCellText,
  splitCell,
  type Cell,
  type TableGrid,
} from "@/lib/table-grid-model";
import { useApiResource } from "@/lib/use-api-resource";
import type { EditTracker } from "@/lib/use-preview";

const DEFAULT_SIZE = "3"; // 새 표의 줄 · 열 기본값

/** 고칠 표 — 범위는 창을 연 때의 글 기준, tracker가 그 뒤 고침을 따라가 지금 글로 옮긴다 */
export interface TableTarget {
  from: number;
  to: number;
  markdown: string;
  tracker: EditTracker;
}

interface TableGridDialogProps {
  target: TableTarget | null; // null = 새 표
  onClose: () => void;
  onApply: (markdown: string) => boolean; // false = 창이 열린 동안 표가 바뀌었거나 읽기 전용이 되어 얹지 못했다
}

export function TableGridDialog({ target, onClose, onApply }: TableGridDialogProps) {
  const t = useT();
  return (
    <Modal title={t(target ? "table-grid.title-edit" : "table-grid.title-new")} onClose={onClose} testId="table-grid" size="wide">
      {target ? <ExistingTable markdown={target.markdown} onApply={onApply} /> : <NewTable onApply={onApply} />}
    </Modal>
  );
}

interface ApplyProps {
  onApply: (markdown: string) => boolean;
}

function ExistingTable({ markdown, onApply }: ApplyProps & { markdown: string }) {
  const t = useT();
  const { data, error } = useApiResource("table-grid", () => parseTable(markdown));
  if (error instanceof ApiError && error.code === "not_a_table") {
    return (
      <p data-testid="table-grid-not-table" role="status" className="text-sm text-warn">
        {t("table-grid.not-table")}
      </p>
    );
  }
  if (error) {
    return (
      <p data-testid="table-grid-error" role="status" className="text-sm text-danger">
        {describeApiError(error, t)}
      </p>
    );
  }
  if (!data) return <p className="text-sm text-ink-3">{t("common.loading")}</p>;
  return <GridEditor initial={data.grid} issues={data.issues} onApply={onApply} />;
}

function NewTable({ onApply }: ApplyProps) {
  const t = useT();
  const [rows, setRows] = useState(DEFAULT_SIZE);
  const [cols, setCols] = useState(DEFAULT_SIZE);
  const [grid, setGrid] = useState<TableGrid | null>(null);
  const [isInvalid, setIsInvalid] = useState(false);

  function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const rowCount = Number(rows);
    const colCount = Number(cols);
    const isValid = Number.isInteger(rowCount) && Number.isInteger(colCount) && rowCount >= 1 && colCount >= 1;
    if (!isValid || rowCount > MAX_GRID_ROWS || colCount > MAX_GRID_COLUMNS) {
      setIsInvalid(true);
      return;
    }
    setGrid(createGrid(rowCount, colCount));
  }

  if (grid) return <GridEditor initial={grid} issues={[]} onApply={onApply} />;
  return (
    <form onSubmit={handleCreate} className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col gap-1 text-sm">
        {t("table-grid.rows")}
        <input
          data-testid="table-grid-rows"
          type="number"
          min={1}
          max={MAX_GRID_ROWS}
          value={rows}
          onChange={(event) => setRows(event.target.value)}
          className="h-8 w-24 rounded-md border border-line-2 px-2"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        {t("table-grid.cols")}
        <input
          data-testid="table-grid-cols"
          type="number"
          min={1}
          max={MAX_GRID_COLUMNS}
          value={cols}
          onChange={(event) => setCols(event.target.value)}
          className="h-8 w-24 rounded-md border border-line-2 px-2"
        />
      </label>
      <Button type="submit" variant="primary" data-testid="table-grid-create">
        {t("table-grid.create")}
      </Button>
      {isInvalid ? (
        <p data-testid="table-grid-size-invalid" role="status" className="w-full text-xs text-danger">
          {t("table-grid.size-invalid")}
        </p>
      ) : null}
    </form>
  );
}

interface Selection {
  anchor: Cell;
  focus: Cell;
}

type GridNote = { kind: "merge-refused" } | { kind: "not-applied" } | { kind: "failed"; error: unknown };

const FIRST_CELL: Cell = { row: 0, col: 0 };

function readRect({ anchor, focus }: Selection) {
  return {
    top: Math.min(anchor.row, focus.row),
    bottom: Math.max(anchor.row, focus.row),
    left: Math.min(anchor.col, focus.col),
    right: Math.max(anchor.col, focus.col),
  };
}

function clampCell(cell: Cell, grid: TableGrid): Cell {
  return { row: Math.min(cell.row, grid.rows.length - 1), col: Math.min(cell.col, grid.aligns.length - 1) };
}

interface GridEditorProps extends ApplyProps {
  initial: TableGrid;
  issues: readonly Issue[];
}

function GridEditor({ initial, issues, onApply }: GridEditorProps) {
  const t = useT();
  const [grid, setGrid] = useState(initial);
  const [selection, setSelection] = useState<Selection>({ anchor: FIRST_CELL, focus: FIRST_CELL });
  const [note, setNote] = useState<GridNote | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const rect = readRect(selection);

  // 줄 · 열을 바꾼 뒤 고른 칸이 격자 밖에 남지 않게
  function updateGrid(next: TableGrid, nextSelection: Selection = selection) {
    setGrid(next);
    setSelection({ anchor: clampCell(nextSelection.anchor, next), focus: clampCell(nextSelection.focus, next) });
    setNote(null);
  }

  function handleMerge() {
    const merged = mergeCells(grid, selection.anchor, selection.focus);
    if (!merged) {
      setNote({ kind: "merge-refused" });
      return;
    }
    const corner = { row: rect.top, col: rect.left };
    updateGrid(merged, { anchor: corner, focus: corner });
  }

  // Shift+누름은 고른 범위를 넓힌다 — 칸 글로 들어가지 않게 기본 동작(초점 옮기기)을 막는다
  function handleCellMouseDown(event: MouseEvent<HTMLTextAreaElement>, cell: Cell) {
    if (!event.shiftKey) return;
    event.preventDefault();
    setSelection((current) => ({ anchor: current.anchor, focus: cell }));
  }

  async function handleApply() {
    setIsBusy(true);
    setNote(null);
    try {
      const [markdown] = await formatTables([grid]);
      if (!onApply(markdown)) setNote({ kind: "not-applied" });
    } catch (error) {
      setNote({ kind: "failed", error });
    } finally {
      setIsBusy(false);
    }
  }

  const isSelected = (row: number, col: number) => row >= rect.top && row <= rect.bottom && col >= rect.left && col <= rect.right;
  return (
    <div className="flex flex-col gap-3">
      {issues.length > 0 ? (
        <ul data-testid="table-grid-issues" className="flex flex-col gap-1 text-sm text-danger">
          {issues.map((issue, index) => (
            <li key={`${index}-${issue.code}`}>{describeCheck(issue, t)}</li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap gap-1">
        <Button data-testid="table-grid-merge" onClick={handleMerge}>
          {t("table-grid.merge")}
        </Button>
        <Button data-testid="table-grid-split" onClick={() => updateGrid(splitCell(grid, selection.focus))}>
          {t("table-grid.split")}
        </Button>
        <Button data-testid="table-grid-row-before" disabled={grid.rows.length >= MAX_GRID_ROWS} onClick={() => updateGrid(insertRow(grid, rect.top, "before"))}>
          {t("table-grid.row-before")}
        </Button>
        <Button data-testid="table-grid-row-after" disabled={grid.rows.length >= MAX_GRID_ROWS} onClick={() => updateGrid(insertRow(grid, rect.bottom, "after"))}>
          {t("table-grid.row-after")}
        </Button>
        <Button data-testid="table-grid-row-delete" disabled={grid.rows.length <= 1} onClick={() => updateGrid(deleteRow(grid, selection.focus.row))}>
          {t("table-grid.row-delete")}
        </Button>
        <Button data-testid="table-grid-col-before" disabled={grid.aligns.length >= MAX_GRID_COLUMNS} onClick={() => updateGrid(insertColumn(grid, rect.left, "before"))}>
          {t("table-grid.col-before")}
        </Button>
        <Button data-testid="table-grid-col-after" disabled={grid.aligns.length >= MAX_GRID_COLUMNS} onClick={() => updateGrid(insertColumn(grid, rect.right, "after"))}>
          {t("table-grid.col-after")}
        </Button>
        <Button data-testid="table-grid-col-delete" disabled={grid.aligns.length <= 1} onClick={() => updateGrid(deleteColumn(grid, selection.focus.col))}>
          {t("table-grid.col-delete")}
        </Button>
      </div>
      <p className="text-xs text-ink-3">{t("table-grid.help")}</p>
      <div className="max-h-[50vh] overflow-auto">
        <table data-testid="table-grid-cells" className="border-collapse text-sm">
          <tbody>
            {grid.rows.map((row, r) => (
              <tr key={r} className={r < grid.header_rows ? "bg-sunken font-semibold" : undefined}>
                {row.map((cell, c) =>
                  cell.covered ? null : (
                    <td
                      key={c}
                      colSpan={cell.colspan}
                      rowSpan={cell.rowspan}
                      className={`border p-0.5 align-top ${isSelected(r, c) ? "border-accent bg-hover" : "border-line-2"}`}
                    >
                      <textarea
                        data-testid={`table-grid-cell-${r}-${c}`}
                        aria-label={t("table-grid.cell", { row: r + 1, col: c + 1 })}
                        value={cell.text}
                        rows={Math.max(1, cell.text.split("\n").length)}
                        onChange={(event) => setGrid((current) => setCellText(current, { row: r, col: c }, event.target.value))}
                        onFocus={() => setSelection({ anchor: { row: r, col: c }, focus: { row: r, col: c } })}
                        onMouseDown={(event) => handleCellMouseDown(event, { row: r, col: c })}
                        className="block w-full min-w-24 resize-y bg-transparent px-1 py-0.5 outline-none"
                      />
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {note ? <GridNoteLine note={note} /> : null}
      <div className="flex justify-end">
        <Button variant="primary" data-testid="table-grid-apply" disabled={isBusy} aria-busy={isBusy} onClick={handleApply}>
          {t("table-grid.apply")}
        </Button>
      </div>
    </div>
  );
}

interface GridNoteLineProps {
  note: GridNote;
}

function GridNoteLine({ note }: GridNoteLineProps) {
  const t = useT();
  const text =
    note.kind === "failed"
      ? t("table-grid.failed", { reason: describeApiError(note.error, t) })
      : t(note.kind === "merge-refused" ? "table-grid.merge-refused" : "table-grid.not-applied");
  return (
    <p data-testid={`table-grid-${note.kind}`} role="status" className="text-sm text-danger">
      {text}
    </p>
  );
}
