// 판 단추 — 서버 RevisionOut.actions에 있는 것만 그린다(얼림 · 얼림 풀기 · 발행 표시 · 다음 판 열기). 얼리기는 친 글을 먼저 저장하고, 안 닫힌 의견이나 저장하지 못해 남긴 글(다른 언어의 것도)이 있으면 묻고(D38), 원문을 잠근 채 한 번 더 저장한 뒤 얼리고, 막는 검사는 막힘 창으로 보인다. 누른 때부터 답까지는 부르는 쪽에 알려 언어를 옮기지 못하게 한다.
"use client";

import { useState } from "react";
import { flushSync } from "react-dom";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang, RevisionAction, RevisionDetail } from "@/lib/api-documents";
import { getAiState } from "@/lib/api-ai";
import { listThreads, type ThreadView } from "@/lib/api-review";
import { freezeRevision, readFreezeBlockers, type FreezeBlocker } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";
import { endWithin } from "@/lib/use-deadline";
import { listKeptLangs } from "@/lib/kept-text";
import { waitForLastSaves } from "@/lib/last-saves";
import { isAnswerLost } from "@/lib/review-errors";
import { buildFreezeAiNotice, isStateRefusal, pickPrimaryAction, type FreezeAiNotice } from "@/lib/revision-actions-model";
import { useLoginId } from "@/lib/signed-in-user";
import type { FlushResult } from "@/lib/use-autosave";

import { FreezeBlockedDialog } from "./freeze-blocked-dialog";
import { FreezeThreadsDialog } from "./freeze-threads-dialog";
import { NextRevisionDialog } from "./next-revision-dialog";
import { PublishDialog } from "./publish-dialog";
import { UnfreezeDialog } from "./unfreeze-dialog";

type ActionNote = { type: "save-failed"; failure: unknown } | { type: "failed"; error: unknown };
type ActionDialog =
  | { type: "blocked"; blockers: FreezeBlocker[] }
  | { type: "open-threads"; threads: ThreadView[]; error: unknown; keptLangs: DocLang[]; ai: FreezeAiNotice | null; isAiUnread: boolean }
  | { type: "unfreeze" }
  | { type: "publish" }
  | { type: "open_next" };

/** ⋯ 메뉴에 더하는 항목 — 판 상태를 바꾸지 않는 일(검토 부탁)이라 부르는 쪽이 서버 판정을 보고 넣는다 */
export interface RevisionMenuItem {
  testId: string;
  label: string;
  onSelect?: () => void;
  href?: string; // 다른 화면으로 가는 항목 — 새 탭으로도 열 수 있게 고리로
}

interface RevisionActionsProps {
  revision: Pick<RevisionDetail, "id" | "document" | "actions" | "rev" | "next_rev">;
  flush?: () => Promise<FlushResult>; // 얼리기 앞에서 친 글을 서버에 — 없으면(편집기 밖) 보낼 글이 없다
  onChanged: () => void; // 판 상태가 바뀌었다(답을 받지 못했거나, 다른 상태라고 거절했으면 화면이 낡았다) — 다시 읽는다
  onOpenedNext: (revisionId: number) => void;
  onSelectBlocker: (blocker: FreezeBlocker) => void;
  onFreezing?: (isFreezing: boolean) => void; // 얼리는 동안 원문을 잠그라고 — 얼린 뒤에는 풀라고 하지 않는다(판이 다시 읽혀 편집기가 새로 뜰 때까지)
  onBusy?: (isBusy: boolean) => void; // 누른 때부터 답까지 — 그 사이 다른 언어로 옮기면 잠금은 떠난 편집기에만 있어, 거기 친 글이 얼린 판에 막힌다
  isBlocked?: boolean; // 부르는 쪽이 다른 언어로 옮기는 중 — 시작하지 않는다
  onViewThreads?: (open: readonly ThreadView[]) => void; // 얼리기 앞의 "의견 보기" — 안 닫힌 의견(두 언어)으로 간다
  menuItems?: readonly RevisionMenuItem[]; // split에서만
  testIdSuffix?: string; // 한 화면에 판이 여럿일 때 단추 이름을 가른다
  variant?: "inline" | "split"; // inline: 받은 단추를 늘어놓음(판 목록), split: 주 단추 하나 + 나머지는 ⋯ 메뉴(편집 화면 머리)
}

const AI_NOTICE_WAIT_MS = 5000; // AI의 수는 알리기만 하는 것 — 이보다 오래 얼림을 붙들지 않는다
const NO_ITEMS: readonly RevisionMenuItem[] = [];
const MENU_ITEM_CLASS = "flex w-full items-center rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover disabled:opacity-50";

