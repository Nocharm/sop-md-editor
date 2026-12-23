// 종이 맞추기 시험 — 합성 조각으로: 두 열 표 · 되풀이되는 머리말 · 쪽을 넘는 문단 · 같은 문장 · 두 언어 세트 · 차례가 어긋난 PDF · 줄표와 합자. 진짜 PDF와 Word 사본은 print-sample.test가 본다.
import { describe, expect, it } from "vitest";

import { findMarks, findPressedParagraph, foldText, listInnerParagraphs, matchPrint, measureFit, type PaperItem, type PaperPage, type WordParagraph } from "./print-match";

const LINE = 14; // pt
const BODY_TOP = 100;

/** 글자마다 6pt(한글 12pt) — 폭으로 나눈 자리를 손으로 셀 수 있게 */
function put(text: string, left: number, top: number): PaperItem {
  const width = Array.from(text).reduce((sum, char) => sum + (/[가-힣]/.test(char) ? 12 : 6), 0);
  return { text, left, top, width, height: 12 };
}

/** 줄마다 한 조각 — 위에서 아래로 */
function lay(lines: readonly string[], { left = 50, top = BODY_TOP } = {}): PaperItem[] {
  return lines.map((text, index) => put(text, left, top + index * LINE));
}

function makePage(...items: readonly (PaperItem | readonly PaperItem[])[]): PaperPage {
  return { width: 595, height: 842, items: items.flat() };
}

function write(texts: readonly string[], tables: readonly number[] = [], from = 1): WordParagraph[] {
  return texts.map((text, index) => ({ number: from + index, text, tables }));
}

/** 문단마다 "쪽:높이" — 못 찾은 것은 "-" */
function locate(paragraphs: readonly WordParagraph[], pages: readonly PaperPage[], margins?: readonly string[]): string[] {
  const places = matchPrint(paragraphs, pages, margins);
  return paragraphs.map(({ number }) => places.get(number)?.map(({ page, top }) => `${page + 1}:${top}`).join(" ") ?? "-");
}

describe("foldText", () => {
  it("writes what Word and the PDF spell differently in one way", () => {
    const same = [
      ["oﬃce ﬁlter", "office filter"],
      ["ＡＢＣ　１２３", "abc 123"],
      ["5 ㎖ · 10 µm · 25 ℃", "5 ml 10 μm 25°C"],
      ["opera-", "opera"],
      ["목적 ........ 3", "목적\t3"],
      ["• 확인한다.", "확인한다"],
      ["측정".normalize("NFD"), "측정"],
    ];
    expect(same.map(([one, other]) => foldText(one).text === foldText(other).text)).toEqual(same.map(() => true));
    expect(foldText("10").text).not.toBe(foldText("1.0 ± 1").text);
  });

  it("knows where each letter came from", () => {
    expect(foldText("• ﬁ-A")).toEqual({ text: "fia", at: [2, 2, 4] });
  });
});

