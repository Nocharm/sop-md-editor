// 점검 보고서의 머리 — 두 언어에 다 있는 비율의 고리(확정할 수 있으면 체크), 무엇이 남았는지 한 줄, 그림과 함께 크게 센 오류 · 경고 · 다시 볼 곳.
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Ring } from "@/components/ui/ring";
import type { RevisionReport } from "@/lib/api-report";
import { useT } from "@/lib/i18n";
import { pickHeadline } from "@/lib/report-model";

const COUNTS = {
  block: { icon: "close", tone: "bad", text: "text-danger" },
  warn: { icon: "warning", tone: "warn", text: "text-warn" },
  suspect: { icon: "eye", tone: "accent", text: "text-accent" },
} as const satisfies Record<string, { icon: IconName; tone: TileTone; text: string }>;

interface ReportSummaryProps {
  report: RevisionReport;
  isDraft: boolean;
}

export function ReportSummary({ report, isDraft }: ReportSummaryProps) {
  const t = useT();
  const { counts, pairs } = report;
  const headline = pickHeadline(report, isDraft);
  const share = pairs && pairs.total > 0 ? pairs.both / pairs.total : 1;
  return (
    <section data-testid="report-summary" data-headline={headline} className="flex flex-wrap items-center gap-x-6 gap-y-4 rounded-md border border-line bg-surface px-5 py-4 break-inside-avoid">
      <Ring share={share} size={72} thickness={8}>
        {headline === "blocked" ? <span className="text-base">{Math.floor(share * 100)}%</span> : <Icon name="check" className="size-6" />}
      </Ring>
      <div className="flex min-w-0 flex-[1_1_16rem] flex-col gap-0.5">
        <h2 className="text-xl font-semibold tracking-tight">{t(`report.headline.${headline}`, { n: counts.block })}</h2>
        <p className="text-sm text-ink-2">{pairs ? t("report.pairs", { total: pairs.total, both: pairs.both }) : t("report.one-language")}</p>
      </div>
      <dl className="flex divide-x divide-line-2">
        {(["block", "warn", "suspect"] as const).map((severity) => {
          const { icon, tone, text } = COUNTS[severity];
          const isNone = counts[severity] === 0;
          return (
            <div key={severity} className="flex items-center gap-2.5 px-5 last:pr-1">
              <IconTile name={icon} tone={isNone ? "plain" : tone} />
              <div className="flex flex-col-reverse">
                <dt className="text-xs text-ink-2">{t(`report.count.${severity}`)}</dt>
                <dd data-testid={`report-count-${severity}`} className={`text-[28px] leading-8 font-semibold tracking-tight tabular-nums ${isNone ? "text-ink-3" : text}`}>
                  {counts[severity]}
                </dd>
              </div>
            </div>
          );
        })}
      </dl>
    </section>
  );
}
