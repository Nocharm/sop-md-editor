// 보고 목록에서 누른 블록으로 미리보기를 굴리고 잠깐 테두리를 건다 — 미리보기가 (언어를 바꿔) 새로 그려진 뒤에도 한 번만. layout effect는 여기에만 둔다(ESLint).
"use client";

import { useLayoutEffect, useRef } from "react";

import type { DocLang } from "./api-documents";
import { findBlockForLine } from "./import-model";

export interface ImportFocus {
  lang: DocLang;
  line: number;
  turn: number; // 누를 때마다 하나 — 같은 줄을 또 눌러도 다시 굴린다
}

export const IMPORT_FOCUS_ATTRIBUTE = "data-import-focus"; // 누른 블록의 표시 — 테두리는 부르는 쪽 클래스가 그린다

export function useImportFocus(root: HTMLElement | null, html: string, lang: DocLang, focus: ImportFocus | null): void {
  const doneTurn = useRef(0);
  useLayoutEffect(() => {
    if (!root || html === "" || !focus || focus.lang !== lang || doneTurn.current === focus.turn) return;
    const blocks = [...root.querySelectorAll<HTMLElement>("[data-line]")].flatMap((element) => {
      const line = Number(element.dataset.line);
      return Number.isInteger(line) ? [{ line, element }] : [];
    });
    const target = findBlockForLine(blocks, focus.line);
    if (!target) return;
    doneTurn.current = focus.turn;
    for (const marked of root.querySelectorAll(`[${IMPORT_FOCUS_ATTRIBUTE}]`)) marked.removeAttribute(IMPORT_FOCUS_ATTRIBUTE);
    target.setAttribute(IMPORT_FOCUS_ATTRIBUTE, "");
    target.scrollIntoView?.({ block: "center" }); // jsdom에는 없다
  }, [root, html, lang, focus]);
}
