// 점검 보고서의 묶음 하나 — 검사 종류마다 제목 · 수와 그 항목들. 두 언어를 견준 것은 조항 | English | 한국어 표로, 한 언어의 것은 까닭과 글 한 줄로. 처음 몇 개만 보이고 나머지는 눌러서(인쇄에는 모두).
"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import type { ReportGroup, ReportItem } from "@/lib/api-report";
import { describeCheck } from "@/lib/check-model";
import { useLang, useT } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { buildItemHref, buildSingleHref, describePlace, isPairGroup, readValues, SHOWN_ITEMS } from "@/lib/report-model";

import { MarkedText, ReportCell } from "./report-text";

const TAG_CLASS = {
  block: "border-danger/30 bg-diff-del-bg text-danger",
  warn: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  suspect: "border-accent/30 bg-accent-soft text-accent-soft-ink",
} as const;

interface PlaceProps {
  code: string;
  item: ReportItem;
}

function Place({ code, item }: PlaceProps) {
  const t = useT();
  const [lang] = useLang();
  const { number, name } = describePlace(code, item, lang, t);
  return (
    <span className="flex gap-2 text-ink-2">
      {number ? <span className="font-semibold text-ink tabular-nums">{number}</span> : null}
      <span className="line-clamp-2 min-w-0 print:line-clamp-none">{name}</span>
    </span>
  );
}

interface SuspectLineProps {
  item: ReportItem;
  onDismiss: ((checkId: number) => void) | null; // 닫을 수 없는 사람이면 null
  isBusy: boolean;
}

/** AI가 본 까닭과 "문제없음" — 나란히 보기의 같은 줄과 같은 일을 한다 */
function SuspectLine({ item, onDismiss, isBusy }: SuspectLineProps) {
  const t = useT();
  const [lang] = useLang();
  const { suspect } = item;
  if (!suspect) return null;
  const note = lang === "ko" ? suspect.note_ko || suspect.note_en : suspect.note_en || suspect.note_ko;
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-ink-2">
      <Icon name="eye" className="text-accent" />
      <span className="min-w-0 flex-1">{note || t("report.suspect-plain")}</span>
      {onDismiss ? (
        <Button size="sm" data-testid={`report-dismiss-${suspect.id}`} title={t("pairs.suspect.dismiss-hint")} disabled={isBusy} onClick={() => onDismiss(suspect.id)} className="print:hidden">
          {t("pairs.suspect.dismiss")}
        </Button>
      ) : null}
    </p>
  );
}

interface ReportGroupProps {
  group: ReportGroup;
  documentId: string;
  revisionId: number;
  action?: ReactNode; // 묶음째 할 일(초안 만들기 · 하나씩 확인)
  onDismiss: ((checkId: number) => void) | null;
  isDismissing: boolean;
}

export function ReportGroupSection({ group, documentId, revisionId, action, onDismiss, isDismissing }: ReportGroupProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const { code, severity, count, items } = group;
  const titleKey = `report.group.${code}`;
  const isPair = isPairGroup(group);
  const hiddenClass = (index: number) => (isOpen || index < SHOWN_ITEMS ? "" : isPair ? "hidden print:table-row" : "hidden print:flex");
  const hiddenCount = isOpen ? 0 : Math.max(items.length - SHOWN_ITEMS, 0);
  return (
    <section data-testid={`report-group-${code}`} data-severity={severity} className="flex flex-col gap-2.5">
      <div className="flex min-h-8 flex-wrap items-center gap-x-3 gap-y-2 break-after-avoid">
        <span className={`inline-flex h-6 items-center gap-1.5 rounded-md border px-2 text-xs font-medium before:size-1.5 before:rounded-full before:bg-current ${TAG_CLASS[severity]}`}>{t(`report.count.${severity}`)}</span>
        <h2 className="text-base font-semibold">
          {titleKey in MESSAGES.en ? t(titleKey) : code} <span className="tabular-nums">{count}</span>
        </h2>
        {action ? <span className="ml-auto print:hidden">{action}</span> : null}
      </div>
      {isPair ? (
        <div className="overflow-hidden rounded-md border border-line bg-surface">
          <table className="w-full table-fixed text-sm">
            <colgroup>
              <col className="w-48" />
              <col />
              <col />
            </colgroup>
            <thead className="text-xs text-ink-3">
              <tr>
                <th scope="col" className="px-4 pt-2.5 pb-1 text-left font-normal">
                  {t("report.place")}
                </th>
                {LANG_ORDER.map((lang) => (
                  <th key={lang} scope="col" className="border-l border-line px-4 pt-2.5 pb-1 text-left font-normal">
                    {t(`lang.${lang}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {items.map((item, index) => {
                const values = readValues(code, item, t);
                return (
                  <tr key={index} data-testid={`report-item-${code}-${index}`} className={`break-inside-avoid border-t border-line align-top first:border-t-0 ${hiddenClass(index)}`}>
                    <td className="px-4 py-2.5">
                      <Place code={code} item={item} />
                    </td>
                    {LANG_ORDER.map((lang, at) => (
                      <td key={lang} className="border-l border-line px-4 py-2.5">
                        <ReportCell
                          href={buildItemHref(documentId, revisionId, item, lang)}
                          text={item[lang]}
                          value={values?.[lang] ?? null}
                          label={t(item[lang] || item.block_id === null ? "report.edit" : "report.translate", { lang: t(`lang.${lang}`) })}
                          testId={`report-cell-${code}-${index}-${lang}`}
                        />
                        {at === 1 && item.suspect ? <span className="mt-2 block border-t border-dashed border-line-2 pt-2"><SuspectLine item={item} onDismiss={onDismiss} isBusy={isDismissing} /></span> : null}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <ul className="rounded-md border border-line bg-surface text-sm">
          {items.map((item, index) => {
            const text = item.lang ? item[item.lang] : null;
            return (
              <li key={index} data-testid={`report-item-${code}-${index}`} className={`flex break-inside-avoid items-start gap-4 border-t border-line px-4 py-2.5 first:border-t-0 ${hiddenClass(index)}`}>
                <span className="w-44 shrink-0">
                  <Place code={code} item={item} />
                </span>
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span>{describeCheck({ code, args: item.args }, t)}</span>
                  {text && text.text ? (
                    <span className="[overflow-wrap:anywhere] text-ink-3">
                      <MarkedText text={text} />
                    </span>
                  ) : null}
                </span>
                {item.lang ? <span className="shrink-0 text-xs text-ink-3">{t(`lang.${item.lang}`)}</span> : null}
                <Link href={buildSingleHref(documentId, revisionId, code, item)} data-testid={`report-fix-${code}-${index}`} className="shrink-0 text-accent-soft-ink hover:underline print:hidden">
                  {t(code === "import_not_confirmed" ? "report.check-original" : "report.fix")}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
      {hiddenCount > 0 ? (
        <Button size="sm" variant="ghost" data-testid={`report-more-${code}`} onClick={() => setIsOpen(true)} className="self-start print:hidden">
          {t("report.more", { n: hiddenCount })}
          <Icon name="chevron-down" />
        </Button>
      ) : null}
      {count > items.length ? <p className="text-xs text-ink-3">{t("report.cut", { n: items.length })}</p> : null}
    </section>
  );
}
