// 문서 화면의 활동 칸 — 마지막 개정에서 있었던 일. 못 읽어도 화면의 다른 것은 그대로다.
"use client";

import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { listEvents } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

import { ActivityList } from "./activity-list";

const SHOWN = 8; // 넘으면 편집 화면의 이력에서 본다

interface ActivityCardProps {
  documentId: number;
  revisionId: number;
  revisionLabel: string;
  refreshKey: string; // 바뀌면 다시 읽는다
}

export function ActivityCard({ documentId, revisionId, revisionLabel, refreshKey }: ActivityCardProps) {
  const t = useT();
  const { data, error } = useApiResource(`activity-${revisionId}-${refreshKey}`, () => listEvents(revisionId));
  return (
    <section data-testid="document-activity" className="flex flex-col gap-3 rounded-md border border-line bg-surface px-5 py-3.5">
      <h2 className="flex items-center gap-2.5 text-base font-semibold">
        {t("history.events")}
        <Tag>{revisionLabel}</Tag>
      </h2>
      {error ? <p className="text-sm text-danger">{describeApiError(error, t)}</p> : null}
      {data ? <ActivityList documentId={documentId} revisionId={revisionId} events={data.slice(0, SHOWN)} /> : null}
    </section>
  );
}