describe("matchPrint", () => {
  it("finds each paragraph on its own lines, however the lines are broken", () => {
    const paragraphs = write(["5.1.1 장비 상태 확인", "로그북에서 청소 상태를 확인하고 압력이 0.5 bar 이하인지 확인한다.", "Record the operating pressure in the logbook."]);
    const page = makePage(lay(["5.1.1 장비 상태 확인", "로그북에서 청소 상태를 확인하고 압력이 0.5", "bar 이하인지 확인한다.", "Record the opera-", "ting pressure in the logbook."]));
    expect(locate(paragraphs, [page])).toEqual(["1:100", "1:114 1:128", "1:142 1:156"]);
  });

  it("goes on over the end of a page, past the header and footer of every page", () => {
    const header = (page: number) => [put("SOP-QA-7001 합성 탱크 운전", 50, 40), put(`Page ${page} of 3`, 400, 40)];
    const footer = put("CONFIDENTIAL", 50, 800);
    const paragraphs = write(["1 목적", "이 절차는 합성 탱크를 운전하고 세척하고 보관하는 방법을 정한다.", "2 범위", "모든 구역에 적용한다."]);
    const pages = [
      makePage(header(1), lay(["1 목적", "이 절차는 합성 탱크를 운전하고"]), footer),
      makePage(header(2), lay(["세척하고 보관하는 방법을 정한다.", "2 범위"]), footer),
      makePage(header(3), lay(["모든 구역에 적용한다."]), footer),
    ];
    expect(locate(paragraphs, pages, ["SOP-QA-7001 합성 탱크 운전", "Page # of 3", "CONFIDENTIAL"])).toEqual(["1:100", "1:114 2:100", "2:114", "3:100"]);
    expect(locate(paragraphs, pages)).toEqual(["1:100", "1:114 2:100", "2:114", "3:100"]); // Word의 머리말을 몰라도 세 쪽에 되풀이되면 안다
  });

  it("does not take the header for the words of the first page that say the same", () => {
    const header = put("SOP-QA-7001 합성 탱크 운전", 50, 40);
    const paragraphs = write(["SOP-QA-7001 합성 탱크 운전", "본문의 글이다."]);
    const pages = [makePage(header, lay(["SOP-QA-7001 합성 탱크 운전", "본문의 글이다."])), makePage(header, lay(["끝"]))];
    expect(locate(paragraphs, pages, ["SOP-QA-7001 합성 탱크 운전"])).toEqual(["1:100", "1:114"]);
  });

  it("keeps the chapter numbers that happen to stand at the same height, and leaves the page numbers", () => {
    const paragraphs = write(["1", "Purpose", "4", "Requirements", "1", "Scope of the second set"]);
    const pages = ["1", "4", "1"].map((chapter, index) => makePage(put(String(index + 7), 300, 800), put(chapter, 50, BODY_TOP), put(["Purpose", "Requirements", "Scope of the second set"][index], 80, BODY_TOP)));
    expect(locate(paragraphs, pages)).toEqual(["1:100", "1:100", "2:100", "2:100", "3:100", "3:100"]);
  });

  it("tells the cells of a two-column table apart, with the short ones that come again and again", () => {
    const cells = ["구역", "제품", "합성 조제 탱크", "공통", "합성 배지 탱크", "공통", "합성 저장 탱크", "공통"];
    const items = cells.map((text, index) => put(text, index % 2 === 0 ? 50 : 300, BODY_TOP + Math.floor(index / 2) * LINE));
    const places = matchPrint(write(cells, [1]), [makePage(items)]);
    expect(cells.map((_, index) => places.get(index + 1)?.map(({ left, top }) => [left, top]))).toEqual(items.map(({ left, top }) => [[left, top]]));
  });

  it("follows a table row that breaks over the page, where the cells take turns", () => {
    const paragraphs = write(["밸브를 천천히 열고 압력이 떨어질 때까지 기다린다.", "압력계의 값이 0.5 bar 아래인지 두 사람이 함께 확인한다."], [1]);
    const pages = [
      makePage(lay(["밸브를 천천히 열고"], { left: 50 }), lay(["압력계의 값이 0.5 bar 아래인지"], { left: 300 })),
      makePage(lay(["압력이 떨어질 때까지 기다린다."], { left: 50 }), lay(["두 사람이 함께 확인한다."], { left: 300 })),
    ];
    const places = matchPrint(paragraphs, pages);
    expect([1, 2].map((number) => places.get(number)?.map(({ page, left }) => [page, left]))).toEqual([[[0, 50], [1, 50]], [[0, 300], [1, 300]]]);
  });

  it("finds a merged cell that the PDF writes after the cells beside it", () => {
    const paragraphs = write(["항목", "값", "내용", "조제 탱크", "배지 탱크"], [1]);
    const page = makePage(put("항목", 50, 100), put("값", 200, 100), put("조제 탱크", 200, 114), put("배지 탱크", 200, 128), put("내용", 50, 121));
    expect(locate(paragraphs, [page])).toEqual(["1:100", "1:100", "1:121", "1:114", "1:128"]);
  });

  it("gives sentences that are repeated word for word to the clauses they stand in", () => {
    const paragraphs = write(["5.1 저울 준비", "값을 기록한다.", "두 사람이 확인한다.", "5.2 시료 올리기", "값을 기록한다.", "두 사람이 확인한다.", "5.3 정리", "값을 기록한다."]);
    expect(locate(paragraphs, [makePage(lay(paragraphs.map(({ text }) => text)))])).toEqual(paragraphs.map((_, index) => `1:${BODY_TOP + index * LINE}`));
  });

  it("keeps the two languages apart, one set after the other, and also when the PDF has them the other way round", () => {
    const korean = ["1 목적", "SOP-QA-0074", "이 절차는 합성 탱크의 운전을 정한다.", "120-PV-0001"];
    const english = ["1 Purpose", "SOP-QA-0074", "This procedure defines the operation of the synthetic tank.", "120-PV-0001"];
    const paragraphs = write([...korean, ...english]);
    const heights = korean.map((_, index) => BODY_TOP + index * LINE);
    expect(locate(paragraphs, [makePage(lay(korean)), makePage(lay(english))])).toEqual([...heights.map((top) => `1:${top}`), ...heights.map((top) => `2:${top}`)]);
    const swapped = matchPrint(paragraphs, [makePage(lay(english)), makePage(lay(korean))]);
    expect([1, 3, 5, 7].map((number) => swapped.get(number)?.[0].page)).toEqual([1, 1, 0, 0]);
  });

  it("leaves out what is not on the paper instead of guessing", () => {
    const paragraphs = write(["첫 문단이다.", "종이에 없는 글이다.", "", "마지막 문단이다."]);
    expect(locate(paragraphs, [makePage(lay(["첫 문단이다.", "마지막 문단이다."]))])).toEqual(["1:100", "-", "-", "1:114"]);
  });

  it("still knows a paragraph whose letters the PDF lost in part, but not one that is mostly gone", () => {
    const paragraphs = write(["The pressure of the synthetic tank is 0.5 bar", "The temperature of the synthetic tank"]);
    const page = makePage(lay(["The pressure of the ????????? tank is 0.5 bar", "?? ??????????? of ??? ????????? tank"]));
    expect(locate(paragraphs, [page])).toEqual(["1:100", "-"]);
  });

  it("marks only the part of a line that is the paragraph's", () => {
    const paragraphs = write(["Pressure", "0.5 bar"], [1]);
    const [pressure, value] = [1, 2].map((number) => matchPrint(paragraphs, [makePage(put("Pressure 0.5 bar", 100, 100))]).get(number)?.[0]);
    expect([pressure?.left, pressure?.width]).toEqual([100, 48]);
    expect([Math.round(value?.left ?? 0), Math.round(value?.width ?? 0)]).toEqual([154, 42]);
  });

  it("joins the pieces of one line, superscripts too", () => {
    const paragraphs = write(["10 6 CFU/mL 이하"]);
    const page = makePage(put("10", 100, 100), { ...put("6", 112, 96), height: 8 }, put(" CFU/mL 이하", 118, 100));
    expect(matchPrint(paragraphs, [page]).get(1)).toEqual([{ page: 0, left: 100, top: 96, width: 18 + 48 + 24, height: 16 }]);
  });

  it("does not take body lines that happen to stand level on page after page for a header", () => {
    const lines = ["값을 읽는다.", "확인한다.", "값을 적는다."];
    const pages = [0, 1, 2, 3].map((page) => makePage(put("SOP-QA-7001", 50, 40), lay([`${page + 1}번째 저울을 준비한다.`, ...lines])));
    const paragraphs = write([0, 1, 2, 3].flatMap((page) => [`${page + 1}번째 저울을 준비한다.`, ...lines]));
    expect(locate(paragraphs, pages)).toEqual([1, 2, 3, 4].flatMap((page) => [100, 114, 128, 142].map((top) => `${page}:${top}`)));
  });

  it("leaves out the head row that Word prints again on every page of a long table", () => {
    const head = (top: number) => [put("단위 업무", 50, top), put("세부 업무 내용", 300, top)];
    const pages = [
      makePage(lay(["5 절차"]), head(114), put("첫째 일", 50, 128)),
      ...["둘째 일", "셋째 일", "넷째 일"].map((text) => makePage(head(60), put(text, 50, 74))),
    ];
    expect(locate(write(["5 절차", "단위 업무", "세부 업무 내용", "첫째 일", "둘째 일", "셋째 일", "넷째 일"]), pages)).toEqual(["1:100", "1:114", "1:114", "1:128", "2:74", "3:74", "4:74"]);
  });

  it("is quick for two hundred pages", () => {
    const texts = Array.from({ length: 200 * 30 }, (_, index) => `${index % 7 === 0 ? `${Math.floor(index / 7) + 1} 장비 ${index}` : "값을 기록지에 적고 두 사람이 확인한다."} ${index % 3 === 0 ? `번호 ${index * 17}` : ""}`);
    const pages = Array.from({ length: 200 }, (_, page) => makePage(put("SOP-QA-7001", 50, 40), lay(texts.slice(page * 30, (page + 1) * 30))));
    const started = performance.now();
    const places = matchPrint(write(texts), pages);
    expect(performance.now() - started).toBeLessThan(5_000);
    const wrong = texts.filter((_, index) => places.get(index + 1)?.[0].page !== Math.floor(index / 30));
    expect(wrong.length).toBeLessThan(texts.length * 0.01);
  });
});