export function RevisionActions({
  revision,
  flush,
  onChanged,
  onOpenedNext,
  onSelectBlocker,
  onFreezing,
  onBusy,
  isBlocked = false,
  onViewThreads,
  menuItems = NO_ITEMS,
  testIdSuffix,
  variant = "inline",
}: RevisionActionsProps) {
  const t = useT();
  const loginId = useLoginId();
  const [dialog, setDialog] = useState<ActionDialog | null>(null);
  const [note, setNote] = useState<ActionNote | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const isDisabled = isBusy || isBlocked;

  async function runBusy(run: () => Promise<void>) {
    setIsBusy(true);
    onBusy?.(true);
    try {
      await run();
    } finally {
      setIsBusy(false);
      onBusy?.(false);
    }
  }

  async function handleFreeze() {
    if (!(await saveTyping())) return;
    await waitForLastSaves(revision.id); // 방금 떠난 다른 언어의 편집기가 보낸 저장 — 들어가면 남긴 글이 지워진다
    const keptLangs = listKeptLangs(loginId, revision.id); // 얼리면 이 판에 넣을 수 없는데, 그 언어를 열어야 보인다
    const open = await readOpenThreads();
    const { notice: ai, isUnread: isAiUnread } = await readAiNotice();
    if (open.error !== null || open.threads.length > 0 || keptLangs.length > 0 || ai !== null || isAiUnread) setDialog({ type: "open-threads", ...open, keptLangs, ai, isAiUnread });
    else await freeze();
  }

  // 저장하지 못하면 까닭을 보이고 false — flush가 없는 화면(판 목록)에는 친 글이 없다
  async function saveTyping(): Promise<boolean> {
    const saved = flush ? await flush() : { ok: true as const };
    if (!saved.ok) setNote({ type: "save-failed", failure: saved.failure });
    return saved.ok;
  }

  // 화면이 가진 수는 낡았을 수 있어 새로 읽는다. 두 언어 모두 — 얼리면 판 전체가 닫힌다
  async function readOpenThreads(): Promise<{ threads: ThreadView[]; error: unknown }> {
    try {
      const { threads } = await listThreads(revision.id);
      return { threads: threads.filter((thread) => thread.state === "open"), error: null };
    } catch (error) {
      return { threads: [], error };
    }
  }

  // AI 번역 확인의 수 — 알리기만 한다. 못 읽었거나 AI_NOTICE_WAIT_MS 안에 답이 없으면 의견처럼 창에 못 읽었다고 적고, 얼리기는 그대로 된다.
  // 한 언어뿐인 판(409 pairs_need_two_langs)은 알릴 것이 없는 것이라 못 읽은 것이 아니다
  async function readAiNotice(): Promise<{ notice: FreezeAiNotice | null; isUnread: boolean }> {
    const got: { value: { notice: FreezeAiNotice | null; isUnread: boolean } | null } = { value: null };
    const read = getAiState(revision.id).then(
      (state) => {
        got.value = { notice: buildFreezeAiNotice(state), isUnread: false };
      },
      (error: unknown) => {
        console.warn("freeze: the AI check counts could not be read", { status: error instanceof ApiError ? error.status : null });
        got.value = { notice: null, isUnread: !(error instanceof ApiError && error.code === "pairs_need_two_langs") };
      },
    );
    await endWithin(read, AI_NOTICE_WAIT_MS);
    return got.value ?? { notice: null, isUnread: true };
  }

  // 의견을 읽고 묻는 사이에도 칠 수 있었다 — 얼리면 더는 저장할 수 없으니, 원문을 잠그고(다음 타자보다 먼저) 그때까지 친 글을 저장한 뒤에 얼린다
  async function freeze() {
    flushSync(() => onFreezing?.(true));
    let isFrozen = false;
    try {
      if (!(await saveTyping())) return;
      await freezeRevision(revision.id);
      isFrozen = true;
      onChanged();
    } catch (error) {
      const blockers = readFreezeBlockers(error);
      if (blockers) setDialog({ type: "blocked", blockers });
      else handleFailure(error);
    } finally {
      if (!isFrozen) onFreezing?.(false);
    }
  }

  function handleFailure(error: unknown) {
    setNote({ type: "failed", error });
    rereadIfBehind(error);
  }

  // 답만 끊겼으면 서버는 이미 했을 수 있고, 다른 상태라고 거절했으면 화면이 낡았다(남이 먼저 했거나, 답이 끊긴 얼리기가 다시 읽은 뒤에 됐다) — 그대로 두면 얼린 판에 계속 친다
  function rereadIfBehind(error: unknown) {
    if (isAnswerLost(error) || isStateRefusal(error)) onChanged();
  }

  function handleFreezeAnyway() {
    setDialog(null);
    void runBusy(freeze);
  }

  function handleClick(action: RevisionAction) {
    setNote(null);
    if (action === "freeze") void runBusy(handleFreeze);
    else setDialog({ type: action });
  }

  function handleDone() {
    setDialog(null);
    onChanged();
  }

  // 막힘 창을 먼저 거둔다(flushSync) — 열린 채면 바깥이 inert라 줄로 간 원문의 focus()가 먹지 않는다
  function handleSelectBlocker(blocker: FreezeBlocker) {
    flushSync(() => setDialog(null));
    onSelectBlocker(blocker);
  }

  function handleViewThreads(open: readonly ThreadView[]) {
    setDialog(null);
    onViewThreads?.(open);
  }

  const suffix = testIdSuffix ? `-${testIdSuffix}` : "";
  let noteText: string | null = null;
  if (note?.type === "save-failed") noteText = t("revision.action.save-failed", { reason: describeApiError(note.failure, t) });
  else if (note) noteText = describeApiError(note.error, t);

  const placed = variant === "split" ? pickPrimaryAction(revision.actions) : null;
  const folded: RevisionMenuItem[] = [
    ...(placed?.rest ?? []).map((action) => ({ testId: `revision-action-${action}${suffix}`, label: t(`revision.action.${action}`), onSelect: () => handleClick(action) })),
    ...menuItems,
  ];

  return (
    <>
      {placed === null
        ? revision.actions.map((action) => (
            <Button
              key={action}
              variant={action === "publish" || action === "open_next" ? "primary" : "secondary"}
              data-testid={`revision-action-${action}${suffix}`}
              disabled={isDisabled}
              aria-busy={isBusy}
              onClick={() => handleClick(action)}
            >
              {t(`revision.action.${action}`)}
            </Button>
          ))
        : null}
      {placed?.primary ? (
        <Button
          variant="primary"
          data-testid={`revision-action-${placed.primary}${suffix}`}
          disabled={isDisabled}
          aria-busy={isBusy}
          onClick={() => {
            if (placed.primary) handleClick(placed.primary);
          }}
        >
          {t(`revision.action.${placed.primary}`)}
        </Button>
      ) : null}
      {placed && folded.length > 0 ? (
        <Menu
          testId={`revision-more-menu${suffix}`}
          label={t("revision.more")}
          align="end"
          trigger={(props) => (
            <Button {...props} data-testid={`revision-more${suffix}`} aria-label={t("revision.more")} disabled={isDisabled} className="w-8 px-0">
              <Icon name="more" />
            </Button>
          )}
        >
          {(close) =>
            folded.map(({ testId, label, onSelect, href }) =>
              href ? (
                <Link key={testId} href={href} data-testid={testId} className={MENU_ITEM_CLASS}>
                  {label}
                </Link>
              ) : (
                <button
                  key={testId}
                  type="button"
                  data-testid={testId}
                  disabled={isDisabled}
                  onClick={() => {
                    close();
                    onSelect?.();
                  }}
                  className={MENU_ITEM_CLASS}
                >
                  {label}
                </button>
              ),
            )
          }
        </Menu>
      ) : null}
      {noteText ? (
        <span data-testid={`revision-action-note${suffix}`} role="alert" className="text-xs text-danger">
          {noteText}
        </span>
      ) : null}
      {dialog?.type === "blocked" ? <FreezeBlockedDialog blockers={dialog.blockers} onSelect={handleSelectBlocker} onClose={() => setDialog(null)} /> : null}
      {dialog?.type === "open-threads" ? (
        <FreezeThreadsDialog
          threads={dialog.threads}
          error={dialog.error}
          keptLangs={dialog.keptLangs}
          ai={dialog.ai}
          isAiUnread={dialog.isAiUnread}
          onView={onViewThreads ? () => handleViewThreads(dialog.threads) : undefined}
          onConfirm={handleFreezeAnyway}
          onClose={() => setDialog(null)}
        />
      ) : null}
      {dialog?.type === "unfreeze" ? <UnfreezeDialog revisionId={revision.id} onDone={handleDone} onFailed={rereadIfBehind} onClose={() => setDialog(null)} /> : null}
      {dialog?.type === "open_next" ? <NextRevisionDialog revision={revision} onOpened={onOpenedNext} onFailed={rereadIfBehind} onClose={() => setDialog(null)} /> : null}
      {dialog?.type === "publish" ? <PublishDialog revisionId={revision.id} onDone={handleDone} onFailed={rereadIfBehind} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
