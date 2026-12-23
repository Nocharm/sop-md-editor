// 관리 칸의 머리 — "관리 / 칸 이름" 경로와 제목. 그 칸에서 할 일의 단추는 오른쪽에 늘 보인다.
"use client";

import type { ReactNode } from "react";

import { PageHeader } from "@/components/page-header";
import type { AdminArea } from "@/lib/admin-areas";
import { useT } from "@/lib/i18n";

interface AreaHeaderProps {
  area: AdminArea;
  title?: string; // 없으면 칸 이름
  meta?: ReactNode;
  actions?: ReactNode;
}

export function AreaHeader({ area, title, meta, actions }: AreaHeaderProps) {
  const t = useT();
  const name = t(`admin.tab.${area}`);
  return <PageHeader testId="admin-header" crumbs={[{ label: t("admin.title"), href: "/admin", testId: "admin-back" }, { label: name }]} title={title ?? name} meta={meta} actions={actions} />;
}
