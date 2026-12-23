// 이어진 단추 — 하나를 고르는 몇 갈래(상태 거르기 · 보기 바꾸기). 모두 단추라 고른 것은 aria-pressed가 말한다. 주소가 바뀌는 것(언어 탭)은 고리라 이것을 쓰지 않는다.
import type { ReactNode } from "react";

export interface SegmentedItem<Value extends string> {
  value: Value;
  label: ReactNode;
  count?: number;
  testId: string;
}

interface SegmentedProps<Value extends string> {
  label: string;
  value: Value;
  items: readonly SegmentedItem<Value>[];
  onChange: (value: Value) => void;
  size?: "md" | "sm";
}

const SIZE_CLASS = { md: "h-8 px-3 text-sm", sm: "h-7 px-2.5 text-xs" } as const;

export function Segmented<Value extends string>({ label, value, items, onChange, size = "md" }: SegmentedProps<Value>) {
  return (
    <div role="group" aria-label={label} className="inline-flex max-w-full divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface">
      {items.map((item) => (
        <button
          key={item.value}
          type="button"
          data-testid={item.testId}
          aria-pressed={item.value === value}
          onClick={() => onChange(item.value)}
          className={`inline-flex items-center gap-1.5 whitespace-nowrap text-ink-2 hover:bg-hover aria-pressed:bg-accent-soft aria-pressed:font-semibold aria-pressed:text-accent-soft-ink ${SIZE_CLASS[size]}`}
        >
          {item.label}
          {item.count === undefined ? null : <span className="text-xs font-normal tabular-nums opacity-75">{item.count}</span>}
        </button>
      ))}
    </div>
  );
}
