// "들여온 초안" 칩 — Word에서 들여와 아직 원래 문서와 대조하지 않은 판. 대조를 끝내면 사라진다(D66). 상태 칩(StatusChip) 옆에 선다 — 판 상태가 아니라 얼리기 앞에 남은 일이다.
"use client";

import { useT } from "@/lib/i18n";

export function ImportedChip({ testId = "imported-chip" }: { testId?: string }) {
  const t = useT();
  return (
    <span data-testid={testId} title={t("imports.chip.title")} className="inline-flex h-5 items-center rounded-md border border-warn px-1.5 text-xs font-medium whitespace-nowrap text-warn">
      {t("imports.chip")}
    </span>
  );
}
