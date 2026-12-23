// 블록 글 시험 — 미리보기 HTML(서버 app/dialect/html.py 꼴)에서 블록 글을 모으고, 고른 범위 → 닻 → 범위가 맞물리는지. 서버와 같은 글인지는 block-text-cases.test.ts가 서버 견본으로 본다.
import { afterEach, describe, expect, it } from "vitest";

import { FLOW_HTML, FLOW_TEXT } from "@/test-utils/review-page";

import { buildAnchorFromRange, findBlock, findBlockAt, findBlockRange, findFlowText, findMarkRange, findMarkTarget, isPointInRange, listFlowTexts, readBlockText, readTopBlock } from "./block-text";

afterEach(() => {
  document.body.replaceChildren();
});

function mount(html: string): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = html;
  document.body.append(root);
  return root;
}

function findText(root: Element, text: string): { node: Text; index: number } {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node instanceof Text && node.data.includes(text)) return { node, index: node.data.indexOf(text) };
  }
  throw new Error(`"${text}" is not in one text node`);
}

/** from이 시작하는 자리부터 to가 끝나는 자리까지 — 끌어서 고른 것처럼 */
function selectText(root: Element, from: string, to: string = from): Range {
  const start = findText(root, from);
  const end = findText(root, to);
  const range = document.createRange();
  range.setStart(start.node, start.index);
  range.setEnd(end.node, end.index + to.length);
  return range;
}

const TABLE =
  '<table class="md-table" data-line="3" data-block-id="b-tab1"><thead><tr data-line="3"><th>항목</th><th>기준</th></tr></thead>' +
  '<tbody><tr data-line="5"><td>온도</td><td>20–25 ℃<br>(실내)</td></tr><tr data-line="6"><td colspan="2">비고</td></tr></tbody></table>';

describe("readBlockText", () => {
  it.each<[string, string, string]>([
    ["plain text", '<p data-block-id="b-aaaa">칭량은 0.5% 이내로 한다.</p>', "칭량은 0.5% 이내로 한다."],
    ["bold, code and link text", '<p data-block-id="b-aaaa"><strong>굵게</strong> <code>x = 1</code> <a href="https://example.com">고리</a></p>', "굵게 x = 1 고리"],
    ["a line break in the source is one space", '<p data-block-id="b-aaaa">첫 줄\n둘째 줄</p>', "첫 줄 둘째 줄"],
    ["a line break in a code block stays", '<pre class="md-code" data-block-id="b-aaaa">a\nb</pre>', "a\nb"],
    ["icons and pictures have no text", '<p data-block-id="b-aaaa">앞<img class="md-icon" data-icon-key="goggles" alt="보안경">뒤</p>', "앞뒤"],
    ["an unregistered icon is skipped", '<p data-block-id="b-aaaa">앞 <span class="md-icon-missing">:icon[gone]</span> 뒤</p>', "앞  뒤"],
    ["a missing picture and raw HTML are skipped", '<p data-block-id="b-aaaa">앞<span class="md-missing">그림</span><span class="md-raw">&lt;u&gt;</span>뒤</p>', "앞뒤"],
    ["a picture caption", '<figure class="md-figure" data-block-id="b-aaaa"><img class="md-img" alt="저울"><figcaption>저울 그림</figcaption></figure>', "저울 그림"],
    ["table cells by tab, rows by line, <br> by line", TABLE, "항목\t기준\n온도\t20–25 ℃\n(실내)\n비고"],
  ])("reads %s", (_, html, text) => {
    expect(readBlockText(mount(html).firstElementChild as Element)).toBe(text);
  });
});

