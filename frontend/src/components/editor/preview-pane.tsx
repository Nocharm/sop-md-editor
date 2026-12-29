// 미리보기 칸 — 서버가 그린 HTML을 걸러 넣고, 그림을 인증 헤더로 채우고, 원문과 굴림을 맞추며, 글자를 누르면 원문의 그 글자로(자리를 모르면 그 줄로). 글을 고르면 그 옆에 의견 도구(할 수 있을 때만), 흐름도를 두 번 누르면 그리기 창(고칠 수 있을 때만).
// 흐름도는 한 번 누르면 상자 · 화살표 글이나(그림의 빈 곳이면) 흐름도 전체가 골라진다(의견을 남길 수 있을 때) — 두 번 누르면 고르기를 거두고 창을 연다.
// 문서 안 링크를 누르면 가리킨 문단으로 — 그 문단을 누른 것처럼 원문의 커서가 가고 미리보기가 따라온다. 링크가 있는 상자는 의견을 남길 수 있는 동안에는 고르기가 먼저라, 고른 뒤 도구에서 간다.
// 고칠 수 있으면 표의 열 경계를 끌어 폭을 정한다(table-borders).
"use client";

import type { EditorView } from "@codemirror/view";
import { useImperativeHandle, useMemo, useRef, useState, type MouseEvent, type Ref } from "react";

import { SelectionToolbar, TOOLBAR_SIZE } from "@/components/review/selection-toolbar";
import { describeApiError } from "@/lib/api";
import type { TableWidths } from "@/lib/api-preview";
import type { AnchorInput } from "@/lib/api-review";
import { findBlock, MAX_QUOTE_LENGTH, readTextSpot } from "@/lib/block-text";
import { CHANGE_LAYER } from "@/lib/change-marks";
import { flashBlock, readPressedLink } from "@/lib/doc-links";
import { useT } from "@/lib/i18n";
import { getPickKey, readPickedText, releaseFlowPart, selectFlowPart, type PickedText } from "@/lib/picked-text";
import { sanitizePreviewHtml } from "@/lib/preview-html";
import type { ComposeDraft } from "@/lib/review-model";
import type { TextSpot } from "@/lib/text-places";
import { useFlowTexts } from "@/lib/use-flow-texts";
import { useIsCursorFollowed, useTextSize } from "@/lib/use-kept-choice";
import { useMediaBlobs, type MediaLoader } from "@/lib/use-media-blobs";
import { useScrollSync } from "@/lib/use-scroll-sync";
import { useTextSelection } from "@/lib/use-text-selection";

import { TableBorders, type ResizeTable } from "./table-borders";

const FLOWCHART_SELECTOR = ".md-flow-figure, .md-flowchart"; // 그린 흐름도 · 그리지 못해 글로 보이는 흐름도(backend app/dialect/html.py)

/** 고른 글에 할 수 있는 것(서버 actions)과 고른 뒤 */
export interface PreviewPick {
  canComment: boolean;
  canSuggest: boolean;
  isPaused: boolean; // 앞 의견을 보내는 중 — 도구만 감춘다. 골라 둔 글은 그대로라 답이 오면 다시 뜬다
  onPick: (kind: ComposeDraft["kind"], anchor: AnchorInput) => void;
}

interface PreviewPaneProps {
  html: string;
  pending: boolean;
  isLoaded: boolean;
  error: unknown;
  view: EditorView | null;
  isHidden?: boolean; // 미리보기 끄기 — 칸만 숨기고 붙어 있는 굴림 맞춤 · 그림 채우기는 그대로 둔다
  isCovered?: boolean; // 의견 · 원래 Word 칸이 앞에 있다 — 보이지만 않게 하고 자리는 지킨다. 굴림 맞춤이 잴 것이 있어 돌아오면 원문과 같은 곳이다
  pick?: PreviewPick | null; // null이면 고른 글에 도구가 뜨지 않는다(복사는 늘 된다)
  mediaLoader: MediaLoader; // 편집 화면의 그림 저장소 — 원문 아이콘 그림 · 아이콘 고르기 창과 함께 쓴다
  onSelectLine: (line: number) => void; // 보인 미리보기 글의 줄(0부터)
  onSelectText?: (spot: TextSpot) => boolean; // 누른 글자 — 그 글자의 원문 자리를 몰라 가지 못했으면 거짓(그 줄로 간다)
  onOpenFlowchart?: ((line: number) => void) | null; // 두 번 누른 흐름도의 줄 — 없으면(읽기 전용) 두 번 누름은 여느 글처럼 낱말을 고른다
  tables?: readonly TableWidths[]; // html과 같은 답의 것
  onResizeTable?: ResizeTable | null; // 없으면(읽기 전용) 열 경계에 손잡이가 없다
  rootRef?: Ref<HTMLDivElement | null>; // 굴림 칸 — 크게 대조가 원본과 굴림을 맞추고 문단을 표시한다
}

