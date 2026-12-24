// 검토 화면(판 하나 · 한 언어) — 왼쪽 미리보기(읽기)에서 글을 골라 의견 · 고침 제안을, 오른쪽 의견 칸에서 답글 · 거절 · 닫기를 하고, 다 보면 "검토 끝". 두 칸이 따로 구른다.
// 무엇을 할 수 있는지는 서버 actions만 따른다. 받기 · 받기 취소는 원문을 바꾸는 일이라 편집 화면에서만(카드에 고리). 탭으로 돌아오면 다시 읽되 읽던 것 · 쓰던 글은 그대로 두고, 그 사이 원문이 바뀌었으면 띠로 알려 사람이 새로 본다.
"use client";

import { useMemo, useState, type MouseEvent } from "react";

import { PreviewHtml } from "@/components/preview-html";
import { PublishedBanner } from "@/components/revisions/published-banner";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { ApiError, describeApiError } from "@/lib/api";
import { getSource, type DocLang, type RevisionDetail } from "@/lib/api-documents";
import { createPreview } from "@/lib/api-preview";
import { createThread, getReviewOverview, listThreads, setRoundDone, type AnchorInput, type ThreadAction, type ThreadView } from "@/lib/api-review";
import { findBlock, findBlockAt, findFlowText, findMarkRange, findMarkTarget, isPointInRange, MAX_QUOTE_LENGTH, readTopBlock } from "@/lib/block-text";
import { followWithin } from "@/lib/doc-links";
import { useT } from "@/lib/i18n";
import { pickOtherLang } from "@/lib/lang-switch-model";
import { getPickKey, readPickedText, releaseFlowPart, selectFlowPart, type PickedText } from "@/lib/picked-text";
import { describeReviewError } from "@/lib/review-errors";
import {
  buildThreadInput,
  pickActiveRound,
  pickNextThread,
  placeThread,
  toSelectedMark,
  toTextMark,
  type ComposeDraft,
  type ThreadRequest,
} from "@/lib/review-model";
import { sendThreadRequest } from "@/lib/thread-requests";
import { useFlowTexts } from "@/lib/use-flow-texts";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useLangShortcut } from "@/lib/use-lang-shortcut";
import { useMediaBlobs, useMediaLoader } from "@/lib/use-media-blobs";
import { useOnEarlierAnswer } from "@/lib/use-on-earlier-answer";
import { useOnVisible } from "@/lib/use-on-visible";
import { useReveal } from "@/lib/use-reveal";
import { useTextHighlights } from "@/lib/use-text-highlights";
import { useTextSelection } from "@/lib/use-text-selection";
import { useUnsentWork } from "@/lib/use-unsent-work";

import { ReviewHeader } from "./review-header";
import { SelectionToolbar, TOOLBAR_SIZE } from "./selection-toolbar";
import { ThreadComposer } from "./thread-composer";
import { ThreadPanel } from "./thread-panel";

const EDITOR_ACTIONS: readonly ThreadAction[] = ["accept", "unaccept"]; // 편집기의 저장 · version과 맞물려 편집 화면에서만 한다

interface ReviewDoc {
  version: number; // 그린 원문의 version — 의견의 닻을 푼 version과 다르면 낡았다
  html: string;
  canWrite: boolean; // 서버 판정 — 이 언어의 작성자(초안)
}

/** 미리보기는 저장된 원문으로 — 검토자에게 원문을 보이지 않고 그린 것만 쓴다 */
async function loadReviewDoc(revisionId: number, lang: DocLang): Promise<ReviewDoc> {
  const { source, version, can_write: canWrite } = await getSource(revisionId, lang);
  const { html } = await createPreview(revisionId, lang, source);
  return { version, html, canWrite };
}

/** 고른 글 — 언어를 바꾸면 앞 언어에서 고른 것은 없는 셈이다 */
interface PickedInLang extends PickedText {
  lang: DocLang;
}

