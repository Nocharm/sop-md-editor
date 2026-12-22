// 발행 표시 창 — 승인일 · 시행일. 날짜 순서 판정(422 dates_order)은 서버가 하고 까닭을 그대로 보인다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { publishRevision } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";
import { isAnswerLost } from "@/lib/review-errors";

interface PublishDialogProps {
  revisionId: number;
  onDone: () => void;
  onAnswerLost: () => void; // 이미 발행됐을 수 있다 — 판을 다시 읽는다(됐으면 이 창도 거둬진다)
  onClose: () => void;
}

export function PublishDialog({ revisionId, onDone, onAnswerLost, onClose }: PublishDialogProps) {
  const t = useT();
  const [approvedOn, setApprovedOn] = useState("");
  const [effectiveOn, setEffectiveOn] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleConfirm() {
    setIsBusy(true);
    setError(null);
    try {
      await publishRevision(revisionId, { approved_on: approvedOn, effective_on: effectiveOn });
      onDone();
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      if (isAnswerLost(caught)) onAnswerLost();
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
      <div className="flex flex-col gap-3 text-sm">
        <p className="text-ink-2">{t("publish.intro")}</p>
        <label className="flex flex-col gap-1">
          {t("publish.approved-on")}
          <input
            type="date"
            data-testid="publish-approved-on"
            value={approvedOn}
            onChange={(event) => setApprovedOn(event.target.value)}
            className="h-8 rounded-md border border-line-2 bg-surface px-2"
          />
        </label>
        <label className="flex flex-col gap-1">
          {t("publish.effective-on")}
          <input
            type="date"
            data-testid="publish-effective-on"
            value={effectiveOn}
            onChange={(event) => setEffectiveOn(event.target.value)}
            className="h-8 rounded-md border border-line-2 bg-surface px-2"
          />
        </label>
        {error ? (
          <p data-testid="publish-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
