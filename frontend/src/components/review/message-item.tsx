// 의견의 글 하나 — 답글이면 이름 · 때와 함께, 의견의 첫 글이면 글만(이름은 카드 머리에). 자기 글이면(서버 actions) 고치기 · 지우기.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { ThreadMessage, ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { formatThreadTime, toSingleLine, type ThreadRequest } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

import { ThreadComposer } from "./thread-composer";

const LINK_CLASS = "rounded-sm text-xs text-ink-3 hover:text-ink hover:underline disabled:opacity-50";

interface MessageItemProps {
  thread: ThreadView;
  message: ThreadMessage;
  isFirst: boolean; // 의견 · 고침 제안의 첫 글 — 제안이면 고칠 때 제안 글도 함께, 지우면 의견째 사라진다
  isFolded: boolean; // 고르지 않은 카드 — 긴 글은 몇 줄만
  isBusy: boolean;
  onRequest: (request: ThreadRequest) => Promise<boolean>; // 됐으면 참
}

export function MessageItem({ thread, message, isFirst, isFolded, isBusy, onRequest }: MessageItemProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const [edit, setEdit] = useState<{ body: string; suggestion: string } | null>(null);
  const [isConfirming, setIsConfirming] = useState(false);
  const isSuggestion = isFirst && thread.kind === "suggestion";

  async function handleSave() {
    if (!edit) return;
    const isSaved = await onRequest({
      type: "edit",
      messageId: message.id,
      body: edit.body.trim(),
      suggestionText: isSuggestion ? edit.suggestion.trim() : null,
    });
    if (isSaved) setEdit(null);
  }

  if (edit) {
    return (
      <ThreadComposer
        kind={isSuggestion ? "suggestion" : "comment"}
        quote={isSuggestion ? thread.quote : ""}
        body={edit.body}
        suggestion={edit.suggestion}
        submitLabel={t("review.compose.save")}
        isBusy={isBusy}
        error={null} // 까닭은 카드가 아래에 보인다
        onChange={setEdit}
        onSubmit={handleSave}
        onCancel={() => setEdit(null)}
        testId={`review-message-form-${message.id}`}
      />
    );
  }

  return (
    <div data-testid={`review-message-${message.id}`} className={isFirst ? "flex flex-col gap-1" : "flex flex-col gap-0.5 rounded-md bg-sunken px-2 py-1.5"}>
      {isFirst ? null : (
        <p className="flex flex-wrap items-baseline gap-x-1.5 text-xs text-ink-3">
          <span className="font-medium text-ink [overflow-wrap:anywhere]">{displayPersonNameForLang(message.author, lang)}</span>
          <time dateTime={message.created_at} title={formatDateTime(message.created_at, lang)}>
            {formatThreadTime(message.created_at, lang, today)}
          </time>
        </p>
      )}
      {message.body ? <p className={`text-sm whitespace-pre-wrap [overflow-wrap:anywhere] ${isFolded ? "line-clamp-6" : ""}`}>{message.body}</p> : null}
      {message.edited_at || message.actions.length > 0 ? (
        <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-3">
          {message.edited_at ? <span title={formatDateTime(message.edited_at, lang)}>{t("review.edited")}</span> : null}
          {isConfirming ? (
            <>
              <span>{t(isFirst ? "review.delete-thread-confirm" : "review.delete-confirm")}</span>
              <Button
                size="sm"
                autoFocus
                data-testid={`review-message-delete-confirm-${message.id}`}
                disabled={isBusy}
                onClick={() => {
                  setIsConfirming(false);
                  void onRequest({ type: "delete", messageId: message.id });
                }}
              >
                {t("review.delete")}
              </Button>
              <Button size="sm" variant="ghost" data-testid={`review-message-delete-cancel-${message.id}`} onClick={() => setIsConfirming(false)}>
                {t("common.cancel")}
              </Button>
            </>
          ) : (
            <>
              {message.actions.includes("edit") ? (
                <button
                  type="button"
                  data-testid={`review-message-edit-${message.id}`}
                  disabled={isBusy}
                  onClick={() => setEdit({ body: message.body, suggestion: toSingleLine(thread.suggestion_text ?? "") })}
                  className={LINK_CLASS}
                >
                  {t("review.edit")}
                </button>
              ) : null}
              {message.actions.includes("delete") ? (
                <button type="button" data-testid={`review-message-delete-${message.id}`} disabled={isBusy} onClick={() => setIsConfirming(true)} className={LINK_CLASS}>
                  {t("review.delete")}
                </button>
              ) : null}
            </>
          )}
        </p>
      ) : null}
    </div>
  );
}
