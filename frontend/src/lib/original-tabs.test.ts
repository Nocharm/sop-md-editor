// 탭 벌리기 시험 — 이름에 적힌 자리 읽기, 다음 자리 찾기, 그리고 글자마다 폭이 같은 가짜 배치에서 탭 뒤의 글이 정말 그 자리에 서는지(줄여 그린 종이에서도). jsdom은 배치하지 않는다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { findStop, layOutTabs, readTabRule } from "./original-tabs";

const LETTER = 6; // pt — 가짜 배치에서 글자 하나의 폭
const SPACE = 3; // pt — 빈칸
const PAPER = 600; // pt

describe("readTabRule", () => {
  it("reads the interval and the stops the server wrote, and nothing else", () => {
    expect(readTabRule("ov_smde-tab-720-1200ln-9000rd")).toEqual({ interval: 36, stops: [{ at: 60, kind: "l", leader: "n" }, { at: 450, kind: "r", leader: "d" }] });
    expect(readTabRule("ov_smde-tab-800")).toEqual({ interval: 40, stops: [] });
    expect(["", "ov_smde-host", "ov_smde-tab-", "ov_smde-tab-720-1200xx"].map(readTabRule)).toEqual([null, null, null, null]);
  });
});

describe("findStop", () => {
  const rule = { interval: 40, stops: [{ at: 60, kind: "l" as const, leader: "n" as const }, { at: 450, kind: "r" as const, leader: "d" as const }] };

  it("takes the next stop, and the usual interval after the last one", () => {
    expect([0, 59, 60, 449, 451, 480].map((at) => findStop(rule, at).at)).toEqual([60, 60, 450, 450, 480, 520]);
  });

  it("does not fold a tab whose text all but reaches the stop", () => {
    expect(findStop(rule, 59.8).at).toBe(450);
  });
});

describe("layOutTabs", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    document.body.replaceChildren();
  });

  const measureText = (text: string) => Array.from(text).reduce((sum, char) => sum + (char === " " ? SPACE : LETTER), 0);
  /** 요소의 폭(pt) — 탭이면 빈칸에 늘린 만큼 */
  const measure = (node: Node): number =>
    node instanceof HTMLElement && node.className.startsWith("ov_smde-tab-") ? measureText(node.textContent ?? "") + (Number.parseFloat(node.style.wordSpacing) || 0) : measureText(node.textContent ?? "");

  /** 한 줄짜리 문단들을 왼쪽부터 글자 폭대로 놓는다 — scale은 종이를 줄여 그린 배율(px ÷ pt) */
  function installLayout(scale: number): (paragraph: HTMLElement, index: number) => number {
    const findLeft = (element: HTMLElement): number => {
      const paragraph = element.closest("p") as HTMLElement;
      const start = (Number.parseFloat(paragraph.style.getPropertyValue("margin-inline-start")) || 0) + (Number.parseFloat(paragraph.style.textIndent) || 0);
      return start + Array.from(paragraph.children).slice(0, Array.from(paragraph.children).indexOf(element)).reduce((sum, child) => sum + measure(child), 0);
    };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function place(this: Element) {
      const element = this as HTMLElement;
      const [left, width] = element.localName === "section" ? [0, PAPER] : element.localName === "p" ? [Number.parseFloat(element.style.getPropertyValue("margin-inline-start")) || 0, PAPER] : [findLeft(element), measure(element)];
      return DOMRect.fromRect({ x: 100 + left * scale, width: width * scale, height: 10 });
    });
    Range.prototype.getBoundingClientRect = function span(this: Range) {
      return DOMRect.fromRect({ width: measureText(this.toString()) * scale });
    };
    return (paragraph, index) => findLeft(paragraph.children[index] as HTMLElement);
  }

  function draw(...paragraphs: string[]): HTMLElement {
    const body = document.createElement("div");
    body.innerHTML = `<section style="width: ${PAPER}pt">${paragraphs.join("")}</section>`;
    document.body.append(body);
    return body;
  }

  const tab = (rule: string) => `<span class="ov_smde-tab-${rule}"><span>\u{2003}</span></span>`;
  const TABS = '[class^="ov_smde-tab-"]';
  const text = (letters: string) => `<span>${letters}</span>`;

  it.each([1.333, 0.6])("starts the text of a numbered line where its other lines start (at %d px a point)", (scale) => {
    const findLeft = installLayout(scale);
    const body = draw(`<p style="margin-inline-start: 20pt; text-indent: -15pt">${text("1.")}${tab("720-400ln")}${text("글")}</p>`);
    layOutTabs(body);
    expect(findLeft(body.querySelector("p") as HTMLElement, 2)).toBeCloseTo(20, 1);
  });

  it("ends the text after a right tab at the stop, with the line of dots before it", () => {
    const findLeft = installLayout(1);
    const body = draw(`<p>${text("1")}${tab("720-1200ln-9000rd")}${text("목적")}${tab("720-1200ln-9000rd")}${text("12")}</p>`);
    layOutTabs(body);
    const paragraph = body.querySelector("p") as HTMLElement;
    expect([findLeft(paragraph, 2), findLeft(paragraph, 4)].map(Math.round)).toEqual([60, 450 - 2 * LETTER]);
    expect(Array.from(paragraph.querySelectorAll<HTMLElement>(TABS), ({ style }) => style.textDecoration)).toEqual(["", "underline dotted"]);
  });

  it("leaves a centred line as it was, and measures a document only once", () => {
    installLayout(1);
    const body = draw(`<p style="text-align: center">${text("가")}${tab("720")}</p>`, `<p>${text("가")}${tab("720")}</p>`);
    layOutTabs(body);
    const read = () => Array.from(body.querySelectorAll<HTMLElement>(TABS), ({ style }) => style.wordSpacing);
    expect(read()).toEqual(["", "27pt"]); // 36 - 6 - 빈칸 3
    body.querySelectorAll<HTMLElement>(TABS)[1].style.wordSpacing = "1pt";
    layOutTabs(body);
    expect(read()).toEqual(["", "1pt"]);
  });

  it("waits for a page that is laid out", () => {
    const body = draw(`<p>${text("가")}${tab("720")}</p>`);
    layOutTabs(body); // 배치되지 않았다 — 폭이 모두 0이다
    expect(body.querySelector<HTMLElement>(TABS)?.style.wordSpacing).toBe("");
    installLayout(1);
    layOutTabs(body);
    expect(body.querySelector<HTMLElement>(TABS)?.style.wordSpacing).toBe("27pt");
  });
});
