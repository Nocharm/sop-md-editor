// 점검 보고서의 머리 — 확정하려면 무엇이 남았는지 한 줄, 두 언어에 다 있는 문단, 크게 센 오류 · 경고 · AI 의심.
import type { RevisionReport } from "@/lib/api-report";
import { useT } from "@/lib/i18n";
import { pickHeadline } from "@/lib/report-model";

const COUNT_CLASS = { block: "text-danger", warn: "text-warn", suspect: "text-accent" } as const;

interface ReportSummaryProps {
  report: RevisionReport;
  isDraft: boolean;
}

export function ReportSummary({ report, isDraft }: ReportSummaryProps) {
  const t = useT();
  const { counts, pairs } = report;
  const headline = pickHeadline(report, isDraft);
  const share = pairs && pairs.total > 0 ? Math.round((pairs.both / pairs.total) * 100) : 100;
  return (
    <section data-testid="report-summary" data-headline={headline} className="flex flex-wrap items-center gap-x-10 gap-y-5 rounded-md border border-line bg-surface px-6 py-5">
      <div className="flex min-w-0 flex-[1_1_22rem] flex-col gap-1.5">
        <h2 className="text-xl font-semibold tracking-tight">{t(`report.headline.${headline}`, { n: counts.block })}</h2>
        <p className="text-sm text-ink-2">{pairs ? t("report.pairs", { total: pairs.total, both: pairs.both }) : t("report.one-language")}</p>
        {pairs ? (
          <div role="progressbar" aria-label={t("report.pairs-bar")} aria-valuemin={0} aria-valuemax={pairs.total} aria-valuenow={pairs.both} className="mt-2 h-2 overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full bg-primary" style={{ width: `${share}%` }} />
          </div>
        ) : null}
      </div>
      <dl className="flex divide-x divide-line-2">
        {(["block", "warn", "suspect"] as const).map((severity) => (
          <div key={severity} className="flex min-w-24 flex-col-reverse items-center px-5 text-center">
            <dt className="text-sm text-ink-2">{t(`report.count.${severity}`)}</dt>
            <dd data-testid={`report-count-${severity}`} className={`text-4xl font-semibold tabular-nums ${counts[severity] > 0 ? COUNT_CLASS[severity] : "text-ink-3"}`}>
              {counts[severity]}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
