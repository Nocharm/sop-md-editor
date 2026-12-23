// 관리 · 사용량 — 누가 언제 어떤 기능을 썼는지(설계 §15 S29). 기간과 부서는 머리에서 한 번 고르고 아래가 모두 그 조각을 본다. 세는 법과 멈춘 문서의 판정은 서버(GET /api/admin/usage)가 하고 여기서는 그린다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { BarList } from "@/components/charts/bar-list";
import { ChartCard } from "@/components/charts/chart-card";
import { ColumnChart } from "@/components/charts/column-chart";
import { Sparkline } from "@/components/charts/sparkline";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { StatusChip } from "@/components/ui/status-chip";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { listDepartments } from "@/lib/api-documents";
import { getUsage, type Usage, type UsageDays, type UsageFeature, type UsageTileName } from "@/lib/api-usage";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { buildDayColumns, describeDay, displayDepartment, formatChange, getChange } from "@/lib/usage-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource } from "@/lib/use-kept-resource";

import { UsagePersons } from "./usage-persons";

const PERIODS: readonly UsageDays[] = [7, 30, 90];
const TILES: readonly { name: UsageTileName; icon: IconName }[] = [
  { name: "people", icon: "people" },
  { name: "documents", icon: "document" },
  { name: "confirmed", icon: "lock" },
  { name: "pdfs", icon: "pdf" },
];
const FEATURE_ICONS: Record<UsageFeature, IconName> = { write: "edit", comment: "comment", translate: "translate", check: "compare", suggest: "ai", pdf: "pdf", flow: "flowchart", word: "word" };
const SHOWN_DEPARTMENTS = 6; // 처음 보이는 부서 — 더 있으면 "n개 더 보기"
const CARD = "flex min-w-0 flex-col gap-3 rounded-md border border-line bg-surface px-4.5 pt-3.5 pb-4";
const CARD_TITLE = "text-base font-semibold tracking-tight";
const COLUMNS = "grid grid-cols-1 gap-3.5 xl:grid-cols-[minmax(0,1.9fr)_minmax(0,1fr)]"; // 이보다 좁으면 사람 표가 옆으로 굴러야 한다

function Tile({ usage, name, icon }: { usage: Usage; name: UsageTileName; icon: IconName }) {
  const t = useT();
  const [lang] = useLang();
  const tile = usage.tiles[name];
  const change = getChange(tile);
  const unit = t(`usage.n.${name}`, { n: "" }); // 수 뒤에 붙는 말만 작게 — 영어에는 없다
  const values = tile.series.join(" · ");
  const before = tile.before === null ? "" : t("usage.before", { days: usage.days, count: t(`usage.n.${name}`, { n: tile.before.toLocaleString(lang) }) });
  return (
    <section data-testid={`usage-tile-${name}`} className="flex min-w-0 flex-col gap-2 rounded-md border border-line bg-surface px-4 py-3.5">
      <header className="flex items-center gap-2.5">
        <span className="inline-flex size-6.5 shrink-0 items-center justify-center rounded-md border border-line bg-sunken text-ink-2">
          <Icon name={icon} className="size-3.5" />
        </span>
        <h2 className="min-w-0 flex-1 text-sm font-medium text-ink-2">{t(`usage.tile.${name}`)}</h2>
        {change === null ? null : (
          <Tag testId={`usage-change-${name}`} tone={change > 0 ? "ok" : change === 0 ? "off" : "plain"} title={before}>
            {formatChange(change)}
            <span className="sr-only"> ({before})</span>
          </Tag>
        )}
      </header>
      <div className="flex items-end justify-between gap-3">
        <span className="text-3xl leading-none font-semibold tracking-tight">
          {tile.count.toLocaleString(lang)}
          {unit ? <small className="ml-0.5 text-sm font-medium tracking-normal text-ink-2">{unit}</small> : null}
        </span>
        <Sparkline values={tile.series} label={usage.series_days === 1 ? t("usage.trend.day", { values }) : t("usage.trend.days", { days: usage.series_days, step: usage.series_step, values })} />
      </div>
    </section>
  );
}

