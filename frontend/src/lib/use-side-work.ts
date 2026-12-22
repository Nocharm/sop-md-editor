// 편집 화면 오른쪽 칸에서 하던 일 — 보던 칸(미리보기 | 의견 | 원래 Word)과 보내지 않은 글(use-unsent-work). 편집기는 언어 · 판 상태 · version마다 새로 뜨므로(key) 그 위의 판 화면이 이것을 들고 넘긴다.
"use client";

import { useState } from "react";

import type { DocLang } from "./api-documents";
import { hasTypedWork } from "./unsent-work";
import { useUnsentWork, type UnsentWorkStore } from "./use-unsent-work";

export type EditorTab = "preview" | "threads" | "original";

export interface SideWork extends UnsentWorkStore {
  tab: EditorTab;
  showTab: (tab: EditorTab) => void;
}

/** lang은 지금 편집하는 언어(판을 읽기 전에는 null) — 하던 일은 언어마다 따로, 보던 칸은 함께 */
export function useSideWork(revisionId: number, lang: DocLang | null, isThreadRequested: boolean): SideWork {
  const unsent = useUnsentWork(revisionId, lang);
  const [tab, showTab] = useState<EditorTab | null>(isThreadRequested ? "threads" : null);
  if (tab === null && lang !== null) showTab(hasTypedWork(unsent.work) ? "threads" : "preview"); // 언어를 안 뒤 한 번 — 다른 화면에 다녀와 되살린 글이 보이게
  return { ...unsent, tab: tab ?? "preview", showTab };
}
