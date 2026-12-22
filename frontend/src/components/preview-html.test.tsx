// 미리보기 HTML 부품 시험 — 부모가 다시 그려도 DOM을 그대로 둔다(고른 글 · 칠한 글 · 채운 그림이 사라지지 않게), 글이 바뀌면 바꾼다.
import { act, useState } from "react";
import { describe, expect, it } from "vitest";

import { installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { PreviewHtml } from "./preview-html";

installDomHarness();

describe("PreviewHtml", () => {
  it("keeps its nodes when the parent draws again with the same HTML", async () => {
    let setValue: (value: { html: string; count: number }) => void = () => undefined;
    function Host() {
      const [value, set] = useState({ html: "<p>가</p>", count: 0 });
      setValue = set;
      return (
        <div data-count={value.count}>
          <PreviewHtml html={value.html} />
        </div>
      );
    }
    const host = await renderUi(<Host />);
    const paragraph = host.querySelector("p");
    await act(async () => setValue({ html: "<p>가</p>", count: 1 }));
    expect(host.querySelector("p")).toBe(paragraph);
    await act(async () => setValue({ html: "<p>나</p>", count: 2 }));
    expect(host.querySelector("p")?.textContent).toBe("나");
  });
});
