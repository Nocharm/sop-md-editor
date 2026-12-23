// 점검 보고서의 글 한 칸 — 다른 숫자 · 단위 · 의심한 낱말을 칠한다. 누르면 고칠 자리로.
import Link from "next/link";

import { Icon } from "@/components/ui/icons";
import type { ReportText } from "@/lib/api-report";
import { useT } from "@/lib/i18n";
import { splitMarks } from "@/lib/report-model";

interface MarkedTextProps {
  text: ReportText;
}

export function MarkedText({ text }: MarkedTextProps) {
  return splitMarks(text).map((part, index) =>
    part.isMarked ? (
      <mark key={index} className="rounded-xs bg-review-mark px-0.5 font-semibold text-ink">
        {part.text}
      </mark>
    ) : (
      part.text
    ),
  );
}

interface ReportCellProps {
  href: string;
  text: ReportText | null; // 그 언어에 없으면 null
  value: string | null; // 글만으로는 다른 점이 보이지 않을 때의 값
  label: string; // 누르면 무엇이 되는지 — 읽어 주는 말
  testId: string;
}

export function ReportCell({ href, text, value, label, testId }: ReportCellProps) {
  const t = useT();
  return (
    <Link href={href} data-testid={testId} title={label} className="group -mx-2 -my-1 flex items-start gap-2 rounded-md px-2 py-1 hover:bg-hover">
      <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
        {text ? <MarkedText text={text} /> : value ? value : <span className="text-ink-3">{t("pairs.missing")}</span>}
        {text && value ? <span className="mt-0.5 block text-xs text-ink-3">{value}</span> : null}
      </span>
      <Icon name={text || value ? "edit" : "arrow-right"} className="mt-0.5 text-ink-4 group-hover:text-ink-2 group-focus-visible:text-ink-2 print:hidden" />
      <span className="sr-only">{label}</span>
    </Link>
  );
}
