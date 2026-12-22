// 의견 · 고침 제안 쓰기 — 고른 글, 제안이면 고른 글이 채워진 칸 + 까닭(선택), 아니면 의견 칸. 글은 부르는 쪽이 든다(다시 읽어도 쓰던 글이 남게). 내 글 고치기도 이것으로 그린다 — 그 사이 고칠 수 없게 됐으면 읽기 전용으로 남겨 복사하게 한다.
"use client";

import type { ChangeEvent, FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import { canSubmitDraft, MAX_MESSAGE_LENGTH, toSingleLine } from "@/lib/review-model";

import { UnsentNote } from "./unsent-note";

const FIELD_CLASS =
  "w-full field-sizing-content max-h-60 min-h-9 rounded-md border border-line-2 bg-surface px-2 py-1.5 text-sm [overflow-wrap:anywhere]";

interface ThreadComposerProps {
  kind: "comment" | "suggestion";
  title?: string; // 없으면 이름표 줄이 없다(내 글 고치기)
  quote: string; // 고른 글 — ""면 문서 전체 의견 · 답글 고치기
  body: string;
  suggestion: string; // 고침 제안일 때만 쓴다
  submitLabel: string;
  isBusy: boolean;
  error: string | null;
  lockedReason?: string | null; // 있으면 보낼 수 없다 — 칸은 읽기 전용, 보내기 자리에 까닭 · 복사 · 버리기(onCancel)
  onChange: (value: { body: string; suggestion: string }) => void;
  onSubmit: () => void;
  onCancel: () => void;
  testId?: string; // 카드 안에서 고칠 때는 새 의견 쓰기와 겹치지 않게 따로
}

export function ThreadComposer({
  kind,
  title,
  quote,
  body,
  suggestion,
  submitLabel,
  isBusy,
  error,
  lockedReason = null,
  onChange,
  onSubmit,
  onCancel,
  testId = "review-compose",
}: ThreadComposerProps) {
  const t = useT();
  const isSuggestion = kind === "suggestion";
  const isLocked = lockedReason !== null;
  const canSubmit = !isLocked && canSubmitDraft(kind, quote, body, suggestion);
  let hint: string | null = null;
  if (isLocked) hint = null;
  else if (isSuggestion && suggestion.trim() === "") hint = t("review.compose.delete-hint");
  else if (isSuggestion && !canSubmit) hint = t("review.compose.unchanged");

  // Enter와 붙여넣은 줄바꿈은 빈칸으로. 바꾼 값을 칸에 먼저 써야 React가 다시 쓰지 않아 커서가 글 끝으로 튀지 않는다
  function handleSuggestion(event: ChangeEvent<HTMLTextAreaElement>) {
    const area = event.currentTarget;
    const next = toSingleLine(area.value);
    if (next !== area.value) {
      const caret = area.selectionStart;
      area.value = next;
      area.setSelectionRange(caret, caret);
    }
    onChange({ body, suggestion: next });
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (canSubmit && !isBusy) onSubmit();
  }

  return (
    <form data-testid={testId} aria-busy={isBusy} onSubmit={handleSubmit} className="flex flex-col gap-2">
      {title ? <p className="text-sm font-semibold">{title}</p> : null}
      {quote ? (
        <p data-testid={`${testId}-quote`} className="max-h-32 overflow-auto border-l-2 border-line-2 pl-2 text-xs whitespace-pre-wrap text-ink-3 [overflow-wrap:anywhere]">
          {quote}
        </p>
      ) : null}
      {isSuggestion ? (
        <textarea
          data-testid={`${testId}-suggestion`}
          autoFocus
          aria-label={t("review.compose.replacement")}
          value={suggestion}
          maxLength={MAX_MESSAGE_LENGTH}
          rows={2}
          readOnly={isBusy || isLocked} // disabled면 포커스를 잃어, 실패한 뒤 이어 쓰려면 다시 눌러야 한다
          onChange={handleSuggestion}
          className={FIELD_CLASS}
        />
      ) : null}
      {hint ? <p className="text-xs text-ink-3">{hint}</p> : null}
      <textarea
        data-testid={`${testId}-body`}
        autoFocus={!isSuggestion}
        aria-label={t(isSuggestion ? "review.compose.reason" : "review.compose.body")}
        placeholder={t(isSuggestion ? "review.compose.reason" : "review.compose.placeholder")}
        value={body}
        maxLength={MAX_MESSAGE_LENGTH}
        rows={2}
        readOnly={isBusy || isLocked}
        onChange={(event) => onChange({ body: event.target.value, suggestion })}
        className={FIELD_CLASS}
      />
      {error ? (
        <p data-testid={`${testId}-error`} role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : null}
      {isLocked ? (
        <UnsentNote testId={`${testId}-locked`} reason={lockedReason} text={(isSuggestion ? [suggestion, body] : [body]).filter(Boolean).join("\n")} onDiscard={onCancel} />
      ) : (
        <div className="flex flex-wrap gap-1.5">
          <Button type="submit" variant="primary" size="sm" data-testid={`${testId}-submit`} disabled={!canSubmit || isBusy}>
            {submitLabel}
          </Button>
          <Button size="sm" data-testid={`${testId}-cancel`} disabled={isBusy} onClick={onCancel}>
            {t("common.cancel")}
          </Button>
        </div>
      )}
    </form>
  );
}
