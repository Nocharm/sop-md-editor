// 템플릿 화면 시험 — 양식으로 고쳐 새 버전으로 저장, 양식과 글(JSON)을 오가도 고친 것이 남고 읽을 수 없는 글이면 옮기지 않기, 파일로 내보내고 가져오기, 옛 버전 불러오기, 서버의 거절.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { TemplatesTab } from "./templates-tab";

const saved = vi.hoisted(() => ({ files: [] as { blob: Blob; name: string }[] }));
vi.mock("@/lib/use-file-save", () => ({ useFileSave: () => (blob: Blob, name: string) => saved.files.push({ blob, name }) }));

installDomHarness();

const RULES = {
  kind: "SOP",
  front_matter: { required: ["doc_no"], severity: "block" },
  sections: { severity: "block", items: [{ key: "purpose", names: { en: "Purpose", ko: "목적" }, required: true }, { key: "scope", names: { en: "Scope", ko: "적용 범위" }, required: false }] },
  numbering: { severity: "block" },
};
const SKELETON = { en: "---\ntype: SOP\n---\n\n# 1 Purpose\n", ko: "---\ntype: SOP\n---\n\n# 1 목적\n" };

function makeSet(version: number, rules: unknown = RULES) {
  return { id: version, kind: "SOP", version, rules, skeleton: SKELETON, created_by: "seed", created_by_name: "", created_at: "2026-12-01T09:00:00+09:00" };
}

const LIST = "GET /api/admin/templates";
const SAVE = "POST /api/admin/templates/SOP/versions";
const PREVIEW = "POST /api/admin/templates/SOP/preview";

function makePage(name: string, guide: string) {
  return { html: `<div class="md-clause" data-depth="1"><span class="md-number">1</span><h1 data-line="4">${name}</h1></div>`, checks: [], blocks: [], numbers: [], targets: [], guides: guide ? [{ line: 4, text: guide }] : [] };
}

async function mount(routes: Parameters<typeof stubApi>[0] = {}) {
  const fetchMock = stubApi({ [LIST]: () => json(200, [makeSet(2), makeSet(1, { ...RULES, sections: { ...RULES.sections, items: [RULES.sections.items[0]] } })]), ...routes });
  await renderUi(<TemplatesTab kind={null} onPickKind={vi.fn()} />);
  return fetchMock;
}

function readSaved(fetchMock: ReturnType<typeof stubApi>) {
  const call = fetchMock.mock.calls.find(([url, init]) => init?.method === "POST" && String(url).endsWith("/versions"));
  return JSON.parse(String(call?.[1]?.body)) as { rules: typeof RULES; skeleton: typeof SKELETON };
}

