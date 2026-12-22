// 차수 창 — 검토를 부탁하거나(새 차수) 지금 차수를 고친다: 검토자 · 마감일 · 메일에 넣을 글. 초안으로 두었다가 보낼 수 있고, 이미 연 차수는 저장만 한다(U6).
// 무엇이 모자란지는 서버가 거절로 알린다(판정 사본을 두지 않는다). 메일이 꺼진 서버에서는 검토 화면 링크를 보여 직접 알리게 한다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { createRound, sendRound, updateRound, type CreateRoundInput, type RoundView } from "@/lib/api-review";
import { copyText } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";
import { buildReviewHref } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";
import { useLeaveWarning } from "@/lib/use-leave-warning";

import { ReviewerPicker } from "./reviewer-picker";

const MAX_MAIL_LENGTH = 2000; // 글자 — 서버 한도(검토 계약)

type RoundFields = Omit<CreateRoundInput, "send">;

interface RoundDialogProps {
  documentId: number;
  revisionId: number;
  round: RoundView | null; // 고칠 차수(초안 · 열림) — null이면 새로 연다
  nextNo: number; // 새 차수의 번호 — 제목에만 쓴다(번호는 서버가 정한다)
  isMailOn: boolean;
  reviewUrl: string | null;
  onChanged: (round: RoundView) => void; // 서버에 남은 차수 — 초안을 고친 뒤 보내기가 거절되어도 먼저 부른다
  onRefused: () => void; // 남이 먼저 열거나 닫았을 수 있다 — 차수를 다시 읽는다
  onClose: () => void;
}

export function RoundDialog({ documentId, revisionId, round, nextNo, isMailOn, reviewUrl, onChanged, onRefused, onClose }: RoundDialogProps) {
  const t = useT();
  const today = useKstToday();
  const [reviewers, setReviewers] = useState(() => round?.reviewers.map(({ person }) => person) ?? []);
  const [dueOn, setDueOn] = useState(round?.due_on ?? "");
  const [message, setMessage] = useState(() => round?.message ?? t("review.mail-message-default"));
  const [isBusy, setIsBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [isAsking, setIsAsking] = useState(false); // 적은 것을 둔 채 닫으려 했다
  const [copyResult, setCopyResult] = useState<"copied" | "failed" | null>(null);

  const fields: RoundFields = { reviewers: reviewers.map((person) => person.login_id), due_on: dueOn || null, message };
  const [savedFields, setSavedFields] = useState(() => JSON.stringify(fields)); // 연 때(또는 초안으로 남은 때)의 것 — 다르면 닫기 전에 묻는다
  const isDirty = JSON.stringify(fields) !== savedFields;
  useLeaveWarning(isDirty);
  const isOpenRound = round?.state === "open";
  const link = reviewUrl ?? `${window.location.origin}${buildReviewHref(documentId, revisionId)}`; // 서버가 바깥 주소를 모르면 지금 보는 주소로

  // 초안은 고친 것을 먼저 남기고 보낸다 — 보내기가 거절되어도(마감일이 없음 등) 적은 것이 초안에 있다
  async function saveRound(isSending: boolean): Promise<RoundView> {
    if (!round) return createRound(revisionId, { ...fields, send: isSending });
    const updated = await updateRound(round.id, fields);
    if (!isSending) return updated;
    onChanged(updated);
    setSavedFields(JSON.stringify(fields));
    return sendRound(round.id);
  }

  async function submit(isSending: boolean) {
    setIsBusy(true);
    setError(null);
    try {
      onChanged(await saveRound(isSending));
      onClose();
    } catch (caught) {
      setError(caught);
      setIsBusy(false);
      onRefused();
    }
  }

  // 한 번만 묻는다 — 물은 뒤 또 닫으려 하면 닫는다(브라우저도 두 번째 Escape는 막지 못하게 한다)
  function handleClose() {
    if (!isAsking && isDirty) setIsAsking(true);
    else onClose();
  }

  async function handleCopy() {
    setCopyResult((await copyText(link)) ? "copied" : "failed");
  }

  const footer = isAsking ? (
    <>
      <p data-testid="round-unsaved" role="alert" className="mr-auto self-center text-sm">
        {t("review.unsaved")}
      </p>
      <Button data-testid="round-stay" autoFocus onClick={() => setIsAsking(false)}>
        {t("review.unsaved-stay")}
      </Button>
      <Button data-testid="round-leave" onClick={onClose}>
        {t("review.unsaved-leave")}
      </Button>
    </>
  ) : (
    <>
      <Button data-testid="round-cancel" onClick={handleClose}>
        {t("common.cancel")}
      </Button>
      {isOpenRound ? null : (
        <Button data-testid="round-save-draft" disabled={isBusy} onClick={() => void submit(false)}>
          {t("review.save-draft")}
        </Button>
      )}
      <Button variant="primary" data-testid="round-submit" disabled={isBusy} aria-busy={isBusy} onClick={() => void submit(!isOpenRound)}>
        {t(isOpenRound ? "review.round-save" : "review.round-send")}
      </Button>
    </>
  );

  return (
    <Modal title={round ? t("review.round", { no: round.no }) : t("review.ask-no", { no: nextNo })} onClose={handleClose} testId="round-dialog" footer={footer}>
      <div className="flex flex-col gap-3.5 text-sm">
        <div role="group" aria-label={t("review.reviewers")} className="flex flex-col gap-1">
          <span className="font-medium">{t("review.reviewers")}</span>
          <ReviewerPicker reviewers={reviewers} onChange={setReviewers} />
        </div>
        <label className="flex flex-col gap-1">
          <span className="font-medium">{t("review.due-date")}</span>
          <input
            type="date"
            data-testid="round-due"
            value={dueOn}
            min={today}
            onChange={(event) => setDueOn(event.target.value)}
            className="h-8 self-start rounded-md border border-line-2 bg-surface px-2"
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-medium">{t("review.mail-message")}</span>
          <textarea
            data-testid="round-message"
            value={message}
            maxLength={MAX_MAIL_LENGTH}
            rows={3}
            onChange={(event) => setMessage(event.target.value)}
            className="field-sizing-content max-h-60 min-h-20 w-full rounded-md border border-line-2 bg-surface px-2 py-1.5 [overflow-wrap:anywhere]"
          />
        </label>
        {isMailOn ? null : (
          <div data-testid="round-mail-off" className="flex flex-col items-start gap-1.5 border-l-2 border-warn bg-sunken px-3 py-2">
            <p>{t("review.mail-off")}</p>
            <p className="font-mono text-xs [overflow-wrap:anywhere] select-all">{link}</p>
            <span className="flex flex-wrap items-center gap-2">
              <Button size="sm" data-testid="round-copy-link" onClick={() => void handleCopy()}>
                {t("review.copy-link")}
              </Button>
              {copyResult ? (
                <span data-testid="round-copy-link-result" role="status" className="text-xs text-ink-3">
                  {t(copyResult === "copied" ? "review.link-copied" : "review.link-copy-failed")}
                </span>
              ) : null}
            </span>
          </div>
        )}
        {error ? (
          <p data-testid="round-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
