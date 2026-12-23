// 나란히 보기에서 다른 낱말 칠하기 — CSS Custom Highlight API라 서버 HTML을 바꾸지 않는다(색은 app/review.css ::highlight(pairs-diff)). 이 API가 없는 브라우저에서는 칩이 값을 말할 뿐이다. effect는 여기에만 둔다.
"use client";

import { useLayoutEffect } from "react";

import type { DocLang } from "./api-documents";
import type { PairRow } from "./api-pairs";
import { findWordRanges } from "./diff-ranges";
import { LANG_ORDER } from "./lang-switch-model";
import { hasOpenSuspect } from "./pairs-model";

const NAME = "pairs-diff";

/** 그 언어 칸에서 다른 낱말 — 숫자 · 단위 검사의 값과, 닫지 않은 의심이 짚은 낱말 */
function listDiffWords(row: PairRow, lang: DocLang): string[] {
  const words = row.issues
    .filter(({ code }) => code === "pair_numbers" || code === "pair_units")
    .flatMap((issue) => String((issue.lang === lang ? issue.args.mine : issue.args.other) ?? "").split(", "));
  return [...new Set([...words, ...(hasOpenSuspect(row) && row.suspect ? [row.suspect[lang]] : [])])].filter(Boolean);
}

export function useDiffHighlights(root: HTMLElement | null, rows: readonly PairRow[]): void {
  useLayoutEffect(() => {
    if (!root || typeof CSS === "undefined" || typeof Highlight === "undefined") return;
    const ranges: Range[] = [];
    for (const row of rows) {
      for (const lang of LANG_ORDER) {
        const words = listDiffWords(row, lang);
        const cell = words.length > 0 ? root.querySelector(`[data-row-id="${row.block_id}"] [data-lang="${lang}"] .md-doc`) : null;
        if (cell) ranges.push(...findWordRanges(cell, words));
      }
    }
    CSS.highlights.set(NAME, new Highlight(...ranges));
    return () => {
      CSS.highlights.delete(NAME);
    };
  }, [root, rows]);
}
