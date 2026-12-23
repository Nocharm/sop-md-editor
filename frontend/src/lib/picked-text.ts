// 미리보기에서 고른 글 — 서버에 보낼 닻과, 그 옆 도구(의견 · 고침 제안)를 세울 자리. 흐름도는 끌지 않고 누르기만 해도 그것을 브라우저의 고르기로 삼아(상자 · 화살표 글이면 그 글 전체, 그림의 빈 곳이면 흐름도 전체), 끌어 고른 글과 같은 길을 간다.
import type { AnchorInput } from "./api-review";
import { buildAnchorFromRange, findFlowDrawing, findFlowPart, findFlowText } from "./block-text";
import { clipToViewport, placeToolbar, type Box, type Placement } from "./reveal-model";

export interface PickedText {
  anchor: AnchorInput; // 고른 글이 비면 흐름도 전체 — 고칠 글이 없으니 의견만 단다
  place: Placement; // 굴림 칸 내용의 왼쪽 위에서 px — 글과 함께 굴러간다
  how: "text" | "flow" | "flow-keys"; // 문단 · 표의 글, 눌러서 고른 흐름도의 것, 글쇠로 고른 흐름도의 것(도구로 포커스를 옮긴다)
  linkTo: string | null; // 고른 흐름도 상자가 링크면 가리킨 블록 — 누름이 고르기라 가는 것은 도구가 맡는다
}

/** 블록 밖을 골랐거나 남는 글이 없으면 null. toolbar는 도구가 가장 클 때의 크기, pressed는 마지막으로 누른 자리(use-text-selection.ts — 글쇠로 골랐으면 null) */
export function readPickedText(pane: HTMLElement, range: Range, toolbar: { width: number; height: number }, pressed: Box | null): PickedText | null {
  const anchor = buildAnchorFromRange(pane, range);
  if (!anchor) return null;
  const flowPart = findFlowPart(pane, anchor);
  const box = pane.getBoundingClientRect();
  const visible = clipToViewport(box, { width: window.innerWidth, height: window.innerHeight });
  // 흐름도의 글은 상자째 — 글 바로 아래에 세우면 누른 상자를 덮는다. 흐름도 전체는 누른 자리 곁에 — 그림이 길면 그 아래는 손에서 멀다
  const target = anchor.quote === "" && pressed ? pressed : (flowPart ?? range).getBoundingClientRect();
  const { center, top } = placeToolbar(target, visible, toolbar);
  const isByKeys = pressed === null && flowPart !== null && flowPart === document.activeElement;
  return {
    anchor,
    // 화면 자리 → 굴림 칸 내용 안의 자리(테두리 두께만큼 빼고 굴린 만큼 더한다)
    place: { center: center - box.left - pane.clientLeft + pane.scrollLeft, top: top - box.top - pane.clientTop + pane.scrollTop },
    how: flowPart ? (isByKeys ? "flow-keys" : "flow") : "text",
    linkTo: flowPart?.getAttribute("data-ref") ?? null,
  };
}

/** 도구의 key — 다른 것을 고르거나 고른 방법이 달라지면 도구를 새로 띄운다. 누른 상자에서 Enter를 치면 포커스가 도구로 가게, 흐름도 전체와 첫 상자는 자리가 같아도 갈리게 */
export function getPickKey({ anchor: { block_id: blockId, start, quote }, how }: PickedText): string {
  return [blockId, start, quote.length, how].join(" ");
}

/** 누른 것을 고른다 — 흐름도의 상자 · 화살표 글이면 그 글 전체, 그림의 빈 곳 · 선 · 글 없는 상자면 흐름도 전체. 의견을 달 수 있는 흐름도(표지가 달린 것) 밖이면 false */
export function selectFlowPart(target: Element): boolean {
  const figure = findFlowDrawing(target)?.parentElement;
  if (!figure) return false;
  const lines = Array.from(findFlowText(target)?.querySelectorAll("text") ?? [], (line) => line.firstChild).filter((node) => node instanceof Text);
  const first = lines.find(({ data }) => data.trim() !== "");
  const last = lines.findLast(({ data }) => data.trim() !== "");
  const selection = document.getSelection();
  selection?.removeAllRanges(); // 이미 이것이 골라져 있어도 고르기가 바뀌었다고 알려지게 — Escape로 도구를 닫고 다시 Enter를 누를 때
  if (first && last) selection?.setBaseAndExtent(first, 0, last, last.length);
  else selection?.setBaseAndExtent(figure, 0, figure, figure.childNodes.length);
  return true;
}

type Press = Pick<MouseEvent, "target" | "button" | "shiftKey" | "ctrlKey">;

/** 이미 골라 둔 상자나 흐름도를 다시 누를 때(mousedown) 먼저 푼다 — 두면 브라우저가 고른 글을 옮기려는 누름으로 보아, 끌어도 일부를 고를 수 없고 누르기만 하면 손을 뗀 뒤에 고르기가 풀리고 두 번 눌러도 낱말이 골라지지 않는다.
 * Shift는 고른 것을 넓히고, 오른쪽 단추(맥은 Ctrl도)는 고른 글을 복사할 메뉴를 여니 그대로 둔다 */
export function releaseFlowPart({ target, button, shiftKey, ctrlKey }: Press): void {
  const selection = document.getSelection();
  if (button !== 0 || shiftKey || ctrlKey || !(target instanceof Element) || !selection || selection.rangeCount === 0) return;
  const { startContainer } = selection.getRangeAt(0); // 흐름도 전체를 골랐으면 그림의 틀(<figure>)이다
  if (startContainer === findFlowDrawing(target)?.parentElement || findFlowText(startContainer)?.contains(target)) selection.removeAllRanges();
}
