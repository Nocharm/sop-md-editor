// 문서 안 링크 고르기 창 시험 — 찾기 칸에서 시작하고, 번호의 앞부분 · 낱말로 거르며, 화살표 글쇠와 Enter로 고른다. 없는 까닭과 다 그리지 않은 수도 말한다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import type { LinkTarget } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";
import { pressKey } from "@/test-utils/review-page";

import { LinkPicker } from "./link-picker";

installDomHarness();

const TARGETS: LinkTarget[] = [
  { id: "b-0001", kind: "heading", label: "5", text: "절차", line: 1 },
  { id: "b-0002", kind: "step", label: "5.1", text: "세척액을 순환한다", line: 3 },
  { id: "b-0003", kind: "table", label: "", text: "표 1. 세척 조건", line: 5 },
];

async function mountPicker(targets: readonly LinkTarget[] = TARGETS) {
  const handlers = { onPick: vi.fn(), onClose: vi.fn() };
  await renderUi(<LinkPicker targets={targets} {...handlers} />);
  return handlers;
}

const readOptions = () => [...document.querySelectorAll('[role="option"]')].map((option) => option.getAttribute("data-testid")?.replace("doc-link-option-", ""));
const readActive = () => document.querySelector('[role="option"][aria-selected="true"]')?.id;

describe("LinkPicker", () => {
  it("starts in the search box with every place in the order of the document", async () => {
    await mountPicker();
    expect(document.activeElement).toBe(findTestId("doc-link-search"));
    expect(readOptions()).toEqual(["b-0001", "b-0002", "b-0003"]);
    expect(readTestId("doc-link-option-b-0002")).toBe(`${MESSAGES.en["doc-link.kind.step"]}5.1세척액을 순환한다`);
    expect(findTestId("doc-link-search").getAttribute("aria-activedescendant")).toBe(readActive());
  });

  it("filters as it is typed and takes the first match with Enter", async () => {
    const { onPick } = await mountPicker();
    await changeValue("doc-link-search", "세척");
    expect(readOptions()).toEqual(["b-0002", "b-0003"]);
    await pressKey(findTestId("doc-link-search"), "Enter");
    expect(onPick.mock.calls).toEqual([[TARGETS[1]]]);
  });

  it("moves with the arrow keys, stops at both ends and starts over when the search changes", async () => {
    const { onPick } = await mountPicker();
    const search = findTestId("doc-link-search");
    await pressKey(search, "ArrowUp");
    for (let turn = 0; turn < 5; turn += 1) await pressKey(search, "ArrowDown");
    expect(readActive()).toBe(findTestId("doc-link-option-b-0003").id);
    await changeValue("doc-link-search", "5");
    expect(readActive()).toBe(findTestId("doc-link-option-b-0001").id);
    await pressKey(search, "ArrowDown");
    await pressKey(search, "Enter");
    expect(onPick.mock.calls).toEqual([[TARGETS[1]]]);
  });

  it("leaves the Enter that ends a Korean syllable to the input method", async () => {
    const { onPick } = await mountPicker();
    await act(async () => findTestId("doc-link-search").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", isComposing: true, bubbles: true, cancelable: true })));
    expect(onPick).not.toHaveBeenCalled();
  });

  it("takes the pressed line and closes with the button", async () => {
    const { onPick, onClose } = await mountPicker();
    await clickTestId("doc-link-option-b-0003");
    expect(onPick.mock.calls).toEqual([[TARGETS[2]]]);
    await clickTestId("doc-link-picker-close");
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("says why there is nothing to choose", async () => {
    const { onPick } = await mountPicker();
    await changeValue("doc-link-search", "없는 말");
    expect(readTestId("doc-link-empty")).toBe(MESSAGES.en["doc-link.empty"]);
    await pressKey(findTestId("doc-link-search"), "Enter");
    expect(onPick).not.toHaveBeenCalled();
  });

  it("asks for a heading or a step first in a document without any", async () => {
    await mountPicker([]);
    expect(readTestId("doc-link-empty")).toBe(MESSAGES.en["doc-link.none"]);
  });

  it("draws the first two hundred of a long document and says how many more there are", async () => {
    await mountPicker(Array.from({ length: 230 }, (_, index) => ({ ...TARGETS[1], id: `b-${1000 + index}`, label: `5.${index + 1}` })));
    expect(readOptions()).toHaveLength(200);
    expect(findTestId("doc-link-picker").textContent).toContain(MESSAGES.en["doc-link.more"].replace("{n}", "30"));
    await changeValue("doc-link-search", "5.23");
    expect(readOptions()).toHaveLength(2); // 5.23 · 5.230
    expect(hasTestId("doc-link-empty")).toBe(false);
  });
});
