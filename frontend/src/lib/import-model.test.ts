// 들여오기 화면의 순수 판정 시험 — 올리기 앞 검사 · 보고 차례 · 아이콘 고름 · 만들기 입력 · 수만 복사(글 · 파일 이름이 없음).
import { describe, expect, it } from "vitest";

import { makeImportView } from "@/test-utils/import-fixtures";

import {
  buildCountsText,
  buildCreateBody,
  buildIconChoice,
  checkImportFile,
  EMPTY_META_EDITS,
  findBlockForLine,
  guessDeptCode,
  guessKind,
  isSameIconChoice,
  isWordFile,
  MAX_IMPORT_BYTES,
  pickCreatedLang,
  readIconDraft,
  sortReport,
} from "./import-model";

describe("checkImportFile", () => {
  it("names the old .doc and PDF files, other names, an empty file and a file over 25 MB", () => {
    expect(checkImportFile({ name: "a.DOC", size: 10 })).toBe("doc");
    expect(checkImportFile({ name: "a.pdf", size: 10 })).toBe("pdf");
    expect(checkImportFile({ name: "a.hwp", size: 10 })).toBe("other");
    expect(checkImportFile({ name: "a.docx", size: 0 })).toBe("empty");
    expect(checkImportFile({ name: "a.docx", size: MAX_IMPORT_BYTES + 1 })).toBe("too_large");
  });

  it("lets a .docx up to the limit through (the server still reads the bytes)", () => {
    expect(checkImportFile({ name: "A.docx", size: MAX_IMPORT_BYTES })).toBeNull();
  });
});

