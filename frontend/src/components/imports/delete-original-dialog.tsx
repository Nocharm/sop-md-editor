// 원래 Word 지우기 창(D67) — 발행하면 저절로 지워지는 대외비 파일을 작성자 · 관리자가 먼저 지운다. 되돌릴 수 없어 한 번 묻는다. 확인 목록은 남아 대조는 끝낼 수 있다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { ApiError, describeApiError } from "@/lib/api";
import { deleteOriginalFile } from "@/lib/api-original";
import { useT } from "@/lib/i18n";
import { isAnswerLost } from "@/lib/review-errors";

interface DeleteOriginalDialogProps {
  importId: number;
  isAwaitingCheck: boolean;
  onChanged: () => void; // 지웠거나, 이미 지워졌을 수 있다 — 판을 다시 읽는다. 지워졌으면 부르는 쪽이 이 창을 거둔다
  onClose: () => void;
}

export function DeleteOriginalDialog({ importId, isAwaitingCheck, onChanged, onClose }: DeleteOriginalDialogProps) {
  const t = useT();
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleConfirm() {
    setIsBusy(true);
    setError(null);
    try {
      await deleteOriginalFile(importId);
      onClose();
      onChanged();
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      if (isAnswerLost(caught) || (caught instanceof ApiError && caught.code !== null)) onChanged();
    }
  }

  return (
    <Modal
      title={t("imports.original.delete.title")}
      onClose={onClose}
      testId="original-delete-dialog"
      footer={
        <>
          <Button data-testid="original-delete-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" data-testid="original-delete-confirm" disabled={isBusy} aria-busy={isBusy} onClick={() => void handleConfirm()}>
            {t("imports.original.delete.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2 text-sm">
        <p>{t("imports.original.delete.body")}</p>
        {isAwaitingCheck ? <p className="text-ink-2">{t("imports.original.delete.check-stays")}</p> : null}
        {error ? (
          <p data-testid="original-delete-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
