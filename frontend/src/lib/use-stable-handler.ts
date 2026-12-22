// 늘 같은 함수로 남는 처리기 — memo한 자식에 넘겨도 부모가 다시 그릴 때 자식이 따라 그려지지 않고, 부르면 마지막으로 그린 것의 처리기가 돈다. effect는 여기에만 둔다.
"use client";

import { useCallback, useLayoutEffect, useRef } from "react";

/** 처리기(누름 · 글쇠)에서만 부른다 — 그리는 동안 부르면 앞 그림의 것이 돈다 */
export function useStableHandler<Args extends unknown[]>(handler: (...args: Args) => void): (...args: Args) => void {
  const latest = useRef(handler);
  useLayoutEffect(() => {
    latest.current = handler;
  });
  return useCallback((...args: Args) => latest.current(...args), []);
}
