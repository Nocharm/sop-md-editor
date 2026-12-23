// 발행 판 띠 — 밸리데이션 대상이 아니다(U14): 앱 안 발행본은 참고용이고 현행본은 EQUIS에 있다. 승인일 · 시행일을 함께 보인다.
"use client";

import type { RevisionDetail } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

import { RevisionDates } from "./revision-dates";

export function PublishedBanner({ revision }: { revision: Pick<RevisionDetail, "approved_on" | "effective_on"> }) {
  const t = useT();
  return (
    <p data-testid="published-banner" role="note" className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border border-line-2 bg-sunken px-3 py-2 text-sm text-ink-2">
      <span>{t("published.banner")}</span>
      <RevisionDates revision={revision} testId="published-dates" />
    </p>
  );
}
