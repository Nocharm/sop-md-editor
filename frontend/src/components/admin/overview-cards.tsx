// 관리 첫 화면의 카드 — 칸마다 머리(그림 · 이름 · 상태 칩), 사실 하나를 그림으로, 아랫줄 하나. 모두 세 줄이라 높이가 같고, 카드 전체가 그 칸으로 가는 고리다.
"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { StateStrip } from "@/components/charts/day-strip";
import { MiniBars } from "@/components/charts/mini-bars";
import { IconTile } from "@/components/ui/icon-tile";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { AREA_ICONS, buildAdminHref, type AdminArea } from "@/lib/admin-areas";
import { describeBackupDays, formatBytes, type AreaFlag } from "@/lib/admin-model";
import { toSeconds } from "@/lib/ai-admin-model";
import type { AdminOverview, AreaState } from "@/lib/api-admin";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { formatChange } from "@/lib/usage-model";
import { useKstToday } from "@/lib/use-kst-today";
import type { MediaLoader } from "@/lib/use-media-blobs";

import { Figure } from "./facts";
import { IconImage } from "./icon-image";

const FRAME_CLASS = { warn: "border-status-draft-line", bad: "border-danger-line" } as const;
const SHOWN_KINDS = 3; // 한 줄에 서는 템플릿 — 더 있으면 "+n"

interface AreaCardProps {
  area: AdminArea;
  state: AreaState;
  flag?: AreaFlag; // 볼 것이 있을 때 — 까닭이 상태 칩을 갈음한다
  chip?: ReactNode; // 상태가 없는 칸(사용량)의 칩 — null이면 칩이 없다
  isBlank?: boolean; // 보일 사실이 없다 — 켜지 않은 칸
  picture: ReactNode;
  foot?: ReactNode;
  action?: ReactNode; // 올렸을 때 오른쪽 아래에 뜬다(줄이 좁아 자리를 잡아 두지 않는다). 마우스가 없는 화면에서는 아랫줄 끝에 선다
}

function AreaCard({ area, state, flag, chip, isBlank = state === "off", picture, foot, action }: AreaCardProps) {
  const t = useT();
  return (
    <section
      data-testid={`admin-card-${area}`}
      data-state={state}
      className={`reveal-row relative flex min-w-0 flex-col gap-2.5 rounded-md border bg-surface px-4 pt-3 pb-2 hover:shadow-md focus-within:shadow-md ${flag ? FRAME_CLASS[flag.tone] : "border-line hover:border-line-2"}`}
    >
      <header className="flex h-7 items-center gap-2.5">
        <IconTile name={AREA_ICONS[area]} tone={flag?.tone ?? "plain"} size="sm" />
        <h2 className="min-w-0 flex-1 truncate text-[15px] font-semibold tracking-tight">
          {/* 고리의 ::after가 카드 전체를 덮는다 */}
          <Link href={buildAdminHref(area)} data-testid={`admin-open-${area}`} className="after:absolute after:inset-0 after:content-['']">
            {t(`admin.tab.${area}`)}
          </Link>
        </h2>
        {chip === undefined ? <StateTag state={state} flag={flag} /> : chip}
      </header>
      <div className="flex h-9 items-center justify-between gap-3">{isBlank ? <p className="text-sm text-ink-3">{t("admin.overview.is-off")}</p> : picture}</div>
      <footer className="flex h-7 min-w-0 items-center gap-1.5 text-[13px] whitespace-nowrap text-ink-2 tabular-nums">
        {isBlank ? null : foot}
        {action ? <span className="reveal relative z-10 ml-auto shrink-0 [@media(hover:hover)]:absolute [@media(hover:hover)]:right-2.5 [@media(hover:hover)]:bottom-2">{action}</span> : null}
      </footer>
    </section>
  );
}

function StateTag({ state, flag }: { state: AreaState; flag?: AreaFlag }) {
  const t = useT();
  if (flag) return <Tag tone={flag.tone} icon={flag.tone === "bad" ? "close" : "warning"}>{flag.chip}</Tag>;
  return state === "off" ? <Tag tone="off" icon="minus">{t("admin.state.off")}</Tag> : <Tag tone="ok" icon="check">{t("admin.state.ok")}</Tag>;
}

/** 시계와 짧은 때 — 온전한 꼴은 툴팁 */
function Moment({ at }: { at: string | null }) {
  const t = useT();
  const today = useKstToday();
  return (
    <span title={at ? formatDateTime(at) : undefined} className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <Icon name="clock" className="size-3.5 text-ink-3" />
      {at ? describeListTime(at, today, t) : t("admin.overview.never")}
    </span>
  );
}