function DailyCard({ usage }: { usage: Usage }) {
  const t = useT();
  const [lang] = useLang();
  const isPartial = usage.since !== null && usage.since > usage.start; // 기간의 앞쪽은 세기 전이다 — 아무도 안 쓴 것으로 읽히지 않게 알린다
  const notes = [isPartial && usage.since ? t("usage.daily.since", { day: usage.since.slice(5) }) : null, t("usage.daily.weekend")];
  return (
    <ChartCard
      testId="usage-daily"
      title={t("usage.daily.title")}
      note={notes.filter(Boolean).join(" · ")}
      table={{
        heads: [t("usage.col.day"), t("usage.col.people")],
        rows: usage.daily.map(({ day, people }) => ({ key: day, cells: [describeDay(day, lang), people.toLocaleString(lang)] })).reverse(), // 최근 날부터
      }}
    >
      <ColumnChart key={usage.days} testId="usage-day" label={t("usage.daily.title")} columns={buildDayColumns(usage.daily, lang, t)} />
    </ChartCard>
  );
}

function FeaturesCard({ usage }: { usage: Usage }) {
  const t = useT();
  const [lang] = useLang();
  const rows = usage.features.map(({ key, uses, people }) => ({ key, name: t(`usage.feature.${key}`), uses, people }));
  return (
    <ChartCard
      testId="usage-features"
      title={t("usage.features.title")}
      foot={t("usage.stretch")}
      table={{
        heads: [t("usage.col.feature"), t("usage.col.uses"), t("usage.col.people")],
        rows: rows.map(({ key, name, uses, people }) => ({ key, cells: [name, uses.toLocaleString(lang), people.toLocaleString(lang)] })),
      }}
    >
      <div className="pt-3">
        <BarList
          testId="usage-feature"
          label={t("usage.features.title")}
          rows={rows.map(({ key, name, uses, people }) => ({ key, name, icon: FEATURE_ICONS[key], value: uses, text: uses.toLocaleString(lang), title: t("usage.feature.people", { n: people }) }))}
        />
      </div>
    </ChartCard>
  );
}

function DepartmentsCard({ usage }: { usage: Usage }) {
  const t = useT();
  const [lang] = useLang();
  const [isOpen, setIsOpen] = useState(false);
  const hidden = usage.departments.length - SHOWN_DEPARTMENTS;
  return (
    <section data-testid="usage-departments" className={CARD}>
      <h2 className={CARD_TITLE}>{t("usage.departments.title")}</h2>
      <BarList
        testId="usage-department"
        label={t("usage.departments.title")}
        rows={(isOpen ? usage.departments : usage.departments.slice(0, SHOWN_DEPARTMENTS)).map((dept) => ({
          key: dept.dept_code ?? "none",
          name: displayDepartment(dept, lang) ?? t("usage.departments.none"),
          value: dept.people,
          text: t("usage.n.people", { n: dept.people }),
        }))}
      />
      {hidden > 0 ? (
        <Button size="sm" variant="ghost" data-testid="usage-departments-more" aria-expanded={isOpen} onClick={() => setIsOpen((open) => !open)} className="-ml-2.5 self-start">
          {isOpen ? t("usage.departments.less") : t("usage.departments.more", { n: hidden })}
        </Button>
      ) : null}
    </section>
  );
}

function StuckCard({ stuck }: { stuck: Usage["stuck"] }) {
  const t = useT();
  const [lang] = useLang();
  const rest = stuck.count - stuck.documents.length;
  return (
    <section data-testid="usage-stuck" className={CARD}>
      <header className="flex items-center gap-2">
        <h2 className={CARD_TITLE}>{t("usage.stuck.title")}</h2>
        {stuck.count > 0 ? (
          <Tag tone="warn" testId="usage-stuck-count">
            {stuck.count.toLocaleString(lang)}
          </Tag>
        ) : null}
      </header>
      {stuck.count === 0 ? (
        <p data-testid="usage-stuck-none" className="text-sm text-ink-2">
          {t("usage.stuck.none")}
        </p>
      ) : (
        <>
          <ul className="-mx-2 flex flex-col">
            {stuck.documents.map(({ document: doc, touched_at: touchedAt, days }) => (
              // 줄 전체가 문서로 가는 고리 — 제목 고리의 ::after가 덮는다
              <li key={doc.id} className="relative flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm hover:bg-hover focus-within:bg-hover">
                <StatusChip state="draft" />
                <span className="min-w-0 flex-1 leading-snug">
                  <Link href={`/documents/${doc.id}`} data-testid={`usage-stuck-${doc.id}`} className="font-semibold [overflow-wrap:anywhere] after:absolute after:inset-0 after:content-['']">
                    {doc.title}
                  </Link>
                  {doc.doc_no ? <span className="ml-1.5 font-mono text-xs text-ink-3">{doc.doc_no}</span> : null}
                </span>
                <span title={formatDateTime(touchedAt)} className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap text-status-draft-ink tabular-nums">
                  <Icon name="clock" className="size-3.5" />
                  {t("usage.stuck.days", { n: days })}
                </span>
              </li>
            ))}
          </ul>
          <p className="text-xs text-ink-3">
            {rest > 0 ? `${t("usage.stuck.rest", { n: rest })} · ` : null}
            {t("usage.stuck.note")}
          </p>
        </>
      )}
    </section>
  );
}

