// 넣기 막대 시험 — 밖에는 자주 쓰는 일곱, "+ Insert" 안에 다섯(그림은 작성자만), 막히면 밖 단추와 메뉴 단추 모두 막힘.
import { describe, expect, it, vi } from "vitest";

import { clickTestId, findTestId, hasTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { InsertToolbar } from "./insert-toolbar";

installDomHarness();

const OUTSIDE = ["insert-heading", "insert-numbered", "insert-bullet", "insert-why", "insert-table", "insert-icon", "insert-flowchart"];
const INSIDE = ["insert-note", "insert-warning", "insert-image", "insert-link", "insert-hr"];

async function mountToolbar(options: { disabled?: boolean; canInsertImages?: boolean } = {}) {
  const onInsert = vi.fn();
  await renderUi(<InsertToolbar disabled={options.disabled ?? false} canInsertImages={options.canInsertImages ?? true} onInsert={onInsert} onUnnumbered={vi.fn()} />);
  return onInsert;
}

describe("InsertToolbar", () => {
  it("shows the seven frequent helpers outside and folds the rest", async () => {
    await mountToolbar();
    for (const id of OUTSIDE) expect(hasTestId(id), id).toBe(true);
    for (const id of INSIDE) expect(hasTestId(id), id).toBe(false);
  });

  it("opens the other five from the insert menu", async () => {
    await mountToolbar();
    await clickTestId("insert-more");
    for (const id of INSIDE) expect(hasTestId(id), id).toBe(true);
  });

  it("leaves the picture out of the menu for someone who is not the author", async () => {
    await mountToolbar({ canInsertImages: false });
    await clickTestId("insert-more");
    expect(hasTestId("insert-note")).toBe(true);
    expect(hasTestId("insert-image")).toBe(false);
  });

  it("inserts from the menu and closes it", async () => {
    const onInsert = await mountToolbar();
    await clickTestId("insert-more");
    await clickTestId("insert-hr");
    expect(onInsert).toHaveBeenCalledWith(expect.objectContaining({ kind: "hr" }));
    expect(hasTestId("insert-hr")).toBe(false);
  });

  it("disables the outside helpers and the menu button together", async () => {
    await mountToolbar({ disabled: true });
    for (const id of OUTSIDE) expect(findTestId<HTMLButtonElement | HTMLSelectElement>(id).disabled, id).toBe(true);
    expect(findTestId<HTMLButtonElement>("insert-more").disabled).toBe(true);
  });
});
