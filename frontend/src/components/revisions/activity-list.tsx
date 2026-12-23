// 판의 활동 — 그림 · 무엇을 · 누가 · 언제를 시간 차례로. 문서 화면(마지막 개정)과 편집 화면의 이력이 함께 쓴다. 의견으로 가는 고리는 그 줄에 올렸을 때 보인다.
"use client";

import Link from "next/link";

import { IconTile } from "@/components/ui/icon-tile";
import type { RevisionEvent } from "@/lib/api-revisions";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { describeEvent, pickEventLook } from "@/lib/history-model";
import { MESSAGES } from "@/lib/i18n-messages";
import { useT } from "@/lib/i18n";
import { buildReviewHref } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

function readEventReason(event: RevisionEvent): string | null {
  return typeof event.payload.reason === "string" && event.payload.reason !== "" ? event.payload.reason : null;
}

interface ActivityListProps {
  documentId: number;
  revisionId: number;
  events: readonly RevisionEvent[];
}

export function ActivityList({ documentId, revisionId, events }: ActivityListProps) {
  const t = useT();
  const today = useKstToday();
  return (
    <ol className="flex flex-col">
      {events.map((event, index) => {
        const [icon, tone] = pickEventLook(event.kind);
        const key = `history.event.${event.kind}`;
        const reason = readEventReason(event);
        const { text, thread } = describeEvent(event, t);
        const isLast = index === events.length - 1;
        return (
          <li key={`${index}-${event.kind}-${event.at}`} data-testid={`history-event-${index}`} className="reveal-row relative grid grid-cols-[1.625rem_minmax(0,1fr)_auto] items-start gap-x-3 pb-3 text-sm last:pb-0">
            {isLast ? null : <span aria-hidden="true" className="absolute top-7.5 bottom-1 left-[0.8125rem] w-px bg-line-2" />}
            <IconTile name={icon} tone={tone} size="sm" />
            <span className="flex min-w-0 flex-wrap items-baseline gap-x-2 pt-0.5">
              <span className="font-medium">
                {key in MESSAGES.en ? t(key) : event.kind /* 서버가 먼저 올라가 새 이름이 생긴 때는 이름 그대로 */}
                {text ? ` · ${text}` : null}
              </span>
              <span className="text-xs text-ink-3">{event.actor_name || event.actor}</span>
              {thread ? (
                <Link href={buildReviewHref(documentId, revisionId, thread.lang, thread.id)} data-testid={`history-event-comment-${index}`} className="reveal text-xs text-accent hover:underline">
                  {t("history.event.show-comment")}
                </Link>
              ) : null}
              {reason ? <span className="basis-full text-xs text-ink-2">{t("history.event.reason", { reason })}</span> : null}
            </span>
            <time dateTime={event.at} title={formatDateTime(event.at)} className="pt-1 text-xs whitespace-nowrap text-ink-3 tabular-nums">
              {describeListTime(event.at, today, t)}
            </time>
          </li>
        );
      })}
    </ol>
  );
}
