// 미리보기 표의 열 경계(설계 S28) — 끌거나 화살표 키로 옮기면 이웃한 두 열이 폭을 주고받고, 놓으면 원문의 구분 줄이 바뀐다. 두 번 누르거나 Delete면 다시 자동.
// 미리보기는 서버 HTML이라 손잡이를 표 안에 둘 수 없다 — 글 위의 층에 표마다 틀을 두고, 틀의 자리와 옮기는 동안의 열 폭은 lib/use-table-frames.ts가 맞춘다.
"use client";

import { useState, type KeyboardEvent, type PointerEvent } from "react";

import type { TableWidths } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { moveBorder } from "@/lib/table-widths";
import { useColumnWidths, useTableFrames } from "@/lib/use-table-frames";

/** 표의 새 폭(null이면 자동)을 원문에 적는다 — 적었으면 참이고 곧 새 미리보기가 온다 */
export type ResizeTable = (table: TableWidths, shares: readonly number[] | null, isByKeys: boolean) => Promise<boolean>;

const STEPS: Readonly<Record<string, number>> = { ArrowLeft: -1, ArrowRight: 1 }; // %
const NEIGHBOURS: Readonly<Record<string, number>> = { ArrowUp: -1, ArrowDown: 1 }; // 표 하나에 Tab은 한 번이라 다른 경계로는 화살표로 간다 — 흐름도의 상자처럼(use-flow-texts.ts)
const HIDDEN_CLASS = "opacity-0 group-hover/border:opacity-100 group-focus-visible/border:opacity-100"; // 올려 두거나 글쇠로 왔을 때만

interface TableBordersProps {
  pane: HTMLElement | null; // 굴림 칸
  tables: readonly TableWidths[]; // 보인 미리보기의 것
  isStale: boolean; // 보인 것이 지금 글의 미리보기가 아니다
  onResize: ResizeTable;
}

/** 부르는 쪽이 md-doc(peer/doc)과 같은 상자(relative)에, 그 뒤에 둔다 — 층의 자리가 글과 함께 움직이고, 글을 누르고 있는 동안에는 층이 비켜 준다 */
export function TableBorders({ pane, tables, isStale, onResize }: TableBordersProps) {
  const [layer, setLayer] = useState<HTMLDivElement | null>(null);
  useTableFrames(pane, layer, tables);
  return (
    <div
      ref={setLayer}
      data-selection-tool="" // use-text-selection이 여기를 누르는 것은 고르기로 보지 않는다
      onMouseDown={(event) => event.preventDefault()} // 끄는 동안 글이 골라지지 않게
      className="absolute top-0 left-0 peer-active/doc:invisible" // 글을 긁다가 경계를 지나면 고른 것이 문서 끝까지 번진다 — 층은 문서 뒤에 있는 요소라서
    >
      {tables.map((table, index) =>
        table.min_share === null ? null : (
          // 표나 열이 늘고 줄면 새 틀이다 — 잡고 있던 경계가 다른 표의 것이 되지 않게
          <TableFrame key={[tables.length, index, table.shares.length].join(" ")} pane={pane} table={table} min={table.min_share} isStale={isStale} onResize={onResize} />
        ),
      )}
    </div>
  );
}

interface Held {
  column: number; // 경계의 왼쪽 열
  from: readonly number[]; // 잡은 때의 폭
  shares: readonly number[];
  drag: { startX: number; width: number } | null; // 끌고 있으면 누른 자리와 표의 폭(px), 글쇠를 누르고 있으면 null
}

interface Written {
  shares: readonly number[];
  isDone: boolean; // 원문에 들어갔다 — 그 글의 미리보기가 올 때까지 보인다
}

interface TableFrameProps {
  pane: HTMLElement | null;
  table: TableWidths;
  min: number;
  isStale: boolean;
  onResize: ResizeTable;
}

