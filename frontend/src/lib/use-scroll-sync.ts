// 원문 ↔ 미리보기 굴림 따라가기 — 한쪽을 굴리면 다른 쪽을 같은 원문 줄로, 따라 굴린 쪽의 메아리 굴림은 잠깐 듣지 않는다.
// 맨 윗줄만 맞추면 사이에 큰 그림이 있을 때 쓰고 있는 문단이 미리보기 아래로 밀려난다 — 커서를 옮기거나 글을 고친 뒤와 미리보기가 새로 그려진 뒤에는 커서가 든 글이 보이는지까지 본다.
// 커서를 따라가는 것은 사람이 끌 수 있다(설정, S30) — 그래도 굴림은 함께 가고, 누른 곳으로 가는 것(미리보기의 링크 · 검사 항목 · 원본의 문단)은 청한 것이라 보인다.
// 굴림 · 창 크기 · 커서 듣기와 rAF는 이 파일에만 둔다(ESLint).
import { Compartment, StateEffect, Transaction } from "@codemirror/state";
import { EditorView, type ViewUpdate } from "@codemirror/view";
import { useEffect } from "react";

import { findPreviewTop, findRevealTop, findSourceLine, normalizeAnchors, type LineAnchor } from "./scroll-sync-model";
import type { TextSize } from "./text-size";
import { ROLL_MS } from "./use-roll";

type Side = "source" | "preview";

const END_SLACK_PX = 1; // 끝까지 굴렸는지 볼 때 반올림 여유
const CURSOR_SCROLL_MS = 300 + ROLL_MS; // 누른 곳까지 굴러가는 동안을 더한다 — 커서를 옮긴 뒤 이 안에 온 원문 굴림은 커서를 보이려고 편집기가 굴린 것이다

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

// 커서가 든 글의 원문 줄(0부터, 감싼 긴 줄이면 줄 안 비율까지)과 그 줄 머리가 원문 칸 위에서 떨어진 높이 — 굴려 지나가 보이지 않으면 null
function readCursor(view: EditorView): { line: number; top: number } | null {
  const { doc, selection } = view.state;
  const { head } = selection.main;
  const line = doc.lineAt(head);
  const top = view.lineBlockAt(head).top + view.documentTop - view.scrollDOM.getBoundingClientRect().top;
  if (top + view.defaultLineHeight < 0 || top > view.scrollDOM.clientHeight) return null;
  return { line: line.number - 1 + (line.length > 0 ? (head - line.from) / (line.length + 1) : 0), top };
}

/** 앱이 옮긴 커서인가 — 사람이 글쇠 · 마우스로 옮기거나 친 것에는 CodeMirror가 userEvent를 적는다 */
function isAskedJump(update: ViewUpdate): boolean {
  return update.transactions.every((transaction) => transaction.annotation(Transaction.userEvent) === undefined);
}

function startScrollSync(view: EditorView, root: HTMLElement, isCursorFollowed: boolean): () => void {
  const scroller = view.scrollDOM;
  let anchors: LineAnchor[] | null = null; // 미리보기가 다시 그려지거나 크기가 바뀌면 다시 잰다
  let ignoredSide: Side | null = null;
  let frame = 0;
  let cursorMovedAt = -Infinity;
  let isSettled = false; // 사람이 어느 쪽이든 굴렸다 — 늦게 들어온 그림이 다시 맞추지 않게

  function readAnchors(): LineAnchor[] {
    anchors ??= measureAnchors(root);
    return anchors;
  }

  function clearAnchors(): void {
    anchors = null;
  }

  // 그림이 들어와 높이가 바뀌었다 — 처음 맞춘 자리가 어긋났으니 사람이 굴리기 전이면 다시 맞춘다
  function handleLoad(): void {
    clearAnchors();
    if (!isSettled) align();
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

  function followTopLine(): void {
    ignoreEcho("preview");
    root.scrollTop = isAtEnd(scroller) ? root.scrollHeight : findPreviewTop(readAnchors(), readTopLine(view));
  }

  function revealCursor(): void {
    const cursor = readCursor(view);
    if (!cursor || root.clientHeight === 0) return;
    const top = findRevealTop(findPreviewTop(readAnchors(), cursor.line), { scrollTop: root.scrollTop, height: root.clientHeight }, cursor.top);
    if (top === null) return;
    ignoreEcho("preview");
    root.scrollTop = top;
  }

  // 새로 그린 미리보기를 원문에 맞춘다 — 다른 언어로 막 옮겨 왔을 때(미리보기는 맨 위에 있다)와 글을 고칠 때마다
  function align(): void {
    followTopLine();
    if (isCursorFollowed) revealCursor();
  }

  function handleSourceScroll(): void {
    if (ignoredSide === "source") return;
    isSettled = true;
    followTopLine();
    if (performance.now() - cursorMovedAt < CURSOR_SCROLL_MS) revealCursor();
  }

  function handlePreviewScroll(): void {
    if (ignoredSide === "preview") return;
    isSettled = true;
    ignoreEcho("source");
    scroller.scrollTop = isAtEnd(root) ? scroller.scrollHeight : findLineScrollTop(view, findSourceLine(readAnchors(), root.scrollTop));
  }

  scroller.addEventListener("scroll", handleSourceScroll, { passive: true });
  root.addEventListener("scroll", handlePreviewScroll, { passive: true });
  root.addEventListener("load", handleLoad, true); // 그림이 들어오면 블록 높이가 바뀐다(load는 거품이 없어 잡는 단계에서)
  window.addEventListener("resize", clearAnchors);
  const listener = new Compartment();
  const watcher = EditorView.updateListener.of((update) => {
    if (!update.selectionSet || !(isCursorFollowed || isAskedJump(update))) return; // 친 글은 새 미리보기가 온 뒤 align이 맞춘다
    cursorMovedAt = performance.now();
    revealCursor();
  });
  view.dispatch({ effects: StateEffect.appendConfig.of(listener.of(watcher)) });
  align();
  return () => {
    view.dispatch({ effects: listener.reconfigure([]) });
    cancelAnimationFrame(frame);
    scroller.removeEventListener("scroll", handleSourceScroll);
    root.removeEventListener("scroll", handlePreviewScroll);
    root.removeEventListener("load", handleLoad, true);
    window.removeEventListener("resize", clearAnchors);
  };
}

interface ScrollSyncOptions {
  isCursorFollowed: boolean;
  textSize: TextSize; // 바뀌면 두 칸의 높이가 모두 달라진다
}

/** html이나 글자 크기가 바뀌면 잰 자리를 버리고 다시 맞춘다 */
export function useScrollSync(view: EditorView | null, previewRoot: HTMLElement | null, html: string, { isCursorFollowed, textSize }: ScrollSyncOptions): void {
  useEffect(() => {
    if (!view || !previewRoot || !html) return;
    return startScrollSync(view, previewRoot, isCursorFollowed);
  }, [view, previewRoot, html, isCursorFollowed, textSize]);
}
