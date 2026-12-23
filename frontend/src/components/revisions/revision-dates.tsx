// 발행된 판의 승인일 · 시행일 — 발행 표시 때 사람이 적은 날(EQUIS의 값). 적은 곳이 없으면 아무것도 그리지 않는다.
"use client";

import type { RevisionDetail } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

export function RevisionDates({ revision, testId }: { revision: Pick<RevisionDetail, "approved_on" | "effective_on">; testId: string }) {
  const t = useT();
  if (!revision.approved_on || !revision.effective_on) return null;
  return (
    <span data-testid={testId} className="text-xs whitespace-nowrap text-ink-2 tabular-nums">
      {t("revision.dates", { approved: revision.approved_on, effective: revision.effective_on })}
    </span>
  );
}