/** 쓰기 칸의 이름 — 이 화면에서 고른 글이 없는 의견은 흐름도 전체와 문서 전체뿐이다 */
function getDraftTitleKey({ kind, anchor }: ComposeDraft): string {
  if (kind === "suggestion") return "review.suggest";
  if (anchor === null) return "review.general";
  return anchor.quote ? "review.comment" : "review.whole-flowchart";
}

function isRuleError(error: unknown): error is ApiError {
  return error instanceof ApiError && error.code !== null;
}

interface ReviewScreenProps {
  revision: RevisionDetail;
  lang: DocLang;
  requestedThreadId: number | null; // 주소의 ?thread — 열 때 고른 채로
  onReloadRevision: () => void;
  onOpenLang: (lang: DocLang) => void;
}

/** 언어를 바꿔도 새로 마운트하지 않는다 — 언어마다 쓰던 의견 · 답글이 남게(자료는 key로 갈린다) */
export function ReviewScreen({ revision, lang, requestedThreadId, onReloadRevision, onOpenLang }: ReviewScreenProps) {
  const t = useT();
  const { id: revisionId } = revision;
  const documentId = revision.document.id;
  const overview = useKeptResource(`review-${revisionId}`, () => getReviewOverview(revisionId));
  const threads = useKeptResource(`review-threads-${revisionId}-${lang}`, () => listThreads(revisionId, lang));
  const doc = useKeptResource(`review-doc-${revisionId}-${lang}`, () => loadReviewDoc(revisionId, lang));
  const [pane, setPane] = useState<HTMLDivElement | null>(null);
  const [pickedText, setPicked] = useState<PickedInLang | null>(null);
  const [focusBlockId, setFocusBlockId] = useState<string | null>(null);
  const [selection, setSelection] = useState({ id: requestedThreadId, count: 0 }); // count — 같은 카드를 다시 골라도 그 글로 굴리게
  const [postedId, setPostedId] = useState<number | null>(null); // 방금 남긴 의견 — 쓰기 칸이 사라진 자리의 포커스를 그 카드로
  const [lost, setLost] = useState<{ lang: DocLang; version: number } | null>(null); // 이 version의 미리보기에서 고른 글을 서버가 못 찾았다
  const [turned, setTurned] = useState<{ lang: DocLang; from: ReturnType<typeof readTopBlock> } | null>(null); // 언어를 바꿀 때 읽던 블록과 그 높이
  const [doneError, setDoneError] = useState<unknown>(null);
  const [isDoneBusy, setIsDoneBusy] = useState(false);
  const { cards, compose, isSending } = useUnsentWork(revisionId, lang);

  const threadList = threads.data?.threads ?? null;
  const html = doc.data?.html ?? "";
  const { draft, isBusy: isPosting, error: postError } = compose;
  const round = pickActiveRound(overview.data?.rounds ?? []);
  const canComment = overview.data?.actions.includes("comment") ?? false;
  const canSuggest = overview.data?.actions.includes("suggest") ?? false;
  const canPick = canComment || canSuggest;
  const selectedThread = threadList?.find((thread) => thread.id === selection.id) ?? null;
  const savedVersion = threads.data?.versions[lang];
  const isLost = lost !== null && lost.lang === lang && lost.version === doc.data?.version;
  const isChanged = isLost || (doc.data !== null && savedVersion !== undefined && savedVersion !== doc.data.version);
  const picked = canPick && !isPosting && pickedText?.lang === lang ? pickedText : null; // 보내는 사이 새로 쓰기 시작하면 앞 의견의 답이 그것을 덮는다
  const revealKey = selectedThread ? `${selectedThread.id}-${selection.count}` : null;

  const mediaLoader = useMediaLoader();
  useMediaBlobs(mediaLoader, pane, html);
  const marks = useMemo(() => (threadList ?? []).flatMap((thread) => (thread.state === "open" ? (toTextMark(thread) ?? []) : [])), [threadList]);
  const draftAnchor = draft?.anchor ?? null;
  const threadMark = useMemo(() => (selectedThread ? toSelectedMark(selectedThread) : null), [selectedThread]);
  useTextHighlights(pane, html, marks, threadMark ?? draftAnchor); // 쓰기 시작하면 고른 카드가 풀린다 — 칸에 포커스가 가면 브라우저의 고르기도 풀려, 쓰는 글의 자리를 여기서 보인다
  useFlowTexts(pane, html, { canPick, label: t("review.flow-texts"), picked: picked?.anchor ?? null });
  useReveal(pane, html ? revealKey : null, (area) => (threadMark ? findMarkTarget(area, threadMark) : null), "center");
  useReveal(pane, html && turned?.lang === lang ? lang : null, (area) => (turned?.from ? findBlock(area, turned.from.block_id) : null), turned?.from?.top ?? 0);
  useTextSelection(pane, (range, pressed) => {
    const next = range && pane && canPick ? readPickedText(pane, range, TOOLBAR_SIZE, pressed) : null;
    setPicked(next ? { ...next, lang } : null);
    if (next) setFocusBlockId(next.anchor.block_id);
  });
  useOnVisible(() => {
    overview.reload();
    threads.reload();
    onReloadRevision();
  });
  useOnEarlierAnswer(`${revisionId}-${lang}`, isSending, () => {
    threads.reload();
    overview.reload();
  });
  const otherLang = pickOtherLang(revision.sources.map((source) => source.lang), lang);
  useLangShortcut(otherLang ? () => openLang(otherLang) : null);

  // 두 언어의 짝 블록은 표지가 같다 — 읽던 문단을 같은 높이에서 이어 본다(U16). 아직 다 읽지 못한 언어에서 되돌아오면 떠난 자리로
  function openLang(next: DocLang) {
    setTurned({ lang: next, from: (pane ? readTopBlock(pane) : null) ?? turned?.from ?? null });
    onOpenLang(next);
  }

  function selectThread(id: number | null) {
    setSelection(({ count }) => ({ id, count: count + 1 }));
  }

  function handleSelect(thread: ThreadView) {
    selectThread(thread.id);
    if (thread.anchor.block_id !== null) setFocusBlockId(thread.anchor.block_id);
  }

  function clearLost() {
    setLost((current) => (current?.lang === lang ? null : current));
  }

  function handleRefresh() {
    setPicked(null);
    clearLost();
    doc.reload();
    threads.reload();
    overview.reload();
    onReloadRevision();
  }

  // 칠한 글을 누르면 그 카드로. 겹쳐 있으면 짧은 것부터, 다시 누르면 다음 것. 흐름도에서는 의견을 남길 수 있으면 누른 글(빈 곳이면 흐름도 전체)도 골라진다
  function handleDocClick(event: MouseEvent<HTMLDivElement>) {
    const { target, clientX, clientY } = event;
    if (!pane || !(target instanceof Element) || target.closest("a, [data-selection-tool]")) return;
    if (window.getSelection()?.isCollapsed === false) return; // 글을 고르는 중
    const blockId = findBlockAt(target)?.dataset.blockId ?? null;
    const flowText = findFlowText(target);
    setFocusBlockId(blockId);
    const hits = (threadList ?? []).filter((thread) => {
      const mark = thread.state === "open" && thread.anchor.block_id === blockId ? toTextMark(thread) : null;
      const range = mark ? findMarkRange(pane, mark) : null;
      if (!range) return false;
      return flowText ? findFlowText(range.startContainer) === flowText : isPointInRange(range, clientX, clientY); // 상자는 글 밖을 눌러도 그 상자다
    });
    const next = pickNextThread(hits, selection.id);
    if (next) selectThread(next.id);
    if (canPick) selectFlowPart(target); // 도구는 끌어 고른 것과 같은 길로 뜬다(useTextSelection)
  }

  // 링크가 있는 흐름도 상자 — 누름은 고르기라 도구에서 간다
  function handleFollow(blockId: string) {
    document.getSelection()?.removeAllRanges();
    setPicked(null);
    if (pane) followWithin(pane, blockId);
  }

  function startDraft(kind: ComposeDraft["kind"], anchor: AnchorInput | null) {
    compose.start(kind, anchor);
    setPicked(null);
    selectThread(null);
  }

  // 서버 답을 목록에 — 의견째 지워졌으면(null) 뺀다
  function placeAnswer(id: number, answer: ThreadView | null) {
    threads.update((current) => ({
      ...current,
      threads: answer ? placeThread(current.threads, answer) : current.threads.filter((thread) => thread.id !== id),
    }));
    overview.reload(); // 열린 수 · 다른 언어의 따라 고칠 것
  }

  async function handlePost() {
    let created: ThreadView;
    try {
      created = await compose.post((sent) => createThread(revisionId, buildThreadInput(lang, sent)));
    } catch (error) {
      if (isRuleError(error) && error.code === "review_anchor_not_found" && doc.data) setLost({ lang, version: doc.data.version });
      threads.reload(); // 답이 끊겼으면 이미 달렸는지 목록에서 보인다. 까닭은 쓰기 칸이 보인다
      overview.reload(); // 그 사이 차수가 닫혔거나 판이 얼었다 — 단추를 서버와 맞춘다
      return;
    }
    clearLost();
    placeAnswer(created.id, created);
    setSelection((current) => (current.id === null ? { id: created.id, count: current.count + 1 } : current)); // 기다리는 사이 다른 카드를 골랐으면 그대로 둔다
    setPostedId(created.id);
  }

  async function handleRequest(thread: ThreadView, request: ThreadRequest): Promise<void> {
    try {
      placeAnswer(thread.id, await sendThreadRequest(thread, request)); // 받기 · 받기 취소는 EDITOR_ACTIONS로 가려 오지 않는다
    } catch (error) {
      threads.reload(); // 남이 먼저 처리했거나, 답이 끊겼어도 서버는 했을 수 있다 — 카드를 서버와 맞추고 까닭은 카드가 보인다
      throw error;
    }
  }

  async function handleDone(roundId: number, isDone: boolean) {
    setIsDoneBusy(true);
    setDoneError(null);
    try {
      const updated = await setRoundDone(roundId, isDone);
      overview.update((current) => ({ ...current, rounds: current.rounds.map((entry) => (entry.id === updated.id ? updated : entry)) }));
    } catch (error) {
      setDoneError(error);
      if (isRuleError(error)) overview.reload();
    } finally {
      setIsDoneBusy(false);
    }
  }

  const readonlyReason = t(round?.state === "open" ? "review.readonly.not-participant" : "review.readonly.no-round");
  let guide: string | null = null;
  if (canPick) guide = t(canSuggest ? "review.guide" : "review.guide-comment");
  else if (overview.data) guide = readonlyReason;
  // 쓰는 사이 차수가 닫혔거나 검토자에서 빠졌다 — 보낼 수 없는 글은 읽기 전용으로 남긴다. 새 차수가 열리면 다시 보낼 수 있다
  const isDraftLocked = draft !== null && overview.data !== null && !(draft.kind === "suggestion" ? canSuggest : canComment);
  const editorHref = `/documents/${documentId}/revisions/${revisionId}?lang=${lang}`;

  return (
    // 창 높이에 맞춘 틀(편집 화면과 같게) — 머리 · 띠를 뺀 나머지를 두 칸이 나누고 저마다 구른다
    <div className="flex h-[calc(100dvh-3rem)] min-h-[36rem] min-w-0 flex-col gap-3">
      <ReviewHeader
        revision={revision}
        lang={lang}
        round={round}
        canComment={canComment}
        isPosting={isPosting}
        editorHref={doc.data?.canWrite ? editorHref : null}
        isDoneBusy={isDoneBusy}
        doneError={doneError}
        onOpenLang={openLang}
        onAddGeneral={() => startDraft("comment", null)}
        onDone={(isDone) => {
          if (round) void handleDone(round.id, isDone);
        }}
      />
      {revision.state === "published" ? <PublishedBanner revision={revision} /> : null}
      {overview.error ? (
        <p data-testid="review-overview-error" role="alert" className="text-sm text-danger">
          {describeApiError(overview.error, t)}
        </p>
      ) : null}
      {guide ? (
        <div className="flex items-start gap-1.5 text-sm text-ink-3">
          <Icon name={canPick ? "hint" : "lock"} className="mt-0.5" />
          <p data-testid={canPick ? "review-guide" : "review-readonly-reason"} title={canPick && html.includes('class="md-flow-figure"') ? t("review.guide-flow") : undefined}>
            {guide}
          </p>
        </div>
      ) : null}
      {isChanged ? (
        <div data-testid="review-stale-bar" role="status" className="flex flex-wrap items-center gap-2 border-l-2 border-warn bg-sunken px-3 py-1.5 text-sm">
          <span>{t("review.changed")}</span>
          <Button size="sm" data-testid="review-refresh" disabled={doc.isFetching} aria-busy={doc.isFetching} onClick={handleRefresh}>
            {t("review.refresh")}
          </Button>
        </div>
      ) : null}
      <div className="grid min-h-0 flex-1 auto-rows-[minmax(0,1fr)] gap-4 lg:grid-cols-[minmax(0,1fr)_clamp(380px,30vw,420px)]">
        <div
          ref={setPane}
          role="region"
          aria-label={t("review.document")}
          aria-busy={doc.isFetching}
          data-testid="review-doc"
          onMouseDown={canPick ? releaseFlowPart : undefined}
          onClick={handleDocClick}
          className="relative h-full min-h-0 min-w-0 overflow-auto rounded-md border border-line bg-surface px-5 py-4"
        >
          {doc.error ? (
            <p data-testid="review-doc-error" role="alert" className="mb-2 text-sm text-danger">
              {t("review.document-error", { reason: describeApiError(doc.error, t) })}
            </p>
          ) : null}
          {doc.isLoading ? (
            <p data-testid="review-doc-loading" className="text-sm text-ink-3">
              {t("common.loading")}
            </p>
          ) : null}
          {doc.data ? <PreviewHtml html={html} picksBoxes={canPick} /> : null}
          {picked ? (
            <SelectionToolbar
              key={getPickKey(picked)}
              place={picked.place}
              takesFocus={picked.how === "flow-keys"}
              canComment={canComment}
              canSuggest={canSuggest && picked.anchor.quote !== ""}
              isTooLong={Array.from(picked.anchor.quote).length > MAX_QUOTE_LENGTH}
              onComment={() => startDraft("comment", picked.anchor)}
              onSuggest={() => startDraft("suggestion", picked.anchor)}
              linkTo={picked.linkTo}
              onFollow={handleFollow}
              onClose={() => setPicked(null)}
            />
          ) : null}
        </div>
        <ThreadPanel
          threads={threadList}
          error={threads.error}
          selectedId={selection.id}
          revealKey={revealKey}
          focusKey={postedId === null ? null : String(postedId)}
          focusBlockId={focusBlockId}
          work={cards}
          hiddenActions={EDITOR_ACTIONS}
          buildOpenHref={(thread) => `${editorHref}&thread=${thread.id}`}
          composer={
            draft ? (
              <ThreadComposer
                key={`${lang}-${draft.turn}`} // 다시 고르면(같은 자리라도) 새 칸에 포커스를 — 글은 초안이 들고 있다
                kind={draft.kind}
                title={t(getDraftTitleKey(draft))}
                quote={draft.anchor?.quote ?? ""}
                body={draft.body}
                suggestion={draft.suggestion}
                submitLabel={t("review.compose.submit")}
                isBusy={isPosting}
                error={postError ? describeReviewError(postError, t) : null}
                lockedReason={isDraftLocked ? readonlyReason : null}
                onChange={compose.change}
                onSubmit={() => void handlePost()}
                onCancel={compose.cancel}
              />
            ) : null
          }
          onSelect={handleSelect}
          onRequest={handleRequest}
        />
      </div>
    </div>
  );
}
