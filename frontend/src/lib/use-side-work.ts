// 편집 화면 오른쪽 칸에서 하던 일 — 보던 칸(미리보기 | 의견), 카드마다 쓰던 답글 · 고치던 글, 새 의견 초안. 편집기는 언어 · 판 상태 · version마다 새로 뜨므로(key) 그 위의 판 화면이 이것을 들고 넘긴다.
"use client";

import { useState } from "react";

import { useCardWork, type CardWorkStore } from "./use-card-work";
import { useCompose, type ComposeStore } from "./use-compose";

export type EditorTab = "preview" | "threads";

export interface SideWork {
  tab: EditorTab;
  showTab: (tab: EditorTab) => void;
  cards: CardWorkStore;
  compose: ComposeStore;
}

/** lang은 지금 편집하는 언어 — 하던 일은 언어마다 따로, 보던 칸은 함께 */
export function useSideWork(lang: string, initialTab: EditorTab): SideWork {
  const [tab, showTab] = useState<EditorTab>(initialTab);
  const cards = useCardWork(lang);
  const compose = useCompose(lang);
  return { tab, showTab, cards, compose };
}
