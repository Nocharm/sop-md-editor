// 관리 첫 화면 — 확인할 것을 맨 위에 모으고, 아래는 칸마다 상태 한 줄(설계 S19). 상태와 까닭은 서버(GET /api/admin/overview)가 정하고, 여기서는 말과 갈 곳만 고른다.
"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Sparkline } from "@/components/charts/sparkline";
import { buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { AREA_ICONS, buildAdminHref, type AdminArea } from "@/lib/admin-areas";
import { formatBytes } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { getAdminOverview, type AdminOverview, type AreaState } from "@/lib/api-admin";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useT, type Translate } from "@/lib/i18n";
import { formatChange } from "@/lib/usage-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKstToday } from "@/lib/use-kst-today";

const CHIP_CLASS: Record<AreaState, string> = {
  ok: "border-status-published-line bg-status-published-bg text-status-published-ink",
  attention: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  off: "border-line-2 bg-sunken text-ink-3",
};

interface CardLink {
  label: string;
  href: string;
  isPrimary?: boolean;
}

interface AreaCardProps {
  area: AdminArea;
  state: AreaState;
  main: ReactNode;
  note: string;
  links: CardLink[];
}

function AreaCard({ area, state, main, note, links }: AreaCardProps) {
  const t = useT();
  return (
    <section data-testid={`admin-card-${area}`} data-state={state} className="flex flex-col gap-1.5 rounded-md border border-line bg-surface px-5 py-4">
      <header className="flex items-center gap-2.5">
        <Icon name={AREA_ICONS[area]} className="size-[18px] text-ink-2" />
        <h2 className="flex-1 text-base font-semibold tracking-tight">{t(`admin.tab.${area}`)}</h2>
        <span className={`inline-flex h-5.5 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap before:size-1.5 before:rounded-full before:bg-current ${CHIP_CLASS[state]}`}>
          {t(`admin.state.${state}`)}
        </span>
      </header>
      <p className="mt-1 text-[15px] font-medium tabular-nums">{state === "off" ? t("admin.overview.is-off") : main}</p>
      <p className="flex-1 text-sm text-ink-2">{note}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {links.map((link) => (
          <Link key={link.href} href={link.href} data-testid={`admin-open-${area}${links.length > 1 ? `-${links.indexOf(link)}` : ""}`} className={buttonClass(link.isPrimary ? "primary" : "secondary", "sm")}>
            {link.label}
          </Link>
        ))}
      </div>
    </section>
  );
}

/** 직전 7일과 견준 한 줄 — 견줄 기록이 없으면(null) 이 칸이 무엇인지 */
function describeUsageChange(change: number | null, t: Translate): string {
  if (change === null) return t("admin.overview.usage.note");
  return change === 0 ? t("admin.overview.usage.same") : t("admin.overview.usage.change", { change: formatChange(change) });
}

/** 볼 것이 있는 칸마다 한 문장 */
function listAttention(overview: AdminOverview, t: Translate): { area: AdminArea; text: string }[] {
  const found: { area: AdminArea; text: string }[] = [];
  const { icons, backups, directory, mail, ai, equis } = overview;
  if (icons.state === "attention") found.push({ area: "icons", text: t("admin.attention.icons", { count: icons.provisional }) });
  if (backups.state === "attention" && backups.reason) found.push({ area: "backups", text: t(`admin.attention.backups.${backups.reason}`) });
  if (directory.state === "attention" && directory.reason) found.push({ area: "directory", text: t(`admin.attention.directory.${directory.reason}`, { count: directory.orphans }) });
  if (mail.state === "attention") found.push({ area: "mail", text: t("admin.attention.mail", { count: mail.failed }) });
  if (ai.state === "attention" && ai.reason) found.push({ area: "ai", text: t(`admin.attention.ai.${ai.reason}`) });
  if (equis.state === "attention" && equis.reason) found.push({ area: "equis", text: t(`admin.attention.equis.${equis.reason}`) });
  return found;
}

