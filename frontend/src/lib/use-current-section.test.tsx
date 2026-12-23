// 지금 보는 절 시험 — 굴린 만큼 따라가고(옆 칸의 절은 빼고, 끝까지 굴리면 마지막 절), 누른 절은 그리로 가는 굴림이 바꾸지 않고 사람이 다시 굴리면 따라간다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { clickTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { findCurrentSection, useCurrentSection } from "./use-current-section";

installDomHarness();

const at = (id: string, top: number, left = 0) => ({ id, top, left });

describe("findCurrentSection", () => {
  it("is the last section that has passed the line, the first one before any has", () => {
    expect(findCurrentSection([at("a", 300), at("b", 600)], false)).toBe("a");
    expect(findCurrentSection([at("a", -200), at("b", 100), at("c", 500)], false)).toBe("b");
  });

  it("does not take a section of the column beside, unless all stand in one", () => {
    expect(findCurrentSection([at("a", -300), at("b", 90), at("me", 120, 700)], false)).toBe("b");
    expect(findCurrentSection([at("a", -900), at("b", -500), at("me", 40)], false)).toBe("me");
  });

  it("is the last one at the end of the page", () => {
    expect(findCurrentSection([at("a", -300), at("b", 200), at("c", 500), at("me", 100, 700)], true)).toBe("c");
  });

  it("is nothing on a page without them", () => {
    expect(findCurrentSection([], false)).toBeNull();
  });
});

describe("useCurrentSection", () => {
  function Page() {
    const [current, markCurrent] = useCurrentSection(["a", "b", "c"]);
    return (
      <>
        <p data-testid="current">{current}</p>
        <button type="button" data-testid="to-c" onClick={() => markCurrent("c")} />
        {["a", "b", "c"].map((id) => (
          <section key={id} id={id} />
        ))}
      </>
    );
  }

  it("follows the scroll, and leaves a section that was pressed until the person scrolls again", async () => {
    let now = 1000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    await renderUi(<Page />);
    const scrollTo = async (tops: Record<string, number>) => {
      for (const [id, top] of Object.entries(tops)) vi.spyOn(document.getElementById(id) as HTMLElement, "getBoundingClientRect").mockReturnValue(new DOMRect(0, top, 100, 100));
      await act(async () => window.dispatchEvent(new Event("scroll")));
    };
    expect(readTestId("current")).toBe("a");
    await scrollTo({ a: -200, b: 100, c: 500 });
    expect(readTestId("current")).toBe("b");

    await clickTestId("to-c");
    now += 50;
    await scrollTo({ a: -300, b: 0, c: 400 }); // 그 절로 가는 굴림 — 끝이라 맨 위까지 오지 못했다
    expect(readTestId("current")).toBe("c");
    now += 1000;
    await scrollTo({ a: -290, b: 10, c: 410 });
    expect(readTestId("current")).toBe("b");
  });
});