describe("buildAnchorFromRange", () => {
  it("anchors a word with the text around it", () => {
    const root = mount('<p data-block-id="b-aaaa">칭량은 0.5% 이내로 한다.</p>');
    expect(buildAnchorFromRange(root, selectText(root, "0.5%"))).toEqual({ block_id: "b-aaaa", quote: "0.5%", prefix: "칭량은 ", suffix: " 이내로 한다.", start: 4 });
  });

  it("follows a selection through bold text and a link", () => {
    const root = mount('<p data-block-id="b-aaaa">칭량은 <strong>±0.5%</strong> 이내로 <a href="https://example.com">기준</a>에 맞춘다</p>');
    const anchor = buildAnchorFromRange(root, selectText(root, "량은 ", "기준"));
    expect(anchor).toMatchObject({ quote: "량은 ±0.5% 이내로 기준", prefix: "칭", suffix: "에 맞춘다", start: 1 });
  });

  it("starts after a missing icon when the selection starts inside it", () => {
    const root = mount('<p data-block-id="b-aaaa">보안경 <span class="md-icon-missing">:icon[gone]</span>을 쓴다</p>');
    expect(buildAnchorFromRange(root, selectText(root, "gone", "을 쓴"))).toMatchObject({ quote: "을 쓴", prefix: "보안경 ", suffix: "다", start: 4 });
  });

  it("stays in one table cell", () => {
    const root = mount(TABLE);
    expect(buildAnchorFromRange(root, selectText(root, "온도"))).toMatchObject({ block_id: "b-tab1", quote: "온도", prefix: "항목\t기준\n", start: 6 });
  });

  it("keeps the tab, line and <br> breaks when it crosses cells and rows", () => {
    const root = mount(TABLE);
    expect(buildAnchorFromRange(root, selectText(root, "기준", "온도"))?.quote).toBe("기준\n온도");
    expect(buildAnchorFromRange(root, selectText(root, "온도", "(실내)"))?.quote).toBe("온도\t20–25 ℃\n(실내)");
  });

  it("finds the paragraph of a list item and of a box, not the box label", () => {
    const root = mount(
      '<ul data-line="0"><li data-line="0"><p data-block-id="b-li01">첫 단계</p></li></ul>' +
        '<div class="md-box md-box-why" data-line="2"><div class="md-box-label">Why</div><p data-block-id="b-box1">눈을 지킨다</p></div>',
    );
    expect(buildAnchorFromRange(root, selectText(root, "단계"))).toMatchObject({ block_id: "b-li01", quote: "단계", start: 2 });
    expect(buildAnchorFromRange(root, selectText(root, "지킨다"))).toMatchObject({ block_id: "b-box1", quote: "지킨다" });
    expect(buildAnchorFromRange(root, selectText(root, "Why", "눈을"))).toBeNull(); // 시작이 블록 밖
  });

  it("stops at the end of the first block when it runs into the next one", () => {
    const root = mount('<p data-block-id="b-aaaa">첫 문단 끝.</p><p data-block-id="b-bbbb">둘째 문단</p>');
    expect(buildAnchorFromRange(root, selectText(root, "문단 끝", "둘째"))).toMatchObject({ block_id: "b-aaaa", quote: "문단 끝.", suffix: "" });
  });

  it("goes to the paragraph that looks selected when the drag began at the very end of the one above", () => {
    const root = mount('<p data-block-id="b-aaaa">첫 문단. </p><p data-block-id="b-img1"><img class="md-img" alt="저울"></p><p data-block-id="b-bbbb">둘째 문단 전체</p>');
    const range = document.createRange();
    range.setStart(findText(root, "첫 문단").node, 5); // 마침표 뒤 — 남은 것은 빈칸뿐
    range.setEnd(findText(root, "둘째").node, 5);
    expect(buildAnchorFromRange(root, range)).toMatchObject({ block_id: "b-bbbb", quote: "둘째 문단", prefix: "", start: 0 });
  });

  it("reads a triple-click, which ends at the start of the next paragraph", () => {
    const root = mount('<p data-block-id="b-aaaa">한 문단.</p><p data-block-id="b-bbbb">다음</p>');
    const range = document.createRange();
    range.setStart(root.children[0], 0);
    range.setEnd(root.children[1], 0);
    expect(buildAnchorFromRange(root, range)).toMatchObject({ block_id: "b-aaaa", quote: "한 문단.", start: 0 });
  });

  it("drops the spaces around the selection — Windows adds one after a double-clicked word", () => {
    const root = mount('<p data-block-id="b-aaaa">저울을 닦는다 꼭</p>');
    expect(buildAnchorFromRange(root, selectText(root, " 닦는다 "))).toMatchObject({ quote: "닦는다", prefix: "저울을 ", suffix: " 꼭", start: 4 });
  });

  it("gives the place in UTF-16 but counts the text around it in characters, like the server, and never cuts an emoji in half", () => {
    const root = mount(`<p data-block-id="b-aaaa">${"😀".repeat(40)}글${"😀".repeat(40)}</p>`);
    const anchor = buildAnchorFromRange(root, selectText(root, "글"));
    expect(anchor).toEqual({ block_id: "b-aaaa", quote: "글", prefix: "😀".repeat(32), suffix: "😀".repeat(32), start: 80 });
    const node = findText(root, "글").node;
    const half = document.createRange();
    half.setStart(node, 1); // 첫 이모지의 가운데 — 브라우저는 여기서 고르지 않지만 스크립트 · 확장은 할 수 있다
    half.setEnd(node, 3);
    expect(buildAnchorFromRange(root, half)?.quote).toBe("😀😀");
  });

  it("leaves out blank lines at the start of a code block, however many the HTML kept", () => {
    const root = mount('<pre class="md-code" data-block-id="b-aaaa"></pre>');
    root.children[0].append("\n\n\nkg = 1\nmg");
    expect(readBlockText(root.children[0])).toBe("kg = 1\nmg");
    expect(buildAnchorFromRange(root, selectText(root, "= 1"))).toMatchObject({ quote: "= 1", prefix: "kg ", suffix: "\nmg", start: 3 });
    expect(findBlockRange(root, "b-aaaa", 3, 6)?.toString()).toBe("= 1");
    expect(buildAnchorFromRange(root, selectText(root, "\n\n\nkg"))).toMatchObject({ quote: "kg", start: 0 });
  });

  it("limits the text around the selection to 32 characters", () => {
    const root = mount(`<p data-block-id="b-aaaa">${"가".repeat(50)}X${"나".repeat(50)}</p>`);
    expect(buildAnchorFromRange(root, selectText(root, "X"))).toMatchObject({ prefix: "가".repeat(32), suffix: "나".repeat(32), start: 50 });
  });

  it("does not anchor to the second block with the same marker — the server looks in the first", () => {
    const root = mount('<p data-block-id="b-aaaa">먼저 나온 글</p><p data-block-id="b-aaaa">붙여 넣은 사본</p>');
    expect(buildAnchorFromRange(root, selectText(root, "사본"))).toBeNull();
    expect(buildAnchorFromRange(root, selectText(root, "나온"))?.quote).toBe("나온");
  });

  it("is null outside a block, outside the preview and for spaces only", () => {
    const root = mount('<p>표지 없는 글</p><p data-block-id="b-aaaa">가 나</p>');
    const outside = mount('<p data-block-id="b-bbbb">다른 칸</p>');
    expect(buildAnchorFromRange(root, selectText(root, "표지"))).toBeNull();
    expect(buildAnchorFromRange(root, selectText(outside, "다른"))).toBeNull();
    expect(buildAnchorFromRange(root, selectText(root, " 나", "가"))).toBeNull(); // 시작이 끝 뒤면 브라우저가 한 점으로 접는다
    const space = document.createRange();
    space.setStart(findText(root, "가 나").node, 1);
    space.setEnd(findText(root, "가 나").node, 2);
    expect(buildAnchorFromRange(root, space)).toBeNull();
  });
});

