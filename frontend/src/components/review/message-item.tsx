// 의견의 글 하나 — 답글이면 이름 · 때와 함께, 의견의 첫 글이면 글만(이름은 카드 머리에). 자기 글이면(서버 actions) 고치기 · 지우기 단추가 글 오른쪽에(올렸을 때만). 고치던 글은 카드 밖(CardWork)에 있다 — 그 사이 고칠 수 없게 됐어도 칸은 남는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import type { ThreadMessage, ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { formatThreadTime, toSingleLine, type MessageEdit, type ThreadRequest } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

import { ThreadComposer } from "./thread-composer";

interface MessageItemProps {
  thread: ThreadView;
  message: ThreadMessage;
  isFirst: boolean; // 의견 · 고침 제안의 첫 글 — 제안이면 고칠 때 제안 글도 함께, 지우면 의견째 사라진다
  isFolded: boolean; // 고르지 않은 카드 — 긴 글은 몇 줄만
  isBusy: boolean;
  edit: MessageEdit | null; // 이 글을 고치던 것
  isEditBlocked: boolean; // 같은 의견의 다른 글을 고치던 것이 남아 있다 — 새로 열면 그 글을 덮는다
  onEdit: (edit: MessageEdit | null) => void;
  onRequest: (request: ThreadRequest) => void;
}

export function MessageItem({ thread, message, isFirst, isFolded, isBusy, edit, isEditBlocked, onEdit, onRequest }: MessageItemProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const [isConfirming, setIsConfirming] = useState(false);
  const isSuggestion = isFirst && thread.kind === "suggestion";

  if (edit) {
    const { body, suggestion } = edit;
    return (
      <ThreadComposer
        kind={isSuggestion ? "suggestion" : "comment"}
        quote={isSuggestion ? thread.quote : ""}
        body={body}
        suggestion={suggestion}
        submitLabel={t("review.compose.save")}
        isBusy={isBusy}
        error={null} // 까닭은 카드가 아래에 보인다
        lockedReason={message.actions.includes("edit") ? null : t("review.edit-locked")}
        onChange={(value) => onEdit({ messageId: message.id, ...value, isTouched: true })}
        onSubmit={() => onRequest({ type: "edit", messageId: message.id, body: body.trim(), suggestionText: isSuggestion ? suggestion.trim() : null })}
        onCancel={() => onEdit(null)}
        testId={`review-message-form-${message.id}`}
      />
    );
  }

  const canEdit = message.actions.includes("edit");
  const canDelete = message.actions.includes("delete");
  return (
    <div data-testid={`review-message-${message.id}`} className={isFirst ? "flex flex-col gap-1" : "flex flex-col gap-0.5 rounded-md bg-sunken px-2 py-1.5"}>
      <div className="flex items-start gap-1.5">
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          {isFirst ? null : (
            <p className="flex flex-wrap items-baseline gap-x-1.5 text-xs text-ink-3">
              <span className="font-medium text-ink [overflow-wrap:anywhere]">{displayPersonNameForLang(message.author, lang)}</span>
              <time dateTime={message.created_at} title={formatDateTime(message.created_at)}>
                {formatThreadTime(message.created_at, lang, today)}
              </time>
            </p>
          )}
          {message.body ? <p className={`text-sm whitespace-pre-wrap [overflow-wrap:anywhere] ${isFolded ? "line-clamp-6" : ""}`}>{message.body}</p> : null}
          {message.edited_at ? (
            <p title={formatDateTime(message.edited_at)} className="text-xs text-ink-3">
              {t("review.edited")}
            </p>
          ) : null}
        </div>
        {(canEdit || canDelete) && !isConfirming ? (
          <div className="reveal -my-0.5 -mr-1 flex shrink-0">
            {canEdit ? (
              <IconButton
                icon="edit"
                size="xs"
                label={t("review.edit")}
                tipSide="left"
                data-testid={`review-message-edit-${message.id}`}
                disabled={isBusy || isEditBlocked}
                onClick={() => onEdit({ messageId: message.id, body: message.body, suggestion: toSingleLine(thread.suggestion_text ?? ""), isTouched: false })}
              />
            ) : null}
            {canDelete ? <IconButton icon="trash" size="xs" label={t("review.delete")} tipSide="left" data-testid={`review-message-delete-${message.id}`} disabled={isBusy} onClick={() => setIsConfirming(true)} /> : null}
          </div>
        ) : null}
      </div>
      {isConfirming ? (
        <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-2">
          <span>{t(isFirst ? "review.delete-thread-confirm" : "review.delete-confirm")}</span>
          <Button
            size="sm"
            autoFocus
            data-testid={`review-message-delete-confirm-${message.id}`}
            disabled={isBusy}
            onClick={() => {
              setIsConfirming(false);
              onRequest({ type: "delete", messageId: message.id });
            }}
          >
            {t("review.delete")}
          </Button>
          <Button size="sm" variant="ghost" data-testid={`review-message-delete-cancel-${message.id}`} onClick={() => setIsConfirming(false)}>
            {t("common.cancel")}
          </Button>
        </p>
      ) : null}
    </div>
  );
}
