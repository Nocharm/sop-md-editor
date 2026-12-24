// 윈도우 앱 안인가 — 앱은 창이 하나라 새 탭으로 여는 고리가 아무 일도 하지 않는다. 앱의 다리는 페이지가 뜨기 전에 걸려 도중에 바뀌지 않는다.
"use client";

import { useSyncExternalStore } from "react";

import { readDesktopBridge } from "./desktop-bridge";

const subscribe = () => () => undefined;

export function useIsDesktop(): boolean {
  return useSyncExternalStore(subscribe, () => readDesktopBridge() !== null, () => false);
}