describe("a drawn flowchart", () => {
  function boxOf(root: Element, index: number): Element {
    return root.querySelectorAll("g")[index];
  }

  it("is one line for each box and then each arrow text, with the lines the server wrapped joined again", () => {
    expect(readBlockText(mount(FLOW_HTML).children[0])).toBe(FLOW_TEXT);
    const broken = mount('<figure data-block-id="b-flow"><svg><g class="md-flow-box"><text>기준에\n</text><text>맞나?</text></g><g class="md-flow-box"><rect></rect><text></text></g><g class="md-flow-box"><text>끝</text></g></svg></figure>');
    expect(readBlockText(broken.children[0])).toBe("기준에\n맞나?\n\n끝"); // SVG 글의 줄바꿈은 원문의 <br>, 빈 줄은 글 없는 상자
  });

  it("anchors a drag to one box — the first one it touches with some text", () => {
    const root = mount(FLOW_HTML);
    expect(buildAnchorFromRange(root, selectText(root, "온도를", "잰다"))).toMatchObject({ quote: "온도를 잰다", prefix: "칭량실의 ", suffix: "\n확인\n확인\n예", start: 5 });
    expect(buildAnchorFromRange(root, selectText(root, "잰다", "예"))).toMatchObject({ quote: "잰다", start: 9 });
    const range = document.createRange();
    range.setStart(findText(root, "잰다").node, 2); // 첫 상자의 맨 끝에서 끌기 시작했다
    range.setEnd(findText(root, "예").node, 1);
    expect(buildAnchorFromRange(root, range)).toMatchObject({ quote: "확인", start: 12 });
  });

  it("knows which of the same boxes was picked by its place", () => {
    const root = mount(FLOW_HTML);
    const starts = [1, 2].map((index) => {
      const range = document.createRange();
      range.selectNodeContents(boxOf(root, index));
      return buildAnchorFromRange(root, range)?.start;
    });
    expect(starts).toEqual([12, 15]);
    expect(findFlowText(findMarkRange(root, { block_id: "b-flow", start: 15, quote: "확인" })?.startContainer ?? null)).toBe(boxOf(root, 2));
  });

  it("finds the box of anything inside it, and scrolls to the whole box", () => {
    const root = mount(`<p data-block-id="b-aaaa">글</p>${FLOW_HTML}`);
    expect(findFlowText(root.querySelector("rect"))).toBe(boxOf(root, 0));
    expect(findFlowText(root.querySelector("path.md-flow-line"))).toBeNull();
    expect(findFlowText(root.children[0].firstChild)).toBeNull();
    expect(listFlowTexts(root)).toHaveLength(4);
    expect(findMarkTarget(root, { block_id: "b-aaaa", start: 0, quote: "글" })?.toString()).toBe("글"); // 문단의 글은 그 범위
    expect(findMarkTarget(root, { block_id: "b-flow", start: 12, quote: "확인" })).toBe(boxOf(root, 1));
    expect(findMarkTarget(root, { block_id: "b-flow", start: null, quote: "없는 글" })).toBe(findBlock(root, "b-flow"));
  });
});

