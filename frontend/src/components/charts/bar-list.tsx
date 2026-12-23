// 가로 막대 목록 — 이름 · 막대 · 수. 길이는 가장 큰 것에 견준 것이고, 수는 줄 끝에 늘 적는다. 온 차례 그대로 그린다.
import { Icon, type IconName } from "@/components/ui/icons";

export interface BarRow {
  key: string;
  name: string;
  value: number;
  text: string; // 줄 끝에 적을 수 — "11명"
  icon?: IconName;
  title?: string; // 올리면 보일 덧붙임 — 여기에만 있는 값은 두지 않는다(곁의 표에도)
}

interface BarListProps {
  label: string;
  rows: readonly BarRow[];
  testId: string; // 줄마다 `<testId>-<key>`
}

export function BarList({ label, rows, testId }: BarListProps) {
  const max = Math.max(1, ...rows.map((row) => row.value));
  const hasIcons = rows.some((row) => row.icon);
  return (
    // 줄마다 같은 세로줄에 서게 칸을 목록이 정한다 — 줄이 저마다 정하면 수의 폭만큼 막대의 끝이 어긋난다
    <ul aria-label={label} data-testid={testId} className={`grid gap-x-2.5 gap-y-2.5 text-sm ${hasIcons ? "grid-cols-[auto_fit-content(9.5rem)_minmax(0,1fr)_max-content]" : "grid-cols-[fit-content(9.5rem)_minmax(0,1fr)_max-content]"}`}>
      {rows.map((row) => (
        <li key={row.key} data-testid={`${testId}-${row.key}`} title={row.title} className="group col-span-full grid grid-cols-subgrid items-center">
          {row.icon ? <Icon name={row.icon} className="text-ink-3" /> : null}
          <span className="[overflow-wrap:anywhere]">{row.name}</span>
          <span className="flex h-3">
            <span className="rounded-r-md bg-accent group-hover:bg-accent-soft-ink" style={{ width: `${(row.value / max) * 100}%` }} />
          </span>
          <span className={`text-right tabular-nums ${row.value === 0 ? "text-ink-3" : ""}`}>{row.text}</span>
        </li>
      ))}
    </ul>
  );
}
