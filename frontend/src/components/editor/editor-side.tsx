// 편집 화면 오른쪽 칸 — 머리의 [미리보기 | 의견 n] [Word | PDF]로 번갈아 보인다(D40 · D67 · S23 — 원본 둘은 들여온 판에만). 의견 칸은 차수 요약 · 카드 · 새 의견 쓰기.
// 어느 쪽도 내리지 않는다: 미리보기는 가려진 채 계산 · 굴림 맞춤 · 표 자리가 돌고, 의견 칸은 숨기기만 하며, 원래 Word는 처음 열 때 그린 뒤 보이지만 않게 한다(다시 그리면 몇 초다). 쓰던 답글 · 고치던 글 · 새 의견은 이 칸보다 위에서 받는다(side — 편집기가 언어 · version마다 새로 떠도 남게).
// 크게 대조(isComparing, S14)면 두 칸 폭을 다 써서 원본을 왼쪽에, 미리보기를 오른쪽에 나란히 — 둘이 서로의 굴림을 따라가고 한쪽을 누르면 다른 쪽도 그 문단을 표시한다.
// 새 의견은 세 길 — 미리보기에서 글을 골라, 커서가 든 문단 전체에, 문서 전체에.
"use client";

import type { EditorView } from "@codemirror/view";
import { useState } from "react";

import { RoundSummary } from "@/components/review/round-summary";
import { ThreadComposer } from "@/components/review/thread-composer";
import { ThreadPanel } from "@/components/review/thread-panel";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import type { DocLang, RevisionImport } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { createThread, type AnchorInput, type ThreadView } from "@/lib/api-review";
import { UnsavedTypingError } from "@/lib/autosave-model";
import { useT, type Translate } from "@/lib/i18n";
import { describeReviewError } from "@/lib/review-errors";
import { buildThreadInput, type ComposeDraft } from "@/lib/review-model";
import type { TextSpot } from "@/lib/text-places";
import type { FlushResult } from "@/lib/use-autosave";
import { useCursorBlock } from "@/lib/use-cursor-block";
import { useCursorWord } from "@/lib/use-cursor-word";
import type { EditorReview } from "@/lib/use-editor-review";
import { useCompareMark } from "@/lib/use-compare-follow";
import type { MediaLoader } from "@/lib/use-media-blobs";
import { useOnEarlierAnswer } from "@/lib/use-on-earlier-answer";
import { useOriginalPrint } from "@/lib/use-original-print";
import type { UsePreviewResult } from "@/lib/use-preview";
import { usePreviewChanges } from "@/lib/use-preview-changes";
import type { SideWork } from "@/lib/use-side-work";

import { ChangePeek } from "./change-peek";
import { OriginalSide } from "./original-side";
import { OriginalActions, OriginalTabs, SIDE_TAB_CLASS, SIDE_TABS_CLASS } from "./original-tabs";
import { PreviewPane } from "./preview-pane";
import type { ResizeTable } from "./table-borders";

/** 쓰기 칸의 이름 — 문단 전체 의견은 고른 글이 없으니 보인 미리보기에서 그 문단의 줄(1부터)을 적는다 */
function describeDraft({ kind, anchor }: ComposeDraft, blocks: readonly BlockInfo[], t: Translate): string {
  if (kind === "suggestion") return t("review.suggest");
  if (anchor === null) return t("review.general");
  if (anchor.quote) return t("review.comment");
  const block = blocks.find(({ id }) => id === anchor.block_id);
  return block ? t("review.paragraph-line", { line: block.line_start + 1 }) : t("review.add-paragraph");
}

interface EditorSideProps {
  isShown: boolean; // 거짓이면 칸째 숨는다
  isComparing: boolean; // 크게 대조 — 원문 칸을 가리고 이 칸이 두 칸 폭을 쓴다
  side: SideWork;
  review: EditorReview;
  openCount: number; // 이 언어의 열린 의견 수
  imported: RevisionImport | null; // Word에서 들여온 판이면 — 원래 Word 칸이 생긴다
  preview: UsePreviewResult;
  view: EditorView | null;
  mediaLoader: MediaLoader;
  revisionId: number;
  lang: DocLang;
  flush: () => Promise<FlushResult>;
  onSelectLine: (line: number) => void; // 미리보기의 블록 → 원문 그 줄
  onSelectText: (spot: TextSpot) => boolean; // 미리보기의 글자 → 원문 그 글자, 자리를 모르면 거짓
  onOpenFlowchart: ((line: number) => void) | null; // 두 번 누른 흐름도 → 그리기 창, null이면 고칠 수 없다
  onResizeTable: ResizeTable | null; // 미리보기에서 옮긴 열 경계 → 원문의 구분 줄, null이면 고칠 수 없다
  onEditRound: () => void; // 차수 창을 연다
  onRevisionChanged: () => void; // 원본의 출력물을 올리거나 지웠다 — 판을 다시 읽는다
}