describe("findBlockRange", () => {
  it("turns every place in the text back into a selection of the same words", () => {
    const root = mount(
      '<p data-block-id="b-aaaa">칭량 <strong>±0.5%</strong> <span class="md-icon-missing">:icon[x]</span>이내 <a href="https://example.com">기준</a></p>' + TABLE,
    );
    for (const block of root.querySelectorAll<HTMLElement>("[data-block-id]")) {
      const text = readBlockText(block);
      const blockId = block.dataset.blockId ?? "";
      for (let start = 0; start < text.length; start += 1) {
        for (let end = start + 1; end <= text.length; end += 1) {
          const wanted = text.slice(start, end);
          const range = findBlockRange(root, blockId, start, end);
          if (wanted.trim() === "") continue; // 구분자뿐인 자리
          const anchor = range && buildAnchorFromRange(root, range);
          expect(anchor?.quote, `${blockId} ${start}–${end}`).toBe(wanted.trim());
          expect(anchor?.start).toBe(start + wanted.length - wanted.trimStart().length);
        }
      }
    }
  });

  it("is null for a missing block and for a place with no text", () => {
    const root = mount(TABLE);
    expect(findBlockRange(root, "b-none", 0, 1)).toBeNull();
    expect(findBlockRange(root, "b-tab1", 2, 3)).toBeNull(); // 칸 사이 탭
    expect(findBlock(root, 'b"] *')).toBeNull();
  });
});

describe("readTopBlock", () => {
  it("is the block at the top edge of the pane and how far its start is from there", () => {
    const root = mount('<p data-block-id="b-aaaa">가</p><p data-block-id="b-bbbb">나</p><p data-block-id="b-cccc">다</p>');
    root.getBoundingClientRect = () => new DOMRect(0, 100, 500, 300);
    Array.from(root.children).forEach((block, index) => {
      block.getBoundingClientRect = () => new DOMRect(0, 20 + index * 50, 500, 50); // 20–70 · 70–120 · 120–170
    });
    expect(readTopBlock(root)).toEqual({ block_id: "b-bbbb", top: -30 });
    expect(readTopBlock(mount(""))).toBeNull();
  });
});

