// 기록 칸 — 이 원문의 저장 기록(지금과 비교 · 작성자만 되돌리기)과 판의 사건 목록(만듦 · 얼림 · 얼림 풀기 사유 · 발행 · 검토 차수 · 제안 받기 …). 검토 사건은 그 의견으로 가는 고리와 함께.
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { listSnapshots, restoreSnapshot, type DocLang, type Snapshot } from "@/lib/api-documents";
import { listEvents, type RevisionEvent } from "@/lib/api-revisions";
import { buildCompareHref } from "@/lib/compare-model";
import { formatDateTime } from "@/lib/documents-model";
import { describeEvent } from "@/lib/history-model";
import { MESSAGES } from "@/lib/i18n-messages";
import { useT } from "@/lib/i18n";
import { buildReviewHref } from "@/lib/review-model";
import { useApiResource } from "@/lib/use-api-resource";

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

function readEventReason(event: RevisionEvent): string | null {
  return typeof event.payload.reason === "string" && event.payload.reason !== "" ? event.payload.reason : null;
}

export function HistoryPanel({ documentId, revisionId, lang, canRestore, prepareRestore, onRestored, refreshKey, previous = null }: HistoryPanelProps) {
  const t = useT();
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

  function labelOf(prefix: string, name: string): string {
    const key = `${prefix}.${name}`;
    return key in MESSAGES.en ? t(key) : name; // 서버가 먼저 올라가 새 이름이 생긴 때는 이름 그대로
  }

  return (
    <section data-testid="history-panel" aria-label={t("history.title")} className="grid gap-4 rounded-md border border-line bg-surface p-3 text-sm lg:grid-cols-2">
      <div>
        <h2 className="mb-1 flex flex-wrap items-baseline justify-between gap-2 font-semibold">
          {t("history.snapshots")}
          {previous ? (
            <Link href={previous.href} data-testid="history-compare-previous" className="font-normal text-accent hover:underline">
              {t("compare.previous", { rev: previous.rev ?? "—" })}
            </Link>
          ) : null}
        </h2>
        {snapshots.isLoading ? <p className="text-ink-3">{t("history.loading")}</p> : null}
        {snapshots.error ? <p className="text-danger">{describeApiError(snapshots.error, t)}</p> : null}
        {snapshots.data?.length === 0 ? <p className="text-ink-3">{t("history.empty")}</p> : null}
        <ul className="max-h-[30vh] overflow-auto">
          {snapshots.data?.map((snapshot) => (
            <li key={snapshot.id} data-testid={`history-snapshot-${snapshot.id}`} className="flex flex-wrap items-baseline gap-2 border-b border-line py-1 last:border-b-0">
              <span className="font-mono text-xs text-ink-3">{t("history.version", { version: snapshot.version })}</span>
              <span>{labelOf("history.reason", snapshot.reason)}</span>
              <span className="text-xs text-ink-3">
                {snapshot.saved_by_name || snapshot.saved_by} · {formatDateTime(snapshot.saved_at)}
              </span>
              <span className="flex-1" />
              <Link
                href={buildCompareHref(documentId, lang, `snap-${snapshot.id}`, `rev-${revisionId}`)}
                data-testid={`history-compare-${snapshot.id}`}
                className="text-accent hover:underline"
              >
                {t("history.compare")}
              </Link>
              {canRestore ? (
                <button type="button" data-testid={`history-restore-${snapshot.id}`} onClick={() => setTarget(snapshot)} className="text-accent hover:underline">
                  {t("history.restore")}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h2 className="mb-1 font-semibold">{t("history.events")}</h2>
        {events.isLoading ? <p className="text-ink-3">{t("history.loading")}</p> : null}
        {events.error ? <p className="text-danger">{describeApiError(events.error, t)}</p> : null}
        {events.data?.length === 0 ? <p className="text-ink-3">{t("history.empty")}</p> : null}
        <ul className="max-h-[30vh] overflow-auto">
          {events.data?.map((event, index) => {
            const reason = readEventReason(event);
            const { text, thread } = describeEvent(event, t);
            return (
              <li key={`${index}-${event.kind}-${event.at}`} data-testid={`history-event-${index}`} className="border-b border-line py-1 last:border-b-0">
                <span>
                  {labelOf("history.event", event.kind)}
                  {text ? ` · ${text}` : null}
                </span>
                <span className="ml-2 text-xs text-ink-3">
                  {event.actor_name || event.actor} · {formatDateTime(event.at)}
                </span>
                {thread ? (
                  <Link
                    href={buildReviewHref(documentId, revisionId, thread.lang, thread.id)}
                    data-testid={`history-event-comment-${index}`}
                    className="ml-2 text-xs text-accent hover:underline"
                  >
                    {t("history.event.show-comment")}
                  </Link>
                ) : null}
                {reason ? <p className="text-xs text-ink-2">{t("history.event.reason", { reason })}</p> : null}
              </li>
            );
          })}
        </ul>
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