/** 아직 센 것이 없거나(isNew) 고른 조각에 쓴 사람이 없다 — 빈 그래프 넷 대신 한 줄 */
function EmptyNote({ isNew }: { isNew: boolean }) {
  const t = useT();
  const key = isNew ? "usage.empty.new" : "usage.empty.none";
  return (
    <div data-testid="usage-empty" data-new={String(isNew)} className="flex flex-col items-center justify-center gap-1 rounded-md border border-dashed border-line-2 px-6 py-14 text-center">
      <Icon name="chart" className="mb-2 size-7 text-ink-4" />
      <p className="font-semibold">{t(key)}</p>
      <p className="text-sm text-ink-2">{t(`${key}.hint`)}</p>
    </div>
  );
}

export function UsageTab() {
  const t = useT();
  const [lang] = useLang();
  const [days, setDays] = useState<UsageDays>(30);
  const [deptCode, setDeptCode] = useState(""); // "" = 모든 부서
  const usage = useKeptResource("admin-usage", () => getUsage(days, deptCode)); // 열쇠가 하나라 기간을 바꿔 다시 읽는 동안 앞의 그림이 남는다
  const departments = useApiResource("departments", listDepartments); // 못 읽으면 부서로 거르지만 못한다
  const isBehind = usage.data !== null && (usage.data.days !== days || (usage.data.dept_code ?? "") !== deptCode); // 보이는 것이 방금 고른 것이 아니다
  const shown = isBehind && usage.error ? null : usage.data; // 새로 고른 것을 읽지 못했으면 다른 기간의 수를 그 기간인 양 두지 않는다

  function pickDays(value: UsageDays) {
    setDays(value);
    usage.reload();
  }

  function pickDepartment(value: string) {
    setDeptCode(value);
    usage.reload();
  }

  return (
    <div data-testid="admin-usage" className="flex flex-col gap-4">
      <PageHeader
        testId="admin-header"
        crumbs={[{ label: t("admin.title"), href: "/admin", testId: "admin-back" }, { label: t("admin.tab.usage") }]}
        title={t("admin.tab.usage")}
        actions={
          <>
            <Segmented
              label={t("usage.period")}
              value={String(days)}
              items={PERIODS.map((each) => ({ value: String(each), label: t("usage.days", { n: each }), testId: `usage-days-${each}` }))}
              onChange={(value) => pickDays(PERIODS.find((each) => String(each) === value) ?? 30)}
            />
            <Select
              data-testid="usage-dept"
              aria-label={t("usage.dept")}
              icon="building"
              className="w-48"
              value={deptCode}
              onChange={pickDepartment}
              options={[{ value: "", label: t("usage.dept.all") }, ...(departments.data ?? []).map((dept) => ({ value: dept.dept_code, label: displayDepartment(dept, lang) ?? dept.dept_code }))]}
            />
          </>
        }
      />
      {usage.error ? (
        <p data-testid="usage-error" role="alert" className="text-danger">
          {describeApiError(usage.error, t)}
        </p>
      ) : null}
      {usage.isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {shown ? (
        <div data-testid="usage-content" aria-busy={isBehind} className={`flex flex-col gap-3.5 transition-opacity ${isBehind ? "opacity-60" : ""}`}>
          <div className="grid grid-cols-2 gap-3.5 xl:grid-cols-4">
            {TILES.map(({ name, icon }) => (
              <Tile key={name} usage={shown} name={name} icon={icon} />
            ))}
          </div>
          {shown.persons.length === 0 ? (
            <div className={COLUMNS}>
              <EmptyNote isNew={shown.since === null} />
              <StuckCard stuck={shown.stuck} />
            </div>
          ) : (
            <>
              <div className={COLUMNS}>
                <DailyCard usage={shown} />
                <FeaturesCard usage={shown} />
              </div>
              <div className={COLUMNS}>
                <UsagePersons persons={shown.persons} end={shown.end} />
                <div className="flex min-w-0 flex-col gap-3.5">
                  <DepartmentsCard usage={shown} />
                  <StuckCard stuck={shown.stuck} />
                </div>
              </div>
            </>
          )}
        </div>
      ) : null}
    </div>
  );
}
