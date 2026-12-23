// 그래프 하나의 칸 — 제목 · 짧은 알림 · 표로 보기. 그래프마다 같은 값의 표가 있어, 색이나 말풍선으로만 읽히는 값이 없다.
"use client";

import { useState, type ReactNode } from "react";

import { buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { useT } from "@/lib/i18n";

export interface ChartTableData {
  heads: readonly string[]; // 첫 칸이 줄의 이름이고 나머지는 수다
  rows: readonly { key: string; cells: readonly string[] }[];
}

interface ChartCardProps {
  title: string;
  testId: string; // 단추는 `<testId>-as-table`, 표는 `<testId>-table`
  note?: string; // 제목 줄 오른쪽 — 그래프를 읽는 법
  foot?: string; // 아래 — 무엇을 센 것인지
  table: ChartTableData;
  children: ReactNode;
}

export function ChartCard({ title, testId, note, foot, table, children }: ChartCardProps) {
  const t = useT();
  const [isTable, setIsTable] = useState(false);
  const label = t(isTable ? "chart.as-chart" : "chart.as-table");
  return (
    <section data-testid={testId} className="flex min-w-0 flex-col rounded-md border border-line bg-surface px-4.5 pt-3.5 pb-4">
      <header className="flex min-h-7 items-center gap-2">
        <h2 className="flex-1 text-base font-semibold tracking-tight">{title}</h2>
        {note && !isTable ? <span className="text-xs text-ink-3">{note}</span> : null}
        <button type="button" data-testid={`${testId}-as-table`} aria-label={label} title={label} onClick={() => setIsTable((on) => !on)} className={`${buttonClass("ghost", "sm")} -mr-1.5 w-7 px-0!`}>
          <Icon name={isTable ? "chart" : "table"} className="size-3.5" />
        </button>
      </header>
      {isTable ? (
        // 그래프만 한 높이 안에서 굴린다 — 석 달의 날이 화면을 밀어내지 않게
        <div className="mt-2 max-h-60 overflow-y-auto">
          <table data-testid={`${testId}-table`} className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-xs text-ink-3">
              <tr>
                {table.heads.map((head, index) => (
                  <th key={head} scope="col" className={`py-1.5 font-medium ${index === 0 ? "text-left" : "text-right"}`}>
                    {head}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map(({ key, cells: [name, ...values] }) => (
                <tr key={key} className="border-t border-line">
                  <th scope="row" className="py-1.5 text-left font-normal">
                    {name}
                  </th>
                  {values.map((value, index) => (
                    <td key={index} className="py-1.5 text-right tabular-nums">
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
      {foot ? <p className="mt-auto pt-3 text-xs text-ink-3">{foot}</p> : null}
    </section>
  );
}
