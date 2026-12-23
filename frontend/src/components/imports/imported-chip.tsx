// "대조 전" 칩 — Word에서 들여와 아직 원래 문서와 대조하지 않은 판. 대조를 끝내면 사라진다(D66). 상태 칩(StatusChip) 옆에 선다 — 판 상태가 아니라 얼리기 앞에 남은 일이다.
"use client";

import { Tag } from "@/components/ui/tag";
import { useT } from "@/lib/i18n";

export function ImportedChip({ testId = "imported-chip" }: { testId?: string }) {
  const t = useT();
  return (
    <Tag tone="warn" icon="word" testId={testId} title={t("imports.chip.title")}>
      {t("imports.chip")}
    </Tag>
  );
}