interface CardProps<Area extends keyof AdminOverview> {
  data: AdminOverview[Area];
  flag?: AreaFlag;
  action?: ReactNode;
}

export function UsageCard({ data }: CardProps<"usage">) {
  const t = useT();
  const { people, change, daily } = data;
  const compared = change === null ? "" : change === 0 ? t("admin.overview.usage.same") : t("admin.overview.usage.change", { change: formatChange(change) });
  return (
    <AreaCard
      area="usage"
      state={data.state}
      chip={
        change === null ? null : (
          <Tag testId="admin-usage-change" tone={change > 0 ? "ok" : change === 0 ? "off" : "plain"} title={compared}>
            {formatChange(change)}
            <span className="sr-only"> ({compared})</span>
          </Tag>
        )
      }
      picture={
        <>
          <Figure value={String(people)} unit={t("admin.n.people", { n: "" })} />
          <MiniBars values={daily} label={t("admin.overview.usage.daily", { values: daily.join(" · ") })} />
        </>
      }
      foot={
        <>
          {t("admin.overview.week")}
          <span className="ml-auto text-ink-3">{t("admin.overview.today", { n: daily.at(-1) ?? 0 })}</span>
        </>
      }
    />
  );
}

export function IconsCard({ data, flag, loader }: CardProps<"icons"> & { loader: MediaLoader }) {
  const t = useT();
  const [lang] = useLang();
  const rest = data.provisional + data.official - data.samples.length;
  const nameOf = (icon: (typeof data.samples)[number]) => (lang === "ko" ? icon.name_ko : icon.name_en);
  return (
    <AreaCard
      area="icons"
      state={data.state}
      flag={flag}
      picture={
        <span role="img" aria-label={data.samples.map(nameOf).join(", ") || t("admin.icons.empty")} className="flex items-center gap-1.5">
          {data.samples.map((icon) => (
            <span key={icon.key} title={nameOf(icon)} className={`inline-flex size-8 items-center justify-center rounded-md border ${icon.status === "provisional" ? "border-dashed border-warn bg-status-draft-bg" : "border-line"}`}>
              <IconImage loader={loader} iconKey={icon.key} size={18} />
            </span>
          ))}
          {rest > 0 ? <span className="ml-0.5 text-[13px] text-ink-3 tabular-nums">+{rest}</span> : null}
        </span>
      }
      foot={t("admin.overview.icons.official", { count: data.official })}
    />
  );
}

/** 종류마다 작은 종이 한 장과 그 버전 — 종이가 그 종류로 가는 고리다 */
export function TemplatesCard({ data }: CardProps<"templates">) {
  const t = useT();
  const shown = data.kinds.slice(0, SHOWN_KINDS);
  const rest = data.kinds.length - shown.length;
  const columns = { gridTemplateColumns: `repeat(${Math.max(2, shown.length)}, minmax(0, 1fr))` };
  return (
    <AreaCard
      area="templates"
      state={data.state}
      picture={
        <span className="grid w-full gap-2.5" style={columns}>
          {shown.map(({ kind }, index) => (
            <Link key={kind} href={buildAdminHref("templates", { kind })} data-testid={`admin-open-templates-${index}`} aria-label={t("admin.template.title", { kind })} className="relative z-10 flex h-9 min-w-0 items-center gap-2 rounded-md border border-line-2 px-2 hover:border-ink-3">
              <b className="truncate text-xs font-semibold">{kind}</b>
              <span aria-hidden="true" className="flex flex-1 flex-col gap-1">
                {["w-9", "w-6", "w-7.5"].map((width) => (
                  <span key={width} className="flex items-center gap-1">
                    <span className="size-[3px] shrink-0 rounded-full bg-ink-3" />
                    <span className={`h-[3px] rounded-full bg-line-2 ${width}`} />
                  </span>
                ))}
              </span>
            </Link>
          ))}
        </span>
      }
      foot={
        <>
          <span className="grid flex-1 gap-2.5" style={columns}>
            {shown.map(({ kind, version }) => (
              <span key={kind}>
                <Tag>{t("admin.templates.version", { version })}</Tag>
              </span>
            ))}
          </span>
          {rest > 0 ? <span className="text-ink-3">+{rest}</span> : null}
        </>
      }
    />
  );
}