describe("findMarkRange", () => {
  it("paints only where the text still is what was selected", () => {
    const root = mount('<p data-block-id="b-aaaa">칭량은 0.5% 이내로</p>');
    expect(findMarkRange(root, { block_id: "b-aaaa", start: 4, quote: "0.5%" })?.toString()).toBe("0.5%");
    expect(findMarkRange(root, { block_id: "b-aaaa", start: 4, quote: "0.3%" })).toBeNull();
    expect(findMarkRange(root, { block_id: "b-aaaa", start: null, quote: "0.5%" })).toBeNull();
  });

  it("takes a cell break for a space — an accepted one-line suggestion had its breaks put back", () => {
    const root = mount(TABLE);
    expect(findMarkRange(root, { block_id: "b-tab1", start: 0, quote: "항목 기준 온도" })?.toString()).toBe("항목기준온도");
    expect(findMarkRange(root, { block_id: "b-tab1", start: 0, quote: "항목-기준" })).toBeNull();
  });
});

describe("isPointInRange", () => {
  it("looks at each line of the text, not at the box around it", () => {
    const range = document.createRange();
    const line = (left: number, top: number) => new DOMRect(left, top, 50, 10);
    range.getClientRects = () => [line(100, 0), line(0, 20)] as unknown as DOMRectList; // 첫 줄은 뒤쪽, 둘째 줄은 앞쪽
    expect(isPointInRange(range, 120, 5)).toBe(true);
    expect(isPointInRange(range, 20, 25)).toBe(true);
    expect(isPointInRange(range, 20, 5)).toBe(false);
  });
});

describe("counted numbers beside the text", () => {
  const NUMBERED =
    '<div class="md-clause" data-depth="3"><span class="md-number">5.3.1</span><h3 data-line="0" data-block-id="b-h001">세척액 순환</h3></div>' +
    '<ol class="md-steps" data-depth="3" data-line="2"><li data-line="2"><span class="md-number">5.3.1.1</span><div class="md-step"><p data-line="2" data-block-id="b-p001">밸브를 연다</p>' +
    '<ol class="md-steps" data-line="4"><li data-line="4"><span class="md-number">5.3.1.1.1</span><div class="md-step"><p data-line="4" data-block-id="b-p002">천천히</p></div></li></ol></div></li></ol>';

  function selectFrom(root: Element, number: number, blockId: string, end: number): Range {
    const range = document.createRange();
    range.setStart(root.querySelectorAll(".md-number")[number].firstChild as Text, 1);
    range.setEnd(findBlock(root, blockId)?.firstChild as Text, end);
    return range;
  }

  it("are not in the text a comment counts", () => {
    const root = mount(NUMBERED);
    expect(["b-h001", "b-p001", "b-p002"].map((id) => readBlockText(findBlock(root, id) as Element))).toEqual(["세척액 순환", "밸브를 연다", "천천히"]);
  });

  it("start a pick at the text they stand beside", () => {
    const root = mount(NUMBERED);
    expect(buildAnchorFromRange(root, selectFrom(root, 0, "b-h001", 3))).toEqual({ block_id: "b-h001", quote: "세척액", prefix: "", suffix: " 순환", start: 0 });
    expect(buildAnchorFromRange(root, selectFrom(root, 1, "b-p001", 3))).toMatchObject({ block_id: "b-p001", quote: "밸브를", start: 0 });
    expect(buildAnchorFromRange(root, selectFrom(root, 2, "b-p002", 3))).toMatchObject({ block_id: "b-p002", quote: "천천히" });
  });

  it("belong to the block they stand beside when pressed", () => {
    const root = mount(NUMBERED);
    expect([...root.querySelectorAll(".md-number")].map((number) => findBlockAt(number)?.dataset.blockId)).toEqual(["b-h001", "b-p001", "b-p002"]);
    expect(findBlockAt(root.querySelector("ol"))).toBeNull();
  });
});
