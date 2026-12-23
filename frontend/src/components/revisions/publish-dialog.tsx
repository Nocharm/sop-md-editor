// 발행 표시 창 — 승인일 · 시행일. EQUIS가 이 판을 알면 그 날짜로 채워 두고(사람이 고칠 수 있다), 아직 승인 전이거나 모르면 그렇게 적는다. 날짜 순서 판정(422 dates_order)은 서버가 하고 까닭을 그대로 보인다.
"use client";

import { useState } from "react";

import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import type { RevisionDetail } from "@/lib/api-documents";
import { publishRevision } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";

type PublishedRevision = Pick<RevisionDetail, "id" | "rev" | "equis" | "equis_match">;

interface PublishDialogProps {
  revision: PublishedRevision;
  onDone: () => void;
  onFailed: (error: unknown) => void; // 부르는 쪽이 판을 다시 읽을지 본다 — 이미 발행됐으면 이 창도 거둬진다
  onClose: () => void;
}

/** EQUIS가 이 판에 대해 아는 것 — 조회가 꺼졌으면 없다 */
function EquisNote({ revision }: { revision: PublishedRevision }) {
  const t = useT();
  const { equis, equis_match: match } = revision;
  if (!equis) return <p className="text-ink-2">{t("publish.intro")}</p>;
  const isApproved = match?.state === "current";
  const detail = match ? `${equis.number} · ${match.version} ${match.status}` : equis.number;
  const key = isApproved ? "publish.equis-approved" : match ? "publish.equis-waiting" : "publish.equis-none";
  return (
    <div
      data-testid="publish-equis"
      data-state={match?.state ?? "none"}
      className={`grid grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-3 rounded-md border px-3.5 py-3 ${isApproved ? "border-status-published-line bg-status-published-bg text-status-published-ink" : "border-line-2 bg-sunken text-ink-2"}`}
    >
      <Icon name={isApproved ? "check" : "clock"} />
      <span>
        <b className="block font-semibold">{t(key, { rev: revision.rev ?? "-" })}</b>
        <span className="tabular-nums">{detail}</span>
        {isApproved ? null : <span className="block text-xs text-ink-3" title={t("equis.delay.why")}>{t("equis.delay")}</span>}
      </span>
      {equis.url ? (
        <a href={equis.url} target="_blank" rel="noreferrer" data-testid="publish-equis-open" className={buttonClass("secondary", "sm")}>
          <Icon name="external" className="size-3.5" />
          {t("equis.open-app")}
        </a>
      ) : null}
    </div>
  );
}

export function PublishDialog({ revision, onDone, onFailed, onClose }: PublishDialogProps) {
  const t = useT();
  const match = revision.equis_match;
  const [approvedOn, setApprovedOn] = useState(match?.approved_on ?? "");
  const [effectiveOn, setEffectiveOn] = useState(match?.effective_on ?? "");
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);
  const isFilled = Boolean(match?.approved_on || match?.effective_on);

  async function handleConfirm() {
    setIsBusy(true);
    setError(null);
    try {
      await publishRevision(revision.id, { approved_on: approvedOn, effective_on: effectiveOn });
      onDone();
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      onFailed(caught);
    }
  }

  return (
    <Modal
      title={t("publish.title")}
      onClose={onClose}
      testId="publish-dialog"
      footer={
        <>
          <Button data-testid="publish-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" data-testid="publish-confirm" disabled={!approvedOn || !effectiveOn || isBusy} onClick={handleConfirm}>
            {t("publish.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4 text-sm">
        <EquisNote revision={revision} />
        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1.5 text-ink-2">
            {t("publish.approved-on")}
            <input
              type="date"
              data-testid="publish-approved-on"
              value={approvedOn}
              onChange={(event) => setApprovedOn(event.target.value)}
              className="h-9 rounded-md border border-line-2 bg-surface px-2.5 text-ink"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-ink-2">
            {t("publish.effective-on")}
            <input
              type="date"
              data-testid="publish-effective-on"
              value={effectiveOn}
              onChange={(event) => setEffectiveOn(event.target.value)}
              className="h-9 rounded-md border border-line-2 bg-surface px-2.5 text-ink"
            />
          </label>
        </div>
        <p className="text-xs text-ink-3">{t(isFilled ? "publish.filled" : "publish.by-hand")}</p>
        {error ? (
          <p data-testid="publish-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
