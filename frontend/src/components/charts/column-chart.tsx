// 세로 막대 그래프 — 날마다의 수처럼 한 가지를 차례로. 막대가 아니라 그 자리 전체가 닿는 곳이고(0인 날도), 올리거나 포커스가 가면 말풍선이 뜬다.
// Tab은 그래프를 한 번에 지나가고(처음에는 가장 최근 막대) 막대 사이는 화살표 · Home · End로 옮긴다. 말풍선에만 있는 값은 없다 — 곁에 표를 함께 둔다(ChartCard).
"use client";

import { useState, type KeyboardEvent } from "react";

import { buildTicks, getTipShift, type ChartColumn } from "@/lib/chart-model";

interface ColumnChartProps {
  label: string;
  columns: readonly ChartColumn[];
  testId: string; // 막대마다 `<testId>-<key>`, 말풍선은 `<testId>-tip`
}

/** 보이는 막대의 수가 바뀌면(기간을 바꿈) 부르는 쪽이 key를 바꾼다 — 짚고 있던 자리가 남지 않게 */
export function ColumnChart({ label, columns, testId }: ColumnChartProps) {
  const [shown, setShown] = useState<number | null>(null); // 말풍선이 뜬 막대
  const [stop, setStop] = useState(columns.length - 1); // Tab이 멈추는 막대
  const ticks = buildTicks(Math.max(0, ...columns.map((column) => column.value)));
  const top = ticks[ticks.length - 1];
  const getCenter = (index: number) => ((index + 0.5) / columns.length) * 100;
  const getHeight = (column: ChartColumn) => (column.value / top) * 100;
  const tip = shown === null ? undefined : columns[shown];

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const next = { ArrowLeft: stop - 1, ArrowRight: stop + 1, Home: 0, End: columns.length - 1 }[event.key];
    const column = next === undefined ? null : event.currentTarget.children.item(next);
    if (!(column instanceof HTMLElement)) return;
    event.preventDefault(); // Home · End가 화면을 굴리지 않게
    column.focus();
  }

  return (
    // 위의 빈자리는 가장 높은 막대의 말풍선이 뜰 곳이다
    <div className="pt-9 pl-7">
      <div className="relative h-44" onPointerLeave={() => setShown(null)}>
        {ticks.map((tick) => (
          <div key={tick} aria-hidden="true" className="absolute inset-x-0 border-t border-line" style={{ bottom: `${(tick / top) * 100}%` }}>
            <span className="absolute top-0 right-full -translate-y-1/2 pr-2 text-[11px] leading-none text-ink-3 tabular-nums">{tick}</span>
          </div>
        ))}
        <div role="group" aria-label={label} data-testid={testId} onKeyDown={handleKeyDown} className="absolute inset-0 flex">
          {columns.map((column, index) => (
            <span
              key={column.key}
              role="img"
              data-testid={`${testId}-${column.key}`}
              aria-label={`${column.name} · ${column.text}`}
              tabIndex={index === stop ? 0 : -1}
              onPointerEnter={() => setShown(index)}
              onFocus={() => {
                setStop(index);
                setShown(index);
              }}
              onBlur={() => setShown(null)}
              className="flex min-w-0 flex-1 items-end justify-center"
            >
              <span className={`w-[62%] max-w-6 rounded-t-md ${index === shown ? "bg-accent-soft-ink" : column.isFaint ? "bg-accent/50" : "bg-accent"}`} style={{ height: `${getHeight(column)}%` }} />
            </span>
          ))}
        </div>
        {tip && shown !== null ? (
          <span
            aria-hidden="true" // 같은 글을 막대의 aria-label이 말한다
            data-testid={`${testId}-tip`}
            className="pointer-events-none absolute z-10 mb-1.5 rounded-md bg-primary px-2.5 py-1.5 text-xs leading-none whitespace-nowrap text-on-primary"
            style={{ left: `${getCenter(shown)}%`, bottom: `${getHeight(tip)}%`, transform: `translateX(${getTipShift(getCenter(shown))}%)` }}
          >
            <b className="font-semibold">{tip.name}</b> · {tip.text}
          </span>
        ) : null}
      </div>
      <div aria-hidden="true" className="relative h-6">
        {columns.map((column, index) =>
          column.tick === undefined ? null : (
            <span key={column.key} className="absolute top-2 -translate-x-1/2 text-[11px] leading-none whitespace-nowrap text-ink-3 tabular-nums" style={{ left: `${getCenter(index)}%` }}>
              {column.tick}
            </span>
          ),
        )}
      </div>
    </div>
  );
}
