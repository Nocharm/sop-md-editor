// 문서 목록 모델 단위 시험 — 만들기 입력 검증 · 판 이름표 · 찾기 · 사람 이름 표시.
import { describe, expect, it } from "vitest";

import type { DocumentRow, RevisionSummary } from "./api-documents";
import { buildCreateInput, displayPersonName, displayPersonNameForLang, filterDocuments, filterDocumentsByKind, formatDateTime, formatRecentTime, formatRevisionLabel, formatTime } from "./documents-model";
import { MESSAGES } from "./i18n-messages";

const translate = (key: string, args?: Record<string, string | number>) => {
  const text = MESSAGES.en[key];
  if (text === undefined) return key;
  return Object.entries(args ?? {}).reduce((acc, [name, value]) => acc.replaceAll(`{${name}}`, String(value)), text);
};

function makeRevision(overrides: Partial<RevisionSummary> = {}): RevisionSummary {
  return { id: 1, seq: 1, state: "draft", rev: "4", authors: [], updated_at: "2026-12-21T10:00:00+09:00", ...overrides };
}

function makeRow(id: number, docNo: string | null, title: string, kind = "sop"): DocumentRow {
  return { id, doc_no: docNo, title, kind, dept_code: null, revision: makeRevision({ id }) };
}

describe("buildCreateInput", () => {
  const valid = { kind: "sop", lang: "ko" as const, title: "  Cleaning  ", deptCode: "" };

  it("builds the input with a trimmed title and no department", () => {
    expect(buildCreateInput(valid)).toEqual({ input: { kind: "sop", lang: "ko", title: "Cleaning", dept_code: null } });
  });

  it("keeps a chosen department", () => {
    expect(buildCreateInput({ ...valid, deptCode: "QA" })).toEqual({
      input: { kind: "sop", lang: "ko", title: "Cleaning", dept_code: "QA" },
    });
  });

  it("refuses when no language was chosen — there is no default", () => {
    expect(buildCreateInput({ ...valid, lang: null })).toEqual({ error: "lang" });
  });

  it("refuses when no kind was chosen", () => {
    expect(buildCreateInput({ ...valid, kind: "" })).toEqual({ error: "kind" });
  });

  it("refuses a blank title", () => {
    expect(buildCreateInput({ ...valid, title: "   " })).toEqual({ error: "title" });
  });

  it("refuses a title over 300 characters but accepts exactly 300", () => {
    expect(buildCreateInput({ ...valid, title: "a".repeat(301) })).toEqual({ error: "title" });
    expect(buildCreateInput({ ...valid, title: "a".repeat(300) })).toHaveProperty("input");
  });
});

describe("formatRevisionLabel", () => {
  it("shows the revision number only — the state is a chip beside it", () => {
    expect(formatRevisionLabel(makeRevision({ rev: "4", state: "draft" }), translate)).toBe("Rev. 4");
    expect(formatRevisionLabel(makeRevision({ rev: "2", state: "published" }), translate)).toBe("Rev. 2");
  });

  it("shows a dash while the revision has no number", () => {
    expect(formatRevisionLabel(makeRevision({ rev: null }), translate)).toBe("Rev. —");
  });
});

describe("filterDocuments", () => {
  const rows = [makeRow(1, "SOP-QA-001", "Cleaning of Rooms"), makeRow(2, null, "Gowning"), makeRow(3, "WI-MFG-010", "Filling")];

  it("matches the document number or the title regardless of case", () => {
    expect(filterDocuments(rows, "sop-qa").map((row) => row.id)).toEqual([1]);
    expect(filterDocuments(rows, "GOWN").map((row) => row.id)).toEqual([2]);
  });

  it("returns every row for a blank query", () => {
    expect(filterDocuments(rows, "  ")).toEqual(rows);
  });

  it("returns nothing when no row matches", () => {
    expect(filterDocuments(rows, "zzz")).toEqual([]);
  });
});

describe("filterDocumentsByKind", () => {
  const rows = [makeRow(1, "SOP-QA-001", "Cleaning of Rooms", "SOP"), makeRow(2, "WI-QA-002", "Cleaning of Tools", "WI"), makeRow(3, "SOP-QA-003", "Gowning", "SOP")];

  it("keeps every row when no kind is picked", () => {
    expect(filterDocumentsByKind(rows, null)).toEqual(rows);
  });

  it("keeps only the rows of the picked kind", () => {
    expect(filterDocumentsByKind(rows, "SOP").map((row) => row.id)).toEqual([1, 3]);
  });

  it("keeps only the rows that match both the search and the kind", () => {
    expect(filterDocumentsByKind(filterDocuments(rows, "cleaning"), "WI").map((row) => row.id)).toEqual([2]);
  });
});

describe("formatDateTime · formatRecentTime", () => {
  it("writes one form for every screen, in Seoul time", () => {
    expect(formatDateTime("2026-12-21T04:05:00Z")).toBe("2026-12-21 13:05");
    expect(formatDateTime("2026-12-20T15:00:00Z")).toBe("2026-12-21 00:00");
  });

  it("leaves the date out for today only", () => {
    expect(formatRecentTime("2026-12-21T04:05:00Z", "2026-12-21")).toBe("13:05");
    expect(formatRecentTime("2026-12-21T04:05:00Z", "2026-12-22")).toBe("2026-12-21 13:05");
  });
});

describe("formatTime", () => {
  it("shows the 24-hour time in Seoul whatever the browser zone", () => {
    expect(formatTime("2026-12-21T04:05:00Z", "en")).toBe("13:05");
    expect(formatTime("2026-12-21T13:05:00+09:00", "ko")).toBe("13:05");
  });
});

describe("displayPersonName", () => {
  it("prefers the Korean name, then the name, then the login id", () => {
    expect(displayPersonName({ korean_name: "홍길동", name: "Gildong", login_id: "gd.hong" })).toBe("홍길동");
    expect(displayPersonName({ korean_name: "", name: "Gildong", login_id: "gd.hong" })).toBe("Gildong");
    expect(displayPersonName({ korean_name: "", name: "", login_id: "gd.hong" })).toBe("gd.hong");
  });
});

describe("displayPersonNameForLang", () => {
  const both = { korean_name: "홍길동", name: "Gildong", login_id: "gd.hong" };

  it("prefers the Korean name in the Korean UI and the English name in the English UI", () => {
    expect(displayPersonNameForLang(both, "ko")).toBe("홍길동");
    expect(displayPersonNameForLang(both, "en")).toBe("Gildong");
  });

  it("falls back to the other name, then the login id", () => {
    expect(displayPersonNameForLang({ ...both, korean_name: "" }, "ko")).toBe("Gildong");
    expect(displayPersonNameForLang({ ...both, name: "" }, "en")).toBe("홍길동");
    expect(displayPersonNameForLang({ korean_name: "", name: "", login_id: "gd.hong" }, "ko")).toBe("gd.hong");
    expect(displayPersonNameForLang({ korean_name: "", name: "", login_id: "gd.hong" }, "en")).toBe("gd.hong");
  });
});