export function EditorSide({
  isShown,
  isComparing,
  side,
  review,
  openCount,
  imported,
  preview,
  view,
  mediaLoader,
  revisionId,
  lang,
  flush,
  onSelectLine,
  onSelectText,
  onOpenFlowchart,
  onResizeTable,
  onEditRound,
  onRevisionChanged,
}: EditorSideProps) {
  const t = useT();
  const { showTab, cards, compose } = side;
  const tab = side.tab === "original" && !imported?.has_file ? "preview" : side.tab;
  const { draft, isBusy: isPosting, error: postError } = compose;
  const [postedId, setPostedId] = useState<number | null>(null); // 방금 남긴 의견 — 쓰기 칸이 사라진 자리의 포커스를 그 카드로
  const isThreads = tab === "threads";
  const isOriginal = tab === "original";
  const original = useOriginalPrint(imported, side.originalKind, side.showOriginal, onRevisionChanged);
  const [previewRoot, setPreviewRoot] = useState<HTMLDivElement | null>(null);
  useOnEarlierAnswer(`${revisionId}-${lang}`, side.isSending, review.reload);
  const cursorBlockId = useCursorBlock(isShown && tab !== "preview" ? view : null, preview);
  useCompareMark(isComparing ? previewRoot : null, preview.html, cursorBlockId);
  const isPreviewSeen = isShown && (tab === "preview" || isComparing);
  useCursorWord(view, isPreviewSeen ? previewRoot : null, preview.html, preview);
  const changes = usePreviewChanges(previewRoot, preview.html, isPreviewSeen);
  const actions = review.overview?.actions ?? [];
  const canComment = actions.includes("comment");
  const canSuggest = actions.includes("suggest");
  // 쓰는 사이 차수가 닫혔거나 빠졌다 — 보낼 수 없는 글은 읽기 전용으로 남긴다. 새 차수가 열리면 다시 보낼 수 있다
  const isDraftLocked = draft !== null && review.overview !== null && !(draft.kind === "suggestion" ? canSuggest : canComment);

  function startDraft(kind: ComposeDraft["kind"], anchor: AnchorInput | null) {
    compose.start(kind, anchor);
    review.selectThread(null);
    showTab("threads");
  }

  async function handlePost() {
    let created: ThreadView;
    try {
      created = await compose.post(async (sent) => {
        const saved = await flush(); // 서버는 고른 글을 저장된 글에서 찾는다 — 미리보기는 저장 안 된 글로도 그린다
        if (!saved.ok) throw new UnsavedTypingError(saved.failure);
        return createThread(revisionId, buildThreadInput(lang, sent));
      });
    } catch (error) {
      if (!(error instanceof UnsavedTypingError)) review.reload(); // 거절이면 단추를 서버와 맞추고, 답이 끊겼으면 이미 달렸는지 목록에서 보인다. 까닭은 쓰기 칸이 보인다
      return;
    }
    review.placeCreated(created);
    setPostedId(created.id);
  }

  const composer = draft ? (
    <ThreadComposer
      key={draft.turn} // 다시 고르면(같은 자리라도) 새 칸에 포커스를 — 글은 초안이 들고 있다
      kind={draft.kind}
      title={describeDraft(draft, preview.blocks, t)}
      quote={draft.anchor?.quote ?? ""}
      body={draft.body}
      suggestion={draft.suggestion}
      submitLabel={t("review.compose.submit")}
      isBusy={isPosting}
      error={postError ? describeReviewError(postError, t) : null}
      lockedReason={isDraftLocked ? t(review.round?.state === "open" ? "review.readonly.not-participant" : "review.readonly.no-round") : null}
      onChange={compose.change}
      onSubmit={() => void handlePost()}
      onCancel={compose.cancel}
    />
  ) : null;

  return (
    <div className={isShown ? `flex min-h-0 min-w-0 flex-col gap-2 ${isComparing ? "[grid-area:1/1/2/-1]" : ""}` : "hidden"}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <div role="group" aria-label={t("review.side-toggle")} className={SIDE_TABS_CLASS}>
          <button type="button" data-testid="editor-side-preview" aria-pressed={tab === "preview"} onClick={() => showTab("preview")} className={SIDE_TAB_CLASS}>
            <Icon name="eye" className="size-3.5" />
            {t("editor.preview")}
            {changes.count > 0 ? (
              <span
                key={changes.count} // 늘 때마다 다시 떠오른다
                data-testid="editor-side-changes"
                title={t("editor.changes.count", { n: changes.count })}
                className="enter-pop min-w-4.5 rounded-full bg-accent px-1.5 text-center text-xs leading-4.5 text-on-accent tabular-nums"
              >
                {changes.count}
              </span>
            ) : null}
          </button>
          <button type="button" data-testid="editor-side-threads" aria-pressed={isThreads} onClick={() => showTab("threads")} className={SIDE_TAB_CLASS}>
            <Icon name="chat" className="size-3.5" />
            {t("review.panel")} <span data-testid="editor-thread-count">{openCount}</span>
          </button>
        </div>
        {imported ? (
          <OriginalTabs
            hasFile={imported.has_file}
            original={original}
            isActive={isOriginal}
            onPick={(kind) => {
              side.showOriginal(kind);
              showTab("original");
            }}
          />
        ) : null}
        {isThreads && canComment ? (
          // 보내는 동안은 새로 시작하지 못한다 — 앞 의견의 답과 뒤섞이지 않게
          <div className="ml-auto flex flex-wrap gap-1.5">
            <Button
              size="sm"
              data-testid="review-paragraph-add"
              disabled={isPosting || cursorBlockId === null}
              title={cursorBlockId === null ? t("review.add-paragraph-hint") : undefined}
              onClick={() => {
                if (cursorBlockId !== null) startDraft("comment", { block_id: cursorBlockId, quote: "", prefix: "", suffix: "", start: 0 });
              }}
            >
              {t("review.add-paragraph")}
            </Button>
            <Button size="sm" data-testid="review-general-add" disabled={isPosting} onClick={() => startDraft("comment", null)}>
              {t("review.add-general")}
            </Button>
          </div>
        ) : null}
        {isOriginal && imported?.has_file ? (
          <div className="flex flex-1 flex-wrap items-center gap-1.5">
            <OriginalActions imported={imported} original={original} />
            <Button size="sm" data-testid="original-compare" onClick={() => side.setComparing(!isComparing)}>
              {t(isComparing ? "original.compare-end" : "original.compare")}
            </Button>
          </div>
        ) : null}
      </div>
      {/* 모두 한 칸에 겹친다 — 가려진 미리보기도 제 크기로 놓여 있어야 굴림을 맞춘다. 크게 대조면 원본이 앞 칸(좁은 창이면 윗줄), 미리보기가 뒤 칸 */}
      <div
        className={`grid min-h-0 flex-1 auto-rows-[minmax(0,1fr)] gap-4 ${isComparing ? "lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" : "grid-cols-[minmax(0,1fr)] *:[grid-area:1/1]"}`}
      >
        <div className="flex min-h-0 min-w-0 flex-col gap-2">
          <PreviewPane
            rootRef={setPreviewRoot}
            isHidden={!isShown}
            isCovered={tab !== "preview" && !isComparing}
            pick={canComment || canSuggest ? { canComment, canSuggest, isPaused: isPosting, onPick: startDraft } : null}
            mediaLoader={mediaLoader}
            html={preview.html}
            pending={preview.pending}
            isLoaded={preview.isLoaded}
            error={preview.error}
            view={view}
            onSelectLine={onSelectLine}
            onSelectText={onSelectText}
            onOpenFlowchart={onOpenFlowchart}
            tables={preview.tables}
            onResizeTable={onResizeTable}
          />
        </div>
        <div className={isThreads ? "min-h-0 min-w-0" : "hidden"}>
          <ThreadPanel
            threads={review.threads}
            error={review.threadsError}
            selectedId={review.selectedId}
            revealKey={review.revealKey}
            focusKey={postedId === null ? null : String(postedId)}
            focusBlockId={cursorBlockId}
            work={cards}
            top={
              <RoundSummary
                round={review.round}
                actions={actions}
                error={review.overviewError}
                isMailOn={review.overview?.is_mail_on ?? true}
                onEdit={onEditRound}
                onChanged={review.placeRound}
                onReload={review.reload}
              />
            }
            composer={composer}
            onSelect={(thread) => review.selectThread(thread.id)}
            onRequest={review.sendRequest}
          />
        </div>
        {imported?.has_file ? (
          <div className={`relative min-h-0 min-w-0 ${isOriginal ? "" : "invisible"} ${isComparing ? "order-first" : ""}`}>
            <OriginalSide
              key={imported.import_id}
              importId={imported.import_id}
              original={original}
              lang={lang}
              isActive={isShown && isOriginal}
              cursorBlockId={cursorBlockId}
              readBlocks={preview.readBlocks}
              onSelectLine={onSelectLine}
              beside={isComparing ? previewRoot : null}
            />
            {isOriginal && changes.latest ? (
              // PDF에는 오른쪽 아래에 배율 막대가 있다 — 그 위에 뜬다
              <div className={`enter-pop absolute right-4 left-4 z-10 ${original.shown === "print" ? "bottom-14" : "bottom-4"}`}>
                <ChangePeek change={changes.latest} turn={changes.turn} onOpen={() => showTab("preview")} onDone={changes.dismiss} />
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