export function BackupsCard({ data, flag, action }: CardProps<"backups">) {
  const t = useT();
  const [lang] = useLang();
  const { days, label } = describeBackupDays(data.days, lang, t);
  return (
    <AreaCard
      area="backups"
      state={data.state}
      flag={flag}
      picture={days.length > 0 ? <StateStrip days={days} label={label} /> : <p className="text-sm text-ink-3">{t("admin.overview.backups.none")}</p>}
      foot={
        <>
          <Moment at={data.last_at} />
          {data.last_size === null ? null : <span className="min-w-0 truncate text-ink-3">{formatBytes(data.last_size)}</span>}
        </>
      }
      action={action}
    />
  );
}

export function DirectoryCard({ data, flag }: CardProps<"directory">) {
  const t = useT();
  const { changes } = data;
  return (
    <AreaCard
      area="directory"
      state={data.state}
      flag={flag}
      isBlank={false} // 동기화가 꺼진 서버에도 앱에 있는 사람과 부서는 있다
      picture={<DirectoryFigures employees={data.employees} departments={data.departments} />}
      foot={
        <>
          <Moment at={data.last_success_at} />
          {changes === null ? null : (
            // 좁으면 뒤의 칩이 다음 줄로 넘어가 통째로 빠진다 — 수가 잘려 다른 수로 읽히지 않게
            <span className="ml-auto flex h-5.5 min-w-0 flex-wrap justify-end gap-1 overflow-hidden">
              {changes.added > 0 ? <ChangeTag tone="ok" text={`+${changes.added}`} hint={t("admin.directory.change.added", { n: changes.added })} /> : null}
              {changes.left > 0 ? <ChangeTag tone="bad" text={`−${changes.left}`} hint={t("admin.directory.change.left", { n: changes.left })} /> : null}
              {changes.updated > 0 ? <Tag tone="off">{t("admin.directory.change.updated", { n: changes.updated })}</Tag> : null}
            </span>
          )}
        </>
      }
    />
  );
}

function DirectoryFigures({ employees, departments }: { employees: number; departments: number }) {
  const t = useT();
  return (
    <span className="flex items-baseline gap-4">
      <Figure value={String(employees)} unit={t("admin.n.people", { n: "" })} />
      <Figure value={String(departments)} unit={t("admin.n.departments", { n: "" })} />
    </span>
  );
}

/** 부호와 수뿐인 칩 — 무엇의 수인지는 툴팁과 낭독이 말한다 */
function ChangeTag({ tone, text, hint }: { tone: "ok" | "bad"; text: string; hint: string }) {
  return (
    <Tag tone={tone} title={hint}>
      <span aria-hidden="true">{text}</span>
      <span className="sr-only">{hint}</span>
    </Tag>
  );
}

export function MailCard({ data, flag, action }: CardProps<"mail">) {
  const t = useT();
  return (
    <AreaCard
      area="mail"
      state={data.state}
      flag={flag}
      picture={
        <>
          <Figure value={String(data.sent)} unit={t("admin.n.mails", { n: "" })} />
          <MiniBars values={data.daily} label={t("admin.mail.daily", { values: data.daily.join(" · ") })} />
        </>
      }
      foot={
        <>
          {t("admin.overview.week")}
          <Tag tone={data.failed > 0 ? "bad" : "ok"}>{t("admin.mail.failed-count", { n: data.failed })}</Tag>
        </>
      }
      action={action}
    />
  );
}

export function TranslationCard({ data, flag }: CardProps<"ai">) {
  const t = useT();
  return (
    <AreaCard
      area="ai"
      state={data.state}
      flag={flag}
      picture={
        <>
          {data.median_ms === null ? <span className="text-sm text-ink-3">{t("admin.overview.ai.none")}</span> : <Figure value={toSeconds(data.median_ms)} unit={t("admin.overview.ai.answer", { n: "" })} />}
          <MiniBars values={data.daily} label={t("admin.overview.ai.daily", { values: data.daily.join(" · ") })} />
        </>
      }
      foot={
        data.model === null ? null : (
          <Tag title={data.model} className="min-w-0 font-mono">
            <span className="truncate">{data.model}</span>
          </Tag>
        )
      }
    />
  );
}

export function EquisCard({ data, flag }: CardProps<"equis">) {
  const t = useT();
  return (
    <AreaCard
      area="equis"
      state={data.state}
      flag={flag}
      picture={
        <span className="flex min-w-0 gap-1.5">
          <Tag tone="ok">{t("admin.equis.count.current", { n: data.current })}</Tag>
          <Tag tone="accent">{t("admin.equis.count.in_progress", { n: data.in_progress })}</Tag>
          <Tag tone="off">{t("admin.equis.count.not_found", { n: data.not_found })}</Tag>
        </span>
      }
      foot={<Moment at={data.last_success_at} />}
    />
  );
}
