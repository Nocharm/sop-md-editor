// 짝 보기 화면 — /documents/[id]/revisions/[rid]/pairs?block=<표지>. 두 언어의 같은 블록을 한 행에 나란히(서버가 짝지은 행 그대로), 살펴볼 행(어긋남 · 확인하지 않은 AI 초안)은 이전 · 다음으로 오간다. ?block이 있으면 그 행으로 가서 고른다.
// 번역 안 한 블록의 AI 초안을 만들고(둘씩, 화면을 떠나면 끊는다) 원문과 나란히 읽어 행마다 · 장마다 확인하거나 버린다(D74 · D75) — 자료와 요청은 use-pair-work, 여기는 고른 행 · 묻는 일 · 옮겨 가기만.
// 위의 대시보드(check-dashboard, 설계 S32)에서 번역 점검(안 본 짝을 묻고 의심만 행에 단다)과 번역 제안을 시키고 볼 까닭마다 다음 행으로 간다. 의심 행은 "문제없음"으로 닫는다(D80 · D81) — 의심이 없는 짝에는 아무 표시도 없다. 대시보드가 굴러 사라지면 얇은 줄(check-bar)이 따라온다.
// 칸을 두 번 누르면 그 언어 편집 화면의 그 줄로, 언어 탭은 고른 행의 그 언어 줄(없으면 0)로 간다. 돌아오면(뒤로) 그 행에서 이어 본다.
"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { CheckBar } from "@/components/pairs/check-bar";
import { CheckDashboard } from "@/components/pairs/check-dashboard";
import { CheckNotes } from "@/components/pairs/check-notes";
import { PairTable } from "@/components/pairs/pair-table";
import { LangTabs, type LangTabTarget } from "@/components/editor/lang-tabs";
import { IconButton } from "@/components/ui/icon-button";
import { StatusChip } from "@/components/ui/status-chip";
import { buildDraftPlan } from "@/lib/ai-run-model";
import { ApiError, describeApiError } from "@/lib/api";
import { getRevision, type DocLang } from "@/lib/api-documents";
import { getPairLine, type PairRow } from "@/lib/api-pairs";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { buildDraftsHref, buildReportHref, buildSourceHref, LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";
import { findNextLook, type LookKind } from "@/lib/pair-progress";
import {
  buildPairView,
  countChanged,
  findNextDraft,
  hasDraft,
  judgeConfirm,
  listMismatchRows,
  listRowDrafts,
  NO_NOTICES,
  stepMismatch,
  type PairAsk,
  type PairRequest,
} from "@/lib/pairs-model";
import { drawBar } from "@/lib/motion";
import { scrollToRow } from "@/lib/row-view";
import { rollInto } from "@/lib/use-roll";
import { useApiResource } from "@/lib/use-api-resource";
import { useDiffHighlights } from "@/lib/use-diff-highlights";
import { useInView } from "@/lib/use-in-view";
import { useLatestTurn } from "@/lib/use-latest-turn";
import { useMediaBlobs, useMediaLoader } from "@/lib/use-media-blobs";
import { usePairWork } from "@/lib/use-pair-work";
import { useStableHandler } from "@/lib/use-stable-handler";

const NO_ROWS: readonly PairRow[] = [];

/** 그 행의 그 언어 줄 — 칸이 있으면 첫 줄, 빠졌으면 서버가 알린 넣을 자리(짝 없음 검사의 줄), 그것도 없으면 null */
function pickLine(row: PairRow, lang: DocLang): number | null {
  const side = row[lang];
  if (side) return side.line;
  return row.issues.find((issue) => issue.lang === lang && issue.code === "pair_missing")?.line ?? null;
}

export default function PairsPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const arrival = useSearchParams().get("block"); // 편집 화면의 검사에서 넘어올 때, 또는 편집 화면에 다녀올 때 보던 문단
  const router = useRouter();
  const revisionId = Number(params.rid);
  const { data: revision } = useApiResource(`revision-${revisionId}`, () => getRevision(revisionId));
  const { pairs, ai, run, settling, settleFailure, closing, dismissFailure, startRun, stopRun, settle, clearNotice, dismiss } = usePairWork(revisionId);
  const [selected, setSelected] = useState<string | null>(null); // 고른 행의 블록 표지
  const [ask, setAsk] = useState<PairAsk | null>(null);
  const [followed, setFollowed] = useState<string | null>(null); // 이미 고른 ?block — 주소가 바뀔 때만 따라간다
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  if (arrival !== followed) {
    setFollowed(arrival);
    if (arrival !== null) setSelected(arrival);
  }

  const rows = pairs.data?.rows ?? NO_ROWS;
  const notices = pairs.data?.notices ?? NO_NOTICES;
  const state = ai.data;
  const confirmed = pairs.data?.confirmed;
  const mismatches = useMemo(() => listMismatchRows(rows), [rows]);
  const view = useMemo(() => buildPairView(rows, { state, run, settling, notices, confirmed, ask, closing }), [rows, state, run, settling, notices, confirmed, ask, closing]);
  const selectedIndex = rows.findIndex((row) => row.block_id === selected);
  const current = selectedIndex === -1 ? null : selectedIndex; // 고른 행이 다시 읽은 목록에 없으면 고르지 않은 것과 같다
  const mediaLoader = useMediaLoader();
  useMediaBlobs(mediaLoader, root, rows);
  useDiffHighlights(root, rows);
  const [dashboardRef, isDashboardShown] = useInView();
  const takeTurn = useLatestTurn();

  function findRow(blockId: string): PairRow | undefined {
    return rows.find((row) => row.block_id === blockId);
  }

  function findRowElement(blockId: string): HTMLElement | null {
    return root?.querySelector<HTMLElement>(`[data-row-id="${blockId}"]`) ?? null;
  }

  function select(blockId: string) {
    setSelected(blockId);
    setAsk((current) => (current?.blockId === blockId ? current : null)); // 다른 행으로 가면 묻던 것은 걷는다
  }

  /** 고르고 포커스를 그 행에 — 누른 단추가 사라져도 글쇠가 거기서 이어진다 */
  function stayOn(blockId: string) {
    select(blockId);
    findRowElement(blockId)?.focus({ preventScroll: true });
  }

  function showRow(blockId: string, align: ScrollLogicalPosition) {
    const element = findRowElement(blockId);
    if (element) scrollToRow(element, align);
  }

  function goTo(blockId: string, align: ScrollLogicalPosition) {
    stayOn(blockId);
    showRow(blockId, align);
  }

  /** 멀리 있는 행을 찾아간다 — 짧게 굴러가 그 행에 막대를 긋는다. 글쇠로 이어서 훑을 때는 쓰지 않는다 */
  function rollToRow(blockId: string) {
    const element = findRowElement(blockId);
    if (element) rollInto(document.documentElement, () => scrollToRow(element, "center"), () => drawBar(element));
  }

  // 마우스로 눌렀으면 포커스도 그 행으로 — 이어 친 Enter가 그 초안을 확인한다. 글쇠로 눌렀으면(detail 0) 단추에 둔다: 거듭 쳐서 훑는 사람의 둘째 Enter가 지나가는 초안을 확인하지 않게
  function handleStep(direction: 1 | -1, isByMouse: boolean) {
    const next = stepMismatch(rows, current, direction);
    if (next === null) return;
    const { block_id: blockId } = rows[next];
    if (isByMouse) {
      stayOn(blockId);
      rollToRow(blockId);
      return;
    }
    select(blockId);
    showRow(blockId, "center");
  }

  function lookAt(blockId: string) {
    stayOn(blockId);
    rollToRow(blockId);
  }

  function handleNextDraft() {
    const next = findNextDraft(rows, selected, view.writable, settling) ?? findNextDraft(rows, null, view.writable, settling);
    if (next !== null) lookAt(next);
  }

  /** 볼 까닭 하나를 거듭 누르며 돈다 — 확인할 번역은 내가 확인할 것만 */
  function handleLook(kind: LookKind) {
    if (kind === "draft" && view.writable.length > 0) return handleNextDraft();
    const next = findNextLook(rows, current, kind);
    if (next !== null) lookAt(next);
  }

  function makeDraft(blockId: string, lang: DocLang) {
    const plan = state ? buildDraftPlan(state, lang, blockId) : null;
    if (!plan) return;
    setAsk(null);
    startRun(plan);
    stayOn(blockId);
  }

  function confirmRow(blockId: string, lang: DocLang | null, isMovingOn: boolean, pressedAt: number) {
    const row = findRow(blockId);
    if (!row || settling.has(blockId)) return;
    const drafts = listRowDrafts(row, view.writable);
    const targets = drafts.filter((draft) => lang === null || draft.lang === lang);
    if (targets.length === 0) return;
    const turn = judgeConfirm(notices.get(blockId), pressedAt);
    if (turn === "clear") clearNotice(blockId, pressedAt);
    if (turn !== "confirm") return;
    setAsk(null); // 버릴지 묻던 행을 확인했다 — 남은 물음에 답하면 확인한 글이 버려진다
    settle("confirm", targets);
    const confirmed = findRowElement(blockId);
    if (confirmed) drawBar(confirmed, "done");
    const next = isMovingOn && targets.length === drafts.length ? findNextDraft(rows, blockId, view.writable, settling) : null;
    if (next === null) stayOn(blockId);
    else goTo(next, "nearest");
  }

  // 취소하면 물은 단추로 — 행으로 돌리면 이어 친 Enter가 버리려던 초안을 확인한다. 그사이 그 단추가 없어졌으면(다른 탭이 확인함) 행으로
  function answerAsk(isYes: boolean) {
    if (!ask) return;
    setAsk(null);
    if (isYes) settle(ask.action, ask.targets);
    const trigger = isYes ? null : findRowElement(ask.blockId)?.querySelector<HTMLButtonElement>(`[data-asks="${ask.trigger}"]:enabled`);
    if (trigger) trigger.focus({ preventScroll: true });
    else stayOn(ask.blockId);
  }

  // 이 언어에 초안을 넣는 동안에는(다 돌고 다시 읽을 때까지) 아는 줄이 넣은 만큼 밀려 있다 — 다른 언어의 줄은 그대로라, 그 짝의 지금 줄을 서버에 묻는다
  async function findLine(row: PairRow, lang: DocLang): Promise<number | null> {
    const line = pickLine(row, lang);
    const other = pickOtherLang(LANG_ORDER, lang);
    const from = other && row[other];
    const isMoved = run?.target.kind === "draft" && run.target.lang === lang && (run.status === "running" || pairs.isFetching);
    if (!isMoved || !from) return line;
    try {
      return (await getPairLine(revisionId, other, lang, from.line)).line;
    } catch (error) {
      console.warn("pairs: the line of a block could not be asked again", { status: error instanceof ApiError ? error.status : null });
      return line; // 조금 밀렸을 수 있어도 가까운 자리다
    }
  }

  async function openSource(row: PairRow | undefined, lang: DocLang, fallbackLine: number | null) {
    const isMyTurn = takeTurn();
    const line = (row ? await findLine(row, lang) : null) ?? fallbackLine;
    if (line === null || !isMyTurn()) return; // 줄을 묻는 사이 다른 곳으로 갔다
    if (row) window.history.replaceState(null, "", `?block=${row.block_id}`); // 뒤로 오면 1,700행의 맨 위가 아니라 이 행에서 이어지게
    router.push(buildSourceHref(params.id, revisionId, lang, line));
  }

  function handleTab(target: LangTabTarget) {
    if (target === "report") router.push(buildReportHref(params.id, revisionId));
    else if (target !== "pairs") void openSource(selected === null ? undefined : findRow(selected), target, 0);
  }

  const handleRequest = useStableHandler((request: PairRequest) => {
    switch (request.type) {
      case "select":
        select(request.blockId);
        break;
      case "move":
        goTo(request.blockId, "nearest");
        break;
      case "follow":
        if (findRow(request.blockId)) lookAt(request.blockId);
        break;
      case "open":
        select(request.blockId);
        void openSource(findRow(request.blockId), request.lang, null);
        break;
      case "make":
        makeDraft(request.blockId, request.lang);
        break;
      case "confirm":
        confirmRow(request.blockId, request.lang, request.isMovingOn, request.pressedAt);
        break;
      case "ask-discard": {
        const row = findRow(request.blockId);
        const targets = row ? listRowDrafts(row, view.writable).filter(({ lang }) => lang === request.lang) : [];
        if (targets.length > 0) setAsk({ blockId: request.blockId, trigger: `discard-${request.lang}`, action: "discard", targets, changedCount: 0 });
        break;
      }
      case "ask-chapter": {
        const targets = view.chapters.get(request.blockId);
        if (targets) setAsk({ blockId: request.blockId, trigger: "chapter", action: "confirm", targets, changedCount: countChanged(targets, notices) });
        break;
      }
      case "answer":
        answerAsk(request.isYes);
        break;
      case "dismiss":
        stayOn(request.blockId); // 누른 단추가 바뀌어도 글쇠가 그 행에서 이어진다
        dismiss(request.checkId, request.isDismissed);
        break;
    }
  });

  const canStep = { previous: stepMismatch(rows, current, -1) !== null, next: stepMismatch(rows, current, 1) !== null };
  const rank = current === null ? -1 : mismatches.indexOf(current);
  const langs: DocLang[] = revision ? revision.sources.map((source) => source.lang) : ["en", "ko"];
  return (
    <section className="flex flex-col gap-3">
      <PageHeader
        testId="pairs-header"
        crumbs={[
          { label: t("rail.documents"), href: "/" },
          { label: revision?.document.doc_no ?? t("docs.no-number"), href: `/documents/${params.id}`, testId: "pairs-back" },
        ]}
        title={revision ? revision.document.title : t("pairs.title")}
        meta={
          <>
            {revision ? (
              <>
                <span className="font-mono text-xs text-ink-2">{revision.document.doc_no}</span>
                <span>{formatRevisionLabel(revision, t)}</span>
                <StatusChip state={revision.state} />
              </>
            ) : null}
            <LangTabs langs={langs} addable={[]} current="pairs" busy={false} onSelect={handleTab} onAdd={() => undefined} />
          </>
        }
        actions={
          <span className="flex items-center gap-2 text-sm text-ink-3">
            <span data-testid="pairs-count">{t("pairs.count", { n: mismatches.length })}</span>
            <IconButton icon="chevron-up" size="md" label={t("pairs.prev")} tipSide="below" data-testid="pairs-prev" disabled={!canStep.previous} onClick={(event) => handleStep(-1, event.detail > 0)} className="border border-line-2" />
            <IconButton icon="chevron-down" size="md" label={t("pairs.next")} tipSide="below" data-testid="pairs-next" disabled={!canStep.next} onClick={(event) => handleStep(1, event.detail > 0)} className="border border-line-2" />
          </span>
        }
      />
      {pairs.error ? (
        <p data-testid="pairs-error" className="text-danger">
          {describeApiError(pairs.error, t)}
        </p>
      ) : null}
      {pairs.isLoading ? (
        <p data-testid="pairs-loading" className="text-ink-3">
          {t("common.loading")}
        </p>
      ) : null}
      {pairs.data && arrival !== null && !findRow(arrival) ? (
        <p role="status" data-testid="pairs-block-gone" className="text-sm text-ink-2">
          {t("pairs.block-gone")}
        </p>
      ) : null}
      {pairs.data ? (
        <>
          <div ref={dashboardRef}>
            <CheckDashboard
              rows={rows}
              state={state}
              run={run}
              view={view}
              draftsHref={buildDraftsHref(params.id, revisionId)}
              onStart={startRun}
              onStop={stopRun}
              onLook={handleLook}
              onGoTo={(blockId) => goTo(blockId, "start")}
            />
          </div>
          <CheckNotes state={state} stateError={ai.error} run={run} view={view} settleFailure={settleFailure} dismissFailure={dismissFailure} onGoTo={lookAt} />
          <div ref={setRoot}>
            <PairTable
              rows={rows}
              view={view}
              selected={selected}
              arrival={arrival}
              hasCheck={state !== null && (state.is_on ? state.check.seen + state.check.unseen > 0 : state.check.suspects > 0)}
              bar={
                isDashboardShown ? null : (
                  <CheckBar
                    rows={rows}
                    state={state}
                    run={run}
                    draftCount={view.writable.length > 0 ? view.draftCount : rows.filter(hasDraft).length}
                    position={rank === -1 ? null : t("pairs.position", { n: rank + 1, total: mismatches.length })}
                    canStep={canStep}
                    onStep={handleStep}
                    onLook={handleLook}
                    onStop={stopRun}
                  />
                )
              }
              onRequest={handleRequest}
            />
          </div>
        </>
      ) : null}
    </section>
  );
}
