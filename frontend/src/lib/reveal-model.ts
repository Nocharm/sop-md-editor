// 굴림 칸 안에서 자리 잡기의 순수 계산 — 고른 것이 보이게 굴릴 만큼(reveal)과 고른 글 옆 도구의 자리(placeToolbar). 자리는 모두 화면(viewport) 기준 px로 받는다.

/** 위 · 왼쪽 · 폭 · 높이 — DOMRect를 그대로 받는다 */
export interface Box {
  top: number;
  left: number;
  width: number;
  height: number;
}

/** 숫자면 칸 위에서 그만큼(px) 아래에 머리를 — 언어를 바꿔도 읽던 블록이 같은 높이에 선다(U16) */
export type RevealAlign = "center" | "nearest" | number;

const REVEAL_GAP = 8; // px — 가장자리에 딱 붙지 않게

/** 지금 굴림에 더할 px. 이미 다 보이면 0(누른 것이 손 밑에서 움직이지 않게), 칸보다 크면 머리부터 */
export function computeReveal(pane: Box, target: Box, align: RevealAlign): number {
  if (typeof align === "number") return target.top - pane.top - align;
  const above = target.top - pane.top - REVEAL_GAP; // 음수면 위로 가렸다
  const below = target.top + target.height - (pane.top + pane.height) + REVEAL_GAP; // 양수면 아래로 가렸다
  if (above >= 0 && below <= 0) return 0;
  if (target.height + REVEAL_GAP * 2 >= pane.height) return above;
  if (align === "center") return target.top + target.height / 2 - (pane.top + pane.height / 2);
  return above < 0 ? above : below;
}

/** center — 도구 가운데의 가로 자리. 폭은 언어마다 달라 왼쪽 끝이 아니라 가운데로 세운다 */
export interface Placement {
  center: number;
  top: number;
}

const TOOLBAR_GAP = 6; // px — 고른 글과 도구 사이

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, max)); // max < min(칸이 도구보다 좁다)이면 min
}

/** 도구 자리 — 고른 글 아래 가운데, 아래가 모자라면 위, 둘 다 모자라면 보이는 칸 안쪽 끝. visible은 칸에서 화면에 보이는 부분, toolbar는 가장 클 때의 크기 */
export function placeToolbar(selection: Box, visible: Box, toolbar: { width: number; height: number }): Placement {
  const bottom = visible.top + visible.height;
  const under = selection.top + selection.height + TOOLBAR_GAP;
  const over = selection.top - TOOLBAR_GAP - toolbar.height;
  const highest = visible.top + TOOLBAR_GAP;
  const lowest = bottom - toolbar.height - TOOLBAR_GAP;
  const margin = toolbar.width / 2 + TOOLBAR_GAP;
  return {
    top: clamp(under <= lowest || over < highest ? under : over, highest, lowest),
    center: clamp(selection.left + selection.width / 2, visible.left + margin, visible.left + visible.width - margin),
  };
}

/** 칸에서 화면에 보이는 부분 — 창이 낮거나 좁으면 칸의 아래 · 오른쪽이 화면 밖이다 */
export function clipToViewport(box: Box, viewport: { width: number; height: number }): Box {
  const top = Math.max(box.top, 0);
  const left = Math.max(box.left, 0);
  return {
    top,
    left,
    width: Math.max(0, Math.min(box.left + box.width, viewport.width) - left),
    height: Math.max(0, Math.min(box.top + box.height, viewport.height) - top),
  };
}
