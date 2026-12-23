// 이 브라우저에 둔 고름을 읽는 훅 — kept-choice.ts의 저장소를 useSyncExternalStore로 읽는다(서버 그림은 기본값, 하이드레이션 뒤 저장값). 바꾸는 길은 하나다: me-store.ts changePreferences.
"use client";

import { useSyncExternalStore } from "react";

import { accentChoice, type AccentId } from "./accent";
import { cursorFollowChoice, lineNumbersChoice } from "./editor-choices";
import type { KeptChoice } from "./kept-choice";
import { textSizeChoice, type TextSize } from "./text-size";

export function useKeptChoice<Value extends string>(choice: KeptChoice<Value>): Value {
  return useSyncExternalStore(choice.subscribe, choice.read, () => choice.fallback);
}

export function useAccent(): AccentId {
  return useKeptChoice(accentChoice);
}

export function useTextSize(): TextSize {
  return useKeptChoice(textSizeChoice);
}

export function useHasLineNumbers(): boolean {
  return useKeptChoice(lineNumbersChoice) === "on";
}

export function useIsCursorFollowed(): boolean {
  return useKeptChoice(cursorFollowChoice) === "on";
}
