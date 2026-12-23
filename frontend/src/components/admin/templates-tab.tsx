// 관리 · 템플릿 — 종류를 골라 그 편집 화면을 연다. 가 본 종류만 그리고 숨겨 두어, 종류를 옮겨도 고치던 것이 남는다.
"use client";

import { Activity, useState } from "react";

import { groupRuleSetsByKind } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { listRuleSets } from "@/lib/api-admin";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

import { TemplateEditor } from "./template-editor";

interface TemplatesTabProps {
  kind: string | null; // 주소가 고른 종류 — 없거나 모르는 종류면 첫 종류
  onPickKind: (kind: string) => void;
}

export function TemplatesTab({ kind, onPickKind }: TemplatesTabProps) {
  const t = useT();
  const { data, error, isLoading, reload } = useApiResource("admin-templates", listRuleSets);
  const groups = data ? groupRuleSetsByKind(data) : [];
  const active = (groups.find((group) => group.kind === kind) ?? groups.at(0))?.kind ?? null;
  const [visited, setVisited] = useState<ReadonlySet<string>>(new Set());
  if (active !== null && !visited.has(active)) setVisited(new Set([...visited, active]));

  return (
    <div data-testid="admin-templates">
      {error ? <p data-testid="admin-templates-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data && groups.length === 0 ? <p data-testid="admin-templates-empty" className="text-ink-3">{t("admin.templates.empty")}</p> : null}
      {groups
        .filter((group) => visited.has(group.kind))
        .map((group) => (
          <Activity key={`${group.kind}-${group.versions[0].id}`} mode={group.kind === active ? "visible" : "hidden"}>
            {/* 새 버전을 저장하면 key가 바뀌어 그 버전에서 새로 시작한다 */}
            <TemplateEditor group={group} kinds={groups.map((each) => each.kind)} onPickKind={onPickKind} onSaved={reload} />
          </Activity>
        ))}
    </div>
  );
}