function TableFrame({ pane, table, min, isStale, onResize }: TableFrameProps) {
  const t = useT();
  const [held, setHeld] = useState<Held | null>(null);
  const [written, setWritten] = useState<Written | null>(null);
  const [tabStop, setTabStop] = useState(0);
  if (written?.isDone && !isStale) setWritten(null); // 지금 글의 미리보기가 왔다 — 이제 서버의 폭이다
  const shares = held?.shares ?? written?.shares ?? table.shares;
  useColumnWidths(pane, table, shares);

  async function write(next: readonly number[], isByKeys: boolean) {
    setWritten({ shares: next, isDone: false });
    const isDone = await onResize(table, next, isByKeys);
    setWritten((latest) => (latest?.shares !== next ? latest : isDone ? { shares: next, isDone } : null)); // 그사이 또 옮겼으면 그것을 둔다
  }

  // 끌던 것은 손을 뗄 때만, 글쇠로 옮기던 것은 글쇠를 떼거나 포커스가 떠날 때만 — 끈 뒤 포커스를 원문으로 옮기는 것도 여기서는 blur라, 가리지 않으면 두 번 적는다
  function release(isByKeys: boolean) {
    if (!held || isByKeys !== (held.drag === null)) return;
    setHeld(null);
    if (held.shares[held.column] !== held.from[held.column]) void write(held.shares, isByKeys);
  }

  function makeAutomatic(isByKeys: boolean) {
    if (!table.is_auto || written) void onResize(table, null, isByKeys);
  }

  function handlePointerDown(event: PointerEvent<HTMLElement>, column: number) {
    if (event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const width = event.currentTarget.parentElement?.getBoundingClientRect().width ?? 0;
    setHeld({ column, from: shares, shares, drag: { startX: event.clientX, width } });
  }

  function handlePointerMove({ clientX }: PointerEvent) {
    if (!held?.drag || held.drag.width === 0) return;
    const next = moveBorder(held.from, held.column, Math.round(((clientX - held.drag.startX) / held.drag.width) * 100), min);
    if (next[held.column] !== held.shares[held.column]) setHeld({ ...held, shares: next }); // 1%를 넘게 움직였을 때만 표를 다시 놓는다
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>, column: number) {
    if (held?.drag || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const step = STEPS[event.key];
    const toward = NEIGHBOURS[event.key];
    if (step !== undefined) setHeld({ column, from: held?.from ?? shares, shares: moveBorder(shares, column, step, min), drag: null });
    else if (toward !== undefined) event.currentTarget.parentElement?.querySelectorAll<HTMLElement>('[role="separator"]')[column + toward]?.focus();
    else if (event.key === "Delete" || event.key === "Backspace") makeAutomatic(true);
    else return;
    event.preventDefault();
  }

  return (
    <div data-delimiter-line={table.line} className="pointer-events-none absolute">
      {shares.slice(0, -1).map((share, column) => {
        const next = shares[column + 1];
        const isHeld = held?.column === column;
        const text = `${share}% · ${next}%`;
        const edge = shares.slice(0, column + 1).reduce((sum, each) => sum + each);
        return (
          <div
            key={column}
            role="separator"
            aria-orientation="vertical"
            aria-label={t("table-widths.border", { left: column + 1, right: column + 2 })}
            aria-valuemin={min}
            aria-valuemax={share + next - min}
            aria-valuenow={share}
            aria-valuetext={text}
            title={t("table-widths.border-hint")}
            tabIndex={column === tabStop ? 0 : -1}
            data-testid={`table-border-${table.line}-${column + 1}`}
            onFocus={() => setTabStop(column)}
            onPointerDown={(event) => handlePointerDown(event, column)}
            onPointerMove={handlePointerMove}
            onPointerUp={() => release(false)}
            onLostPointerCapture={() => setHeld(null)} // 브라우저가 누름을 가져갔다 — 놓은 뒤에도 오지만 그때는 잡은 것이 없다
            onDoubleClick={() => makeAutomatic(false)}
            onKeyDown={(event) => handleKeyDown(event, column)}
            onKeyUp={() => release(true)}
            onBlur={() => release(true)}
            style={{ left: `${edge}%` }}
            className="group/border pointer-events-auto absolute inset-y-0 flex w-[11px] -translate-x-1/2 cursor-col-resize touch-none flex-col items-center justify-center"
          >
            <span className={`absolute inset-y-0 left-1/2 w-[3px] -translate-x-1/2 bg-accent ${isHeld ? "" : HIDDEN_CLASS}`} />
            {/* 표가 칸보다 길어도 보이는 곳에 — 손잡이와 폭은 굴려도 표 안에서 따라온다 */}
            <span className={`sticky top-2 bottom-2 h-[22px] w-2.5 shrink-0 rounded-md border-2 border-accent bg-surface ${isHeld ? "" : HIDDEN_CLASS}`} />
            <span className={`pointer-events-none absolute top-0 -bottom-7 left-1/2 z-10 -translate-x-1/2 flex-col justify-end ${isHeld ? "flex" : "hidden group-focus-visible/border:flex"}`}>
              <span data-testid={isHeld ? "table-border-shares" : undefined} className="sticky bottom-2 rounded-md bg-primary px-2 py-1 text-xs whitespace-nowrap text-on-primary tabular-nums">
                {text}
              </span>
            </span>
          </div>
        );
      })}
    </div>
  );
}
