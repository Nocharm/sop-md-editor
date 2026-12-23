// 점검 보고서의 장 표 — 장마다의 오류 · 경고 · AI 의심. 장을 누르면 아래 묶음이 그 장의 것만 남고, 다시 누르면 모두.
import { Icon } from "@/components/ui/icons";
import type { ReportChapter } from "@/lib/api-report";
import { useLang, useT } from "@/lib/i18n";
import { pickName, type ChapterPick } from "@/lib/report-model";

const SEVERITIES = ["block", "warn", "suspect"] as const;
const CHIP_CLASS = { block: "bg-diff-del-bg text-danger", warn: "bg-status-draft-bg text-status-draft-ink", suspect: "bg-accent-soft text-accent-soft-ink" } as const;

interface ReportChaptersProps {
  chapters: readonly ReportChapter[];
  picked: ChapterPick;
  onPick: (chapter: ChapterPick) => void;
}

export function ReportChapters({ chapters, picked, onPick }: ReportChaptersProps) {
  const t = useT();
  const [lang] = useLang();
  return (
    <div className="overflow-hidden rounded-md border border-line bg-surface">
      <table data-testid="report-chapters" className="w-full text-sm">
        <thead className="bg-sunken text-ink-2">
          <tr>
            <th scope="col" className="px-4 py-2 text-left font-medium">
              {t("report.chapter")}
            </th>
            {SEVERITIES.map((severity) => (
              <th key={severity} scope="col" className="w-28 px-2 py-2 text-center font-medium">
                {t(`report.count.${severity}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {chapters.map((chapter) => {
            const isEmpty = SEVERITIES.every((severity) => chapter[severity] === 0);
            const name = chapter.id === null ? t("report.place.head") : pickName(chapter.names, lang);
            return (
              <tr key={chapter.id ?? "head"} data-testid={`report-chapter-${chapter.id ?? "head"}`} className={`border-t border-line ${picked === chapter.id ? "bg-accent-soft" : ""}`}>
                <th scope="row" className="p-0 text-left font-normal">
                  <button
                    type="button"
                    aria-pressed={picked === chapter.id}
                    disabled={isEmpty}
                    title={isEmpty ? undefined : t("report.chapter-pick")}
                    onClick={() => onPick(picked === chapter.id ? undefined : chapter.id)}
                    className="flex w-full items-baseline gap-3 px-4 py-2 text-left enabled:hover:bg-hover"
                  >
                    <span className="min-w-5 font-semibold tabular-nums">{chapter.number}</span>
                    <span className="min-w-0 [overflow-wrap:anywhere]">{name}</span>
                  </button>
                </th>
                {SEVERITIES.map((severity) => (
                  <td key={severity} className="px-2 py-1.5 text-center">
                    {chapter[severity] > 0 ? (
                      <span className={`inline-flex h-7 min-w-9 items-center justify-center rounded-md px-2 font-semibold tabular-nums ${CHIP_CLASS[severity]}`}>{chapter[severity]}</span>
                    ) : (
                      <>
                        <Icon name="check" className="inline text-ink-4" />
                        <span className="sr-only">0</span>
                      </>
                    )}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
