// 미리보기 답의 번호 · 안내 · 표의 폭을 편집기에 놓는다 — 답은 보낸 때의 줄로 오므로 그 뒤 친 글을 따라 옮긴 자리로. effect는 여기에만 둔다.
"use client";

import type { EditorView } from "@codemirror/view";
import { useEffect } from "react";

import type { ChapterGuide, NumberedLine, TableWidths } from "./api-preview";
import { setDocumentMarks } from "./cm-document-look";
import { formatMessage, type Lang } from "./i18n";
import { describeWidths } from "./table-widths";

interface DocumentMarksOptions {
  view: EditorView | null;
  numbers: readonly NumberedLine[];
  guides: readonly ChapterGuide[];
  tables: readonly TableWidths[];
  uiLang: Lang; // 바뀌면 폭의 꼬리표를 그 말로 다시 적는다
  findLinePos: (line: number) => number | null; // 보인 미리보기의 줄 → 지금 글의 그 줄 머리
}

export function useDocumentMarks({ view, numbers, guides, tables, uiLang, findLinePos }: DocumentMarksOptions): void {
  useEffect(() => {
    if (!view) return;
    const place = <Item extends { line: number }>(items: readonly Item[]) => items.flatMap((item) => (findLinePos(item.line) === null ? [] : [{ ...item, pos: findLinePos(item.line) ?? 0 }]));
    const widths = place(tables).map(({ pos, ...table }) => ({ pos, ...describeWidths(table, formatMessage) }));
    view.dispatch({ effects: setDocumentMarks.of({ numbers: place(numbers), guides: place(guides), tables: widths }) });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- findLinePos는 그릴 때마다 새 함수다. 번호가 새로 왔을 때만 놓고, 그 사이의 고침은 편집기가 옮긴다
  }, [view, numbers, guides, tables, uiLang]);
}
