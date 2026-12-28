// 초안 하나를 크게 — 두 글과 앱이 먼저 견준 것, 아래에 버리기 · 다시 만들기 · 이전 · 확인하고 다음(Enter). 항목마다 새로 마운트되고(key), 열리면 확인 단추에 포커스가 가서 Enter로 이어 갈 수 있다.
// 읽지 않은 초안을 확인하지 않게, 글쇠로 누른 확인은 포커스가 온 뒤 잠깐(CONFIRM_HOLD_MS)과 누른 채 둔 동안은 듣지 않는다.
"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import type { DraftFailure } from "@/lib/api-ai";
import { getPairDetail, type PairDetail } from "@/lib/api-report";
import type { DraftItem } from "@/lib/draft-focus-model";
import { useLang, useT } from "@/lib/i18n";
import { buildSourceHref, LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";
import { CONFIRM_HOLD_MS, type ChangedReason } from "@/lib/pairs-model";
import { pickName } from "@/lib/report-model";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useMountFocus } from "@/lib/use-mount-focus";

import { DraftFacts } from "./draft-facts";
import { DraftTexts } from "./draft-texts";

interface DraftPanelProps {
  documentId: string;
  revisionId: number;
  item: DraftItem;
  texts: readonly string[] | null; // 고치는 중인 글 — 다른 초안에 다녀와도 남는다
  changed: ChangedReason | null; // 그사이 글이 바뀌었다는 알림
  failure: string | null; // 확인하거나 버리지 못한 까닭
  makeFailure: DraftFailure | null; // AI가 다시 쓰지 못한 까닭
  canRemake: boolean;
  isHeld: boolean; // 방금 확인했다 — 곧 다음 것으로 넘어간다
  hasPrevious: boolean;
  onEdit: (texts: string[]) => void;
  onConfirm: (pressedAt: number) => void;
  onDiscard: () => void;
  onRemake: () => void;
  onPrevious: () => void;
  onNext: () => void;
}

