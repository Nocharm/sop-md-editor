// AI 초안 확인 — /documents/[id]/revisions/[rid]/drafts?block=<표지>(설계 S17). 한 문단씩 원문과 AI의 글을 크게 놓고, 앱이 먼저 견준 숫자 · 단위 · 용어를 보며 확인하거나 고치거나 버린다. 나란히 보기와 같은 자료와 요청을 쓴다(use-pair-work).
// 확인한 것은 목록에 체크로 남아 어디까지 왔는지 보이고, 확인하면 다음 것으로 넘어간다. 고치는 중인 글은 다른 초안에 다녀와도 남는다.
"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { useMemo, useRef, useState } from "react";

import { DraftList, type ConfirmAsk } from "@/components/drafts/draft-list";
import { DraftPanel } from "@/components/drafts/draft-panel";
import { PageHeader } from "@/components/page-header";
import { buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { buildDraftPlan, describeAiError, listWorkingBlocks } from "@/lib/ai-run-model";
import { describeApiError } from "@/lib/api";
import { getRevision } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { findNextItem, findPreviousItem, groupByChapter, listDraftKeys, listItems, type DraftItem } from "@/lib/draft-focus-model";
import { useT } from "@/lib/i18n";
import { buildPairsHref, buildReportHref } from "@/lib/lang-switch-model";
import { buildPairView, countChanged, judgeConfirm, NO_NOTICES } from "@/lib/pairs-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useHeldStep } from "@/lib/use-held-step";
import { useLeaveWarning } from "@/lib/use-leave-warning";
import { usePairWork } from "@/lib/use-pair-work";

const NO_ROWS: readonly PairRow[] = [];
const NO_KEYS: ReadonlySet<string> = new Set();
const NO_TEXTS: ReadonlyMap<string, readonly string[]> = new Map();

export default function DraftsPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const arrival = useSearchParams().get("block"); // 점검 보고서나 나란히 보기에서 고른 문단
  const revisionId = Number(params.rid);
  const { data: revision } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const { pairs, ai, run, settling, settleFailure, settle, rewrite, remake, startRun, clearNotice } = usePairWork(revisionId);
  const [known, setKnown] = useState(NO_KEYS); // 이 화면에서 본 초안 — 확인한 것도 남는다
  const [emptied, setEmptied] = useState(NO_KEYS); // 다시 만들려고 버린 초안
  const [dropped, setDropped] = useState(NO_KEYS); // 버린 초안 — 답이 오기 전에는 행이 아직 초안이라 다시 세지 않게
  const [edits, setEdits] = useState(NO_TEXTS);
  const [picked, setPicked] = useState<string | null>(null);
  const shown = useRef<string | null>(null); // 지금 고른 초안 — 저장의 답을 기다리는 동안 다른 것으로 옮겨 갔는지 본다(답은 그때의 화면을 모른다)
  const [held, setHeld] = useState<string | null>(null); // 방금 확인한 초안 — 확인된 것을 잠깐 보인 뒤 넘어간다
  const heldStep = useHeldStep();
  useLeaveWarning(edits.size > 0);

  const rows = pairs.data?.rows ?? NO_ROWS;
  const notices = pairs.data?.notices ?? NO_NOTICES;
  const view = useMemo(() => buildPairView(rows, { state: ai.data, run, settling, notices, ask: null }), [rows, ai.data, run, settling, notices]);
  const drafts = listDraftKeys(rows, view.writable);
  const fresh = drafts.filter((key) => !known.has(key) && !dropped.has(key));
  if (fresh.length > 0) setKnown(new Set([...known, ...fresh]));
  if (pairs.data && [...dropped].some((key) => !drafts.includes(key))) setDropped(new Set([...dropped].filter((key) => drafts.includes(key)))); // 버려졌다 — 뒤에 다시 만든 초안은 새것으로 온다

  const making = new Set(run?.status === "running" && run.target.kind === "draft" ? listWorkingBlocks(run) : []);
  const items = listItems(rows, { known, writable: view.writable, settling, making, emptied });
  const chapters = groupByChapter(items, rows);
  const doneCount = items.filter((item) => item.status === "confirmed").length;
  const current = items.find((item) => item.key === picked) ?? items.find((item) => item.row.block_id === arrival && item.status === "draft") ?? items.find((item) => item.status === "draft") ?? null;
  const isLoading = pairs.isLoading || ai.isLoading;

  function editTexts(key: string, texts: readonly string[] | null) {
    setEdits((shown) => {
      const next = new Map(shown);
      if (texts) next.set(key, texts);
      else next.delete(key);
      return next;
    });
  }

  function show(key: string | null) {
    shown.current = key;
    setPicked(key);
  }

  function pick(key: string | null) {
    heldStep.cancel();
    setHeld(null);
    show(key);
  }

  function moveOn(item: DraftItem) {
    pick(findNextItem(items, item.key)?.key ?? null);
  }

  /** 확인한 것을 잠깐 둔 채 막대를 초록으로 — 그 사이 또 누르면 기다리지 않고 넘어간다(다음 것을 확인하지는 않는다) */
  function holdConfirmed(item: DraftItem) {
    const next = findNextItem(items, item.key)?.key ?? null;
    setHeld(item.key);
    heldStep.hold(() => {
      setHeld(null);
      show(next);
    });
  }

  /** 다시 만든 것을 확인했다 — 이제 비어 있는 것이 아니다 */
  function markFilled(targets: readonly DraftItem[]) {
    const keys = new Set(targets.map((item) => item.key));
    if ([...emptied].some((key) => keys.has(key))) setEmptied(new Set([...emptied].filter((key) => !keys.has(key))));
  }

  function listConfirmable(targets: readonly DraftItem[]): ConfirmAsk {
    const ready = targets.filter((item) => !edits.has(item.key)); // 고치는 중인 것은 그 글과 함께 따로 확인한다
    return { items: ready, changedCount: countChanged(ready.flatMap((item) => item.target ?? []), notices) };
  }

  function confirmAll(targets: readonly DraftItem[]) {
    markFilled(targets);
    settle("confirm", targets.flatMap((item) => (item.target ? [item.target] : [])));
    if (targets.some((item) => item.key === picked)) pick(null); // 보던 것도 확인됐다 — 남은 초안으로, 없으면 다 끝났다는 말로
  }

  async function confirmItem(item: DraftItem, pressedAt: number) {
    const { target, key, row } = item;
    if (!target) return;
    const turn = judgeConfirm(notices.get(row.block_id), pressedAt);
    if (turn === "clear") clearNotice(row.block_id, pressedAt);
    if (turn !== "confirm") return;
    const texts = edits.get(key);
    markFilled([item]);
    if (!texts) {
      show(key); // 확인된 것으로 바뀌어도 잠깐 이 문단에 머문다
      settle("confirm", [target]);
      holdConfirmed(item);
      return;
    }
    show(key); // 답이 와 확인된 것으로 바뀌어도 이 문단에 머문다
    if (!(await rewrite(target, texts))) return; // 쓰지 못했다 — 고친 글과 까닭을 둔 채 머문다
    editTexts(key, null);
    if (shown.current === key) holdConfirmed(item); // 기다리는 사이 다른 것을 골랐으면 그대로 — 그쪽의 머무름도 건드리지 않는다
  }

  function discardItem(item: DraftItem) {
    if (!item.target) return;
    editTexts(item.key, null);
    settle("discard", [item.target]);
    setDropped(new Set([...dropped, item.key]));
    setKnown(new Set([...known].filter((key) => key !== item.key))); // 버린 것은 이제 초안이 아니다 — 번역 안 한 문단으로 돌아간다
    moveOn(item);
  }

  function remakeItem(item: DraftItem) {
    editTexts(item.key, null);
    setEmptied(new Set([...emptied, item.key]));
    pick(item.key);
    if (item.target) {
      remake(item.target);
      return;
    }
    const plan = ai.data ? buildDraftPlan(ai.data, item.lang, item.row.block_id) : null; // 앞서 버리고 다시 만들지 못한 것 — 버릴 것이 없다
    if (plan) startRun(plan);
  }

  return (
    <div className="flex h-[calc(100dvh-3rem)] min-h-[34rem] min-w-0 flex-col gap-5">
      <PageHeader
        testId="drafts-header"
        crumbs={[
          { label: t("rail.documents"), href: "/" },
          { label: revision?.document.doc_no ?? t("docs.no-number"), href: `/documents/${params.id}`, testId: "drafts-back" },
          { label: t("drafts.title") },
        ]}
        title={t("drafts.title")}
        meta={revision ? <span>{revision.document.title}</span> : null}
        actions={
          <Link href={buildPairsHref(params.id, revisionId, current?.row.block_id)} data-testid="drafts-to-pairs" className={buttonClass()}>
            {t("drafts.to-pairs")}
          </Link>
        }
      />
      {pairs.error ? (
        <p role="alert" data-testid="drafts-error" className="text-sm text-danger">
          {describeApiError(pairs.error, t)}
        </p>
      ) : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {items.length > 0 ? (
        <div className="flex items-center gap-5">
          <p data-testid="drafts-progress" className="shrink-0 text-lg font-semibold tabular-nums">
            {t("drafts.progress", { done: doneCount, total: items.length })}
          </p>
          <span role="progressbar" aria-label={t("drafts.title")} aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={doneCount} className="h-2 flex-1 overflow-hidden rounded-full bg-line">
            <span className="block h-full rounded-full bg-accent transition-[width]" style={{ width: `${(doneCount / items.length) * 100}%` }} />
          </span>
          {doneCount < items.length ? <p className="shrink-0 text-sm text-ink-2">{t("drafts.left", { n: items.length - doneCount })}</p> : null}
        </div>
      ) : null}
      {items.length > 0 ? (
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(15rem,21rem)_minmax(0,1fr)] gap-5">
          <DraftList chapters={chapters} current={current?.key ?? null} onPick={pick} listConfirmable={listConfirmable} onConfirmAll={confirmAll} />
          {current ? (
            <DraftPanel
              key={current.key}
              documentId={params.id}
              revisionId={revisionId}
              item={current}
              texts={edits.get(current.key) ?? null}
              changed={notices.get(current.row.block_id)?.reason ?? null}
              failure={settleFailure ? describeAiError(settleFailure.error, t, `pairs.ai.${settleFailure.action}-failed`) : null}
              makeFailure={current.status === "empty" ? (view.failures.find((failed) => failed.row.block_id === current.row.block_id)?.reason ?? null) : null}
              canRemake={ai.data?.is_on === true && run?.status !== "running"}
              isHeld={held === current.key}
              hasPrevious={findPreviousItem(items, current.key) !== null}
              onEdit={(texts) => editTexts(current.key, texts)}
              onConfirm={(pressedAt) => void confirmItem(current, pressedAt)}
              onDiscard={() => discardItem(current)}
              onRemake={() => remakeItem(current)}
              onPrevious={() => pick(findPreviousItem(items, current.key)?.key ?? current.key)}
              onNext={() => moveOn(current)}
            />
          ) : (
            <DraftsDone title={t("drafts.all-done")} reportHref={buildReportHref(params.id, revisionId)} />
          )}
        </div>
      ) : null}
      {!isLoading && pairs.data && items.length === 0 ? <DraftsDone title={t("drafts.none")} reportHref={buildReportHref(params.id, revisionId)} /> : null}
    </div>
  );
}

interface DraftsDoneProps {
  title: string;
  reportHref: string;
}

function DraftsDone({ title, reportHref }: DraftsDoneProps) {
  const t = useT();
  return (
    <div data-testid="drafts-done" role="status" className="flex flex-col items-center justify-center gap-4 rounded-md border border-line bg-surface px-6 py-16 text-center">
      <span className="flex size-11 items-center justify-center rounded-full bg-status-published-bg text-status-published-ink">
        <Icon name="check" className="size-5" />
      </span>
      <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
      <Link href={reportHref} data-testid="drafts-open-report" className={buttonClass("primary")}>
        {t("drafts.open-report")}
      </Link>
    </div>
  );
}
