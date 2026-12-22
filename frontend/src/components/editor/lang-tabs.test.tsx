// 언어 탭 시험 — 차례(영어 먼저) · 지금 탭 · 짝 보기 탭은 두 언어일 때만 · 더하기 · 바쁠 때 모두 막힘 · Alt+L 안내.
import { describe, expect, it, vi } from "vitest";

import type { DocLang } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { LangTabs, type LangTabTarget } from "./lang-tabs";

installDomHarness();

interface MountOptions {
  langs: DocLang[];
  addable?: DocLang[];
  current: LangTabTarget;
  busy?: boolean;
  hasPairs?: boolean;
}

async function mountTabs({ langs, addable = [], current, busy = false, hasPairs }: MountOptions) {
  const onSelect = vi.fn<(target: LangTabTarget) => void>();
  const onAdd = vi.fn<(lang: DocLang) => void>();
  const host = await renderUi(<LangTabs langs={langs} addable={addable} current={current} busy={busy} hasPairs={hasPairs} onSelect={onSelect} onAdd={onAdd} />);
  return { host, onSelect, onAdd };
}

function listButtons(host: HTMLElement): HTMLButtonElement[] {
  return [...host.querySelectorAll("button")];
}

describe("LangTabs", () => {
  it("shows English first, then Korean and the side-by-side tab, and marks the current one", async () => {
    const { host } = await mountTabs({ langs: ["ko", "en"], current: "ko" });
    expect(listButtons(host).map((button) => button.dataset.testid)).toEqual(["lang-tab-en", "lang-tab-ko", "lang-tab-pairs"]);
    expect(findTestId("lang-tab-ko").getAttribute("aria-current")).toBe("page");
    expect(findTestId("lang-tab-en").hasAttribute("aria-current")).toBe(false);
    expect(findTestId("lang-tab-en").textContent).toBe(MESSAGES.en["lang.en"]);
    expect(findTestId("lang-tab-pairs").textContent).toBe(MESSAGES.en["lang-tabs.pairs"]);
  });

  it("leaves the side-by-side tab out on the review screen but still tells about Alt+L", async () => {
    const { host } = await mountTabs({ langs: ["ko", "en"], current: "ko", hasPairs: false });
    expect(listButtons(host).map((button) => button.dataset.testid)).toEqual(["lang-tab-en", "lang-tab-ko"]);
    expect(findTestId("lang-tabs").getAttribute("aria-keyshortcuts")).toBe("Alt+L");
  });

  it("asks for another tab but not for the one already open", async () => {
    const { onSelect } = await mountTabs({ langs: ["ko", "en"], current: "ko" });
    await clickTestId("lang-tab-ko");
    await clickTestId("lang-tab-en");
    await clickTestId("lang-tab-pairs");
    expect(onSelect.mock.calls).toEqual([["en"], ["pairs"]]);
  });

  it("marks the side-by-side tab when that view is open", async () => {
    await mountTabs({ langs: ["en", "ko"], current: "pairs" });
    expect(findTestId("lang-tab-pairs").getAttribute("aria-current")).toBe("page");
    expect(findTestId("lang-tab-en").hasAttribute("aria-current")).toBe(false);
  });

  it("offers a missing language and no side-by-side tab when there is one language", async () => {
    const { onAdd } = await mountTabs({ langs: ["ko"], addable: ["en"], current: "ko" });
    expect(hasTestId("lang-tab-ko")).toBe(true);
    expect(hasTestId("lang-tab-pairs")).toBe(false);
    expect(findTestId("lang-add-en").textContent).toBe("+ English");
    await clickTestId("lang-add-en");
    expect(onAdd).toHaveBeenCalledWith("en");
  });

  it.each<[string, MountOptions]>([
    ["one language with one to add", { langs: ["ko"], addable: ["en"], current: "ko", busy: true }],
    ["two languages", { langs: ["ko", "en"], current: "en", busy: true }],
  ])("disables every button while busy (%s)", async (_, options) => {
    const { host, onSelect, onAdd } = await mountTabs(options);
    const buttons = listButtons(host);
    expect(buttons.length).toBeGreaterThan(1);
    for (const button of buttons) expect(button.disabled, button.dataset.testid).toBe(true);
    for (const button of buttons) await clickTestId(button.dataset.testid ?? "");
    expect(onSelect).not.toHaveBeenCalled();
    expect(onAdd).not.toHaveBeenCalled();
  });

  it("tells about Alt+L only when there are two languages to switch between", async () => {
    await mountTabs({ langs: ["en", "ko"], current: "en" });
    expect(findTestId("lang-tabs").getAttribute("aria-keyshortcuts")).toBe("Alt+L");
    expect(findTestId("lang-tabs").title).toBe(MESSAGES.en["lang-tabs.shortcut"]);
  });

  it("has no shortcut to tell about with one language", async () => {
    await mountTabs({ langs: ["ko"], addable: ["en"], current: "ko" });
    expect(findTestId("lang-tabs").hasAttribute("aria-keyshortcuts")).toBe(false);
    expect(findTestId("lang-tabs").title).toBe("");
  });
});
