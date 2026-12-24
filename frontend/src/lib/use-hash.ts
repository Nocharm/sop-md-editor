// 주소의 #자리 — 고리로 옮기면 따라간다. 서버 그림에는 자리가 없다.
"use client";

import { useLayoutEffect, useRef, useSyncExternalStore, type RefObject } from "react";

function subscribe(listener: () => void): () => void {
  window.addEventListener("hashchange", listener);
  return () => window.removeEventListener("hashchange", listener);
}

export function useHash(): string {
  return useSyncExternalStore(subscribe, () => window.location.hash.slice(1), () => "");
}

/** key가 바뀌면 창을 맨 위로 — 같은 화면에서 다른 글로 갈아 끼울 때. 처음 그릴 때는 그대로 둔다 */
export function useScrollTopOnChange(key: string): void {
  const shown = useRef(key);
  useLayoutEffect(() => {
    if (shown.current === key) return;
    shown.current = key;
    window.scrollTo(0, 0);
  }, [key]);
}

/** 스스로 굴리는 차례에서 지금 항목(aria-current)이 보이게 — 차례만 굴리고 창은 그대로 둔다 */
export function useRevealCurrent(key: string): RefObject<HTMLElement | null> {
  const listRef = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    const list = listRef.current;
    const item = list?.querySelector("[aria-current]");
    if (!list || !item) return;
    const [box, spot] = [list.getBoundingClientRect(), item.getBoundingClientRect()];
    if (spot.top < box.top || spot.bottom > box.bottom) list.scrollTop += spot.top - box.top - (box.height - spot.height) / 2;
  }, [key]);
  return listRef;
}
