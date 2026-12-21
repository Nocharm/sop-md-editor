// 포인트 색 훅 — lib/accent.ts의 저장소를 useSyncExternalStore로 읽는다(서버 그림은 기본색, 하이드레이션 뒤 저장값).
"use client";

import { useSyncExternalStore } from "react";

import { DEFAULT_ACCENT, readAccent, subscribeAccent, writeAccent, type AccentId } from "./accent";

export function useAccent(): [AccentId, (id: AccentId) => void] {
  const accent = useSyncExternalStore(subscribeAccent, readAccent, () => DEFAULT_ACCENT);
  return [accent, writeAccent];
}
