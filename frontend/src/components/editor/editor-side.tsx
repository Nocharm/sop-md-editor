// 편집 화면 오른쪽 칸 — 머리의 [미리보기 | 의견 n]으로 둘을 번갈아 보인다(D40). 의견 칸은 차수 요약 · 카드 · 새 의견 쓰기.
// 어느 쪽도 내리지 않는다: 미리보기는 가려진 채 계산 · 굴림 맞춤 · 표 자리가 돌고, 의견 칸은 숨기기만 한다. 쓰던 답글 · 고치던 글 · 새 의견은 이 칸보다 위에서 받는다(side — 편집기가 언어 · version마다 새로 떠도 남게).
// 새 의견은 세 길 — 미리보기에서 글을 골라, 커서가 든 문단 전체에, 문서 전체에.
"use client";

import type { EditorView } from "@codemirror/view";
import { useState } from "react";

import { RoundSummary } from "@/components/review/round-summary";
import { ThreadComposer } from "@/components/review/thread-composer";
import { ThreadPanel } from "@/components/review/thread-panel";
import { Button } from "@/components/ui/button";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { createThread, type AnchorInput, type ThreadView } from "@/lib/api-review";
import { useT, type Translate } from "@/lib/i18n";
import { buildThreadInput, type ComposeDraft } from "@/lib/review-model";
import type { FlushResult } from "@/lib/use-autosave";
import { useCursorBlock } from "@/lib/use-cursor-block";
import type { EditorReview } from "@/lib/use-editor-review";
import type { MediaLoader } from "@/lib/use-media-blobs";
import type { UsePreviewResult } from "@/lib/use-preview";
import type { SideWork } from "@/lib/use-side-work";

import { PreviewPane } from "./preview-pane";

const TAB_CLASS =
  "inline-flex h-7 items-center gap-1 px-2.5 text-xs whitespace-nowrap text-ink-2 hover:bg-hover aria-pressed:bg-accent-soft aria-pressed:font-medium aria-pressed:text-accent-soft-ink";

/** 친 글을 먼저 저장하지 못해 의견을 보내지 않았다 — failure는 저장이 안 된 까닭 */
class UnsavedTypingError extends Error {
  constructor(readonly failure: unknown) {
    super("the typing could not be saved before posting the comment");
    this.name = "UnsavedTypingError";
  }
}

function describePostError(error: unknown, t: Translate): string {
  if (error instanceof UnsavedTypingError) return t("revision.action.save-failed", { reason: describeApiError(error.failure, t) });
  return describeApiError(error, t);
}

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
  side: SideWork;
  review: EditorReview;
  openCount: number; // 이 언어의 열린 의견 수
  preview: UsePreviewResult;
  view: EditorView | null;
  mediaLoader: MediaLoader;
  revisionId: number;
  lang: DocLang;
  flush: () => Promise<FlushResult>;
  onSelectLine: (line: number) => void; // 미리보기의 블록 → 원문 그 줄
  onOpenFlowchart: ((line: number) => void) | null; // 두 번 누른 흐름도 → 그리기 창, null이면 고칠 수 없다
  onEditRound: () => void; // 차수 창을 연다
}

export function EditorSide({
  isShown,
  side,
  review,
  openCount,
  preview,
  view,
  mediaLoader,
  revisionId,
  lang,
  flush,
  onSelectLine,
  onOpenFlowchart,
  onEditRound,
}: EditorSideProps) {
  const t = useT();
  const { tab, showTab, cards, compose } = side;
  const { draft, isBusy: isPosting, error: postError } = compose;
  const [postedId, setPostedId] = useState<number | null>(null); // 방금 남긴 의견 — 쓰기 칸이 사라진 자리의 포커스를 그 카드로
  const isThreads = tab === "threads";
  const cursorBlockId = useCursorBlock(isShown && isThreads ? view : null, preview);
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
      if (error instanceof ApiError && error.code !== null) review.reload(); // 그 사이 차수가 닫혔거나 판이 얼었다 — 단추를 서버와 맞춘다. 까닭은 쓰기 칸이 보인다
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
      error={postError ? describePostError(postError, t) : null}
      lockedReason={isDraftLocked ? t(review.round?.state === "open" ? "review.readonly.not-participant" : "review.readonly.no-round") : null}
      onChange={compose.change}
      onSubmit={() => void handlePost()}
      onCancel={compose.cancel}
    />
  ) : null;

  return (
    <div className={isShown ? "flex min-h-0 min-w-0 flex-col gap-2" : "hidden"}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <div role="group" aria-label={t("review.side-toggle")} className="inline-flex divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface">
          <button type="button" data-testid="editor-side-preview" aria-pressed={!isThreads} onClick={() => showTab("preview")} className={TAB_CLASS}>
            {t("editor.preview")}
          </button>
          <button type="button" data-testid="editor-side-threads" aria-pressed={isThreads} onClick={() => showTab("threads")} className={TAB_CLASS}>
            {t("review.panel")} <span data-testid="editor-thread-count">{openCount}</span>
          </button>
        </div>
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
      </div>
      {/* 둘을 한 칸에 겹친다 — 가려진 미리보기도 제 크기로 놓여 있어야 굴림을 맞춘다 */}
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] *:[grid-area:1/1]">
        <PreviewPane
          isHidden={!isShown}
          isCovered={isThreads}
          pick={canComment || canSuggest ? { canComment, canSuggest, isPaused: isPosting, onPick: startDraft } : null}
          mediaLoader={mediaLoader}
          html={preview.html}
          pending={preview.pending}
          isLoaded={preview.isLoaded}
          error={preview.error}
          view={view}
          onSelectLine={onSelectLine}
          onOpenFlowchart={onOpenFlowchart}
        />
        <div className={isThreads ? "min-h-0 min-w-0" : "hidden"}>
          <ThreadPanel
            threads={review.threads}
            error={review.threadsError}
            selectedId={review.selectedId}
            revealKey={review.revealKey}
            focusKey={postedId === null ? null : String(postedId)}
            focusBlockId={cursorBlockId}
            canWrite={canComment || canSuggest}
            work={cards}
            top={
              <RoundSummary
                round={review.round}
                actions={actions}
                error={review.overviewError}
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
      </div>
    </div>
  );
}
