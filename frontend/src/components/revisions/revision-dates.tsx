// 승인일 · 시행일 칩 — 발행 표시 때 적은 날(또는 EQUIS가 준 날). 아는 것만 그린다. 발행 띠 · 개정 줄 · 지금 할 일 카드가 함께 쓴다.
"use client";

import { Tag } from "@/components/ui/tag";
import { useT } from "@/lib/i18n";

interface RevisionDatesProps {
  dates: { approved_on: string | null; effective_on: string | null };
  testId?: string;
}

export function RevisionDates({ dates, testId }: RevisionDatesProps) {
  const t = useT();
  if (!dates.approved_on && !dates.effective_on) return null;
  return (
    <span data-testid={testId} className="inline-flex flex-wrap items-center gap-1.5 tabular-nums">
      {dates.approved_on ? <Tag icon="calendar">{t("revision.approved", { date: dates.approved_on })}</Tag> : null}
      {dates.effective_on ? <Tag icon="calendar">{t("revision.effective", { date: dates.effective_on })}</Tag> : null}
    </span>
  );
}