async function importFile(content: string) {
  const input = findTestId<HTMLInputElement>("template-import");
  Object.defineProperty(input, "files", { value: [new File([content], "template.json")], configurable: true });
  await act(async () => {
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await settle();
}

describe("TemplateEditor — preview", () => {
  const readPage = () => findTestId("template-preview").querySelector(".md-doc")?.innerHTML;

  it("shows how a new document starts in either language, with the guides in place", async () => {
    await mount({ [PREVIEW]: () => json(200, { ko: makePage("목적", "목적을 쓰세요."), en: makePage("Purpose", "") }) });
    await settle();
    expect(readPage()).toContain('</div><p class="md-guide" data-depth="1">목적을 쓰세요.</p>');
    await clickTestId("template-preview-en");
    expect(readPage()).toContain("Purpose");
    expect(readPage()).not.toContain("md-guide");
  });

  it("keeps the last picture when the server cannot draw the change, and says why", async () => {
    const answers = [json(200, { ko: makePage("목적", ""), en: makePage("Purpose", "") }), json(422, { detail: { code: "rules_invalid", path: "sections.items[0].names", message: "must not be empty" } })];
    await mount({ [PREVIEW]: () => answers.shift() ?? json(500, {}) });
    await settle();
    await changeValue("template-chapter-name-0-en", "");
    // 치기를 멈추고 잠시 뒤에 묻는다
    await vi.waitFor(
      async () => {
        await settle();
        expect(hasTestId("template-preview-error")).toBe(true);
      },
      { timeout: 2000 },
    );
    expect(readTestId("template-preview-error")).toContain("sections.items[0].names");
    expect(readPage()).toContain("목적");
  });
});

describe("TemplateEditor — form", () => {
  it("says which version is open, whether it is the one in use, and that something is not saved yet", async () => {
    await mount();
    const readMeta = () => findTestId("admin-template-made-SOP").parentElement?.textContent;
    expect(readMeta()).toMatch(/^v2In useCame with the app · /);
    await clickTestId("template-chapter-required-1");
    expect(readMeta()).toMatch(/^v2In useNot saved/);
    await changeSelect("template-version", "1");
    expect(readMeta()).toMatch(/^v1Older versionNot saved/); // 옛 버전을 저장하면 그것이 새 버전이 된다
    await clickTestId("template-reset");
    expect(readMeta()).toMatch(/^v2In useCame/);
  });

  it("starts from the version in use with nothing to save, though the old skeleton has typed numbers", async () => {
    await mount();
    expect(findTestId<HTMLInputElement>("template-chapter-name-0-ko").value).toBe("목적");
    expect([findTestId<HTMLButtonElement>("admin-template-save").disabled, readTestId("admin-template-save"), hasTestId("template-reset")]).toEqual([true, "Save as v3", false]);
  });

  it("saves the changes as a new version", async () => {
    const fetchMock = await mount({ [SAVE]: () => json(201, makeSet(3)) });
    await clickTestId("template-chapter-required-1");
    await changeValue("template-chapter-guide-1-en", "Say where\nit applies.");
    await clickTestId("template-chapter-add");
    expect(findTestId<HTMLButtonElement>("admin-template-save").disabled).toBe(true); // 이름이 비었다
    await changeValue("template-chapter-name-2-ko", "부록");
    await changeValue("template-chapter-name-2-en", "Appendices");
    await clickTestId("template-front-dept");
    await clickTestId("template-steps-plain");
    await clickTestId("admin-template-save");
    const { rules, skeleton } = readSaved(fetchMock);
    expect(rules.numbering).toEqual({ severity: "block", steps: "plain" });
    expect(rules.front_matter.required).toEqual(["doc_no", "dept"]);
    expect(rules.sections.items.slice(1)).toEqual([
      { key: "scope", names: { en: "Scope", ko: "적용 범위" }, required: true, guide: { en: "Say where it applies." } },
      { key: "appendices", names: { en: "Appendices", ko: "부록" }, required: false },
    ]);
    expect(skeleton.ko).toBe("---\ntype: SOP\n---\n\n# 목적\n\n# 적용 범위\n");
  });

  it("moves a chapter with the arrow keys, and takes one out", async () => {
    await mount();
    const press = async (id: string, key: string) => {
      await act(async () => {
        findTestId(id).dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
      });
    };
    await press("template-chapter-move-1", "ArrowUp");
    expect(findTestId<HTMLInputElement>("template-chapter-name-0-en").value).toBe("Scope");
    await clickTestId("template-chapter-remove-0");
    expect([findTestId<HTMLInputElement>("template-chapter-name-0-en").value, hasTestId("template-chapter-1")]).toEqual(["Purpose", false]);
    await clickTestId("template-reset");
    expect(hasTestId("template-chapter-1")).toBe(true);
  });

  it("says where the server found the rule wrong", async () => {
    await mount({ [SAVE]: () => json(422, { detail: { code: "rules_invalid", path: "sections.items[1].guide", message: "too long" } }) });
    await clickTestId("template-chapter-required-1");
    await clickTestId("admin-template-save");
    expect(readTestId("admin-template-error")).toContain("sections.items[1].guide: too long");
    expect(findTestId<HTMLButtonElement>("admin-template-save").disabled).toBe(false);
  });
});

describe("TemplateEditor — text, files and versions", () => {
  it("carries changes between the form and the text, and stays on the text while it cannot be read", async () => {
    await mount();
    await changeValue("template-chapter-name-0-en", "Aim");
    await clickTestId("template-mode-text");
    const text = findTestId<HTMLTextAreaElement>("template-text").value;
    expect(text).toContain('"Aim"');
    await changeValue("template-text", "{");
    await clickTestId("template-mode-form");
    expect(readTestId("admin-template-error")).toContain("not a valid JSON object");
    expect(hasTestId("template-text")).toBe(true);
    await changeValue("template-text", text.replace('"Aim"', '"Goal"'));
    await clickTestId("template-mode-form");
    expect(findTestId<HTMLInputElement>("template-chapter-name-0-en").value).toBe("Goal");
  });

  it("gives out a file and takes one in", async () => {
    await mount();
    saved.files.length = 0;
    await clickTestId("template-export");
    expect(saved.files[0].name).toBe("sop-template-v2.json");
    const file = JSON.parse(await saved.files[0].blob.text());
    expect(Object.keys(file)).toEqual(["rules", "skeleton"]);

    file.rules.sections.items[0].names.ko = "가져온 이름";
    await importFile(JSON.stringify(file));
    expect(findTestId<HTMLInputElement>("template-chapter-name-0-ko").value).toBe("가져온 이름");
    expect(findTestId<HTMLButtonElement>("admin-template-save").disabled).toBe(false);
  });

  it("refuses a file of another kind, or one that is not a template", async () => {
    await mount();
    await importFile(JSON.stringify({ rules: { ...RULES, kind: "WI" }, skeleton: SKELETON }));
    expect(readTestId("admin-template-error")).toContain("WI template");
    await importFile("[]");
    expect(readTestId("admin-template-error")).toContain("not a template file");
    expect(findTestId<HTMLInputElement>("template-chapter-name-0-ko").value).toBe("목적");
  });

  it("brings back an old version to be saved again", async () => {
    await mount();
    await changeSelect("template-version", "1");
    expect(hasTestId("template-chapter-1")).toBe(false);
    expect(findTestId<HTMLButtonElement>("admin-template-save").disabled).toBe(false);
    await changeSelect("template-version", "2");
    expect(findTestId<HTMLButtonElement>("admin-template-save").disabled).toBe(true);
  });
});
