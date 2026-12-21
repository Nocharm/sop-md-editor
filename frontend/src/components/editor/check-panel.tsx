// 검사 칸 — 서버 검사를 막음 먼저 · 경고 다음으로 늘어놓고, 줄을 누르면 원문 그 줄로, 서버 고침이 있으면 고치기 단추.
"use client";

import { Button } from "@/components/ui/button";
import type { Issue } from "@/lib/api-preview";
import { describeCheck, groupChecks } from "@/lib/check-model";
import { useT } from "@/lib/i18n";

const SEVERITY_CLASS: Record<Issue["severity"], string> = {
  block: "border-danger text-danger",
  warn: "border-warn text-warn",
};

interface CheckPanelProps {
  checks: readonly Issue[];
  canFix: boolean; // 쓸 수 있는 원문일 때만 고치기 단추 — 서버 판정 can_write와 자동 저장의 읽기 전용을 따른다
  onSelect: (issue: Issue) => void;
  onFix: (issue: Issue) => void;
}

export function CheckPanel({ checks, canFix, onSelect, onFix }: CheckPanelProps) {
  const t = useT();
  const { block, warn } = groupChecks(checks);
  const ordered = [...block, ...warn];

  return (
    <section data-testid="check-panel" aria-label={t("check-panel.title")} className="rounded-md border border-line bg-surface">
      <header className="flex items-center gap-3 border-b border-line px-3 py-2 text-sm">
        <h2 className="font-semibold">{t("check-panel.title")}</h2>
        <span data-testid="check-count-block" className={block.length > 0 ? "text-danger" : "text-ink-3"}>
          {t("check-panel.count-block", { count: block.length })}
        </span>
        <span data-testid="check-count-warn" className={warn.length > 0 ? "text-warn" : "text-ink-3"}>
          {t("check-panel.count-warn", { count: warn.length })}
        </span>
      </header>
      {ordered.length === 0 ? (
        <p data-testid="check-empty" className="px-3 py-2 text-sm text-ink-3">
          {t("check-panel.empty")}
        </p>
      ) : (
        <ul data-testid="check-list" className="max-h-[30vh] overflow-auto">
          {ordered.map((issue, index) => (
            <li key={`${index}-${issue.code}-${issue.line}`} className="flex items-center gap-2 border-b border-line px-3 py-1 last:border-b-0">
              <button
                type="button"
                data-testid={`check-item-${index}`}
                onClick={() => onSelect(issue)}
                className="flex min-w-0 flex-1 items-baseline gap-2 rounded-sm px-1 py-0.5 text-left text-sm hover:bg-hover"
              >
                <span className={`shrink-0 rounded-sm border px-1 text-xs ${SEVERITY_CLASS[issue.severity]}`}>{t(`check-panel.severity.${issue.severity}`)}</span>
                <span className="shrink-0 font-mono text-xs text-ink-3">{t("check-panel.line", { line: issue.line + 1 })}</span>
                <span className="min-w-0 break-words">{describeCheck(issue, t)}</span>
              </button>
              {canFix && issue.fix.length > 0 ? (
                <Button data-testid={`check-fix-${index}`} onClick={() => onFix(issue)} className="shrink-0">
                  {t("check-panel.fix")}
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
