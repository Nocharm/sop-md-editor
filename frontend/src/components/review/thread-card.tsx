// 의견 카드 하나 — 누가 · 언제, 고른 글(제안은 지움 · 더함 꼴, 따라 고칠 것은 다른 언어에서 받은 고침), 글들과 답글, 낡음 까닭, 서버 actions의 단추. API를 부르지 않고 onRequest로 부탁한다 — 검토 화면과 편집 화면이 같이 쓴다.
// 쓰던 답글 · 고치던 글 · 보내는 중은 목록(thread-panel)이 든 work로 받는다. 그 사이 답글을 달 수 없게 됐으면 쓰던 글은 읽기 전용 칸에 남겨 복사하게 한다.
// 카드 아무 데나 누르면 고르고(문서의 그 글로), 답글 칸은 고른 카드에만 편다. 단추를 눌러도 고른다 — "열린 것"만 보일 때 닫은 카드가 바로 사라지지 않고 누가 닫았는지 · 다시 열기가 남는다.
"use client";

import Link from "next/link";
import { useMemo, useRef, useState, type FormEvent, type MouseEvent, type RefObject } from "react";

import { DiffText } from "@/components/diff-text";
import { Button, buttonClass } from "@/components/ui/button";
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import type { ThreadAction, ThreadMessage, ThreadOrigin, ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT, type Translate } from "@/lib/i18n";
import { describeReviewError } from "@/lib/review-errors";
import {
  diffWords,
  displayDepartmentForLang,
  formatThreadTime,
  getTaskKey,
  MAX_MESSAGE_LENGTH,
  NO_WORK,
  readUnsentText,
  toSingleLine,
  type CardWork,
  type ThreadRequest,
} from "@/lib/review-model";
import { isFocusFree } from "@/lib/use-focus-move";
import { useKstToday } from "@/lib/use-kst-today";

import { MessageItem } from "./message-item";
import { UnsentNote } from "./unsent-note";

const NONE: readonly ThreadAction[] = [];
const ACTION_ICONS: Partial<Record<string, IconName>> = { accept: "check", reject: "close", apply: "edit", reopen: "undo", unaccept: "undo" };

/** 카드 머리의 그림 — 열린 것은 무엇인지(의견 · 수정 제안 · 함께 수정할 항목), 닫힌 것은 어떻게 끝났는지 */
function pickLook(thread: ThreadView, taskKey: string | null): { name: IconName; tone: TileTone } {
  if (thread.state === "rejected") return { name: "close", tone: "plain" };
  if (thread.state !== "open") return { name: "check", tone: thread.state === "accepted" || thread.is_applied ? "ok" : "plain" };
  if (taskKey !== null) return { name: taskKey === "review.undo-task" ? "undo" : "compare", tone: "warn" };
  return { name: thread.kind === "suggestion" ? "edit" : "chat", tone: "accent" };
}

interface ThreadCardProps {
  thread: ThreadView;
  isSelected: boolean;
  work: CardWork; // 이 카드에서 하던 일 — 목록이 든다(카드가 내려가도 남게)
  hiddenActions?: readonly ThreadAction[]; // 이 화면에서 하지 않는 일 — 단추를 그리지 않는다
  openHref?: string | null; // 그 일을 하는 화면(편집 화면) — 이 사람이 그 일을 할 수 있을 때만 고리를 보인다
  onSelect: (thread: ThreadView) => void;
  onWork: (change: Partial<CardWork>) => void;
  onRequest: (request: ThreadRequest) => Promise<void>; // 답이 오면 풀린다 — 안 된 까닭은 work.error로 온다
}

interface CardButton {
  name: string; // testid · 문구 — review.action.<name>
  request: ThreadRequest;
}

// 열린 의견의 resolve는 둘로 — "반영함"(원문을 고쳤다, 다른 언어에 따라 고칠 것이 남는다)과 "닫기". 따라 고칠 것은 "반영함" 하나
function listButtons(thread: ThreadView, actions: readonly ThreadAction[], note: string): CardButton[] {
  const buttons: CardButton[] = [];
  if (actions.includes("accept")) buttons.push({ name: "accept", request: { type: "accept" } });
  if (actions.includes("reject")) buttons.push({ name: "reject", request: { type: "reject", body: note } });
  if (actions.includes("resolve")) {
    buttons.push({ name: "apply", request: { type: "resolve", applied: true, body: note } });
    if (thread.kind !== "follow_up") buttons.push({ name: "resolve", request: { type: "resolve", applied: false, body: note } });
  }
  if (actions.includes("reopen")) buttons.push({ name: "reopen", request: { type: "reopen" } });
  if (actions.includes("unaccept")) buttons.push({ name: "unaccept", request: { type: "unaccept" } });
  return buttons;
}

