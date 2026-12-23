// 날마다의 띠 — 작은 칸 하나가 하루다. 활동 띠(DayStrip)는 진할수록 많이 쓴 날이고, 됐나 안 됐나의 띠(StateStrip)는 됨 · 빠짐 · 셀 것 없음 셋이다. 단계와 상태는 서버가 정한다.
// 진하기 셋(50 · 75 · 100%)은 포인트 색 여섯 모두에서 흰 바탕과 2:1, 이웃과 갈리는 밝기다 — 더 옅게 하면 조금 쓴 날이 안 쓴 날(회색)과 같아 보인다.
const STEP_CLASS = ["bg-line", "bg-accent/50", "bg-accent/75", "bg-accent"] as const;
const CELL_CLASS = "h-3.5 w-[11px] rounded-[2px]";

interface DayStripProps {
  steps: readonly number[]; // 오래된 날부터
  titles: readonly string[]; // 칸마다 올리면 보일 글
  label: string;
}

export function DayStrip({ steps, titles, label }: DayStripProps) {
  return (
    <span role="img" aria-label={label} className="inline-flex gap-0.5">
      {steps.map((step, index) => (
        <span key={index} data-step={step} title={titles[index]} className={`${CELL_CLASS} ${STEP_CLASS[step] ?? STEP_CLASS[3]}`} />
      ))}
    </span>
  );
}

export type StripState = "ok" | "bad" | "none";

// 색만으로 가르지 않는다 — 빠진 날은 속이 빈 칸, 셀 것이 없는 날은 낮은 칸이다
const STATE_CLASS: Record<StripState, string> = {
  ok: "h-5.5 bg-status-published-ink/55",
  bad: "h-5.5 border-[1.5px] border-danger bg-danger-bg",
  none: "h-1.5 bg-line-2",
};

interface StateStripProps {
  days: readonly { state: StripState; title: string }[]; // 오래된 날부터
  label: string;
}

/** 날마다 해야 할 일이 됐는지 — 마지막에 된 날이 가장 진하다 */
export function StateStrip({ days, label }: StateStripProps) {
  const last = days.findLastIndex((day) => day.state === "ok");
  return (
    <span role="img" aria-label={label} className="flex h-5.5 items-end gap-[3px]">
      {days.map(({ state, title }, index) => (
        <span key={index} data-state={state} title={title} className={`w-[11px] rounded-[3px] ${index === last ? "h-5.5 bg-status-published-ink" : STATE_CLASS[state]}`} />
      ))}
    </span>
  );
}

/** 진하기의 뜻 — 띠가 서는 열의 머리에 */
export function StripLegend({ less, more }: { less: string; more: string }) {
  return (
    <span className="inline-flex items-center gap-1 text-[11px] leading-none font-normal text-ink-3">
      {less}
      <span aria-hidden="true" className="inline-flex gap-0.5">
        {STEP_CLASS.map((step) => (
          <span key={step} className={`${CELL_CLASS} ${step}`} />
        ))}
      </span>
      {more}
    </span>
  );
}
