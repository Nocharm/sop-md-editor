// 갈 곳을 잃은 포커스 옮기기 — 의견을 보내면 쓰기 칸 · 누른 단추가 사라지거나 꺼져 포커스가 페이지로 떨어진다. 새 카드가 그려진 뒤에 옮겨야 해서 effect로 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

/** 답을 기다리는 사이 사람이 다른 곳으로 가지 않았는가 — 다른 칸에서 쓰거나 문서의 글을 고르는 중이면 포커스를 빼앗지 않는다. pressed는 누른 단추(꺼져도 포커스를 쥐고 있는 브라우저가 있다) */
export function isFocusFree(pressed: Element | null = null): boolean {
  const active = document.activeElement;
  return (active === null || active === document.body || active === pressed) && document.getSelection()?.isCollapsed !== false;
}

/** key가 바뀔 때마다 한 번(null이면 쉰다). 굴리는 것은 use-reveal의 몫 */
export function useFocusMove(pane: HTMLElement | null, key: string | null, findTarget: (pane: HTMLElement) => HTMLElement | null): void {
  const find = useEffectEvent(findTarget);
  useEffect(() => {
    if (pane && key !== null && isFocusFree()) find(pane)?.focus({ preventScroll: true });
  }, [pane, key]);
}
