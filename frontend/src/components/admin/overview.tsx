// 관리 첫 화면 — 확인할 것을 맨 위 한 줄에 모으고, 아래는 칸마다 카드 하나(설계 S19 · S33). 상태와 까닭은 서버(GET /api/admin/overview)가 정하고, 여기서는 말과 그림과 갈 곳만 고른다.
"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { tagClass } from "@/components/ui/tag";
import { ADMIN_AREAS, AREA_ICONS, buildAdminHref, type AdminArea } from "@/lib/admin-areas";
import { readAreaFlags, type AreaFlag } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { getAdminOverview, requestBackup, sendTestMail } from "@/lib/api-admin";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useKstToday } from "@/lib/use-kst-today";
import { useMediaLoader } from "@/lib/use-media-blobs";

import { BackupsCard, DirectoryCard, EquisCard, IconsCard, MailCard, TemplatesCard, TranslationCard, UsageCard } from "./overview-cards";

function AttentionBar({ flags }: { flags: Partial<Record<AdminArea, AreaFlag>> }) {
  const t = useT();
  const areas = ADMIN_AREAS.filter((area) => flags[area]);
  if (areas.length === 0) return null;
  return (
    <section data-testid="admin-attention" className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-md border border-status-draft-line bg-status-draft-bg px-3.5 py-2">
      <h2 className="inline-flex items-center gap-2 text-sm font-semibold text-status-draft-ink">
        <Icon name="warning" />
        {t("admin.attention.title", { count: areas.length })}
      </h2>
      <ul className="flex flex-wrap gap-1.5">
        {areas.map((area) => (
          <li key={area}>
            <Link href={buildAdminHref(area)} data-testid={`admin-attention-${area}`} className={buttonClass("secondary", "sm")}>
              <Icon name={AREA_ICONS[area]} className="size-3.5" />
              {flags[area]?.text}
              <Icon name="chevron-right" className="size-3 text-ink-3" />
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function AdminOverviewPanel() {
  const t = useT();
  const router = useRouter();
  const today = useKstToday();
  const loader = useMediaLoader();
  const { data, error, isLoading, isFetching, reload } = useKeptResource("admin-overview", getAdminOverview);
  const [busy, setBusy] = useState<AdminArea | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const flags = data ? readAreaFlags(data, t) : {};
  const version = t("app.version", { version: process.env.APP_VERSION ?? "" });

  /** 카드에서 바로 하는 일 — 시키고 나면 그 칸으로 간다. 어떻게 됐는지는 거기서 보인다 */
  async function handleAction(area: AdminArea, run: () => Promise<unknown>) {
    setActionError(null);
    setBusy(area);
    try {
      await run();
      router.push(buildAdminHref(area));
    } catch (caught) {
      setActionError(caught);
    }
    setBusy(null);
  }

  const shownError = actionError ?? error;
  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        testId="admin-header"
        title={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {t("admin.title")}
            {/* 카드 여덟이 두 줄을 꽉 채워 아홉째 카드를 두지 않는다(설계 S41) */}
            <Link href={buildAdminHref("versions")} data-testid="admin-open-versions" aria-label={`${t("admin.tab.versions")} ${version}`} title={t("admin.tab.versions")} className={`${tagClass("plain")} tracking-normal hover:bg-hover`}>
              {version}
              <Icon name="chevron-right" className="size-3 text-ink-3" />
            </Link>
          </span>
        }
        actions={
          data ? (
            <Button variant="ghost" size="sm" data-testid="admin-overview-reload" title={`${t("admin.overview.reload")} - ${formatDateTime(data.at)}`} aria-busy={isFetching} disabled={isFetching} onClick={reload}>
              <Icon name="refresh" className="size-3.5" />
              {t("admin.overview.at", { at: describeListTime(data.at, today, t) })}
              <span className="sr-only">, {t("admin.overview.reload")}</span>
            </Button>
          ) : null
        }
      />
      {shownError ? (
        <p data-testid="admin-overview-error" role="alert" className="text-danger">
          {describeApiError(shownError, t)}
        </p>
      ) : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <AttentionBar flags={flags} />
          <div data-testid="admin-overview" className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <UsageCard data={data.usage} />
            <IconsCard data={data.icons} flag={flags.icons} loader={loader} />
            <TemplatesCard data={data.templates} />
            <BackupsCard
              data={data.backups}
              flag={flags.backups}
              action={
                // 백업 서비스가 멈췄으면 아무도 집지 않는다 — 그때 서버는 거절한다
                data.backups.state === "off" || data.backups.reason === "stale" ? null : (
                  <Button size="sm" data-testid="admin-quick-backups" disabled={busy !== null} onClick={() => void handleAction("backups", requestBackup)}>
                    <Icon name="database" className="size-3.5" />
                    {t("admin.backups.run")}
                  </Button>
                )
              }
            />
            <DirectoryCard data={data.directory} flag={flags.directory} />
            <MailCard
              data={data.mail}
              flag={flags.mail}
              action={
                data.mail.state === "off" ? null : (
                  <Button size="sm" data-testid="admin-quick-mail" disabled={busy !== null} onClick={() => void handleAction("mail", sendTestMail)}>
                    <Icon name="mail" className="size-3.5" />
                    {t("admin.overview.mail.test")}
                  </Button>
                )
              }
            />
            <TranslationCard data={data.ai} flag={flags.ai} />
            <EquisCard data={data.equis} flag={flags.equis} />
          </div>
        </>
      ) : null}
    </div>
  );
}
