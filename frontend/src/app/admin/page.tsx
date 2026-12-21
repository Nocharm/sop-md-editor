// 관리 화면 — 템플릿 · 아이콘 탭. 관리자가 아니면 한 줄만(거절은 서버가 한다).
"use client";

import { useState } from "react";

import { IconsTab } from "@/components/admin/icons-tab";
import { TemplatesTab } from "@/components/admin/templates-tab";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

type AdminTab = "templates" | "icons";

export default function AdminPage() {
  const t = useT();
  const { me, error } = useMe();
  const [tab, setTab] = useState<AdminTab>("templates");

  if (!me) return <p data-testid="admin-loading" className="text-ink-3">{error ? t("rail.me.error") : t("common.loading")}</p>;
  if (!me.is_sysadmin) return <p data-testid="admin-forbidden" className="text-danger">{t("admin.forbidden")}</p>;

  return (
    <section className="mx-auto flex max-w-5xl flex-col gap-4">
      <PageHeader testId="admin-header" title={t("admin.title")} />
      <div role="tablist" className="flex gap-2">
        {(["templates", "icons"] as const).map((value) => (
          <Button
            key={value}
            role="tab"
            aria-selected={tab === value}
            variant={tab === value ? "primary" : "secondary"}
            data-testid={`admin-tab-${value}`}
            onClick={() => setTab(value)}
          >
            {t(`admin.tab.${value}`)}
          </Button>
        ))}
      </div>
      {tab === "templates" ? <TemplatesTab /> : <IconsTab />}
    </section>
  );
}
