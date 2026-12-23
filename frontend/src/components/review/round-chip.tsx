// 검토 차수 칩 — "검토 R1 · 12-30까지", 보내기 전이면 흐리게 "검토 R1 보내기 전", 마감이 지났으면 붉게. 판 상태 칩(StatusChip) 옆에 선다 — 검토 중은 판 상태가 아니다(D31).
"use client";

import { Tag, type TagTone } from "@/components/ui/tag";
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
  let tone: TagTone = isOverdue ? "bad" : "accent";
  if (round.state === "draft") tone = "off";
  return (
    <Tag tone={tone} icon="people" testId={testId} data-state={round.state} data-overdue={isOverdue ? "true" : "false"} title={days ? t(days.key, days.args) : undefined}>
      {label}
    </Tag>
  );
}
