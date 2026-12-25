// 튜토리얼의 장면이 화면 · 문구 · 연습 문서와 어긋나지 않는지 — 카드의 글이 두 언어에 다 있고, 밝힐 testid가 화면 소스에 있고, 짚는 표지가 연습 글에 있고, 카드가 부르는 단추 이름이 화면의 라벨 그대로인지. 그리고 넘어가는 때.
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { MESSAGES } from "./i18n-messages";
import { buildStepHref, isInPractice, listScenes, readChapterText, readStepScreen, TUTORIAL_ROLES, type ScreenFacts, type TutorialStep } from "./tutorial-scenes";

const SRC = resolve(import.meta.dirname, "..");
const PRACTICE = resolve(import.meta.dirname, "../../../backend/app/practice");
const LANGS = ["ko", "en"] as const;
const TEXTS = Object.fromEntries(LANGS.map((lang) => [lang, readFileSync(join(PRACTICE, "texts", `${lang}.md`), "utf8")]));
const PLACE = { document_id: 3, revision_id: 5, lang: "ko" as const };

const steps = TUTORIAL_ROLES.flatMap((role) => listScenes(role).flatMap((scene) => scene.steps.map((step) => ({ role, scene: scene.id, step }))));

function readSources(folder: string): string {
  return readdirSync(folder, { withFileTypes: true })
    .map((entry) => (entry.isDirectory() ? readSources(join(folder, entry.name)) : /(?<!\.test)\.tsx$/.test(entry.name) ? readFileSync(join(folder, entry.name), "utf8") : ""))
    .join("\n");
}

function findStep(role: "author" | "reviewer", scene: string, id: string): TutorialStep {
  const found = steps.find((each) => each.role === role && each.scene === scene && each.step.id === id);
  if (!found) throw new Error(`no step ${role}.${scene}.${id}`);
  return found.step;
}

function makeFacts(changes: Partial<ScreenFacts> & { shown?: string[] } = {}): ScreenFacts {
  const { shown = [], ...rest } = changes;
  return { screen: "source", lang: "ko", isReady: true, source: "", cards: 0, isSaved: true, has: (selector) => shown.includes(selector), wasClicked: () => false, ...rest };
}

const startAt = (source: string, cards = 0) => ({ source, cards });

