// 판 단추 — 서버 RevisionOut.actions에 있는 것만 그린다(얼림 · 얼림 풀기 · 발행 표시 · 다음 판 열기). 얼림은 막는 검사를 막힘 창으로 보이고, 얼리기 전에 친 글을 먼저 저장한다.
"use client";

import { useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { describeApiError } from "@/lib/api";
import type { RevisionAction, RevisionDetail } from "@/lib/api-documents";
import { freezeRevision, openNextRevision, readFreezeBlockers, type FreezeBlocker } from "@/lib/api-revisions";
import { useT } from "@/lib/i18n";
import { pickPrimaryAction } from "@/lib/revision-actions-model";
import type { FlushResult } from "@/lib/use-autosave";

import { FreezeBlockedDialog } from "./freeze-blocked-dialog";
import { PublishDialog } from "./publish-dialog";
import { UnfreezeDialog } from "./unfreeze-dialog";

type ActionNote = { type: "save-failed"; failure: unknown } | { type: "failed"; error: unknown };
type ActionDialog = { type: "blocked"; blockers: FreezeBlocker[] } | { type: "unfreeze" } | { type: "publish" };

interface RevisionActionsProps {
  revision: Pick<RevisionDetail, "id" | "document" | "actions">;
  flush?: () => Promise<FlushResult>; // 얼리기 앞에서 친 글을 서버에 — 없으면(편집기 밖) 보낼 글이 없다
  onChanged: () => void; // 판 상태가 바뀌었다 — 다시 읽는다
  onOpenedNext: (revisionId: number) => void;
  onSelectBlocker: (blocker: FreezeBlocker) => void;
  testIdSuffix?: string; // 한 화면에 판이 여럿일 때 단추 이름을 가른다
  variant?: "inline" | "split"; // inline: 받은 단추를 늘어놓음(판 목록), split: 주 단추 하나 + 나머지는 ⋯ 메뉴(편집 화면 머리)
}

export function RevisionActions({ revision, flush, onChanged, onOpenedNext, onSelectBlocker, testIdSuffix, variant = "inline" }: RevisionActionsProps) {
  const t = useT();
  const [dialog, setDialog] = useState<ActionDialog | null>(null);
  const [note, setNote] = useState<ActionNote | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleFreeze() {
    setIsBusy(true);
    setNote(null);
    try {
      const saved = flush ? await flush() : { ok: true as const };
      if (!saved.ok) {
        setNote({ type: "save-failed", failure: saved.failure });
        return;
      }
      await freezeRevision(revision.id);
      onChanged();
    } catch (error) {
      const blockers = readFreezeBlockers(error);
      if (blockers) setDialog({ type: "blocked", blockers });
      else setNote({ type: "failed", error });
    } finally {
      setIsBusy(false);
    }
  }

  async function handleOpenNext() {
    setIsBusy(true);
    setNote(null);
    try {
      const opened = await openNextRevision(revision.document.id);
      onOpenedNext(opened.id);
    } catch (error) {
      setNote({ type: "failed", error });
    } finally {
      setIsBusy(false);
    }
  }

  function handleClick(action: RevisionAction) {
    setNote(null);
    if (action === "freeze") void handleFreeze();
    else if (action === "open_next") void handleOpenNext();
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

  const suffix = testIdSuffix ? `-${testIdSuffix}` : "";
  let noteText: string | null = null;
  if (note?.type === "save-failed") noteText = t("revision.action.save-failed", { reason: describeApiError(note.failure, t) });
  else if (note) noteText = describeApiError(note.error, t);

  const placed = variant === "split" ? pickPrimaryAction(revision.actions) : null;

  return (
    <>
      {placed === null
        ? revision.actions.map((action) => (
            <Button
              key={action}
              variant={action === "publish" || action === "open_next" ? "primary" : "secondary"}
              data-testid={`revision-action-${action}${suffix}`}
              disabled={isBusy}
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
          disabled={isBusy}
          aria-busy={isBusy}
          onClick={() => {
            if (placed.primary) handleClick(placed.primary);
          }}
        >
          {t(`revision.action.${placed.primary}`)}
        </Button>
      ) : null}
      {placed && placed.rest.length > 0 ? (
        <Menu
          testId={`revision-more-menu${suffix}`}
          label={t("revision.more")}
          align="end"
          trigger={(props) => (
            <Button {...props} data-testid={`revision-more${suffix}`} aria-label={t("revision.more")} disabled={isBusy} className="w-8 px-0">
              <Icon name="more" />
            </Button>
          )}
        >
          {(close) =>
            placed.rest.map((action) => (
              <button
                key={action}
                type="button"
                data-testid={`revision-action-${action}${suffix}`}
                disabled={isBusy}
                onClick={() => {
                  close();
                  handleClick(action);
                }}
                className="flex w-full items-center rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover disabled:opacity-50"
              >
                {t(`revision.action.${action}`)}
              </button>
            ))
          }
        </Menu>
      ) : null}
      {noteText ? (
        <span data-testid={`revision-action-note${suffix}`} role="alert" className="text-xs text-danger">
          {noteText}
        </span>
      ) : null}
      {dialog?.type === "blocked" ? <FreezeBlockedDialog blockers={dialog.blockers} onSelect={handleSelectBlocker} onClose={() => setDialog(null)} /> : null}
      {dialog?.type === "unfreeze" ? <UnfreezeDialog revisionId={revision.id} onDone={handleDone} onClose={() => setDialog(null)} /> : null}
      {dialog?.type === "publish" ? <PublishDialog revisionId={revision.id} onDone={handleDone} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
