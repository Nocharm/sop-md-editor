// Word 들여오기 시험의 견본 — 계약(docs/architecture/word-import-api.md) 꼴의 ImportView. 글은 모두 합성이다.
import type { ImportView } from "@/lib/api-imports";

const HEAD = (title: string) => ({
  doc_no: { value: "SOP-QA-0001", origin: "cover" as const },
  title: { value: title, origin: "title" as const },
  type: { value: "SOP", origin: "cover" as const },
  rev: { value: "3", origin: "header" as const },
  dept: { value: "Quality Assurance", origin: "cover" as const },
});

export function makeImportView(overrides: Partial<ImportView> = {}): ImportView {
  return {
    id: 1,
    file_name: "SECRET-customer-name.docx",
    size: 1_234_567,
    state: "read",
    layout: "sets_ko_en",
    is_layout_pinned: false,
    langs: ["ko", "en"],
    head: { ko: HEAD("합성 절차서"), en: HEAD("Synthetic procedure") },
    report: [
      { code: "toc_dropped", level: "note", lang: null, block_id: null, line: null, text: "", count: 2 },
      { code: "text_lost", level: "must", lang: "en", block_id: "b-0001", line: 8, text: "synthetic lost sentence", count: 1 },
      { code: "comments_dropped", level: "note", lang: null, block_id: null, line: null, text: "", count: 3 },
      { code: "symbol_unknown", level: "must", lang: "ko", block_id: "b-0002", line: 4, text: "", count: 2 },
    ],
    icons: [],
    images: [],
    images_pending: 0,
    checks: { ko: { block: 0, warn: 2 }, en: { block: 1, warn: 0 } },
    same_file: [],
    document_id: null,
    revision_id: null,
    has_file: true,
    print: null,
    counts: { "table.band": 2, "table.step": 3, "block.heading": 40, "lang.ko": 38 },
    ...overrides,
  };
}

export const PREVIEW_HTML = '<h2 data-line="0" data-block-id="b-0000">1. Purpose</h2><p data-line="4" data-block-id="b-0002">First paragraph</p><p data-line="8" data-block-id="b-0001">Second paragraph</p>';
