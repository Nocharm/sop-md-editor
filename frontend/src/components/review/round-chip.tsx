// 검토 차수 칩 — "검토 R1 · 12-30까지", 보내기 전이면 "검토 R1 초안", 마감이 지났으면 경고 띠. 판 상태 칩(StatusChip) 옆에 선다 — 검토 중은 판 상태가 아니다(D31).
"use client";

import type { ActiveRound } from "@/lib/api-review";
import { useT } from "@/lib/i18n";
import { countDaysLeft, describeDaysLeft, formatShortDate } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

interface RoundChipProps {
  round: ActiveRound;
  testId?: string;
}

export function RoundChip({ round, testId = "review-round-chip" }: RoundChipProps) {
  const t = useT();
  const today = useKstToday();
  const daysLeft = round.state === "open" && round.due_on !== null ? countDaysLeft(round.due_on, today) : null;
  const isOverdue = daysLeft !== null && daysLeft < 0;
  let label = t("review.round", { no: round.no });
  if (round.state === "draft") label = t("review.round-draft", { no: round.no });
  else if (round.due_on !== null) label = t("review.round-due", { no: round.no, due: formatShortDate(round.due_on, today) });
  const days = daysLeft === null ? null : describeDaysLeft(daysLeft);
  return (
    <span
      data-testid={testId}
      data-state={round.state}
      data-overdue={isOverdue ? "true" : "false"}
      title={days ? t(days.key, days.args) : undefined}
      className={`inline-flex h-5 items-center rounded-md rounded-l-none border border-l-2 border-line-2 bg-surface px-1.5 text-xs font-medium whitespace-nowrap ${isOverdue ? "border-l-warn text-warn" : round.state === "draft" ? "text-ink-3" : "border-l-accent text-ink-2"}`}
    >
      {label}
    </span>
  );
}