function describeOrigin({ lang: originLang, quote: from, suggestion_text: to, is_undone: isUndone }: ThreadOrigin, t: Translate): string {
  const lang = t(`lang.${originLang}`);
  // null은 "반영함"으로 닫은 의견 — 무엇으로 고쳤는지 모르니 어디서 왔는지만
  if (to === null) return from ? t("review.follow-up.from-comment", { lang, quote: from }) : t("review.follow-up.from-comment-whole", { lang });
  if (to === "") return t(isUndone ? "review.undo-task.deleted" : "review.follow-up.deleted", { lang, from });
  return t(isUndone ? "review.undo-task.replaced" : "review.follow-up.accepted", { lang, from, to });
}

function describeClosing(thread: ThreadView): string {
  if (thread.state === "resolved") return thread.is_applied ? "review.closed.applied" : "review.closed.resolved";
  return `review.closed.${thread.state}`;
}

function hasContent(message: ThreadMessage): boolean {
  return message.body !== "" || message.edited_at !== null || message.actions.length > 0;
}

export function ThreadCard({
  thread,
  isSelected,
  work,
  hiddenActions = NONE,
  openHref = null,
  onSelect,
  onWork,
  onRequest,
}: ThreadCardProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const cardRef = useRef<HTMLElement | null>(null);
  const replyRef = useRef<HTMLTextAreaElement | null>(null);
  const [firstState] = useState(thread.state); // 이 화면에서 닫혔는지 — 닫힌 채 열린 카드에는 긋지 않는다
  const { reply, edit, isBusy, error } = work;
  const { id, kind, quote, suggestion_text: suggestionText } = thread;
  // 제안 칸은 한 줄이라 칸 경계 · 줄바꿈이 빈칸으로 온다(넣을 때 서버가 되살린다) — 그 차이는 바뀜으로 보이지 않게 두 글을 한 줄로 놓고 견준다
  const pieces = useMemo(() => (suggestionText === null ? [] : diffWords(toSingleLine(quote), toSingleLine(suggestionText))), [quote, suggestionText]);

  const actions = thread.actions.filter((action) => !hiddenActions.includes(action));
  const note = reply.trim();
  const buttons = listButtons(thread, actions, note);
  const noteActions = buttons.flatMap(({ name, request }) => ("body" in request ? [t(`review.action.${name}`)] : [])); // 답글 칸의 글을 함께 싣는 단추
  const canOpenElsewhere = openHref !== null && thread.actions.some((action) => hiddenActions.includes(action));
  const canReply = actions.includes("reply");
  const isReplyShown = canReply ? isSelected || reply !== "" : note !== "";
  const taskKey = getTaskKey(thread);
  const isFollowUp = taskKey !== null;
  // 받은 글이 원문에서 사라졌으면(저장 기록으로 되돌림 · 나중 제안이 덮음) 취소할 것이 없어, 서버가 받기 취소 대신 다시 열기를 준다
  const isAcceptLost = thread.state === "accepted" && thread.actions.includes("reopen");
  const [first, ...rest] = thread.messages;
  const replies = isFollowUp ? thread.messages : rest; // 따라 고칠 것에는 첫 글이 없다 — 글은 모두 사람이 단 답글
  const department = displayDepartmentForLang(thread.created_by, lang);
  const openEdit = edit && (edit.isTouched || thread.messages.some((message) => message.id === edit.messageId)) ? edit : null; // 열기만 한 글이 지워졌으면 남길 것이 없다
  const lostEdit = openEdit && !thread.messages.some((message) => message.id === openEdit.messageId) ? openEdit : null; // 고치던 글이 다른 창에서 지워졌다

  // 누른 단추는 보내는 동안 꺼지고 끝나면 사라지기도 한다 — 답이 오면 포커스를 target으로
  async function sendRequest(request: ThreadRequest, target: RefObject<HTMLElement | null>) {
    const pressed = document.activeElement;
    await onRequest(request);
    if (isFocusFree(pressed)) target.current?.focus({ preventScroll: true });
  }

  function handleReply(event: FormEvent) {
    event.preventDefault();
    if (canReply && note && !isBusy) void sendRequest({ type: "reply", body: note }, replyRef);
  }

  function renderMessage(message: ThreadMessage, isFirst: boolean) {
    return (
      <MessageItem
        key={message.id}
        thread={thread}
        message={message}
        isFirst={isFirst}
        isFolded={!isSelected}
        isBusy={isBusy}
        edit={openEdit?.messageId === message.id ? openEdit : null}
        isEditBlocked={openEdit !== null}
        onEdit={(next) => onWork({ edit: next })}
        onRequest={(request) => void sendRequest(request, cardRef)}
      />
    );
  }

  function handleCardClick(event: MouseEvent<HTMLElement>) {
    const isControl = event.target instanceof Element && event.target.closest("a, button, form") !== null;
    if (isControl ? isSelected : window.getSelection()?.isCollapsed === false) return; // 고른 카드의 단추 · 칸을 누르거나 카드의 글을 긁는 중이면 그대로
    onSelect(thread);
  }

  const place = isFollowUp ? (
    thread.origin ? describeOrigin(thread.origin, t) : null
  ) : kind === "suggestion" ? (
    <DiffText pieces={pieces} />
  ) : (
    quote || t(thread.anchor.state === "general" ? "review.general" : "review.whole-paragraph")
  );
  const closing =
    thread.closed_by && thread.closed_at
      ? t(describeClosing(thread), { name: displayPersonNameForLang(thread.closed_by, lang), when: formatThreadTime(thread.closed_at, lang, today) })
      : null;
  const actionButtons =
    buttons.length > 0 || canOpenElsewhere ? (
      <>
        {buttons.map(({ name, request }) => (
          <Button
            key={name}
            size="sm"
            variant={name === "accept" ? "primary" : "secondary"}
            data-testid={`review-action-${name}-${id}`}
            disabled={isBusy}
            onClick={() => void sendRequest(request, cardRef)}
          >
            {ACTION_ICONS[name] ? <Icon name={ACTION_ICONS[name]} className="size-3.5" /> : null}
            {t(`review.action.${name}`)}
          </Button>
        ))}
        {canOpenElsewhere && openHref !== null ? (
          <Link href={openHref} data-testid={`review-open-in-editor-${id}`} className={buttonClass("secondary", "sm")}>
            <Icon name="edit" className="size-3.5" />
            {t("review.open-in-editor")}
          </Link>
        ) : null}
      </>
    ) : null;
  const placeName = isFollowUp ? "origin" : kind === "suggestion" ? "suggestion" : "quote";

  return (
    <article
      ref={cardRef}
      tabIndex={-1} // 글쇠로 들르지는 않는다 — 보낸 뒤 포커스를 받을 자리
      data-testid={`review-card-${id}`}
      data-thread-id={id}
      data-kind={kind}
      data-state={thread.state}
      data-anchor={thread.anchor.state}
      data-selected={isSelected ? "true" : "false"}
      data-picked={isSelected ? "true" : "false"} // 고른 카드의 단추는 올리지 않아도 보인다(controls.css .reveal)
      onClick={handleCardClick}
      className={`reveal-row relative flex min-w-0 flex-col gap-1.5 rounded-md border px-3 py-2.5 text-sm ${thread.state === "open" ? "bg-surface" : "bg-sunken"} ${isSelected ? "border-accent ring-1 ring-accent" : "border-line-2"}`}
    >
      {firstState === "open" && thread.state !== "open" ? <span aria-hidden="true" data-tone="done" className="margin-bar inset-y-0 left-0" /> : null}
      <header className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-ink-3">
        <IconTile {...pickLook(thread, taskKey)} size="sm" />
        <span className="ml-0.5 text-sm font-semibold text-ink [overflow-wrap:anywhere]">
          {taskKey !== null ? t(taskKey) : displayPersonNameForLang(thread.created_by, lang)}
        </span>
        {isFollowUp || !department ? null : <span className="[overflow-wrap:anywhere]">{department}</span>}
        {kind === "suggestion" ? <Tag>{t("review.suggestion")}</Tag> : null}
        <time dateTime={thread.created_at} title={formatDateTime(thread.created_at)} className="ml-auto tabular-nums">
          {formatThreadTime(thread.created_at, lang, today)}
        </time>
      </header>
      {place ? (
        // 글쇠로 고르는 단추. 이미 고른 카드에서 눌러도 문서의 그 글로 다시 굴린다
        <button
          type="button"
          data-testid={`review-card-${placeName}-${id}`}
          title={t("review.show-in-document")}
          onClick={(event) => {
            event.stopPropagation();
            onSelect(thread);
          }}
          className={`block w-full text-left ${kind === "suggestion" ? "rounded-sm text-sm" : "border-l-2 border-line-2 pl-2 text-xs text-ink-3 hover:text-ink"}`}
        >
          <span className={`whitespace-pre-wrap [overflow-wrap:anywhere] ${isSelected ? "" : "line-clamp-4"}`}>{place}</span>
        </button>
      ) : null}
      {isAcceptLost ? (
        <p data-testid={`review-card-accept-lost-${id}`} className="text-xs text-warn">
          {t("review.accept-lost")}
        </p>
      ) : thread.anchor.state === "stale" ? (
        <p data-testid={`review-card-stale-${id}`} className="text-xs text-ink-3">
          <span className="font-medium text-warn">{t("review.outdated")}</span> · {t(`review.stale.${thread.anchor.reason ?? "text_changed"}`)}
        </p>
      ) : null}
      {(thread.apply_blocked === "markup" || thread.apply_blocked === "too_long") && actions.includes("resolve") ? ( // 낡은 것은 위 줄이 말한다
        <p data-testid={`review-card-blocked-${id}`} className="text-xs text-ink-3">
          {t(`rule.review_cannot_apply.${thread.apply_blocked}`)}
        </p>
      ) : null}
      {!isFollowUp && first && (hasContent(first) || edit?.messageId === first.id) ? renderMessage(first, true) : null}
      {replies.map((message) => renderMessage(message, false))}
      {lostEdit ? (
        <UnsentNote
          testId={`review-edit-lost-${id}`}
          reason={t("review.edit-locked")}
          text={readUnsentText({ ...NO_WORK, edit: lostEdit })}
          isTextShown
          onDiscard={() => onWork({ edit: null })}
        />
      ) : null}
      {closing ? (
        // 닫힌 카드는 누가 닫았는지와 단추(다시 열기 · 반영 취소)를 한 줄에 — 단추는 올렸을 때만
        <div className="flex min-h-7 items-center gap-2">
          <p data-testid={`review-card-closed-${id}`} className="min-w-0 flex-1 text-xs text-ink-3 [overflow-wrap:anywhere]">
            {closing}
          </p>
          {actionButtons ? <div className="reveal flex shrink-0 gap-1.5">{actionButtons}</div> : null}
        </div>
      ) : null}
      {isReplyShown ? (
        <form onSubmit={handleReply} className="flex flex-col items-start gap-1.5">
          <textarea
            ref={replyRef}
            data-testid={`review-reply-input-${id}`}
            aria-label={t("review.reply-placeholder")}
            placeholder={t("review.reply-placeholder")}
            value={reply}
            maxLength={MAX_MESSAGE_LENGTH}
            rows={1}
            readOnly={isBusy || !canReply}
            onChange={(event) => onWork({ reply: event.target.value })}
            className="field-sizing-content max-h-60 min-h-8 w-full rounded-md border border-line-2 bg-surface px-2 py-1 text-sm [overflow-wrap:anywhere]"
          />
          {canReply ? (
            <>
              {thread.state === "rejected" || thread.state === "resolved" ? <p className="text-xs text-ink-3">{t("review.reply-reopens")}</p> : null}
              {note && noteActions.length > 0 ? <p className="text-xs text-ink-3">{t("review.reply-with-close", { actions: noteActions.join(" · ") })}</p> : null}
              {/* 답글 단추는 오른쪽 끝에, 이 의견을 처리하는 단추와 한 줄로 */}
              <div className="flex w-full flex-wrap items-center gap-1.5">
                {closing ? null : actionButtons}
                <Button type="submit" size="sm" data-testid={`review-reply-submit-${id}`} disabled={!note || isBusy} className="ml-auto">
                  {t("review.action.reply")}
                </Button>
              </div>
            </>
          ) : (
            <UnsentNote testId={`review-reply-locked-${id}`} reason={t("review.reply-locked")} text={reply} onDiscard={() => onWork({ reply: "" })} />
          )}
        </form>
      ) : null}
      {!closing && actionButtons && !(isReplyShown && canReply) ? <div className="flex flex-wrap gap-1.5">{actionButtons}</div> : null}
      {error ? (
        <p data-testid={`review-card-error-${id}`} role="alert" className="text-xs text-danger">
          {describeReviewError(error, t)}
        </p>
      ) : null}
    </article>
  );
}
