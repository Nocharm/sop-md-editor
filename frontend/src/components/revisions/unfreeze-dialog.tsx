// 얼림 풀기 창 — 사유(1~500자)를 적어야 풀린다. 사유는 사건 기록에 남는다. 거절은 서버가 하고 까닭을 그대로 보인다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { unfreezeRevision } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";
import { isAnswerLost } from "@/lib/review-errors";

const MAX_REASON_LENGTH = 500; // backend MAX_REASON_CHARS

interface UnfreezeDialogProps {
  revisionId: number;
  onDone: () => void;
  onAnswerLost: () => void; // 이미 풀렸을 수 있다 — 판을 다시 읽는다(풀렸으면 이 창도 거둬진다). 아니면 쓴 사유가 그대로 남는다
  onClose: () => void;
}

export function UnfreezeDialog({ revisionId, onDone, onAnswerLost, onClose }: UnfreezeDialogProps) {
  const t = useT();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);
  const trimmed = reason.trim();

  async function handleConfirm() {
    setIsBusy(true);
    setError(null);
    try {
      await unfreezeRevision(revisionId, trimmed);
      onDone();
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      if (isAnswerLost(caught)) onAnswerLost();
    }
  }

  return (
    <Modal
      title={t("unfreeze.title")}
      onClose={onClose}
      testId="unfreeze-dialog"
      footer={
        <>
          <Button data-testid="unfreeze-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" data-testid="unfreeze-confirm" disabled={trimmed === "" || isBusy} onClick={handleConfirm}>
            {t("unfreeze.confirm")}
          </Button>
        </>
      }
    >
      <label className="flex flex-col gap-1 text-sm">
        {t("unfreeze.reason")}
        <textarea
          data-testid="unfreeze-reason"
          value={reason}
          maxLength={MAX_REASON_LENGTH}
          rows={3}
          onChange={(event) => setReason(event.target.value)}
          className="rounded-md border border-line-2 bg-surface px-2 py-1"
        />
      </label>
      {error ? (
        <p data-testid="unfreeze-error" role="alert" className="mt-2 text-sm text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
    </Modal>
  );
}
