// 검사 알약 — 화면 오른쪽 아래에 막음 · 경고 수(AI 의심은 따로, 0이면 안 보임), 누르면 위로 검사 판(설계 개편 V1 · 6.6). 항목을 눌러 줄로 가도 판은 열린 채, Escape · 바깥 누름으로 닫는다.
"use client";

import { useId, useRef, useState } from "react";

import { Icon } from "@/components/ui/icons";
import type { Issue } from "@/lib/api-preview";
import { groupChecks } from "@/lib/check-model";
import { useT } from "@/lib/i18n";
import { isFocusInside, useDismiss } from "@/lib/use-dismiss";

import { CheckPanel, type CheckPanelProps } from "./check-panel";

type PillSeverity = "block" | "warn" | "none";

const PILL_CLASS: Record<PillSeverity, string> = {
  block: "border-danger text-danger", // 얼림을 막는다 — 막음 색
  warn: "border-ink text-ink", // 막지 않으면 검정(설계 6.6)
  none: "border-ink text-ink",
};

interface CheckPillProps {
  checks: readonly Issue[];
  canFix: boolean;
  onSelect: (issue: Issue) => void;
  onFix: (issue: Issue) => void;
  onOpenView: CheckPanelProps["onOpenView"];
}

export function CheckPill({ checks, canFix, onSelect, onFix, onOpenView }: CheckPillProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const pillRef = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();
  const { block, warn, suspect } = groupChecks(checks);
  const severity: PillSeverity = block.length > 0 ? "block" : warn.length > 0 ? "warn" : "none";

  useDismiss(boxRef, isOpen, (reason) => {
    // 항목을 눌러 원문으로 간 뒤 친 Escape면 포커스는 원문에 둔다 — 알약으로 옮기면 다음 타자가 원문에 들어가지 않는다
    const shouldRefocus = reason === "escape" && isFocusInside(boxRef.current);
    setIsOpen(false);
    if (shouldRefocus) pillRef.current?.focus();
  });

  return (
    // 판은 알약 뒤에 둬 Tab이 알약에서 목록으로 간다 — 보이기는 flex-col-reverse로 알약 위
    <div ref={boxRef} className="fixed right-8 bottom-4 z-30 flex flex-col-reverse items-end gap-2">
      <button
        ref={pillRef}
        type="button"
        data-testid="check-pill"
        data-severity={severity}
        aria-expanded={isOpen}
        aria-controls={isOpen ? panelId : undefined}
        onClick={() => setIsOpen((open) => !open)}
        className={`inline-flex h-8 items-center gap-2 rounded-full border bg-surface px-3 text-xs font-medium whitespace-nowrap shadow-md hover:bg-hover ${PILL_CLASS[severity]}`}
      >
        <Icon name="checks" />
        <span>{t("check-panel.title")}</span>
        <span aria-hidden="true">·</span>
        <span data-testid="check-count-block">{t("check-panel.count-block", { count: block.length })}</span>
        <span aria-hidden="true">·</span>
        <span data-testid="check-count-warn">{t("check-panel.count-warn", { count: warn.length })}</span>
        {/* AI 의심은 막음 · 경고와 따로 — 0이면 아예 없고, 있으면 점선 밑줄과 "?"로 가른다(색만으로 가르지 않는다) */}
        {suspect.length > 0 ? (
          <>
            <span aria-hidden="true">·</span>
            <span data-testid="check-count-suspect" className="border-b border-dashed border-ink-2">
              <span aria-hidden="true">? </span>
              {t("check-panel.count-suspect", { count: suspect.length })}
            </span>
          </>
        ) : null}
        <Icon name={isOpen ? "chevron-down" : "chevron-up"} />
      </button>
      {isOpen ? <CheckPanel id={panelId} checks={checks} canFix={canFix} onSelect={onSelect} onFix={onFix} onOpenView={onOpenView} /> : null}
    </div>
  );
}
