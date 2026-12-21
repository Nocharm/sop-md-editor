// 원문 :icon[키] 옆 그림 — 받은 주소만 그리고, 받으면 refreshIconPreview로 다시 그린다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { iconPreviewExtension, refreshIconPreview } from "./cm-icon-preview";

let view: EditorView | null = null;

afterEach(() => {
  view?.destroy();
  view = null;
});

function readPictures(): string[] {
  return Array.from(view?.dom.querySelectorAll<HTMLImageElement>("img.cm-icon-preview") ?? []).map((img) => img.getAttribute("src") ?? "");
}

describe("iconPreviewExtension", () => {
  it("draws a picture after each icon key it has a url for and redraws on refresh", () => {
    const urls = new Map([["goggles", "blob:test/1"]]);
    const asked: string[] = [];
    const extension = iconPreviewExtension((key) => {
      asked.push(key);
      return urls.get(key) ?? null;
    });
    view = new EditorView({ state: EditorState.create({ doc: "Wear :icon[goggles] and :icon[mask] or :icon[Bad]", extensions: [extension] }), parent: document.body });
    expect(readPictures()).toEqual(["blob:test/1"]);
    expect(asked).toEqual(["goggles", "mask"]);

    urls.set("mask", "blob:test/2");
    view.dispatch({ effects: refreshIconPreview.of(null) });
    expect(readPictures()).toEqual(["blob:test/1", "blob:test/2"]);
  });
});
