// 관리 화면 — 첫 화면은 칸마다 상태 한 줄(설계 S19), 칸은 ?area=로 연다(templates는 ?kind=까지). 관리자가 아니면 한 줄만(거절은 서버가 한다).
"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Activity, useState, type ComponentType } from "react";

import { AiTab } from "@/components/admin/ai-tab";
import { BackupsTab } from "@/components/admin/backups-tab";
import { DirectoryTab } from "@/components/admin/directory-tab";
import { EquisTab } from "@/components/admin/equis-tab";
import { IconsTab } from "@/components/admin/icons-tab";
import { MailTab } from "@/components/admin/mail-tab";
import { AdminOverviewPanel } from "@/components/admin/overview";
import { TemplatesTab } from "@/components/admin/templates-tab";
import { UsageTab } from "@/components/admin/usage-tab";
import { PageHeader } from "@/components/page-header";
import { ADMIN_AREAS, buildAdminHref, parseAdminArea, type AdminArea } from "@/lib/admin-areas";
import { useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

// 머리를 화면이 함께 그리는 칸 — 템플릿과 사용량은 머리에 고르는 것이 있어 제 머리를 그린다
const PANELS: Record<Exclude<AdminArea, "templates" | "usage">, ComponentType> = { icons: IconsTab, backups: BackupsTab, directory: DirectoryTab, mail: MailTab, ai: AiTab, equis: EquisTab };

export default function AdminPage() {
  const t = useT();
  const router = useRouter();
  const params = useSearchParams();
  const { me, error } = useMe();
  const area = parseAdminArea(params.get("area"));
  const [visited, setVisited] = useState<ReadonlySet<AdminArea>>(new Set()); // 가 본 칸만 그린다 — 안 간 칸은 읽기도 시작하지 않는다
  if (area !== null && !visited.has(area)) setVisited(new Set([...visited, area]));

  if (!me) return <p data-testid="admin-loading" className="text-ink-3">{error ? t("rail.me.error") : t("common.loading")}</p>;
  if (!me.is_sysadmin) return <p data-testid="admin-forbidden" className="text-danger">{t("admin.forbidden")}</p>;

  return (
    <section className="mx-auto max-w-6xl">
      {area === null ? (
        <div className="flex flex-col gap-4">
          <PageHeader testId="admin-header" title={t("admin.title")} />
          <AdminOverviewPanel />
        </div>
      ) : null}
      {/* 숨긴 칸은 Activity가 상태를 지킨다(동기화 도중 다른 칸을 보고 와도 단추 · 결과가 남고, 효과는 멈춰 Backups 다시 읽기도 쉰다) */}
      {ADMIN_AREAS.filter((each) => visited.has(each)).map((each) => {
        const Panel = each === "templates" || each === "usage" ? null : PANELS[each];
        return (
          <Activity key={each} mode={each === area ? "visible" : "hidden"}>
            {each === "templates" ? <TemplatesTab kind={params.get("kind")} onPickKind={(kind) => router.replace(buildAdminHref("templates", { kind }))} /> : null}
            {each === "usage" ? <UsageTab /> : null}
            {Panel === null ? null : (
              <div className="flex flex-col gap-4">
                <PageHeader testId="admin-header" crumbs={[{ label: t("admin.title"), href: "/admin", testId: "admin-back" }, { label: t(`admin.tab.${each}`) }]} title={t(`admin.tab.${each}`)} />
                <Panel />
              </div>
            )}
          </Activity>
        );
      })}
    </section>
  );
}
