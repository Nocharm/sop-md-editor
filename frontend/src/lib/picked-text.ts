// 미리보기에서 고른 글 — 서버에 보낼 닻과, 그 옆 도구(의견 · 고침 제안)를 세울 자리. 흐름도의 상자 · 화살표 글은 끌지 않고 누르기만 해도 그 글 전체를 브라우저의 고르기로 삼아, 끌어 고른 글과 같은 길을 간다.
import type { AnchorInput } from "./api-review";
import { buildAnchorFromRange, findBlockRange, findFlowText } from "./block-text";
import { clipToViewport, placeToolbar, type Placement } from "./reveal-model";

export interface PickedText {
  anchor: AnchorInput;
  place: Placement; // 굴림 칸 내용의 왼쪽 위에서 px — 글과 함께 굴러간다
  how: "text" | "flow" | "flow-keys"; // 문단 · 표의 글, 흐름도의 글, 글쇠로 고른 흐름도의 글(도구로 포커스를 옮긴다)
}

/** 블록 밖을 골랐거나 남는 글이 없으면 null. toolbar는 도구가 가장 클 때의 크기 */
export function readPickedText(pane: HTMLElement, range: Range, toolbar: { width: number; height: number }): PickedText | null {
  const anchor = buildAnchorFromRange(pane, range);
  if (!anchor) return null;
  const own = findBlockRange(pane, anchor.block_id, anchor.start, anchor.start + anchor.quote.length); // 상자 여럿을 끌었으면 닻은 첫 상자의 것이다
  const flowText = own && findFlowText(own.startContainer);
  const box = pane.getBoundingClientRect();
  const visible = clipToViewport(box, { width: window.innerWidth, height: window.innerHeight });
  const { center, top } = placeToolbar((flowText ?? range).getBoundingClientRect(), visible, toolbar); // 흐름도는 상자째 — 글 바로 아래에 세우면 누른 상자를 덮는다
  const isByKeys = flowText !== null && flowText === document.activeElement && flowText.matches(":focus-visible"); // 눌러서 포커스가 간 것은 focus-visible이 아니다
  return {
    anchor,
    // 화면 자리 → 굴림 칸 내용 안의 자리(테두리 두께만큼 빼고 굴린 만큼 더한다)
    place: { center: center - box.left - pane.clientLeft + pane.scrollLeft, top: top - box.top - pane.clientTop + pane.scrollTop },
    how: flowText ? (isByKeys ? "flow-keys" : "flow") : "text",
  };
}

/** 누른 상자 · 화살표 글 전체를 고른다 — 글이 없거나 표지 없는 흐름도(저장 전)면 고를 것이 없어 false */
export function selectFlowText(flowText: Element): boolean {
  const lines = Array.from(flowText.querySelectorAll("text"), (line) => line.firstChild).filter((node) => node instanceof Text);
  const first = lines.find(({ data }) => data.trim() !== "");
  const last = lines.findLast(({ data }) => data.trim() !== "");
  if (!first || !last || !flowText.closest("[data-block-id]")) return false;
  const selection = document.getSelection();
  selection?.removeAllRanges(); // 이미 이 글이 골라져 있어도 고르기가 바뀌었다고 알려지게 — Escape로 도구를 닫고 다시 Enter를 누를 때
  selection?.setBaseAndExtent(first, 0, last, last.length);
  return true;
}

type Press = Pick<MouseEvent, "target" | "button" | "shiftKey" | "ctrlKey">;

/** 이미 골라 둔 상자를 다시 누를 때(mousedown) 먼저 푼다 — 두면 브라우저가 고른 글을 옮기려는 누름으로 보아, 끌어도 일부를 고를 수 없고 누르기만 하면 손을 뗀 뒤에 고르기가 풀린다.
 * Shift는 고른 것을 넓히고, 오른쪽 단추(맥은 Ctrl도)는 고른 글을 복사할 메뉴를 여니 그대로 둔다 */
export function releaseFlowText({ target, button, shiftKey, ctrlKey }: Press): void {
  if (button !== 0 || shiftKey || ctrlKey) return;
  const selection = document.getSelection();
  const flowText = findFlowText(target);
  if (flowText && selection && selection.rangeCount > 0 && flowText.contains(selection.getRangeAt(0).startContainer)) selection.removeAllRanges();
}