describe("what the screen asks", () => {
  const paragraphs: WordParagraph[] = [
    { number: 1, text: "앞 글", tables: [] },
    { number: 2, text: "바깥 칸", tables: [1] },
    { number: 3, text: "안쪽 칸", tables: [1, 2] },
    { number: 4, text: "바깥 끝", tables: [1] },
    { number: 5, text: "뒤 글", tables: [] },
  ];
  const pages = [makePage(put("앞 글", 50, 100), put("바깥 칸", 50, 120), put("안쪽 칸", 200, 134)), makePage(put("바깥 끝", 50, 100), put("뒤 글", 50, 140))];
  const places = matchPrint(paragraphs, pages);

  it("gives one box a page — of the paragraph, or of the whole table it stands in", () => {
    const describeBox = (number: number, isTable: boolean) => findMarks(places, paragraphs, number, isTable).map(({ page, left, top, width, height }) => [page, left, top, width, height]);
    expect(describeBox(2, false)).toEqual([[0, 50, 120, 42, 12]]);
    expect(describeBox(2, true)).toEqual([[0, 50, 120, 192, 26], [1, 50, 100, 42, 12]]);
    expect(describeBox(3, true)).toEqual([[0, 200, 134, 42, 12]]);
    expect(describeBox(1, true)).toEqual([[0, 50, 100, 30, 12]]);
    expect(describeBox(99, false)).toEqual([]);
  });

  it("finds the paragraph under a press, or the nearest one beside it, and nothing far from any text", () => {
    const press = (page: number, left: number, top: number) => findPressedParagraph(places, page, left, top);
    expect([press(0, 60, 125), press(0, 230, 140), press(0, 50, 98), press(1, 100, 106)]).toEqual([2, 3, 1, 4]);
    expect([press(0, 400, 400), press(1, 50, 60), press(2, 50, 100)]).toEqual([null, null, null]);
  });

  it("tells a PDF of another document, or one without letters, from the right one", () => {
    const fit = (lines: readonly string[]) => measureFit(matchPrint(paragraphs, [makePage(lay(lines))]), paragraphs);
    expect(measureFit(places, paragraphs)).toBe(1);
    expect(fit(["세척 밸리데이션 계획서", "승인자 서명"])).toBe(0);
    expect([fit([]), measureFit(new Map(), [])]).toEqual([0, 1]);
  });

  it("tells the paragraphs of the other tables in the pressed table", () => {
    expect([1, 2, 3, 4].map((number) => [...listInnerParagraphs(paragraphs, number)])).toEqual([[], [3], [], [3]]);
  });
});
