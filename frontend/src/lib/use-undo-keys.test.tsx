// 되돌리기 글쇠 시험 — 어느 글쇠가 무엇인지(한글 자판 포함), 창 어디서나 듣고, 받지 않은 글쇠는 브라우저에 그대로 둔다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { readHistoryAction, useUndoKeys, type HistoryAction } from "./use-undo-keys";

installDomHarness();

const KEY = { key: "z", code: "KeyZ", ctrlKey: true, metaKey: false, altKey: false, shiftKey: false };

describe("readHistoryAction", () => {
  it.each<[string, Partial<typeof KEY>, HistoryAction | null]>([
    ["Ctrl+Z", {}, "undo"],
    ["Cmd+Z", { ctrlKey: false, metaKey: true }, "undo"],
    ["Ctrl+Shift+Z", { key: "Z", shiftKey: true }, "redo"],
    ["Ctrl+Y", { key: "y", code: "KeyY" }, "redo"],
    ["Ctrl+Z on a Korean keyboard", { key: "ㅋ" }, "undo"],
    ["Cmd+Y", { key: "y", code: "KeyY", ctrlKey: false, metaKey: true }, null],
    ["Z alone", { ctrlKey: false }, null],
    ["Ctrl+Alt+Z", { altKey: true }, null],
    ["Ctrl+S", { key: "s", code: "KeyS" }, null],
  ])("%s", (_name, patch, expected) => {
    expect(readHistoryAction({ ...KEY, ...patch })).toBe(expected);
  });
});

describe("useUndoKeys", () => {
  function Host({ onAction }: { onAction: (action: HistoryAction, isInField: boolean) => boolean }) {
    useUndoKeys(onAction);
    return (
      <>
        <textarea data-testid="field" />
        <button type="button" data-testid="button" />
      </>
    );
  }

  async function press(target: EventTarget): Promise<boolean> {
    const event = new KeyboardEvent("keydown", { ...KEY, bubbles: true, cancelable: true });
    await act(async () => target.dispatchEvent(event));
    return event.defaultPrevented;
  }

  it("hears the keys anywhere, says when they were pressed in a text field, and leaves what is not taken to the browser", async () => {
    const onAction = vi.fn((_action: HistoryAction, isInField: boolean) => !isInField);
    await renderUi(<Host onAction={onAction} />);
    expect(await press(findTestId("field"))).toBe(false);
    expect(await press(findTestId("button"))).toBe(true);
    expect(await press(document.body)).toBe(true); // 포커스를 쥔 상자가 되돌려져 사라지면 글쇠는 페이지로 간다
    expect(onAction.mock.calls).toEqual([["undo", true], ["undo", false], ["undo", false]]);
  });
});
