// 보고 목록 — 꼭 볼 것 먼저, 알림은 그 아래. 줄이 있는 항목은 누르면 미리보기가 그 블록으로 굴러 간다(그 블록이 다른 언어면 탭도 옮긴다).
"use client";

import type { ReportItem } from "@/lib/api-imports";
import { useT } from "@/lib/i18n";
import { countReportLevels, describeReportItem, shouldShowCountBadge, sortReport } from "@/lib/import-model";

interface ReportListProps {
  items: readonly ReportItem[];
  onGo: (item: ReportItem) => void;
}

export function ReportList({ items, onGo }: ReportListProps) {
  const t = useT();
  const sorted = sortReport(items);
  const counts = countReportLevels(items);
  return (
    <section data-testid="import-report" aria-labelledby="import-report-title" className="flex flex-col gap-2">
      <h2 id="import-report-title" className="text-sm font-semibold">
        {t("imports.report.title")}
      </h2>
      {sorted.length === 0 ? (
        <p data-testid="import-report-empty" className="text-xs text-ink-3">
          {t("imports.report.empty")}
        </p>
      ) : (
        <>
          <p className="text-xs text-ink-3">
            <span data-testid="import-report-must-count">{t("imports.report.must", { count: counts.must })}</span>
            {" · "}
            <span data-testid="import-report-note-count">{t("imports.report.note", { count: counts.note })}</span>
          </p>
          <ul className="flex max-h-72 flex-col divide-y divide-line overflow-auto rounded-md border border-line">
            {sorted.map((item, index) => {
              const label = describeReportItem(item, t);
              const badge = (
                <span className="mr-2 inline-flex gap-1 align-middle text-[11px] text-ink-3">
                  <span className={item.level === "must" ? "font-medium text-danger" : ""}>{item.level === "must" ? t("imports.report.level.must") : ""}</span>
                  {item.lang ? <span>{item.lang.toUpperCase()}</span> : null}
                </span>
              );
              const body = (
                <>
                  {badge}
                  <span className="[overflow-wrap:anywhere]">{label}</span>
                  {shouldShowCountBadge(item, t) ? <span className="ml-1 text-ink-3">×{item.count}</span> : null}
                </>
              );
              return (
                <li key={index} data-testid={`import-report-item-${index}`} data-level={item.level} data-code={item.code}>
                  {item.line === null ? (
                    <p className="px-2 py-1.5 text-xs">{body}</p>
                  ) : (
                    <button
                      type="button"
                      data-testid={`import-report-go-${index}`}
                      title={t("imports.report.go")}
                      onClick={() => onGo(item)}
                      className="block w-full px-2 py-1.5 text-left text-xs hover:bg-hover focus-visible:bg-hover"
                    >
                      {body}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </section>
  );
}