describe("tutorial scenes", () => {
  it("have the text of every card in both languages, and no text without a card", () => {
    const wanted = new Set<string>();
    for (const role of TUTORIAL_ROLES) {
      for (const { id, steps: each } of listScenes(role)) {
        wanted.add(`tutorial.${role}.${id}.name`);
        for (const card of each.flatMap((step) => (step.detour ? [step, step.detour] : [step]))) {
          expect(card.lines.length, card.id).toBeLessThanOrEqual(3);
          for (const part of ["do", ...card.lines.map((_, index) => index + 1)]) wanted.add(`tutorial.${role}.${id}.${card.id}.${part}`);
        }
      }
    }
    for (const lang of LANGS) expect(Object.keys(MESSAGES[lang]).filter((key) => /^tutorial\.(author|reviewer)\./.test(key)).sort()).toEqual([...wanted].sort());
  });

  it("point at things the screens really have", () => {
    const sources = readSources(SRC);
    const selectors = steps.flatMap(({ step }) => [...step.targets.flatMap((target) => ("css" in target ? [target.css] : [])), ...(step.detour ? [step.detour.css] : [])]);
    const ids = new Set(selectors.flatMap((selector) => Array.from(selector.matchAll(/data-testid="([^"]+)"/g), ([, id]) => id)));
    const isMade = (id: string) => sources.includes(`"${id}"`) || /^(insert|doc-link-option|revision-action)-/.test(id); // 이름을 지어 붙이는 것 — 아래에서 따로
    expect([...ids].filter((id) => !isMade(id))).toEqual([]);
    for (const pattern of ["insert-${item.kind}", "doc-link-option-${target.id}", "revision-action-${primary}", "data-code={issue.code}", "data-thread-id={id}"]) expect(sources).toContain(pattern);
  });

  it("name blocks that the practice text has, in both languages", () => {
    const named = new Set([
      ...steps.flatMap(({ step }) => [step.cursor, step.show, ...step.targets.map((target) => ("block" in target ? target.block : undefined))]).filter((id) => id !== undefined),
      ...Array.from(JSON.stringify(steps).matchAll(/b-[a-z]{3}\d/g), ([id]) => id),
    ]);
    expect(named.size).toBeGreaterThan(5);
    for (const lang of LANGS) expect([...named].filter((id) => !TEXTS[lang].includes(`{#${id}}`)), lang).toEqual([]);
  });

  it("call the buttons what the screen calls them", () => {
    const named: [string, string][] = [
      ["author.table.open.do", "insert.table"], ["author.table.fill.do", "table-grid.create"], ["author.table.fill.2", "table-grid.apply"], ["author.link.open.do", "insert.link"],
      ["author.number.insert.do", "insert.heading"], ["author.check.open.do", "check-panel.title"], ["author.check.fix.do", "check-panel.fix"], ["author.langs.copy.do", "check-panel.copy"],
      ["author.threads.open.do", "review.panel"], ["author.threads.accept.do", "review.action.accept"], ["author.threads.reply.do", "review.action.resolve"],
      ["author.confirm.confirm.do", "revision.action.freeze"], ["author.look.source.do", "editor.source"], ["author.look.preview.do", "editor.preview"],
      ["reviewer.comment.write.do", "review.comment"], ["reviewer.comment.write.do", "review.compose.submit"], ["reviewer.suggest.write.do", "review.suggest"], ["reviewer.suggest.write.3", "review.action.accept"],
      ["reviewer.finish.done.do", "review.done"], ["reviewer.finish.end.1", "home.todos"],
    ];
    for (const lang of LANGS) for (const [card, label] of named) expect(MESSAGES[lang][`tutorial.${card}`].toLowerCase(), `${lang}:${card}`).toContain(MESSAGES[lang][label].toLowerCase());
  });

  it("move on when the sentence is written and saved, not at the first word", () => {
    const { isDone } = findStep("author", "write", "type");
    const empty = TEXTS.ko.replace(/저울 사용 교육[^\n]*\n\n/, "");
    const write = (text: string) => empty.replace("# 절차 {#b-pro1}", `${text}\n\n# 절차 {#b-pro1}`);
    expect(readChapterText(empty, "b-gen1")).toBe("");
    expect([empty, write("저울"), write("저울의 수평을 확인한다. {#b-ab12}")].map((source) => isDone?.(makeFacts({ source }), startAt(empty)))).toEqual([false, false, true]);
    expect(isDone?.(makeFacts({ source: write("저울의 수평을 확인한다."), isSaved: false }), startAt(empty))).toBe(false);
  });

  it("move on when the new clause is there and has a name", () => {
    const added = TEXTS.ko.replace("## 영점 확인", "## \n\n## 영점 확인");
    expect(findStep("author", "number", "insert").isDone?.(makeFacts({ source: added }), startAt(TEXTS.ko))).toBe(true);
    const { isDone } = findStep("author", "number", "name");
    expect([added, added.replace("## \n", "## 수평 조정 {#b-zz99}\n")].map((source) => isDone?.(makeFacts({ source }), startAt(added)))).toEqual([false, true]);
  });

  it("move on when the table, its width, the link, the typed number and the other number have changed", () => {
    const table = "| A | B |\n|---|---|\n| 1 | 2 |\n";
    const withTable = TEXTS.ko.replace("측정값의 오차", `${table}\n측정값의 오차`);
    const cases: [string, string, string, string][] = [
      ["table", "fill", TEXTS.ko, withTable],
      ["table", "width", withTable, withTable.replace("|---|---|\n| 1", "|------|---|\n| 1")],
      ["link", "pick", TEXTS.ko, TEXTS.ko.replace("확인한다. {#b-zer2}", "확인한다. [5.1](#b-rdy1) {#b-zer2}")],
      ["check", "fix", TEXTS.ko.replace("## 기준을", "## 5.4 기준을"), TEXTS.ko],
      ["langs", "number", TEXTS.en.replace("the 4 analytical", "the 5 analytical"), TEXTS.en],
    ];
    for (const [scene, id, before, after] of cases) {
      const { isDone } = findStep("author", scene, id);
      expect([before, after].map((source) => isDone?.(makeFacts({ source }), startAt(before))), `${scene}.${id}`).toEqual([false, true]);
    }
  });

  it("move on when the comment is posted, and only for a suggestion when that is the task", () => {
    const comment = findStep("reviewer", "comment", "write");
    expect([1, 2].map((cards) => comment.isDone?.(makeFacts({ screen: "review", cards }), startAt("", 1)))).toEqual([false, true]);
    const suggest = findStep("reviewer", "suggest", "write");
    const suggestion = '[data-thread-id][data-kind="suggestion"][data-state="open"]';
    expect([[], [suggestion]].map((shown) => suggest.isDone?.(makeFacts({ screen: "review", cards: 2, shown }), startAt("", 1)))).toEqual([false, true]);
  });

  it("know the screens of the practice document and their addresses", () => {
    expect(["/documents/3/revisions/5", "/documents/3/revisions/5/drafts", "/documents/3/revisions/5/review", "/documents/3/revisions/5/pairs", "/documents/3"].map((path) => readStepScreen(path, PLACE))).toEqual(["source", "drafts", "review", null, null]);
    expect(["/documents/3", "/documents/3/revisions/5/pairs", "/documents/31", "/"].map((path) => isInPractice(path, PLACE))).toEqual([true, true, false, false]);
    expect(buildStepHref(findStep("author", "langs", "number"), PLACE)).toBe("/documents/3/revisions/5?lang=en");
    expect(buildStepHref(findStep("author", "drafts", "confirm"), PLACE)).toBe("/documents/3/revisions/5/drafts");
    expect(buildStepHref(findStep("reviewer", "comment", "pick"), PLACE)).toBe("/documents/3/revisions/5/review?lang=ko");
  });
});
