// 점검 보고서의 "고칠 곳" — 표 하나에 종류(칩) | 조항 | English | 한국어. 종류마다 처음 몇 줄만 보이고 나머지는 눌러서(인쇄에는 모두), 그 종류를 한꺼번에 푸는 단추가 있으면 그 아래에. 위의 장을 누르면 그 장의 것만 남는다.
// 두 언어를 견준 것은 두 글을 나란히, 한 언어의 것은 그 언어의 칸에 글과 까닭을 적는다. 글을 누르면 고칠 자리로 간다.
"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import type { DocLang } from "@/lib/api-documents";
import type { ReportChapter, ReportGroup, ReportItem } from "@/lib/api-report";
import { describeCheck } from "@/lib/check-model";
import { dropOtherName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { buildItemHref, buildSingleHref, countChapter, describePlace, isPairGroup, joinSingles, needsReason, pickName, readValues, SHOWN_ITEMS, type ChapterPick } from "@/lib/report-model";

import { MarkedText, ReportCell } from "./report-text";

const LOOKS: Record<ReportGroup["severity"], { tone: TagTone; icon: IconName }> = { block: { tone: "bad", icon: "warning" }, warn: { tone: "warn", icon: "warning" }, suspect: { tone: "accent", icon: "eye" } };
const HEAD = "px-3 pb-1.5 text-left text-xs font-normal text-ink-3 first:pl-4";
const CELL = "px-3 py-2.5 align-top first:pl-4";

function KindTag({ group }: { group: Pick<ReportGroup, "code" | "severity"> }) {
  const t = useT();
  const key = `report.group.${group.code}`;
  // 긴 이름은 칸 안에서 줄을 바꾼다 — 칩의 정한 높이를 푼다
  return (
    <Tag {...LOOKS[group.severity]} className="h-auto! min-h-5.5 py-0.5 whitespace-normal!">
      {key in MESSAGES.en ? t(key) : group.code}
    </Tag>
  );
}

function Place({ code, item }: { code: string; item: ReportItem }) {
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

/** 왜 다시 볼 곳인지와 "문제없음" — 나란히 보기의 같은 줄과 같은 일을 한다 */
function SuspectLine({ item, onDismiss, isBusy }: { item: ReportItem; onDismiss: ((checkId: number) => void) | null; isBusy: boolean }) {
  const t = useT();
  const [lang] = useLang();
  const { suspect } = item;
  if (!suspect) return null;
  const note = lang === "ko" ? suspect.note_ko || suspect.note_en : suspect.note_en || suspect.note_ko;
  return (
    <span className="mt-1.5 flex items-start gap-3 text-xs text-ink-2">
      <span className="min-w-0 flex-1">{note || t("report.suspect-plain")}</span>
      {onDismiss ? (
        <Button size="sm" data-testid={`report-dismiss-${suspect.id}`} title={t("pairs.suspect.dismiss-hint")} disabled={isBusy} onClick={() => onDismiss(suspect.id)} className="reveal -my-1 print:hidden">
          {t("pairs.suspect.dismiss")}
        </Button>
      ) : null}
    </span>
  );
}

interface SingleCellProps {
  item: ReportItem | null; // 그 언어의 것 — 없으면 빈 칸
  lang: DocLang | null; // null이면 문서 전체의 일
  code: string;
  href: string;
  testId: string;
}

/** 한 언어의 것 — 글이 무엇인지 말하면 글만, 아니면 까닭까지 */
function SingleCell({ item, lang, code, href, testId }: SingleCellProps) {
  const t = useT();
  if (!item) return <span className="text-ink-4">-</span>;
  const text = lang ? item[lang] : null;
  const hasText = Boolean(text?.text);
  return (
    <Link href={href} data-testid={testId} className="group -mx-2 -my-1 flex items-start gap-2 rounded-md px-2 py-1 hover:bg-hover">
      <span className="flex min-w-0 flex-1 flex-col [overflow-wrap:anywhere]">
        {hasText && text ? (
          <span>
            <MarkedText text={text} />
          </span>
        ) : null}
        {!hasText || needsReason(code) ? <span className={hasText ? "text-xs text-ink-3" : ""}>{describeCheck({ code, args: item.args }, t)}</span> : null}
      </span>
      <span className="reveal inline-flex shrink-0 items-center gap-1 text-xs font-medium text-accent-soft-ink print:hidden">
        <Icon name="edit" className="size-3.5" />
        {t(code === "import_not_confirmed" ? "report.check-original" : "report.fix")}
      </span>
    </Link>
  );
}

interface ReportItemsProps {
  groups: readonly ReportGroup[]; // 고른 장의 것만
  total: number; // 거르기 전의 모두
  chapters: readonly ReportChapter[];
  picked: ChapterPick;
  onPick: (chapter: ChapterPick) => void;
  documentId: string;
  revisionId: number;
  buildAction: (group: ReportGroup) => ReactNode; // 그 종류를 한꺼번에 푸는 일(번역 제안 · 하나씩 확인) — 없으면 null
  onDismiss: ((checkId: number) => void) | null; // 닫을 수 없는 사람이면 null
  isDismissing: boolean;
}

export function ReportItems({ groups, total, chapters, picked, onPick, documentId, revisionId, buildAction, onDismiss, isDismissing }: ReportItemsProps) {
  const t = useT();
  const [lang] = useLang();
  const shown = chapters.filter((chapter) => countChapter(chapter) > 0);
  return (
    <section data-testid="report-items" className="overflow-hidden rounded-md border border-line bg-surface">
      <header className="flex flex-wrap items-center gap-x-2.5 gap-y-2 px-4 pt-3.5 pb-2.5">
        <h2 className="text-base font-semibold">{t("report.items")}</h2>
        <Tag className="tabular-nums">{total}</Tag>
        {/* 볼 것이 있는 장이 하나뿐이면 거를 것이 없다 */}
        {shown.length > 1 ? (
          <div role="group" aria-label={t("report.chapter")} data-testid="report-chapters" className="ml-auto flex flex-wrap items-center gap-1.5 print:hidden">
            {shown.map((chapter) => (
              <button
                key={chapter.id ?? "head"}
                type="button"
                data-testid={`report-chapter-${chapter.id ?? "head"}`}
                aria-pressed={picked === chapter.id}
                title={t("report.chapter-pick")}
                onClick={() => onPick(picked === chapter.id ? undefined : chapter.id)}
                className="inline-flex h-6.5 items-center gap-1.5 rounded-md border border-line-2 px-2 text-xs font-medium text-ink-2 hover:bg-hover aria-pressed:border-accent/25 aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink"
              >
                <span>{chapter.id === null ? t("report.place.head") : `${chapter.number} ${dropOtherName(pickName(chapter.names, lang))}`.trim()}</span>
                <span className="tabular-nums opacity-75">{countChapter(chapter)}</span>
              </button>
            ))}
          </div>
        ) : null}
      </header>
      <table className="w-full table-fixed text-sm">
        <colgroup>
          <col className="w-46" />
          <col className="w-44" />
          <col />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th scope="col" className={HEAD}>{t("report.kind")}</th>
            <th scope="col" className={HEAD}>{t("report.place")}</th>
            {LANG_ORDER.map((each) => (
              <th key={each} scope="col" className={HEAD}>
                {t(`lang.${each}`)}
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((group) => (
          <GroupRows key={`${group.severity}-${group.code}`} group={group} documentId={documentId} revisionId={revisionId} action={buildAction(group)} onDismiss={onDismiss} isDismissing={isDismissing} />
        ))}
      </table>
    </section>
  );
}

interface GroupRowsProps {
  group: ReportGroup;
  documentId: string;
  revisionId: number;
  action: ReactNode;
  onDismiss: ((checkId: number) => void) | null;
  isDismissing: boolean;
}

function GroupRows({ group, documentId, revisionId, action, onDismiss, isDismissing }: GroupRowsProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  const { code, severity, count, items } = group;
  const rowClass = (index: number) => `reveal-row break-inside-avoid border-t border-line hover:bg-hover/50 ${isOpen || index < SHOWN_ITEMS ? "" : "hidden print:table-row"}`; // 인쇄에는 모두 나오게 그려 두고 숨긴다
  const isPair = isPairGroup(group);
  const singles = isPair ? [] : joinSingles(items);
  const hidden = isOpen ? 0 : Math.max((isPair ? items.length : singles.length) - SHOWN_ITEMS, 0);
  return (
    <tbody data-testid={`report-group-${code}`} data-severity={severity}>
      {isPair
        ? items.map((item, index) => {
            const values = readValues(code, item, t);
            return (
              <tr key={index} data-testid={`report-item-${code}-${index}`} className={rowClass(index)}>
                <td className={CELL}>
                  <KindTag group={group} />
                </td>
                <td className={CELL}>
                  <Place code={code} item={item} />
                </td>
                {LANG_ORDER.map((lang, at) => (
                  <td key={lang} className={CELL}>
                    <ReportCell
                      href={buildItemHref(documentId, revisionId, item, lang)}
                      text={item[lang]}
                      value={values?.[lang] ?? null}
                      label={t(item[lang] || item.block_id === null ? "report.edit" : "report.translate", { lang: t(`lang.${lang}`) })}
                      testId={`report-cell-${code}-${index}-${lang}`}
                    />
                    {at === LANG_ORDER.length - 1 ? <SuspectLine item={item} onDismiss={onDismiss} isBusy={isDismissing} /> : null}
                  </td>
                ))}
              </tr>
            );
          })
        : singles.map(({ key, first, byLang }, index) => (
            <tr key={key} data-testid={`report-item-${code}-${index}`} className={rowClass(index)}>
              <td className={CELL}>
                <KindTag group={group} />
              </td>
              <td className={CELL}>
                <Place code={code} item={first} />
              </td>
              {byLang === null ? (
                <td colSpan={2} className={CELL}>
                  <SingleCell item={first} lang={null} code={code} href={buildSingleHref(documentId, revisionId, code, first)} testId={`report-fix-${code}-${index}`} />
                </td>
              ) : (
                LANG_ORDER.map((lang) => (
                  <td key={lang} className={CELL}>
                    <SingleCell item={byLang[lang] ?? null} lang={lang} code={code} href={byLang[lang] ? buildSingleHref(documentId, revisionId, code, byLang[lang]) : ""} testId={`report-fix-${code}-${index}-${lang}`} />
                  </td>
                ))
              )}
            </tr>
          ))}
      {hidden > 0 || action || count > items.length ? (
        <tr className="border-t border-line print:hidden">
          <td colSpan={4} className="px-3 py-1.5">
            <span className="flex flex-wrap items-center gap-2">
              {action}
              {hidden > 0 ? (
                <Button size="sm" variant="ghost" data-testid={`report-more-${code}`} onClick={() => setIsOpen(true)}>
                  {t("report.more", { n: hidden })}
                  <Icon name="chevron-down" className="size-3.5" />
                </Button>
              ) : null}
              {count > items.length ? <span className="text-xs text-ink-3">{t("report.cut", { n: items.length })}</span> : null}
            </span>
          </td>
        </tr>
      ) : null}
    </tbody>
  );
}