describe("isWordFile", () => {
  it("recognises .docx and .doc by name or type", () => {
    expect(isWordFile({ name: "x.docx", type: "" })).toBe(true);
    expect(isWordFile({ name: "x.doc", type: "" })).toBe(true);
    expect(isWordFile({ name: "x", type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" })).toBe(true);
    expect(isWordFile({ name: "x.png", type: "image/png" })).toBe(false);
  });
});

describe("sortReport", () => {
  it("puts must-check items first and keeps the server order inside each level", () => {
    const sorted = sortReport(makeImportView().report);
    expect(sorted.map((item) => item.code)).toEqual(["text_lost", "symbol_unknown", "toc_dropped", "comments_dropped"]);
  });
});

describe("icon choices", () => {
  it("builds the four kinds, and link / new need a key", () => {
    expect(buildIconChoice({ action: "link", key: " goggles " })).toEqual({ action: "link", key: "goggles" });
    expect(buildIconChoice({ action: "new", key: "brand-new" })).toEqual({ action: "new", key: "brand-new" });
    expect(buildIconChoice({ action: "image", key: "ignored" })).toEqual({ action: "image" });
    expect(buildIconChoice({ action: "drop", key: "" })).toEqual({ action: "drop" });
    expect(buildIconChoice({ action: "link", key: " " })).toBeNull();
  });

  it("reads the saved choice back into a draft and compares choices", () => {
    expect(readIconDraft({ choice: null })).toEqual({ action: "link", key: "" });
    expect(readIconDraft({ choice: { action: "new", key: "x" } })).toEqual({ action: "new", key: "x" });
    expect(isSameIconChoice({ action: "link", key: "a" }, { action: "link", key: "a" })).toBe(true);
    expect(isSameIconChoice({ action: "link", key: "a" }, { action: "new", key: "a" })).toBe(false);
    expect(isSameIconChoice({ action: "image" }, { action: "image" })).toBe(true);
    expect(isSameIconChoice(null, { action: "image" })).toBe(false);
  });
});

describe("create body", () => {
  const view = makeImportView();

  it("guesses the kind and department from what was read, and falls back to nothing", () => {
    expect(guessKind(view, ["WI", "sop"])).toBe("sop");
    expect(guessKind(view, ["WI"])).toBe("");
    expect(guessDeptCode(view, [{ dept_code: "QA", name: "Quality Assurance", name_ko: "품질보증" }])).toBe("QA");
    expect(guessDeptCode(view, [{ dept_code: "HR", name: "People", name_ko: "인사" }])).toBe("");
  });

  it("asks for a kind and a title in every language, and sends edited values over the read ones", () => {
    expect(buildCreateBody(view, EMPTY_META_EDITS, "", "")).toEqual({ error: "kind" });
    const blankTitle = { ...EMPTY_META_EDITS, head: { en: { title: "  " } } };
    expect(buildCreateBody(view, blankTitle, "SOP", "")).toEqual({ error: "title" });
    const edits = { ...EMPTY_META_EDITS, createdLang: "en" as const, head: { ko: { title: " 고친 제목 " } } };
    const built = buildCreateBody(view, edits, "SOP", "QA");
    expect(built).toEqual({
      body: {
        kind: "SOP",
        dept_code: "QA",
        created_lang: "en",
        head: {
          ko: { doc_no: "SOP-QA-0001", title: "고친 제목", rev: "3", dept: "Quality Assurance" },
          en: { doc_no: "SOP-QA-0001", title: "Synthetic procedure", rev: "3", dept: "Quality Assurance" },
        },
      },
    });
  });

  it("lists Korean by default, and the only language when there is one", () => {
    expect(pickCreatedLang(view, null)).toBe("ko");
    expect(pickCreatedLang({ langs: ["en"] }, "ko")).toBe("en");
  });
});

describe("buildCountsText", () => {
  const view = makeImportView({
    file_name: "CONFIDENTIAL file name.docx",
    report: [
      { code: "text_lost", level: "must", lang: "en", block_id: "b-secret1", line: 3, text: "Secret sentence from the document", count: 2 },
      { code: "text_lost", level: "must", lang: "ko", block_id: "b-secret2", line: 9, text: "또 다른 비밀 문장", count: 1 },
      { code: "toc_dropped", level: "note", lang: null, block_id: null, line: null, text: "", count: 1 },
      { code: "Not A Code With Spaces: leaked text", level: "note", lang: null, block_id: null, line: null, text: "", count: 1 },
    ],
    head: { ko: { doc_no: { value: "DOC-9", origin: "cover" }, title: { value: "비밀 제목", origin: "title" }, type: { value: "SOP", origin: "" }, rev: { value: "1", origin: "" }, dept: { value: "QA", origin: "" } } },
    counts: { "tables.band": 2, "leaked free text": 5 },
  });
  const text = buildCountsText(view, new Date("2026-12-23T01:02:03.000Z"));

  it("holds the layout, table kinds, counts per report code, checks and the time", () => {
    expect(text).toContain("at: 2026-12-23T01:02:03.000Z");
    expect(text).toContain("layout: sets_ko_en");
    expect(text).toContain("counts.tables.band: 2");
    expect(text).toContain("report.must.text_lost: items=2 count=3");
    expect(text).toContain("report.note.toc_dropped: items=1 count=1");
    expect(text).toContain("checks.ko: block=0 warn=2");
  });

  it("has no file name, no document text, no block id and no name that is not a plain code", () => {
    for (const secret of ["CONFIDENTIAL", ".docx", "Secret sentence", "비밀", "b-secret", "DOC-9", "leaked", "Not A Code"]) {
      expect(text, secret).not.toContain(secret);
    }
  });
});

describe("findBlockForLine", () => {
  it("takes the block at or before the line, and the first block when the line is before them all", () => {
    const a = document.createElement("p");
    const b = document.createElement("p");
    const blocks = [{ line: 2, element: a }, { line: 6, element: b }];
    expect(findBlockForLine(blocks, 7)).toBe(b);
    expect(findBlockForLine(blocks, 6)).toBe(b);
    expect(findBlockForLine(blocks, 3)).toBe(a);
    expect(findBlockForLine(blocks, 0)).toBe(a);
    expect(findBlockForLine([], 0)).toBeNull();
  });
});