export function DraftPanel({ documentId, revisionId, item, texts, changed, failure, makeFailure, canRemake, isHeld, hasPrevious, onEdit, onConfirm, onDiscard, onRemake, onPrevious, onNext }: DraftPanelProps) {
  const t = useT();
  const [uiLang] = useLang();
  const { row, lang, status } = item;
  const partner = pickOtherLang(LANG_ORDER, lang) ?? lang;
  const detail = useKeptResource(`${row.block_id}-${row.en?.hash}-${row.ko?.hash}`, () => getPairDetail(revisionId, row.block_id));
  const [isAsking, setIsAsking] = useState(false); // 버릴지 묻는 중
  const mainRef = useRef<HTMLButtonElement>(null);
  const focusedAt = useRef(0);
  useMountFocus(() => mainRef.current?.focus({ preventScroll: true }));
  const [sent, setSent] = useState<{ detail: PairDetail; texts: readonly string[] | null } | null>(null); // 확인하며 보낸 그대로 — 저장이 글의 해시를 바꿔 새로 읽는 동안에도 확인한 글이 보이게
  const kept = detail.data === null && status === "confirmed" ? sent : null;
  const data = detail.data ?? kept?.detail ?? null;
  const shownTexts = kept ? kept.texts : texts;
  const isDraft = status === "draft";
  const isReady = !isDraft || data !== null; // 글이 보이기 전의 확인은 듣지 않는다 — 단추를 끄지는 않는다(꺼진 단추는 포커스를 받지 못한다)

  function confirm(pressedAt: number) {
    if (data) setSent({ detail: data, texts });
    onConfirm(pressedAt);
  }

  function handleMain(pressedAt: number, isByKey: boolean) {
    if (!isReady || (isByKey && pressedAt - focusedAt.current < CONFIRM_HOLD_MS)) return;
    if (isDraft) confirm(pressedAt);
    else onNext();
  }

  return (
    <section data-testid="draft-panel" data-key={item.key} data-status={status} aria-label={t("drafts.title")} className="relative flex min-h-0 min-w-0 flex-col overflow-hidden rounded-md border border-line bg-surface">
      <span key={isHeld ? "done" : "now"} aria-hidden="true" data-tone={isHeld ? "done" : "accent"} data-stay="true" className="margin-bar inset-y-0 left-0" />
      <div className="flex min-h-0 flex-1 flex-col gap-6 overflow-auto px-9 py-7">
        <p data-testid="draft-place" className="min-h-5 text-sm text-ink-3">
          {data ? `${data.place.number} ${pickName(data.place.names, uiLang)}`.trim() : ""}
        </p>
        {changed ? (
          <p role="status" data-testid="draft-changed" className="text-sm text-warn">
            {t(`pairs.ai.changed-row.${changed}`)}
          </p>
        ) : null}
        {detail.error ? (
          <p role="alert" data-testid="draft-error" className="text-sm text-danger">
            {describeApiError(detail.error, t)}
          </p>
        ) : null}
        {data ? (
          <div className="enter-fade flex flex-col gap-6">
            <DraftTexts detail={data} lang={lang} partner={partner} status={status} texts={shownTexts} editorHref={buildSourceHref(documentId, revisionId, lang, row[lang]?.line ?? 0)} onEdit={onEdit} onEnter={confirm} />
            <div className="flex flex-col gap-3">
              {isDraft && data.pieces[lang] ? <p className="text-sm text-ink-3">{t(texts ? "drafts.edited" : "drafts.edit-hint")}</p> : null}
              {status === "making" || status === "empty" ? null : <DraftFacts facts={data.facts} isStale={shownTexts !== null} />}
            </div>
          </div>
        ) : null}
        {status === "making" ? (
          <p role="status" className="flex items-center gap-2 text-sm text-ink-2">
            <Icon name="translate" className="animate-pulse text-accent" />
            {t("drafts.making")}
          </p>
        ) : null}
        {makeFailure ? (
          <p role="alert" data-testid="draft-make-failed" className="text-sm text-warn">
            {t("drafts.make-failed", { reason: t(`ai.reason.${makeFailure}`) })}
          </p>
        ) : null}
      </div>
      <div className="flex flex-wrap items-center gap-2 border-t border-line bg-sunken px-6 py-3.5">
        {failure ? (
          <p role="alert" data-testid="draft-failure" className="w-full text-sm text-danger">
            {failure}
          </p>
        ) : null}
        {isAsking ? (
          <>
            <span className="text-sm">{t("drafts.discard-ask")}</span>
            <Button
              data-testid="draft-discard-yes"
              onClick={() => {
                setIsAsking(false);
                onDiscard();
              }}
            >
              {t("drafts.discard")}
            </Button>
            <Button variant="ghost" data-testid="draft-discard-no" onClick={() => setIsAsking(false)}>
              {t("common.cancel")}
            </Button>
          </>
        ) : (
          <>
            {isDraft ? (
              <Button data-testid="draft-discard" onClick={() => setIsAsking(true)}>
                {t("drafts.discard")}
              </Button>
            ) : null}
            {canRemake && (isDraft || status === "empty") ? (
              <Button data-testid="draft-remake" title={t("drafts.remake-hint")} onClick={onRemake}>
                <Icon name="refresh" />
                {t("drafts.remake")}
              </Button>
            ) : null}
          </>
        )}
        <span className="flex-1" />
        <Button data-testid="draft-previous" disabled={!hasPrevious} onClick={onPrevious}>
          {t("drafts.previous")}
        </Button>
        <button
          ref={mainRef}
          type="button"
          data-testid="draft-confirm"
          disabled={status === "making"}
          aria-disabled={!isReady}
          onFocus={(event) => {
            focusedAt.current = event.timeStamp;
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && event.repeat) event.preventDefault(); // 누른 채 두면 읽지 않은 것까지 이어서 확인된다
          }}
          onClick={(event) => handleMain(event.timeStamp, event.detail === 0)}
          className="inline-flex h-11 items-center gap-2.5 rounded-md bg-accent px-5 text-base font-medium text-on-accent hover:bg-accent-hover disabled:opacity-50"
        >
          {t(isDraft ? "drafts.confirm" : "drafts.next")}
          <kbd className="rounded-sm border border-on-accent/50 px-1.5 py-0.5 font-sans text-xs font-semibold">Enter</kbd>
        </button>
      </div>
    </section>
  );
}
