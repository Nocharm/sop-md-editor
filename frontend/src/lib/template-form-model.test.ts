// 템플릿 양식의 규칙 시험 — 읽고 그대로 쓰면 같고, 장을 옮기거나 이름을 바꾸면 그 장의 글이 따라가며, 양식이 모르는 칸은 남고, 파일이 아닌 것을 가린다.
import { describe, expect, it } from "vitest";

import {
  addChapter,
  buildTemplateContent,
  changeChapter,
  findBadNames,
  moveChapter,
  readTemplateForm,
  readTemplateText,
  removeChapter,
  setChapterRequired,
  toggleFrontField,
  writeTemplateText,
  type TemplateContent,
} from "./template-form-model";

const CONTENT: TemplateContent = {
  rules: {
    kind: "SOP",
    front_matter: { required: ["doc_no", "title"], severity: "warn" },
    sections: {
      severity: "block",
      items: [
        { key: "purpose", names: { en: "Purpose", ko: "목적" }, required: true, guide: { en: "Say what it defines." } },
        { key: "scope", names: { en: "Scope", ko: "적용 범위" }, required: true, note: "kept" },
        { key: "attachments", names: { en: "Attachments", ko: "첨부" }, required: false },
      ],
    },
    numbering: { severity: "block", steps: "clause" },
  },
  skeleton: { en: "---\ntype: {kind}\n---\n\n# Purpose\n\n# Scope\n\n- All sites\n", ko: "---\ntype: {kind}\n---\n\n# 목적\n\n# 적용 범위\n\n- 모든 사업장\n" },
};

function readSkeleton(content: TemplateContent, lang: "en" | "ko"): string {
  return String(content.skeleton[lang]);
}

describe("template form", () => {
  it("gives back what it read, whatever the form does not know", () => {
    expect(buildTemplateContent(readTemplateForm(CONTENT))).toEqual(CONTENT);
  });

  it("keeps headings the rules do not name, before the chapters or after them", () => {
    const part = "# 작업 지시 {#b-instr .no-number}";
    const bare: TemplateContent = { rules: { ...CONTENT.rules, sections: { severity: "block", items: [] } }, skeleton: { en: "---\ntype: WI\n---\n\n# Instruction\n", ko: `---\ntype: WI\n---\n\n${part}\n\n손을 씻는다.\n` } };
    expect(buildTemplateContent(readTemplateForm(bare))).toEqual(bare);
    const mixed = { ...CONTENT, skeleton: { en: CONTENT.skeleton.en, ko: `${part}\n\n# 목적\n\n# 적용 범위\n\n# 붙임\n\n- 양식\n` } };
    const form = readTemplateForm(mixed);
    expect(buildTemplateContent(form)).toEqual(mixed);
    expect(readSkeleton(buildTemplateContent(moveChapter(form, form.chapters[1].id, 0)), "ko")).toBe(`${part}\n\n# 적용 범위\n\n# 목적\n\n# 붙임\n\n- 양식\n`);
  });

  it("reads an old skeleton with typed numbers and markers, and writes headings without them", () => {
    const form = readTemplateForm({ ...CONTENT, skeleton: { en: "# 1 Purpose {#b-0001}\n\n# 2. Scope\n", ko: "# 1 목적\n" } });
    const built = buildTemplateContent(form);
    expect(readSkeleton(built, "en")).toBe("# Purpose\n\n# Scope\n");
    expect(readSkeleton(built, "ko")).toBe("# 목적\n"); // 한국어 뼈대에는 적용 범위가 없었다
  });

  it("carries the text of a chapter along when it moves or is renamed", () => {
    const form = readTemplateForm(CONTENT);
    const [purpose, scope] = form.chapters;
    const built = buildTemplateContent(changeChapter(moveChapter(form, scope.id, 0), purpose.id, { names: { ko: "이 문서의 목적", en: "Purpose of this document" } }));
    expect(readSkeleton(built, "ko")).toBe("---\ntype: {kind}\n---\n\n# 적용 범위\n\n- 모든 사업장\n\n# 이 문서의 목적\n");
    expect(readTemplateForm(built).chapters.map((chapter) => chapter.key)).toEqual(["scope", "purpose", "attachments"]);
  });

  it("puts a required chapter into new documents, and takes it out again unless text was prepared for it", () => {
    let form = readTemplateForm(CONTENT);
    const [, scope, attachments] = form.chapters;
    form = setChapterRequired(form, attachments.id, true);
    expect(readSkeleton(buildTemplateContent(form), "en")).toContain("# Attachments");
    form = setChapterRequired(setChapterRequired(form, attachments.id, false), scope.id, false);
    expect(readSkeleton(buildTemplateContent(form), "en")).not.toContain("# Attachments");
    expect(readSkeleton(buildTemplateContent(form), "en")).toContain("# Scope\n\n- All sites");
  });

  it("gives a new chapter a key of its own", () => {
    let form = addChapter(addChapter(readTemplateForm(CONTENT)));
    const [first, second] = form.chapters.slice(-2);
    form = changeChapter(changeChapter(form, first.id, { names: { ko: "목적 2", en: "Purpose" } }), second.id, { names: { ko: "부록", en: "부록" } });
    expect(readTemplateForm(buildTemplateContent(form)).chapters.map((chapter) => chapter.key)).toEqual(["purpose", "scope", "attachments", "purpose_2", "chapter"]);
  });

  it("points to the names that cannot be saved: empty ones and two of the same", () => {
    let form = addChapter(readTemplateForm(CONTENT));
    const added = form.chapters.at(-1);
    if (!added) throw new Error("no chapter was added");
    expect(findBadNames(form)).toEqual(new Set([`${added.id}-ko`, `${added.id}-en`]));
    form = changeChapter(form, added.id, { names: { ko: "목적", en: "Aim" } });
    expect(findBadNames(form)).toEqual(new Set(["1-ko", `${added.id}-ko`]));
    expect(findBadNames(removeChapter(form, added.id)).size).toBe(0);
  });

  it("changes what a revision needs to be confirmed", () => {
    const form = toggleFrontField(toggleFrontField(readTemplateForm(CONTENT), "dept", true), "doc_no", false);
    expect(buildTemplateContent(form).rules.front_matter).toEqual({ required: ["title", "dept"], severity: "warn" });
  });
});

describe("template file", () => {
  it("reads back what it wrote, with the kind it is for", () => {
    expect(readTemplateText(writeTemplateText(CONTENT))).toEqual({ ok: true, content: CONTENT, kind: "SOP" });
  });

  it.each([
    ["{", "json"],
    ["[]", "shape"],
    ['{"rules": {}}', "shape"],
  ])("refuses %s", (text, reason) => {
    expect(readTemplateText(text)).toMatchObject({ ok: false, reason });
  });
});
