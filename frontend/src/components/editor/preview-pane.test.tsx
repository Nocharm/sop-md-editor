// 미리보기 칸 시험 — 화면이 다시 그려져도 채운 그림이 남는다(저장 상태가 바뀔 때마다 편집 화면은 다시 그린다).
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useMediaLoader } from "@/lib/use-media-blobs";
import { clickTestId, installDomHarness, renderUi, stubApi } from "@/test-utils/dom-harness";

import { PreviewPane } from "./preview-pane";

installDomHarness();

const PICTURE = "GET /api/assets/a-abcd1234";
const realUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }; // jsdom에는 없을 수 있다 — 시험 뒤 그대로 돌려놓는다

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:test/picture");
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  URL.createObjectURL = realUrl.create;
  URL.revokeObjectURL = realUrl.revoke;
});

/** 부모가 다시 그리는 것을 단추로 — 편집 화면은 저장 상태 · 기록 열기로 자주 다시 그린다 */
function Host({ html }: { html: string }) {
  const mediaLoader = useMediaLoader();
  const [count, setCount] = useState(0);
  return (
    <div data-count={count}>
      <button type="button" data-testid="redraw" onClick={() => setCount(count + 1)} />
      <PreviewPane html={html} pending={false} isLoaded error={null} view={null} mediaLoader={mediaLoader} onSelectLine={() => undefined} />
    </div>
  );
}

describe("PreviewPane — drawing again", () => {
  it("keeps the pictures it filled in", async () => {
    const fetchMock = stubApi({ [PICTURE]: () => new Response(new Blob(["png"], { type: "image/png" }), { status: 200 }) });
    const host = await renderUi(<Host html={'<p data-line="0"><img data-asset-id="a-abcd1234" alt=""></p>'} />);
    const readSrc = () => host.querySelector("img")?.getAttribute("src");
    await vi.waitFor(() => expect(readSrc()).toMatch(/^(blob|data):/));
    const filled = readSrc();

    await clickTestId("redraw");

    expect(readSrc()).toBe(filled);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
