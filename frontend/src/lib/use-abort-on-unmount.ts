// 부품이 사라지면(탭을 옮김 · 창을 닫음 · 화면을 떠남) 진행 중인 요청을 끊는다 — 늦게 온 답이 이미 떠난 사람의 화면을 옮기지 않게. effect는 여기에만 둔다(ESLint).
"use client";

import { useEffect, type RefObject } from "react";

export function useAbortOnUnmount(controllerRef: RefObject<AbortController | null>): void {
  useEffect(
    () => () => {
      controllerRef.current?.abort();
    },
    [controllerRef],
  );
}
