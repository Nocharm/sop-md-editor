// 발행 판 띠 — 밸리데이션 대상이 아니다(U14): 앱 안 발행본은 참고용이고 현행본은 EQUIS에 있다.
"use client";

import { useT } from "@/lib/i18n";

export function PublishedBanner() {
  const t = useT();
  return (
    <p data-testid="published-banner" role="note" className="rounded-md border border-line-2 bg-sunken px-3 py-2 text-sm text-ink-2">
      {t("published.banner")}
    </p>
  );
}
