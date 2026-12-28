// 목록 ↔ 문서 — 누른 줄이 제목으로 올라가며 그 자리에서 문서가 펼쳐지고, 돌아오면 그 줄로 접힌다(설계 §15 S37, 시안 "누른 줄에서 펼침").
// 두 화면이 같은 커밋에서 바뀐다: 떠나는 쪽의 ref 정리(DOM에서 빠지기 전)가 제 모습을 두고, 뒤이어 서는 쪽의 ref가 그것을 쓴다. 화면 전환 API를 쓰지 않는다 — react 19.2의 시험 환경에 <ViewTransition>이 없다.
import type { MouseEvent } from "react";

import { forgetSeenRow, readSeenRow } from "./list-view";
import { copyLook, drawBar, isCalm } from "./motion";

const OPEN_MS = 420; // 시안의 값 — 줄이면 어디서 펼쳐지는지 보이지 않는다
const CLOSE_MS = 340;
const FOLD = "cubic-bezier(0.45, 0, 0.15, 1)";
const MAX_NODES = 6000; // 밑에 깔 모습을 베낄 한도 — 문서가 아주 많은 목록이면 깔지 않고 펼치기만 한다

interface LeftScreen {
  id: number | null; // 문서면 그 id, 목록이면 null
  element: HTMLElement;
  box: DOMRect;
}

let left: LeftScreen | null = null;

function leaveScreen(id: number | null, element: HTMLElement): void {
  const screen = { id, element, box: element.getBoundingClientRect() };
  left = screen;
  queueMicrotask(() => {
    if (left === screen) left = null; // 같은 커밋에서만 쓴다 — 떠난 화면을 붙들고 있지 않는다
  });
}

/** 떠난 화면의 모습을 보이던 자리에 */
function placeCopy({ element, box }: LeftScreen, layer: "under" | "over"): { sheet: HTMLElement; copy: HTMLElement } | null {
  if (element.querySelectorAll("*").length > MAX_NODES) return null;
  const placed = copyLook(element, box);
  placed.sheet.className = "fold-sheet";
  placed.sheet.dataset.layer = layer;
  document.body.append(placed.sheet);
  return placed;
}

/** 문서 판은 목록보다 좁다 — 모자라는 만큼 바탕을 넓혀(motion.css) 양옆에 줄 조각이 비치지 않게 한다 */
function widenTo(list: DOMRect, page: DOMRect, panel: HTMLElement): number {
  const side = Math.max(0, page.left - list.left, list.right - page.right);
  panel.style.setProperty("--fold-side", `${side}px`);
  return side;
}

function buildFold(lift: number, height: number, side: number): Keyframe[] {
  return [
    { transform: `translateY(${lift}px)`, clipPath: `inset(0 -${side}px calc(100% - ${height}px))` },
    { transform: "none", clipPath: `inset(0 -${side}px 0)` },
  ];
}

function unfold(element: HTMLElement, list: LeftScreen, row: Pick<DOMRect, "top" | "height">): void {
  const under = placeCopy(list, "under");
  document.documentElement.scrollTop = 0; // Next는 새 화면의 머리가 이미 창 안에 보이면 굴리지 않는데, 줄 자리로 내려 두면 그렇게 보인다
  const box = element.getBoundingClientRect();
  const side = widenTo(list.box, box, element);
  element.dataset.folding = "true";
  under?.sheet.animate([{ opacity: 1 }, { opacity: 0 }], { duration: OPEN_MS, easing: "ease-in", fill: "forwards" });
  const end = () => {
    delete element.dataset.folding;
    element.style.removeProperty("--fold-side");
    under?.sheet.remove();
  };
  element.animate(buildFold(row.top - box.top, row.height, side), { duration: OPEN_MS, easing: FOLD }).finished.then(end, end);
}

function foldInto(row: Element, list: HTMLElement, page: LeftScreen, onEnd: () => void): void {
  const over = placeCopy(page, "over");
  if (!over) {
    onEnd();
    return;
  }
  const { top, height } = row.getBoundingClientRect();
  const side = widenTo(list.getBoundingClientRect(), page.box, over.copy);
  const end = () => {
    over.sheet.remove();
    onEnd();
  };
  over.sheet.animate([{ opacity: 1 }, { opacity: 1, offset: 0.7 }, { opacity: 0 }], { duration: CLOSE_MS });
  over.copy.animate(buildFold(top - page.box.top, height, side).reverse(), { duration: CLOSE_MS, easing: FOLD, fill: "forwards" }).finished.then(end, end);
}

/** 이 탭에서 가는 누름 — Ctrl · Cmd · Shift를 누르면 새 탭이나 창이라 이 화면은 그대로다 */
export function isPlainClick({ ctrlKey, metaKey, shiftKey, altKey }: MouseEvent): boolean {
  return !(ctrlKey || metaKey || shiftKey || altKey);
}

const canFold = (element: HTMLElement) => typeof element.animate === "function" && !isCalm(); // jsdom에는 없다

/** 문서 화면의 ref — 목록에서 그 줄을 눌러 왔으면 그 자리에서 펼친다 */
export function watchDocument(id: number): (element: HTMLElement | null) => (() => void) | undefined {
  return (element) => {
    if (!element) return undefined;
    const seen = readSeenRow();
    if (left !== null && left.id === null && seen?.id === id && canFold(element)) unfold(element, left, seen.box);
    return () => leaveScreen(id, element);
  };
}

let isReturning = false; // "문서"를 눌렀다 — 보고 온 줄이 없으면 맨 위에서

/** 목록으로 가는 고리(경로 · 왼쪽 막대)의 onClick — 그 고리는 scroll={false}라 굴리는 것을 목록에 맡긴다 */
export function askReturn(event: MouseEvent): void {
  if (isPlainClick(event)) isReturning = true;
}

/** 목록의 ref — 보던 데까지 굴려 놓고, 보고 온 줄에 막대를 긋는다. 그 문서에서 바로 왔으면 그 줄로 접힌 뒤에 */
export function watchList(element: HTMLElement | null): (() => void) | undefined {
  if (!element) return undefined;
  const seen = readSeenRow();
  const row = element.querySelector('[data-seen="true"]');
  if (seen && row) {
    document.documentElement.scrollTop += row.getBoundingClientRect().top - seen.box.top;
    forgetSeenRow();
    if (left?.id === seen.id && canFold(element)) foldInto(row, element, left, () => drawBar(row));
    else drawBar(row);
  } else if (isReturning) {
    document.documentElement.scrollTop = 0;
  }
  isReturning = false;
  return () => leaveScreen(null, element);
}
