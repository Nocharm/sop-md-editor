// 다음 개정을 시작하는 창 — 새 Rev.를 먼저 정한다. 번호를 그대로 이어받으면 같은 Rev.가 둘이 되고, 얼릴 때에야 막힌다. 제안은 서버(next_rev), 앞 판과 같은 번호의 거절도 서버(422 next_rev_same)가 한다.
"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import type { RevisionDetail } from "@/lib/api-documents";
import { openNextRevision } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";

const FORM_ID = "next-revision-form";
const MAX_REV_CHARS = 50; // backend NextRevisionIn

interface NextRevisionDialogProps {
  revision: Pick<RevisionDetail, "document" | "rev" | "next_rev">;
  onOpened: (revisionId: number) => void;
  onFailed: (error: unknown) => void; // 부르는 쪽이 판을 다시 읽을지 본다 — 남이 먼저 열었으면 이 창도 거둬진다
  onClose: () => void;
}

export function NextRevisionDialog({ revision, onOpened, onFailed, onClose }: NextRevisionDialogProps) {
  const t = useT();
  const [rev, setRev] = useState(revision.next_rev ?? "");
  const [error, setError] = useState<unknown>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsBusy(true);
    setError(null);
    try {
      const opened = await openNextRevision(revision.document.id, rev.trim());
      onOpened(opened.id);
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      onFailed(caught);
    }
  }

  return (
    <Modal
      title={t("next-revision.title")}
      onClose={onClose}
      testId="next-revision"
      footer={
        <>
          <Button data-testid="next-revision-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" form={FORM_ID} variant="primary" data-testid="next-revision-confirm" disabled={rev.trim() === "" || isBusy} aria-busy={isBusy}>
            {t("next-revision.confirm")}
          </Button>
        </>
      }
    >
      <form id={FORM_ID} onSubmit={handleSubmit} className="flex flex-col gap-3 text-sm">
        <p className="text-ink-2">{t("next-revision.intro", { rev: revision.rev ?? "-" })}</p>
        <label className="flex flex-col gap-1">
          {t("next-revision.rev")}
          <input
            data-testid="next-revision-rev"
            value={rev}
            maxLength={MAX_REV_CHARS}
            autoComplete="off"
            onChange={(event) => setRev(event.target.value)}
            className="h-8 w-40 rounded-md border border-line-2 bg-surface px-2"
          />
        </label>
        {error ? (
          <p data-testid="next-revision-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null}
      </form>
    </Modal>
  );
}
