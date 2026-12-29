// 관리 화면 — 첫 화면은 칸마다 카드 하나(설계 S19 · S33), 칸은 ?area=로 연다(templates는 ?kind=까지). 관리자가 아니면 한 줄만(거절은 서버가 한다).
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
import { VersionsTab } from "@/components/admin/versions-tab";
import { ADMIN_AREAS, buildAdminHref, parseAdminArea, type AdminArea } from "@/lib/admin-areas";
import { useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

// 칸마다 제 머리를 그린다 — 할 일의 단추와 거르기가 머리에 선다. 템플릿만 주소의 종류를 받는다
const PANELS: Record<Exclude<AdminArea, "templates">, ComponentType> = { usage: UsageTab, icons: IconsTab, backups: BackupsTab, directory: DirectoryTab, mail: MailTab, ai: AiTab, equis: EquisTab, versions: VersionsTab };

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
    <section className="mx-auto max-w-7xl">
      {area === null ? <AdminOverviewPanel /> : null}
      {/* 숨긴 칸은 Activity가 상태를 지킨다(동기화 도중 다른 칸을 보고 와도 단추 · 결과가 남고, 효과는 멈춰 Backups 다시 읽기도 쉰다) */}
      {ADMIN_AREAS.filter((each) => visited.has(each)).map((each) => {
        const Panel = each === "templates" ? null : PANELS[each];
        return (
          <Activity key={each} mode={each === area ? "visible" : "hidden"}>
            {Panel === null ? <TemplatesTab kind={params.get("kind")} onPickKind={(kind) => router.replace(buildAdminHref("templates", { kind }))} /> : <Panel />}
          </Activity>
        );
      })}
    </section>
  );
}