export function PreviewPane({
  html,
  pending,
  isLoaded,
  error,
  view,
  isHidden = false,
  isCovered = false,
  pick = null,
  mediaLoader,
  onSelectLine,
  onSelectText,
  onOpenFlowchart = null,
  tables = [],
  onResizeTable = null,
  rootRef,
}: PreviewPaneProps) {
  const t = useT();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  useImperativeHandle<HTMLDivElement | null, HTMLDivElement | null>(rootRef, () => root, [root]);
  const [picked, setPicked] = useState<PickedText | null>(null);
  // 첫 누름이 닿은 흐름도 — 첫 누름에 원문이 그 줄로 굴러 미리보기도 따라 움직이므로, 둘째 누름 때 손 밑에 있는 것으로 정하면 다른 블록이 된다
  const pressedFlowchart = useRef<HTMLElement | null>(null);
  // 객체째 고정한다(components/preview-html.tsx와 같은 까닭) — 새 객체면 React가 innerHTML을 다시 써서, 저장 상태가 바뀌기만 해도 채운 그림과 고른 글이 사라진다
  const safeHtml = useMemo(() => ({ __html: sanitizePreviewHtml(html) }), [html]);
  useMediaBlobs(mediaLoader, root, safeHtml.__html);
  useScrollSync(view, root, safeHtml.__html, { isCursorFollowed: useIsCursorFollowed(), textSize: useTextSize() });
  useTextSelection(pick ? root : null, (range, pressed) => setPicked(range && root ? readPickedText(root, range, TOOLBAR_SIZE, pressed) : null));
  const shown = pick && !pick.isPaused ? picked : null;
  useFlowTexts(root, safeHtml.__html, { canPick: pick !== null, label: t("review.flow-texts"), picked: shown?.anchor ?? null });

  function handleMouseDown(event: MouseEvent<HTMLDivElement>) {
    if (pick) releaseFlowPart(event); // 둘째 누름에도 — 창이 열리지 않으면(읽기 전용) 두 번 누른 낱말이 골라지게
    if (event.detail > 1) {
      // 둘째 누름은 낱말을 고른다 — 막지 않으면 그리기 창 뒤에 의견 도구가 뜬다. 끌어서 고르는 것(첫 누름)은 그대로다
      if (onOpenFlowchart && pressedFlowchart.current) event.preventDefault();
      return;
    }
    pressedFlowchart.current = event.target instanceof Element ? event.target.closest<HTMLElement>(FLOWCHART_SELECTOR) : null;
  }

  // 두 번 누르는 사이 새 미리보기가 왔으면 첫 누름이 닿은 그림은 문서에서 빠졌고 그 줄도 낡았다(그 사이 위에 친 줄만큼 밀린다) — 같은 블록의 새 그림을 본다
  function findPressedFlowchart(): HTMLElement | null {
    const pressed = pressedFlowchart.current;
    if (!pressed || pressed.isConnected) return pressed;
    const { blockId } = pressed.dataset;
    const figures = blockId && root ? [...root.querySelectorAll<HTMLElement>(FLOWCHART_SELECTOR)] : [];
    return figures.find((figure) => figure.dataset.blockId === blockId) ?? null;
  }

  function handleDoubleClick() {
    const line = Number(findPressedFlowchart()?.dataset.line);
    if (!onOpenFlowchart || !Number.isInteger(line)) return;
    document.getSelection()?.removeAllRanges(); // 첫 누름이 고른 상자 — 두면 창을 닫은 뒤에도 의견 도구가 남는다
    setPicked(null);
    onOpenFlowchart(line);
  }

  // 굴림은 원문이 맡는다 — 커서가 그 줄로 가면 미리보기가 따라온다(use-scroll-sync). 여기서도 굴리면 둘이 서로를 끌어 커서의 줄이 밀려난다
  function followLink(blockId: string) {
    const block = root && findBlock(root, blockId);
    const line = Number(block?.dataset.line);
    if (!block || !Number.isInteger(line)) return;
    onSelectLine(line);
    flashBlock(block);
  }

  function handleClick(event: MouseEvent<HTMLDivElement>) {
    const link = readPressedLink(event.target);
    if (link && !link.isBox) event.preventDefault(); // 둘째 누름에도 — 주소에 #b-…가 붙지 않게
    if (event.detail > 1 && onOpenFlowchart && pressedFlowchart.current) return; // 곧 창이 열린다 — 커서를 또 옮기지 않는다
    if (link && !(link.isBox && pick)) {
      followLink(link.blockId);
      return;
    }
    const target = event.target;
    if (!(target instanceof Element) || target.closest("a")) return; // 바깥 링크는 링크대로 연다
    if (window.getSelection()?.isCollapsed === false) return; // 글을 골라 복사하는 중
    if (pick && selectFlowPart(target)) return; // 원문으로는 가지 않는다 — 편집기가 포커스를 가져가면 고른 것이 풀리고, 굴러서 둘째 누름이 빗나간다
    const block = target.closest<HTMLElement>("[data-line]") ?? target.closest(".md-clause")?.querySelector<HTMLElement>("[data-line]"); // 제목의 번호는 제목 요소 밖에 있다
    const line = Number(block?.dataset.line);
    if (!Number.isInteger(line)) return;
    const caret = window.getSelection(); // 누르면 브라우저가 가장 가까운 글자에 세운 자리 — 줄 끝의 빈 곳을 눌러도 그 줄의 끝이다
    const spot = caret?.anchorNode && block?.contains(caret.anchorNode) && !target.closest(".md-number") ? readTextSpot(caret.anchorNode, caret.anchorOffset) : null;
    if (!spot || !onSelectText?.(spot)) onSelectLine(line);
  }

  function handleFollow(blockId: string) {
    document.getSelection()?.removeAllRanges();
    setPicked(null);
    followLink(blockId);
  }

  function handlePick(kind: ComposeDraft["kind"]) {
    if (!pick || !shown) return;
    setPicked(null);
    pick.onPick(kind, shown.anchor);
  }

  return (
    // 실패 줄은 칸 안에 둔다 — 칸 밖에 두면 원문 칸과 높이가 어긋난다
    <div
      ref={setRoot}
      hidden={isHidden}
      role="region"
      aria-label={t("editor.preview")}
      aria-busy={pending}
      data-testid="preview-pane"
      className={`relative h-full min-h-0 min-w-0 overflow-auto rounded-md border border-line bg-surface px-5 py-4 ${isCovered ? "invisible" : ""}`}
    >
      {error ? (
        <p data-testid="preview-error" role="status" className="mb-2 text-xs text-warn">
          {t("editor.preview.error", { reason: describeApiError(error, t) })}
        </p>
      ) : null}
      {!isLoaded && !error ? (
        <p data-testid="preview-loading" className="text-sm text-ink-3">
          {t("editor.preview.loading")}
        </p>
      ) : (
        <div className="relative">
          {/* 서버가 이스케이프하고 sanitizePreviewHtml이 허용한 태그 · 속성만 남긴 HTML이다 */}
          <div className="peer/doc md-doc" onMouseDown={handleMouseDown} onClick={handleClick} onDoubleClick={handleDoubleClick} dangerouslySetInnerHTML={safeHtml} />
          <div className={CHANGE_LAYER} aria-hidden="true" /> {/* 바뀐 곳의 표시 — lib/use-preview-changes.ts가 채우고 비운다 */}
          {onResizeTable ? <TableBorders pane={root} tables={tables} isStale={pending} onResize={onResizeTable} /> : null}
        </div>
      )}
      {pick && shown ? (
        <SelectionToolbar
          key={getPickKey(shown)}
          place={shown.place}
          takesFocus={shown.how === "flow-keys"}
          isLate={shown.how === "flow" && onOpenFlowchart !== null}
          canComment={pick.canComment}
          canSuggest={pick.canSuggest && shown.anchor.quote !== ""}
          isTooLong={Array.from(shown.anchor.quote).length > MAX_QUOTE_LENGTH}
          onComment={() => handlePick("comment")}
          onSuggest={() => handlePick("suggestion")}
          linkTo={shown.linkTo}
          onFollow={handleFollow}
          onClose={() => setPicked(null)}
        />
      ) : null}
    </div>
  );
}
