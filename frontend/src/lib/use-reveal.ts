// 고른 것을 굴림 칸 안에 보이게 — 카드를 고르면 미리보기의 그 글로, 미리보기의 글을 누르면 그 카드로. 고른 것이 바뀌어 화면이 다시 그려진 뒤에 재야 해서 effect로 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

import { computeReveal, type RevealAlign } from "./reveal-model";

function scrollToTarget(pane: HTMLElement, target: Element | Range, align: RevealAlign): void {
  pane.scrollTop += computeReveal(pane.getBoundingClientRect(), target.getBoundingClientRect(), align);
}

/** key가 바뀔 때마다 한 번(null이면 쉰다). 같은 것을 다시 고르면 부르는 쪽이 key를 새로 준다 */
export function useReveal(pane: HTMLElement | null, key: string | null, findTarget: (pane: HTMLElement) => Element | Range | null, align: RevealAlign): void {
  const find = useEffectEvent(findTarget);
  useEffect(() => {
    if (!pane || key === null) return;
    const target = find(pane);
    if (target) scrollToTarget(pane, target, align);
  }, [pane, key, align]);
}
