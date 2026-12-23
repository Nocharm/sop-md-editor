// 들여오기 화면의 순수 판정 시험 — 올리기 앞 검사 · 보고 차례 · 아이콘 고름 · 만들기 입력 · 수만 복사(글 · 파일 이름이 없음).
import { describe, expect, it } from "vitest";

import { makeImportView } from "@/test-utils/import-fixtures";

import { interpolateMessage } from "./i18n";
import { MESSAGES, type Lang, type Translate } from "./i18n-messages";
import {
  buildCountsText,
  buildCreateBody,
  buildIconChoice,
  checkImportFile,
  EMPTY_META_EDITS,
  findBlockForLine,
  guessDeptCode,
  guessKind,
  applyHeadEdit,
  collectPendingIconChoices,
  describeReportItem,
  isHeadLinked,
  isSameIconChoice,
  setHeadLinked,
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

describe("describeReportItem", () => {
  const speak = (lang: Lang): Translate => (key, args) => interpolateMessage(MESSAGES[lang][key] ?? key, args);

  it("names the language that was not put in", () => {
    const item = { code: "lang_left_out", level: "note", lang: "en", block_id: null, line: null, text: "", count: 1 } as const;
    expect(describeReportItem(item, speak("ko"))).toBe("이번 Word 파일의 영문 내용은 가져오지 않았습니다.");
    expect(describeReportItem({ ...item, lang: "ko" }, speak("en"))).toBe("The Korean text of this Word file was not put in.");
  });

  it("shows a code it does not know as it is", () => {
    expect(describeReportItem({ ...makeImportView().report[0], code: "made_up" }, speak("en"))).toBe("made_up");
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
        layout: "sets_ko_en", // 화면이 본 배치 — 다르면 서버가 import_changed로 거절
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
    counts: { "table.band": 2, "leaked free text": 5, "acme_batch_record.docx": 1, "read.ms": 120, "layout.ko_blocks": 7, "pair.matched": 39, "pair.only_ko": 2, "pair.weak": 1, "image.emf": 1, "icon.unknown": 1, "chars.lost": 0 },
  });
  const text = buildCountsText(view, new Date("2026-12-23T01:02:03.000Z"));

  it("holds the layout, table kinds, counts per report code, checks and the time", () => {
    expect(text).toContain("at: 2026-12-23T01:02:03.000Z");
    expect(text).toContain("layout: sets_ko_en");
    expect(text).toContain("counts.table.band: 2");
    expect(text).toContain("counts.read.ms: 120");
    expect(text).toContain("counts.layout.ko_blocks: 7");
    expect(text).toContain("report.must.text_lost: items=2 count=3");
    expect(text).toContain("report.note.toc_dropped: items=1 count=1");
    expect(text).toContain("checks.ko: block=0 warn=2");
  });

  it("holds the pair, picture, icon and character counts — which language is missing and how sure the pairs are", () => {
    for (const line of ["counts.pair.matched: 39", "counts.pair.only_ko: 2", "counts.pair.weak: 1", "counts.image.emf: 1", "counts.icon.unknown: 1", "counts.chars.lost: 0"]) {
      expect(text.split("\n"), line).toContain(line);
    }
  });

  it("leaves out the lists the server empties once the import became a document — a zero there would be wrong", () => {
    expect(text).toContain("state: read");
    expect(text).toContain("images_pending: 0");
    const created = buildCountsText({ ...view, state: "created", checks: {}, icons: [], images: [] }, new Date("2026-12-23T01:02:03.000Z"));
    expect(created).toContain("state: created");
    expect(created).toContain("counts.image.emf: 1");
    for (const name of ["unknown_icons:", "images:", "images_pending:", "checks."]) expect(created, name).not.toContain(name);
  });

  it("has no file name, no document text, no block id and no name that is not a plain code", () => {
    for (const secret of ["CONFIDENTIAL", ".docx", "Secret sentence", "비밀", "b-secret", "DOC-9", "leaked", "Not A Code", "acme_batch_record"]) {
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

describe("number and Rev. in two languages", () => {
  const view = makeImportView();

  it("are edited together while they are the same, so the pair-front-matter check does not block the new document", () => {
    expect(isHeadLinked(view, EMPTY_META_EDITS)).toBe(true);
    const edits = applyHeadEdit(view, EMPTY_META_EDITS, "ko", "rev", "4");
    expect(edits.head.ko?.rev).toBe("4");
    expect(edits.head.en?.rev).toBe("4");
    expect(applyHeadEdit(view, edits, "en", "doc_no", "SOP-X").head.ko?.doc_no).toBe("SOP-X");
  });

  it("leave the other language alone for the title, and when linking is switched off", () => {
    expect(applyHeadEdit(view, EMPTY_META_EDITS, "ko", "title", "새 제목").head.en?.title).toBeUndefined();
    const unlinked = setHeadLinked(view, EMPTY_META_EDITS, false);
    const edits = applyHeadEdit(view, unlinked, "ko", "rev", "9");
    expect(edits.head.en?.rev).toBeUndefined();
    expect(isHeadLinked(view, edits)).toBe(false);
  });

  it("start unlinked when Word had different values, and linking again copies the first language's", () => {
    const differing = makeImportView({ head: { ko: { ...view.head.ko!, rev: { value: "1", origin: "header" } }, en: view.head.en! } });
    expect(isHeadLinked(differing, EMPTY_META_EDITS)).toBe(false);
    const linked = setHeadLinked(differing, EMPTY_META_EDITS, true);
    expect(linked.head.en?.rev).toBe("1");
    expect(isHeadLinked({ ...differing, langs: ["ko"] }, EMPTY_META_EDITS)).toBe(false); // 한 언어면 묶을 것이 없다
  });
});

describe("collectPendingIconChoices", () => {
  const icons = [
    { sha256: "a", count: 1, url: "/x", choice: null, from_alias: false },
    { sha256: "b", count: 1, url: "/x", choice: { action: "link" as const, key: "goggles" }, from_alias: true },
    { sha256: "c", count: 1, url: "/x", choice: { action: "image" as const }, from_alias: false },
  ];

  it("takes the choices that are not on the server yet — complete ones that differ", () => {
    const pending = collectPendingIconChoices(icons, {
      a: { action: "new", key: "lab-coat" },
      b: { action: "link", key: "goggles" }, // 서버의 것과 같다
      c: { action: "link", key: "" }, // 아직 아이콘을 안 골랐다
    });
    expect(pending).toEqual({ a: { action: "new", key: "lab-coat" } });
  });

  it("sends nothing when nothing was touched", () => {
    expect(collectPendingIconChoices(icons, {})).toEqual({});
  });
});
