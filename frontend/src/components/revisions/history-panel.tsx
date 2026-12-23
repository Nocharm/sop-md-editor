// 기록 칸 — 이 원문의 저장 기록(지금과 비교 · 작성자만 되돌리기 — 줄에 올렸을 때)과 판의 활동(activity-list).
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton, IconLink } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { listSnapshots, restoreSnapshot, type DocLang, type Snapshot } from "@/lib/api-documents";
import { listEvents } from "@/lib/api-revisions";
import { buildCompareHref } from "@/lib/compare-model";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { MESSAGES } from "@/lib/i18n-messages";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useKstToday } from "@/lib/use-kst-today";

import { ActivityList } from "./activity-list";

export type RestorePreparation = { ok: true; version: number } | { ok: false; failure: unknown };

interface HistoryPanelProps {
  documentId: number;
  revisionId: number;
  lang: DocLang;
  canRestore: boolean; // 서버 판정(SourceView.can_write) — 작성자의 초안만
  prepareRestore: () => Promise<RestorePreparation>; // 친 글을 먼저 저장하고 서버가 지금 가진 version을 돌려준다
  onRestored: () => void;
  refreshKey: string; // 바뀌면 목록을 다시 읽는다(저장 · 상태 바뀜 뒤)
  previous?: { rev: string | null; href: string } | null; // 바로 앞 판과의 비교 — 앞 판이 없으면 없다
}

export function HistoryPanel({ documentId, revisionId, lang, canRestore, prepareRestore, onRestored, refreshKey, previous = null }: HistoryPanelProps) {
  const t = useT();
  const today = useKstToday();
  const snapshots = useApiResource(`snapshots-${revisionId}-${lang}-${refreshKey}`, () => listSnapshots(revisionId, lang));
  const events = useApiResource(`events-${revisionId}-${refreshKey}`, () => listEvents(revisionId));
  const [target, setTarget] = useState<Snapshot | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);

  function closeDialog() {
    setTarget(null);
    setError(null);
  }

  async function handleRestore() {
    if (!target) return;
    setIsBusy(true);
    setError(null);
    try {
      const prepared = await prepareRestore();
      if (!prepared.ok) {
        setError(prepared.failure);
        return;
      }
      await restoreSnapshot(revisionId, lang, { snapshot_id: target.id, base_version: prepared.version });
      setTarget(null);
      onRestored();
    } catch (caught) {
      setError(caught);
    } finally {
      setIsBusy(false);
    }
  }

  function describeReason(reason: string): string {
    const key = `history.reason.${reason}`;
    return key in MESSAGES.en ? t(key) : reason; // 서버가 먼저 올라가 새 이름이 생긴 때는 이름 그대로
  }

  return (
    <section data-testid="history-panel" aria-label={t("history.title")} className="grid gap-x-8 gap-y-4 rounded-md border border-line bg-surface px-5 py-3.5 text-sm lg:grid-cols-2">
      <div>
        <h2 className="mb-2 flex h-6 items-center justify-between gap-2 text-base font-semibold">
          {t("history.snapshots")}
          {previous ? (
            <Link href={previous.href} data-testid="history-compare-previous" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
              <Icon name="compare" className="size-3.5" />
              {t("compare.previous", { rev: previous.rev ?? "-" })}
            </Link>
          ) : null}
        </h2>
        {snapshots.isLoading ? <p className="text-ink-3">{t("history.loading")}</p> : null}
        {snapshots.error ? <p className="text-danger">{describeApiError(snapshots.error, t)}</p> : null}
        {snapshots.data?.length === 0 ? <p className="text-ink-3">{t("history.empty")}</p> : null}
        <ul className="-mx-2 max-h-[34vh] overflow-auto">
          {snapshots.data?.map((snapshot) => (
            <li key={snapshot.id} data-testid={`history-snapshot-${snapshot.id}`} className="reveal-row flex min-h-9 items-center gap-x-2.5 rounded-md px-2 hover:bg-hover/60">
              <Tag className="tabular-nums">{t("history.version", { version: snapshot.version })}</Tag>
              <span className="min-w-0 truncate font-medium">{describeReason(snapshot.reason)}</span>
              <span className="min-w-0 truncate text-xs text-ink-3">{snapshot.saved_by_name || snapshot.saved_by}</span>
              <time dateTime={snapshot.saved_at} title={formatDateTime(snapshot.saved_at)} className="ml-auto text-xs whitespace-nowrap text-ink-3 tabular-nums">
                {describeListTime(snapshot.saved_at, today, t)}
              </time>
              <span className="reveal flex items-center">
                <IconLink icon="compare" size="sm" tipSide="left" label={t("history.compare")} href={buildCompareHref(documentId, lang, `snap-${snapshot.id}`, `rev-${revisionId}`)} data-testid={`history-compare-${snapshot.id}`} />
                {canRestore ? <IconButton icon="undo" tipSide="left" label={t("history.restore")} data-testid={`history-restore-${snapshot.id}`} onClick={() => setTarget(snapshot)} /> : null}
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h2 className="mb-2 flex h-6 items-center text-base font-semibold">{t("history.events")}</h2>
        {events.isLoading ? <p className="text-ink-3">{t("history.loading")}</p> : null}
        {events.error ? <p className="text-danger">{describeApiError(events.error, t)}</p> : null}
        {events.data?.length === 0 ? <p className="text-ink-3">{t("history.empty")}</p> : null}
        {events.data ? (
          <div className="max-h-[34vh] overflow-auto">
            <ActivityList documentId={documentId} revisionId={revisionId} events={events.data} />
          </div>
        ) : null}
      </div>
      {target ? (
        <Modal
          title={t("history.restore.title")}
          onClose={closeDialog}
          testId="history-restore-dialog"
          footer={
            <>
              <Button data-testid="history-restore-cancel" onClick={closeDialog}>
                {t("common.cancel")}
              </Button>
              <Button variant="primary" data-testid="history-restore-confirm" disabled={isBusy} onClick={handleRestore}>
                {t("history.restore.confirm")}
              </Button>
            </>
          }
        >
          <p className="text-sm">{t("history.restore.body", { version: target.version })}</p>
          {error ? (
            <p data-testid="history-restore-error" role="alert" className="mt-2 text-sm text-danger">
              {t("history.restore.failed", { reason: describeApiError(error, t) })}
            </p>
          ) : null}
        </Modal>
      ) : null}
    </section>
  );
}
