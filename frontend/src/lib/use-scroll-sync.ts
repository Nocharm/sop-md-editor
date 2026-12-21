// 원문 ↔ 미리보기 굴림 따라가기 — 한쪽을 굴리면 다른 쪽을 같은 원문 줄로, 따라 굴린 쪽의 메아리 굴림은 잠깐 듣지 않는다.
// 굴림 · 창 크기 듣기와 rAF는 이 파일에만 둔다(ESLint).
import type { EditorView } from "@codemirror/view";
import { useEffect } from "react";

import { findPreviewTop, findSourceLine, normalizeAnchors, type LineAnchor } from "./scroll-sync-model";

type Side = "source" | "preview";

const END_SLACK_PX = 1; // 끝까지 굴렸는지 볼 때 반올림 여유

function isAtEnd(element: HTMLElement): boolean {
  return element.scrollTop > 0 && element.scrollTop + element.clientHeight >= element.scrollHeight - END_SLACK_PX;
}

// 미리보기 블록(data-line)의 굴림 자리 — 미리보기 줄은 보인 미리보기 글 기준이라 그 뒤 친 줄만큼 어긋날 수 있다(굴림 맞추기에는 넉넉하다)
function measureAnchors(root: HTMLElement): LineAnchor[] {
  const rootTop = root.getBoundingClientRect().top - root.scrollTop;
  const anchors: LineAnchor[] = [{ line: 0, top: 0 }];
  for (const element of root.querySelectorAll<HTMLElement>("[data-line]")) {
    const line = Number(element.dataset.line);
    if (Number.isFinite(line)) anchors.push({ line, top: element.getBoundingClientRect().top - rootTop });
  }
  return normalizeAnchors(anchors);
}

// 원문 칸 맨 위에 걸친 줄(0부터, 줄 안 비율까지) — 줄 바꿈으로 한 줄이 여러 화면 줄일 수 있다
function readTopLine(view: EditorView): number {
  const height = view.scrollDOM.getBoundingClientRect().top - view.documentTop;
  const block = view.lineBlockAtHeight(height);
  const line = view.state.doc.lineAt(block.from).number - 1;
  const fraction = block.height > 0 ? Math.min(Math.max((height - block.top) / block.height, 0), 1) : 0;
  return line + fraction;
}

function findLineScrollTop(view: EditorView, line: number): number {
  const { doc } = view.state;
  const block = view.lineBlockAt(doc.line(Math.min(Math.max(line + 1, 1), doc.lines)).from);
  const offset = view.documentTop - view.scrollDOM.getBoundingClientRect().top + view.scrollDOM.scrollTop; // 문서 머리의 굴림 안 자리
  return block.top + offset;
}

function startScrollSync(view: EditorView, root: HTMLElement): () => void {
  const scroller = view.scrollDOM;
  let anchors: LineAnchor[] | null = null; // 미리보기가 다시 그려지거나 크기가 바뀌면 다시 잰다
  let ignoredSide: Side | null = null;
  let frame = 0;

  function readAnchors(): LineAnchor[] {
    anchors ??= measureAnchors(root);
    return anchors;
  }

  function clearAnchors(): void {
    anchors = null;
  }

  // 따라 굴린 쪽의 굴림 이벤트는 다음 그리기 틀에 온다 — 이번 틀의 rAF는 그보다 먼저 돌 수 있어 두 틀을 기다린다
  function ignoreEcho(side: Side): void {
    ignoredSide = side;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      frame = requestAnimationFrame(() => {
        ignoredSide = null;
      });
    });
  }

  function handleSourceScroll(): void {
    if (ignoredSide === "source") return;
    ignoreEcho("preview");
    root.scrollTop = isAtEnd(scroller) ? root.scrollHeight : findPreviewTop(readAnchors(), readTopLine(view));
  }

  function handlePreviewScroll(): void {
    if (ignoredSide === "preview") return;
    ignoreEcho("source");
    scroller.scrollTop = isAtEnd(root) ? scroller.scrollHeight : findLineScrollTop(view, findSourceLine(readAnchors(), root.scrollTop));
  }

  scroller.addEventListener("scroll", handleSourceScroll, { passive: true });
  root.addEventListener("scroll", handlePreviewScroll, { passive: true });
  root.addEventListener("load", clearAnchors, true); // 그림이 들어오면 블록 높이가 바뀐다(load는 거품이 없어 잡는 단계에서)
  window.addEventListener("resize", clearAnchors);
  return () => {
    cancelAnimationFrame(frame);
    scroller.removeEventListener("scroll", handleSourceScroll);
    root.removeEventListener("scroll", handlePreviewScroll);
    root.removeEventListener("load", clearAnchors, true);
    window.removeEventListener("resize", clearAnchors);
  };
}

/** html이 바뀌면(미리보기를 다시 그리면) 잰 자리를 버리고 다시 붙는다 */
export function useScrollSync(view: EditorView | null, previewRoot: HTMLElement | null, html: string): void {
  useEffect(() => {
    if (!view || !previewRoot || !html) return;
    return startScrollSync(view, previewRoot);
  }, [view, previewRoot, html]);
}
