// 편집 화면 오른쪽 칸에서 하던 일 — 보던 칸(미리보기 | 의견 | 원래 Word)과 원본을 보던 꼴(Word | 출력물, 크게 대조), 보내지 않은 글(use-unsent-work). 편집기는 언어 · 판 상태 · version마다 새로 뜨므로(key) 그 위의 판 화면이 이것을 들고 넘긴다.
"use client";

import { useState } from "react";

import type { DocLang } from "./api-documents";
import { hasTypedWork } from "./unsent-work";
import { useUnsentWork, type UnsentWorkStore } from "./use-unsent-work";

export type EditorTab = "preview" | "threads" | "original";
export type OriginalKind = "word" | "print"; // 우리가 그린 Word · 작성자가 올린 출력물 PDF

export interface SideWork extends UnsentWorkStore {
  tab: EditorTab;
  showTab: (tab: EditorTab) => void; // 다른 칸을 열면 크게 대조도 끝난다
  originalKind: OriginalKind | null; // 원본에서 고른 보기 — 고르기 전이면 null(출력물이 있으면 출력물부터)
  showOriginal: (kind: OriginalKind) => void;
  isComparing: boolean; // 크게 대조 — 원문 칸 자리에 원본을, 그 옆에 미리보기를
  setComparing: (isComparing: boolean) => void;
}

/** lang은 지금 편집하는 언어(판을 읽기 전에는 null) — 하던 일은 언어마다 따로, 보던 칸은 함께 */
export function useSideWork(revisionId: number, lang: DocLang | null, isThreadRequested: boolean): SideWork {
  const unsent = useUnsentWork(revisionId, lang);
  const [tab, setTab] = useState<EditorTab | null>(isThreadRequested ? "threads" : null);
  const [originalKind, showOriginal] = useState<OriginalKind | null>(null);
  const [isComparing, setComparing] = useState(false);
  if (tab === null && lang !== null) setTab(hasTypedWork(unsent.work) ? "threads" : "preview"); // 언어를 안 뒤 한 번 — 다른 화면에 다녀와 되살린 글이 보이게

  function showTab(next: EditorTab) {
    setTab(next);
    if (next !== "original") setComparing(false);
  }

  return { ...unsent, tab: tab ?? "preview", showTab, originalKind, showOriginal, isComparing, setComparing };
}
