// 관리 화면 — 템플릿 · 아이콘 · Backups · Directory sync · Mail · AI 탭. 관리자가 아니면 한 줄만(거절은 서버가 한다).
"use client";

import { Activity, useState } from "react";

import { AiTab } from "@/components/admin/ai-tab";
import { BackupsTab } from "@/components/admin/backups-tab";
import { DirectoryTab } from "@/components/admin/directory-tab";
import { IconsTab } from "@/components/admin/icons-tab";
import { MailTab } from "@/components/admin/mail-tab";
import { TemplatesTab } from "@/components/admin/templates-tab";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

type AdminTab = "templates" | "icons" | "backups" | "directory" | "mail" | "ai";

const TAB_PANELS = [
  ["templates", TemplatesTab],
  ["icons", IconsTab],
  ["backups", BackupsTab],
  ["directory", DirectoryTab],
  ["mail", MailTab],
  ["ai", AiTab],
] as const;

export default function AdminPage() {
  const t = useT();
  const { me, error } = useMe();
  const [tab, setTab] = useState<AdminTab>("templates");
  const [visited, setVisited] = useState<ReadonlySet<AdminTab>>(() => new Set<AdminTab>(["templates"])); // 가 본 탭만 그린다 — 안 간 탭은 읽기도 시작하지 않는다

  if (!me) return <p data-testid="admin-loading" className="text-ink-3">{error ? t("rail.me.error") : t("common.loading")}</p>;
  if (!me.is_sysadmin) return <p data-testid="admin-forbidden" className="text-danger">{t("admin.forbidden")}</p>;

  return (
    <section className="mx-auto flex max-w-5xl flex-col gap-4">
      <PageHeader testId="admin-header" title={t("admin.title")} />
      <div role="tablist" className="flex gap-2">
        {(["templates", "icons", "backups", "directory", "mail", "ai"] as const).map((value) => (
          <Button
            key={value}
            role="tab"
            aria-selected={tab === value}
            variant="ghost"
            className="aria-selected:bg-accent-soft aria-selected:text-accent-soft-ink" // 고른 탭은 soft(설계 개편 6.2) — 검정은 주 단추에만
            data-testid={`admin-tab-${value}`}
            onClick={() => {
              setTab(value);
              setVisited((prev) => new Set(prev).add(value));
            }}
          >
            {t(`admin.tab.${value}`)}
          </Button>
        ))}
      </div>
      {/* 숨긴 탭은 Activity가 상태를 지킨다(동기화 도중 탭을 옮겨도 단추 · 결과가 남고, 효과는 멈춰 Backups 다시 읽기도 쉰다) */}
      {TAB_PANELS.filter(([value]) => visited.has(value)).map(([value, Panel]) => (
        <Activity key={value} mode={tab === value ? "visible" : "hidden"}>
          <Panel />
        </Activity>
      ))}
    </section>
  );
}
