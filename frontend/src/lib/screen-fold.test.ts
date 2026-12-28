// 목록 ↔ 문서의 펼침 시험 — 누른 줄에서 온 문서만 펼치고, 돌아오면 그 줄로 접힌 뒤 막대, 움직임을 줄였으면 자리와 막대만.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetListView, keepSeenRow, readSeenRow } from "./list-view";
import { watchDocument, watchList } from "./screen-fold";

let endAnimations: () => void;
const animate = vi.fn();

function place(html: string, box: DOMRect): HTMLElement {
  const holder = document.createElement("div");
  holder.innerHTML = html;
  const element = holder.firstElementChild as HTMLElement;
  document.body.append(element);
  element.getBoundingClientRect = () => box;
  return element;
}

const placeList = () => {
  const list = place('<section data-testid="list"><div data-seen="true" style="position:relative"></div></section>', new DOMRect(100, -300, 1200, 2000));
  const row = list.querySelector<HTMLElement>("[data-seen]");
  if (row) row.getBoundingClientRect = () => new DOMRect(100, 400, 1200, 60);
  return list;
};
const placePage = () => place('<section data-testid="page"><h1>Gloves</h1></section>', new DOMRect(160, 24, 1080, 600));

beforeEach(() => {
  const finished = new Promise<void>((resolve) => (endAnimations = resolve));
  animate.mockReset().mockReturnValue({ finished });
  HTMLElement.prototype.animate = animate;
});

afterEach(() => {
  Reflect.deleteProperty(HTMLElement.prototype, "animate");
  vi.unstubAllGlobals();
  forgetListView();
  document.body.innerHTML = "";
  document.documentElement.scrollTop = 0;
});

const seeRow = (id: number) => keepSeenRow({ id, box: { top: 100, height: 60 } });

describe("opening a document", () => {
  it("unfolds from the pressed row over a copy of the list that nobody can press or find", async () => {
    const list = placeList();
    const leave = watchList(list);
    seeRow(3);
    leave?.();
    list.remove();
    const page = placePage();
    watchDocument(3)(page);
    const sheet = document.querySelector<HTMLElement>('.fold-sheet[data-layer="under"]');
    expect([sheet?.inert, sheet?.querySelector("[data-testid]"), page.dataset.folding]).toEqual([true, null, "true"]);
    const [from] = animate.mock.calls.at(-1)?.[0] as Keyframe[];
    expect([from.transform, from.clipPath]).toEqual(["translateY(76px)", "inset(0 -60px calc(100% - 60px))"]); // 100 - 24, 목록이 양옆으로 60px 넓다

    endAnimations();
    await Promise.resolve();
    expect([document.querySelector(".fold-sheet"), page.dataset.folding]).toEqual([null, undefined]);
  });

  it("just opens when it did not come from that row", async () => {
    const page = placePage();
    seeRow(3);
    watchDocument(3)(page); // 떠난 목록이 없다
    const leave = watchList(placeList());
    seeRow(4);
    leave?.();
    watchDocument(3)(page); // 다른 줄을 눌렀다
    seeRow(3);
    await Promise.resolve();
    watchDocument(3)(page); // 목록을 떠난 지 오래다
    expect([animate.mock.calls.length, page.dataset.folding]).toEqual([0, undefined]);
  });
});

describe("coming back to the list", () => {
  it("puts the row back where it was seen and folds into the row, then draws the bar", async () => {
    seeRow(3);
    const page = placePage();
    const leave = watchDocument(3)(page);
    leave?.();
    page.remove();
    watchList(placeList());
    expect([document.documentElement.scrollTop, readSeenRow(), document.querySelectorAll('.fold-sheet[data-layer="over"]').length, document.querySelector(".margin-bar")]).toEqual([300, null, 1, null]);
    endAnimations();
    await Promise.resolve();
    expect([document.querySelector(".fold-sheet"), document.querySelectorAll('[data-seen="true"] > .margin-bar').length]).toEqual([null, 1]);
  });

  it("keeps the place and the bar when motion is reduced", () => {
    vi.stubGlobal("matchMedia", () => ({ matches: true }));
    seeRow(3);
    watchDocument(3)(placePage())?.();
    watchList(placeList());
    expect([document.documentElement.scrollTop, animate.mock.calls.length, document.querySelectorAll(".margin-bar").length]).toEqual([300, 0, 1]);
  });
});
