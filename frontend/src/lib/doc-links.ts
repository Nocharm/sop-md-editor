// 그린 글의 문서 안 링크(설계 S13) — 누른 것(글의 링크 · 링크가 있는 흐름도 상자)이 어느 블록으로 가는지 읽고, 그 블록을 제 칸 안에서 보이게 굴린 뒤 잠깐 표시한다. 순수 DOM 함수.
// 화면에 없는 곳(비교는 바뀐 블록만 펼친다)으로 가는 링크는 아무 일도 하지 않는다. 누름은 늘 막는다 — 두면 브라우저가 주소에 #b-…를 붙이고 페이지를 옮긴다.
import { findBlock } from "./block-text";
import { computeReveal } from "./reveal-model";

const LINK_SELECTOR = "a[data-ref], .md-flow-box[data-ref]"; // backend app/dialect/html.py · flowchart/svg.py
const SHOWN_MS = 1600; // 가 있는 블록의 테두리가 옅어지는 동안

export interface PressedLink {
  blockId: string;
  isBox: boolean; // 흐름도 상자 — 의견을 달 수 있으면 누름이 고르기라 화면이 따로 정한다
}

export function readPressedLink(target: EventTarget | null): PressedLink | null {
  const link = target instanceof Element ? target.closest(LINK_SELECTOR) : null;
  const blockId = link?.getAttribute("data-ref");
  return link && blockId ? { blockId, isBox: link.localName !== "a" } : null;
}

/** 이 요소를 굴리는 칸 — 없으면 페이지가 구른다 */
function findPane(element: Element): HTMLElement | null {
  for (let parent = element.parentElement; parent; parent = parent.parentElement) {
    if (/^(?:auto|scroll)$/.test(getComputedStyle(parent).overflowY) && parent.scrollHeight > parent.clientHeight) return parent;
  }
  return null;
}

/** 어느 블록인지 잠깐 알린다 — 제목은 번호까지(번호는 제목 요소 밖에 있다) */
export function flashBlock(block: Element): void {
  const shown = block.closest(".md-clause") ?? block;
  const frame = (color: string) => ({ outline: `2px solid ${color}`, outlineOffset: "4px" });
  shown.animate?.([frame("var(--accent)"), frame("var(--accent)"), frame("transparent")], { duration: SHOWN_MS }); // jsdom에는 없다
}

/** 그 블록을 보이게 굴리고 표시한다 — 이미 다 보이면 굴리지 않는다 */
export function showBlock(block: Element): void {
  const pane = findPane(block);
  if (pane) pane.scrollTop += computeReveal(pane.getBoundingClientRect(), block.getBoundingClientRect(), "center");
  else block.scrollIntoView?.({ block: "center" }); // jsdom에는 없다
  flashBlock(block);
}

/** 이 글 안의 그 블록으로 — 없으면 그대로 */
export function followWithin(root: Element, blockId: string): void {
  const block = findBlock(root, blockId);
  if (block) showBlock(block);
}
