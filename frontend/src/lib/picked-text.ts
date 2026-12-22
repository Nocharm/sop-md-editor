// 미리보기에서 고른 글 — 서버에 보낼 닻과, 그 옆 도구(의견 · 고침 제안)를 세울 자리.
import type { AnchorInput } from "./api-review";
import { buildAnchorFromRange } from "./block-text";
import { clipToViewport, placeToolbar, type Placement } from "./reveal-model";

export interface PickedText {
  anchor: AnchorInput;
  place: Placement; // 굴림 칸 내용의 왼쪽 위에서 px — 글과 함께 굴러간다
}

/** 블록 밖을 골랐거나 남는 글이 없으면 null. toolbar는 도구가 가장 클 때의 크기 */
export function readPickedText(pane: HTMLElement, range: Range, toolbar: { width: number; height: number }): PickedText | null {
  const anchor = buildAnchorFromRange(pane, range);
  if (!anchor) return null;
  const box = pane.getBoundingClientRect();
  const visible = clipToViewport(box, { width: window.innerWidth, height: window.innerHeight });
  const { center, top } = placeToolbar(range.getBoundingClientRect(), visible, toolbar);
  // 화면 자리 → 굴림 칸 내용 안의 자리(테두리 두께만큼 빼고 굴린 만큼 더한다)
  return { anchor, place: { center: center - box.left - pane.clientLeft + pane.scrollLeft, top: top - box.top - pane.clientTop + pane.scrollTop } };
}