function AttentionBox({ items }: { items: { area: AdminArea; text: string }[] }) {
  const t = useT();
  return (
    <section data-testid="admin-attention" className="rounded-md border border-status-draft-line bg-status-draft-bg px-4 py-3 text-sm">
      <h2 className="font-semibold text-status-draft-ink">{t("admin.attention.title", { count: items.length })}</h2>
      <ul className="mt-1.5 flex flex-col gap-1.5">
        {items.map(({ area, text }) => (
          <li key={area} data-testid={`admin-attention-${area}`} className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span className="flex-1">{text}</span>
            <Link href={buildAdminHref(area)} className={buttonClass("secondary", "sm")}>
              {t("admin.attention.open", { area: t(`admin.tab.${area}`) })}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function AdminOverviewPanel() {
  const t = useT();
  const today = useKstToday();
  const { data, error, isLoading } = useApiResource("admin-overview", getAdminOverview);
  if (error) return <p data-testid="admin-overview-error" className="text-danger">{describeApiError(error, t)}</p>;
  if (isLoading || !data) return <p className="text-ink-3">{t("common.loading")}</p>;

  const { usage, icons, templates, backups, directory, mail, ai, equis } = data;
  const when = (at: string | null) => (at ? describeListTime(at, today, t) : t("admin.overview.never"));
  const attention = listAttention(data, t);
  return (
    <div className="flex flex-col gap-4">
      {attention.length > 0 ? <AttentionBox items={attention} /> : null}
      <div data-testid="admin-overview" className="grid grid-cols-1 gap-3.5 md:grid-cols-2 xl:grid-cols-3">
        <AreaCard
          area="usage"
          state={usage.state}
          main={
            <span className="flex items-center justify-between gap-3">
              {t("admin.overview.usage", { people: usage.people })}
              <Sparkline values={usage.daily} label={t("admin.overview.usage.daily", { values: usage.daily.join(" · ") })} />
            </span>
          }
          note={describeUsageChange(usage.change, t)}
          links={[{ label: t("admin.overview.usage.open"), href: buildAdminHref("usage") }]}
        />
        <AreaCard
          area="icons"
          state={icons.state}
          main={t("admin.overview.icons", { provisional: icons.provisional, official: icons.official })}
          note={t("admin.overview.icons.note")}
          links={[{ label: t(icons.provisional > 0 ? "admin.overview.icons.decide" : "admin.overview.icons.open"), href: buildAdminHref("icons"), isPrimary: icons.provisional > 0 }]}
        />
        <AreaCard
          area="templates"
          state={templates.state}
          main={templates.kinds.map(({ kind, version }) => t("admin.overview.template", { kind, version })).join(" · ")}
          note={t("admin.overview.templates.note")}
          links={templates.kinds.map(({ kind }) => ({ label: t("admin.overview.template.edit", { kind }), href: buildAdminHref("templates", { kind }) }))}
        />
        <AreaCard
          area="backups"
          state={backups.state}
          main={backups.last_at ? `${when(backups.last_at)} · ${formatBytes(backups.last_size ?? 0)}` : t("admin.overview.backups.none")}
          note={t("admin.overview.backups.note")}
          links={[{ label: t("admin.overview.backups.open"), href: buildAdminHref("backups") }]}
        />
        <AreaCard
          area="directory"
          state={directory.state}
          main={t("admin.overview.directory", { employees: directory.employees, departments: directory.departments })}
          note={t("admin.overview.directory.note", { at: when(directory.last_success_at) })}
          links={[{ label: t("admin.overview.directory.open"), href: buildAdminHref("directory") }]}
        />
        <AreaCard
          area="mail"
          state={mail.state}
          main={t("admin.overview.mail", { sent: mail.sent, failed: mail.failed })}
          note={t("admin.overview.mail.note")}
          links={[{ label: t("admin.overview.mail.open"), href: buildAdminHref("mail") }]}
        />
        <AreaCard
          area="ai"
          state={ai.state}
          main={t("admin.overview.ai", { calls: ai.calls })}
          note={t("admin.overview.ai.note", { at: when(ai.last_ok_at) })}
          links={[{ label: t("admin.overview.ai.open"), href: buildAdminHref("ai") }]}
        />
        <AreaCard
          area="equis"
          state={equis.state}
          main={t("admin.overview.equis", { at: when(equis.last_success_at) })}
          note={t("admin.overview.equis.note")}
          links={[{ label: t("admin.overview.equis.open"), href: buildAdminHref("equis") }]}
        />
      </div>
      <p className="text-right text-xs text-ink-3" title={formatDateTime(data.at)}>
        {t("admin.overview.at", { at: when(data.at) })}
      </p>
    </div>
  );
}
