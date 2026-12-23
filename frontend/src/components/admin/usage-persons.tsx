// 사용량 화면의 사람 표 — 마지막에 쓴 사람부터. 이름으로 찾고, 많으면 접어 둔다. 최근 14일은 고른 기간과 상관없이 늘 같다.
"use client";

import { useState } from "react";

import { DayStrip, StripLegend } from "@/components/charts/day-strip";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import type { UsagePerson } from "@/lib/api-usage";
import { describeListTime, displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { displayDepartmentForLang } from "@/lib/review-model";
import { describeDay, filterPersons, listDaysUntil } from "@/lib/usage-model";
import { useKstToday } from "@/lib/use-kst-today";

const SHOWN = 10; // 처음 보이는 줄 — 더 있으면 "n명 더 보기"
const HEAD = "px-3.5 py-2.5 text-xs font-semibold whitespace-nowrap text-ink-2 first:pl-4.5 last:pr-4.5";
const CELL = "px-3.5 py-2.5 align-middle first:pl-4.5 last:pr-4.5";
const NUMBER = "text-right tabular-nums";

interface UsagePersonsProps {
  persons: readonly UsagePerson[];
  end: string; // 활동 띠의 마지막 날
}

export function UsagePersons({ persons, end }: UsagePersonsProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const [query, setQuery] = useState("");
  const [isOpen, setIsOpen] = useState(false);
  const found = filterPersons(persons, query);
  const hidden = found.length - SHOWN;
  const days = listDaysUntil(end, persons[0]?.activity.length ?? 0).map((day) => describeDay(day, lang));

  return (
    <section data-testid="usage-persons" className="min-w-0 overflow-hidden rounded-md border border-line bg-surface">
      <header className="flex flex-wrap items-center gap-2 px-4.5 pt-3.5 pb-3">
        <h2 className="text-base font-semibold tracking-tight">{t("usage.persons.title")}</h2>
        <Tag testId="usage-persons-count">{found.length.toLocaleString(lang)}</Tag>
        <span className="relative ml-auto inline-flex">
          <Icon name="search" className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-3" />
          <input
            data-testid="usage-persons-search"
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t("usage.persons.search")}
            aria-label={t("usage.persons.search")}
            className="h-7.5 w-48 rounded-md border border-line-2 bg-surface pr-2 pl-8 text-sm"
          />
        </span>
      </header>
      {found.length === 0 ? (
        <p data-testid="usage-persons-none" className="border-t border-line px-4.5 py-8 text-center text-sm text-ink-2">
          {t("usage.persons.none")}
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table data-testid="usage-persons-table" className="w-full text-sm">
            <thead className="bg-sunken">
              <tr>
                <th scope="col" className={`${HEAD} text-left`}>{t("usage.col.name")}</th>
                <th scope="col" className={`${HEAD} text-left`}>{t("usage.col.last")}</th>
                <th scope="col" className={`${HEAD} text-right`}>{t("usage.col.documents")}</th>
                <th scope="col" className={`${HEAD} text-right`}>{t("usage.col.writes")}</th>
                <th scope="col" className={`${HEAD} text-right`}>{t("usage.col.comments")}</th>
                <th scope="col" className={`${HEAD} text-left`}>
                  {/* 띠와 같은 폭 — 뜻(적게 · 많이)이 띠의 오른쪽 끝에 맞는다 */}
                  <span className="flex w-45 items-center justify-between">
                    {t("usage.col.activity")}
                    <StripLegend less={t("usage.activity.less")} more={t("usage.activity.more")} />
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              {(isOpen ? found : found.slice(0, SHOWN)).map(({ person, last_at: lastAt, documents, writes, comments, activity }) => (
                <tr key={person.login_id} data-testid={`usage-person-${person.login_id}`} className="border-t border-line">
                  <th scope="row" className={`${CELL} text-left font-normal`}>
                    <span className="font-semibold">{displayPersonNameForLang(person, lang)}</span>
                    <span className="ml-2 text-xs text-ink-3">{displayDepartmentForLang(person, lang)}</span>
                  </th>
                  <td className={`${CELL} whitespace-nowrap text-ink-2 tabular-nums`} title={formatDateTime(lastAt)}>
                    {describeListTime(lastAt, today, t)}
                  </td>
                  <td className={`${CELL} ${NUMBER}`}>{documents.toLocaleString(lang)}</td>
                  <td className={`${CELL} ${NUMBER}`}>{writes.toLocaleString(lang)}</td>
                  <td className={`${CELL} ${NUMBER}`}>{comments.toLocaleString(lang)}</td>
                  <td className={CELL}>
                    <DayStrip
                      steps={activity}
                      titles={activity.map((step, index) => `${days[index]} · ${t(`usage.activity.${step}`)}`)}
                      label={t("usage.activity", { n: activity.filter((step) => step > 0).length, days: activity.length })}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {hidden > 0 ? (
        <div className="border-t border-line px-2 py-1.5">
          <Button size="sm" variant="ghost" data-testid="usage-persons-more" aria-expanded={isOpen} onClick={() => setIsOpen((open) => !open)}>
            {isOpen ? t("usage.persons.less") : t("usage.persons.more", { n: hidden })}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
