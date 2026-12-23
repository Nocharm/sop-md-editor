// 원래 Word 그리기 시험 — 진짜 docx-preview로 서버가 만든 사본(backend tests/word/view_samples.json)을 그려 문단 · 번호 · 그림이 하나도 빠지지 않는지, 거르기가 아는 것만 남기는지.
// 표본이 없으면 읽다가 실패한다 — 조용히 건너뛰지 않는다. 사본의 꼴을 바꾸면 backend에서 표본을 다시 뽑고 이 시험을 본다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { cleanRendered, drawOriginal, filterStyles, fitPages, FRAME_HTML, FRAME_SANDBOX, labelOriginal, markTarget, openOriginal, placeMetafile, readPressed, type DrawnOriginal } from "./original-render";

interface Sample {
  name: string;
  docx: string; // base64
  paragraphs: { mark: number; text: string; pictures: number }[]; // 빈칸을 뺀 글 — readMarked의 꼴
  around: string[]; // 머리말 · 꼬리말 · 각주
}

const samples = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../backend/tests/word/view_samples.json"), "utf8")) as Sample[];
const copies = samples.filter(({ name }) => name !== "raw");

function readSample(name: string): Blob {
  const sample = samples.find((candidate) => candidate.name === name);
  if (!sample) throw new Error(`no sample ${name}`);
  return new Blob([Uint8Array.from(atob(sample.docx), (char) => char.charCodeAt(0))]);
}

const EM_SPACE = String.fromCharCode(0x2003); // 그리개가 탭 대신 그리는 빈칸

/** 화면에 보이는 글 — 감추는 것(그리개가 새로 센 각주 번호)을 빼고 빈칸 없이 */
function readShown(element: Element): string {
  const copy = element.cloneNode(true) as Element;
  for (const hidden of copy.querySelectorAll(".ov_smde-note")) hidden.remove();
  return (copy.textContent ?? "").replaceAll(EM_SPACE, "").replace(/\s+/g, "");
}

/** 그려진 수식의 꼴 — 서버 시험이 손으로 적은 것(view_samples.py EQUATIONS)과 같은 꼴 */
function readEquation(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) return node.nodeValue ?? "";
  const parts = Array.from(node.childNodes, readEquation);
  const [first = "", second = "", third = ""] = parts;
  switch ((node as Element).localName) {
    case "msup":
    case "mover":
      return `${first}^{${second}}`;
    case "msub":
    case "munder":
      return `${first}_{${second}}`;
    case "munderover":
    case "msubsup":
      return `${first}_{${second}}^{${third}}`;
    case "mfrac":
      return `${first}/${second}`;
    case "msqrt":
      return `√{${parts.join("")}}`;
    case "mroot":
      return `[${second}]√{${first}}`;
    case "mtable":
      return `[${parts.join(";")}]`;
    case "mtr":
      return parts.join(",");
    default:
      return parts.join("");
  }
}

/** 화면에 보이는 글 — 첨자와 취소선까지(10^{6} · ~{지운 글}). 글자만 견주면 10⁶이 106으로, 지운 글이 산 글로 보여도 모른다 */
function readMarked(root: Element): string {
  const chars: { char: string; look: string }[] = [];
  const add = (text: string, look: string) => {
    for (const char of text.replaceAll(EM_SPACE, "").replace(/\s+/g, "")) chars.push({ char, look });
  };
  function walk(node: Node, vert: string, struck: string): void {
    if (node.nodeType === Node.TEXT_NODE) return add(node.nodeValue ?? "", struck + vert);
    const element = node as HTMLElement;
    if (element.classList.contains("ov_smde-note")) return; // 그리개가 새로 센 각주 번호 — 감춘다
    if (element.localName === "math") return add(readEquation(element), "");
    const own = { sup: "^", sub: "_" }[element.localName] ?? vert;
    const isStruck = element.style.getPropertyValue("text-decoration").includes("line-through");
    element.childNodes.forEach((child) => walk(child, own, isStruck ? "~" : struck));
  }
  walk(root, "", "");
  let out = "";
  chars.forEach(({ char, look }, index) => {
    if (look !== chars[index - 1]?.look) out += look && `${look}{`;
    out += char;
    if (look !== chars[index + 1]?.look) out += look && "}";
  });
  return out;
}

// jsdom에는 MathMLElement가 없어 수식 요소에 style이 없다 — 그리개가 거기에 쓰다 멈춘다. 브라우저에는 있다
beforeAll(() => {
  const holder = document.createElement("span");
  Object.defineProperty(Element.prototype, "style", { configurable: true, get: () => holder.style });
});
afterAll(() => {
  Reflect.deleteProperty(Element.prototype, "style");
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe("drawing the server's view copies with the real painter", () => {
  it("has samples to draw", () => {
    expect(copies.length).toBeGreaterThan(5);
  });

  it.each(copies)("draws every paragraph once, with its number, text, scripts, strikes and pictures — $name", async ({ name, paragraphs, around }) => {
    const { body } = await drawOriginal(readSample(name));
    const marks = new Map(Array.from(body.querySelectorAll('span[id^="p"]'), (mark) => [mark.id, mark]));
    expect(marks.size).toBe(paragraphs.length);
    const drawn = paragraphs.map(({ mark }) => {
      const paragraph = marks.get(`p${mark}`)?.closest("p");
      if (!paragraph) throw new Error(`p${mark} is not drawn`);
      return { mark, text: readMarked(paragraph), pictures: paragraph.querySelectorAll("img, .original-missing").length };
    });
    expect(drawn).toEqual(paragraphs);
    const all = readShown(body);
    for (const text of around) expect(all).toContain(text);
  });

  it("puts a place of the same size where the browser cannot draw a picture", async () => {
    const { body } = await drawOriginal(readSample("everything"));
    const missing = Array.from(body.querySelectorAll<HTMLElement>(".original-missing"), ({ style }) => [style.width, style.height].map(Number.parseFloat));
    expect(missing).toEqual([
      [72, 72], // EMF
      [141.73, 70.87], // TIFF
    ]);
    expect(body.querySelectorAll('img[src^="data:image/png;base64,"]')).toHaveLength(1);
  });

  it("sets a metafile aside to be drawn later, without its bytes in the page", async () => {
    const { body, metafiles } = await drawOriginal(readSample("everything"));
    const [place, other] = body.querySelectorAll<HTMLElement>(".original-missing");
    expect([...metafiles].map(([ticket, { kind, url }]) => [ticket, kind, url.startsWith("data:image/x-emf;base64,")])).toEqual([[place.dataset.metafile, "emf", true]]);
    expect(other.dataset.metafile).toBeUndefined(); // TIFF는 그릴 길이 없다
    expect(body.innerHTML).not.toContain("image/x-emf");
  });

  it("starts a page where Word did, keeps a wide page wide, and hides a cell that is merged into the one above", async () => {
    const { body } = await drawOriginal(readSample("everything"));
    const pages = Array.from(body.querySelectorAll<HTMLElement>("section"));
    expect(pages.map(({ style }) => Number.parseFloat(style.width))).toEqual([841.9, 841.9, 595.3]);
    expect(readShown(pages[1])).toContain("새쪽의글");
    expect(readShown(pages[2])).toBe("머리말의글2.마지막장꼬리말의글");
    expect(body.querySelectorAll("td[data-merged]")).toHaveLength(1);
  });

  it("draws the header of each page once and shares its picture", async () => {
    const read = vi.spyOn(FileReader.prototype, "readAsDataURL");
    const { body } = await drawOriginal(readSample("pages"));
    expect(Array.from(body.querySelectorAll("header"), readShown)).toEqual(["홀수#/3", "짝수#", "홀수#/3"]);
    expect(Array.from(body.querySelectorAll("section"), (page) => Array.from(page.querySelectorAll("li"), readMarked))).toEqual([["^{1}하나", "^{2}둘10^(-3)M"], ["^{1}셋"], []]);
    const logos = Array.from(body.querySelectorAll("img"), (image) => image.src);
    expect(logos).toHaveLength(3);
    expect(new Set(logos).size).toBe(1);
    expect(read).toHaveBeenCalledTimes(1); // 200쪽이면 200번 읽어 그만큼의 글자를 들었다
  });

  it("shows a cropped or turned picture whole, with a word about it where there is room", async () => {
    const { doc } = await openSample("look");
    labelOriginal(doc, { shape: "s", picture: "p", altered: "바뀐 그림", redrawn: "r" });
    const holders = Array.from(doc.querySelectorAll<HTMLElement>(".ov_smde-altered"));
    expect(holders.map((holder) => [readShown(holder.closest("p") as Element), holder.classList.contains("original-noted"), holder.title])).toEqual([
      ["자른그림", true, "바뀐 그림"],
      ["돌린그림", true, "바뀐 그림"],
    ]);
    expect(doc.documentElement.style.getPropertyValue("--original-altered")).toBe('"바뀐 그림"');
    expect(doc.body.innerHTML).not.toMatch(/transform|clip-path/); // 모양만 바꾸면 위아래 글을 덮는다
  });

  it("keeps web and mail links only", async () => {
    const { body } = await drawOriginal(readSample("everything"));
    expect(Array.from(body.querySelectorAll("a"), (link) => [link.getAttribute("href"), link.target])).toEqual([
      ["https://example.com/a", "_blank"],
      ["mailto:qa@example.com", "_blank"],
    ]);
  });

  it("holds on its own when a file reaches it without the server's cleaning", async () => {
    vi.stubGlobal("requestAnimationFrame", () => 0); // 그리개가 옛 도형의 크기를 다음 틀에서 재는데 jsdom에는 그 함수가 없다
    const { styles, body } = await drawOriginal(readSample("raw"));
    expect(readShown(body)).toContain("Bad0글");
    expect(body.querySelectorAll("iframe, script, svg, image, form, object")).toHaveLength(0);
    expect(body.querySelectorAll("a[href]")).toHaveLength(0);
    for (const text of [styles, body.innerHTML]) expect(text).not.toMatch(/url\(|@import|(?<![\w-])position:|inset|behavior|javascript:|tracker\.example|:host/i);
    expect(styles).toContain("rgb(31, 73, 125)"); // 멀쩡한 스타일은 남는다
  });
});

describe("filterStyles", () => {
  it.each([
    ["an import", '@import url("http://x.example/a.css"); .ov { color: red }', ".ov { color: red; }"],
    ["an outside picture", ".ov { background-image: url(http://x.example/a.png); color: red }", ".ov { color: red; }"],
    ["a picture through an escape", ".ov { background: u\\72l(http://x.example/a.png); color: red }", ".ov { color: red; }"],
    ["a font", "@font-face { font-family: x; src: url(http://x.example/a.woff) } .ov { color: red }", ".ov { color: red; }"],
    ["a cover", ".ov { position: fixed; inset: 0; z-index: 9; color: red }", ".ov { color: red; }"],
    ["hidden text", ".ov { display: none; visibility: hidden; color: red }", ".ov { color: red; }"],
    ["hyphens that are not in the document", ".ov { hyphens: auto; color: red }", ".ov { color: red; }"],
  ])("drops %s and keeps the rest", (_, css, expected) => {
    expect(filterStyles(css).replace(/\s+/g, " ")).toBe(expected);
  });

  it("keeps what the painter writes", () => {
    const css = "p.ov_s1 { font-family: 'Times New Roman', '맑은 고딕'; margin-top: 6.00pt; line-height: calc(100% + 3pt); border-left: 0.50pt solid black; text-align: center }";
    const kept = filterStyles(css);
    for (const part of ["Times New Roman", "맑은 고딕", "margin-top: 6pt", "calc(100% + ", "solid", "text-align: center"]) expect(kept).toContain(part);
  });
});

describe("cleanRendered", () => {
  function clean(html: string): string {
    const { body } = new DOMParser().parseFromString(html, "text/html"); // 창이 없는 문서라 읽는 동안 아무것도 돌거나 불러오지 않는다
    cleanRendered(body);
    return body.innerHTML;
  }

  it.each([
    ["scripts", "<p>글<script>alert(1)</script></p>"],
    ["frames", '<p>글</p><iframe srcdoc="x"></iframe>'],
    ["forms", "<form><input></form><p>글</p>"],
    ["drawings that can call out", '<p>글</p><svg><image href="http://x.example/a.png"></image></svg>'],
  ])("removes %s", (_, html) => {
    expect(clean(html)).toBe("<p>글</p>");
  });

  it("removes handlers, script links and outside addresses", () => {
    expect(clean('<p onclick="alert(1)" title="x">글</p>')).toBe("<p>글</p>");
    expect(clean('<a href="javascript:alert(1)">글</a>')).toBe("<a>글</a>");
    expect(clean('<a href=" JavaScript:alert(1)">글</a>')).toBe("<a>글</a>");
    expect(clean('<p style="position: fixed; background-image: url(http://x.example/a.png); color: red">글</p>')).toBe('<p style="color: red;">글</p>');
    expect(clean('<img src="http://x.example/a.png">')).toBe('<span class="original-missing"></span>');
  });

  it("keeps a picture in its line", () => {
    expect(clean('<div style="display: inline-block; position: relative"><img src="data:image/png;base64,AA=="></div>')).toBe(
      '<div style="display: inline-block;"><img src="data:image/png;base64,AA=="></div>',
    );
  });
});

async function openSample(name: string): Promise<{ doc: Document; original: DrawnOriginal; close: () => void }> {
  const original = await drawOriginal(readSample(name));
  const frame = document.createElement("iframe");
  document.body.append(frame);
  const doc = frame.contentDocument as Document;
  return { doc, original, close: openOriginal(doc, original) };
}

describe("placeMetafile", () => {
  const PNG = "data:image/png;base64,AA==";

  function makeOriginal(...sizes: string[]): DrawnOriginal {
    const body = document.createElement("div");
    body.innerHTML = sizes.map((style) => `<span class="original-missing" data-metafile="data:,metafile-0" style="${style}"></span>`).join("") + '<span class="original-missing" data-metafile="data:,metafile-1"></span>';
    return { styles: "", body, metafiles: new Map() };
  }

  it("puts the drawn picture in every place of that file, in the same size, and leaves the others", () => {
    const original = makeOriginal("width: 300pt; height: 200pt", "width: 40pt; height: 40pt");
    placeMetafile(original, "data:,metafile-0", PNG);
    expect(Array.from(original.body.querySelectorAll<HTMLElement>(".original-redrawn"), ({ style, innerHTML }) => [style.width, style.height, innerHTML])).toEqual([
      ["300pt", "200pt", `<img src="${PNG}">`],
      ["40pt", "40pt", `<img src="${PNG}">`],
    ]);
    expect(Array.from(original.body.querySelectorAll<HTMLElement>(".original-missing"), ({ dataset }) => dataset.metafile)).toEqual(["data:,metafile-1"]);
  });

  it("writes that it is not the original picture where that fits, and says it in a tooltip everywhere", async () => {
    const { doc, original } = await openSample("everything");
    original.body.append(...makeOriginal("width: 300pt; height: 200pt", "width: 300pt; height: 20pt", "width: 40pt; height: 40pt", "").body.childNodes);
    placeMetafile(original, "data:,metafile-0", PNG);
    labelOriginal(doc, { shape: "s", picture: "p", altered: "a", redrawn: "다시 그린 그림" });
    const holders = Array.from(doc.querySelectorAll<HTMLElement>(".original-redrawn")).slice(-4);
    expect(holders.map((holder) => [holder.classList.contains("original-noted"), holder.title])).toEqual([[true, "다시 그린 그림"], [false, "다시 그린 그림"], [false, "다시 그린 그림"], [false, "다시 그린 그림"]]);
    expect(doc.documentElement.style.getPropertyValue("--original-redrawn")).toBe('"다시 그린 그림"');
  });
});

describe("the frame", () => {
  it("runs no script and calls nowhere", () => {
    expect(FRAME_SANDBOX).toBe("allow-same-origin");
    const csp = /Content-Security-Policy" content="([^"]*)"/.exec(FRAME_HTML)?.[1];
    expect(csp).toBe("default-src 'none'; style-src 'unsafe-inline'; img-src blob: data:; font-src blob: data:");
  });

  it("hides what the painter counted or doubled on its own, and nothing else", async () => {
    const { doc } = await openSample("everything");
    const isHidden = (element: Element) => doc.defaultView?.getComputedStyle(element).display === "none";
    const hidden = Array.from(doc.body.querySelectorAll("*")).filter((element) => element instanceof HTMLElement && isHidden(element)); // jsdom은 수식 요소의 꼴을 재지 못한다
    expect(new Set(hidden.map((element) => element.className || element.localName))).toEqual(new Set(["ov_smde-note", "ov_smde-host", "td"]));
    expect(hidden.filter(({ localName }) => localName === "td").map(readShown)).toEqual([""]);
    expect(hidden.filter(({ className }) => className === "ov_smde-host").map(readShown)).toEqual(["", ""]);
  });

  it("lets every text be seen on what is behind it, and leaves the colours of the document otherwise", async () => {
    const { doc } = await openSample("look");
    const view = doc.defaultView as Window;
    const { paragraphs } = samples.find(({ name }) => name === "look") as Sample;
    function readInk(text: string): string {
      const mark = paragraphs.find((paragraph) => paragraph.text === text)?.mark;
      const holder = Array.from(doc.getElementById(`p${mark}`)?.parentElement?.querySelectorAll("span") ?? []).findLast((span) => span.textContent);
      let ground = "";
      for (let node: Element | null = holder ?? null; node && !ground; node = node.parentElement) {
        const { backgroundColor } = view.getComputedStyle(node);
        if (backgroundColor && backgroundColor !== "rgba(0, 0, 0, 0)") ground = backgroundColor;
      }
      return `${holder && view.getComputedStyle(holder).color} on ${ground || "paper"}`;
    }
    const [white, black, navy] = ["rgb(255, 255, 255)", "rgb(0, 0, 0)", "rgb(31, 73, 125)"];
    expect(readInk("색으로칠한칸의흰글")).toBe(`${white} on ${navy}`); // 무늬 solid — 그리개는 fill만 칠한다
    expect(readInk("짙은칸의자동색글")).toBe(`${white} on ${navy}`); // Word도 희게 그린다
    expect(readInk("4분의1회색")).toBe(`${black} on rgb(191, 191, 191)`);
    expect(readInk("바탕없는흰글")).toMatch(new RegExp(`^${black.replace(/[()]/g, "\\$&")} on `));
    expect(readInk("표스타일의머리")).toBe(`${white} on rgb(0, 0, 128)`);
    expect(readInk("짙은상자의흰글")).toBe(`${white} on ${navy}`);
    expect(readInk("바탕을모르는흰글")).toMatch(/^rgb\(0, 0, 0\) on /);
    expect(readInk("짙은도형")).toBe(`${white} on ${navy}`);
    expect(readInk("그냥도형")).toMatch(/^rgb\(0, 0, 0\) on /);
    expect(readInk("검은문단스타일에서빨강굵게")).toMatch(/^rgb\(255, 0, 0\) on /); // 글자 스타일이 문단 스타일에 지지 않는다
  });

  it("cuts a table where Word turned the page, and puts the header on every page", async () => {
    const sop = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../backend/tests/imports/print_sample.json"), "utf8")) as { view: string };
    const { body } = await drawOriginal(new Blob([Uint8Array.from(atob(sop.view), (char) => char.charCodeAt(0))]));
    const pages = Array.from(body.querySelectorAll("section"));
    expect(pages.map((page) => readShown(page.querySelector("header") as Element).slice(0, 34))).toEqual(Array(6).fill("StandardOperatingProcedurePage#of6"));
    expect(pages.map((page) => readShown(Array.from(page.querySelectorAll("article p")).find((line) => readShown(line) !== "") as Element))).toEqual([
      "SOP-IMP-0101합성탱크운전", "4", "5.1.2필터설치", "1", "4", "5.1.2Installthefilter", // 출력물 PDF와 같은 자리다
    ]);
  });

  it("draws the lines and the shades a table style gives, and the paragraphs in the size of the document", async () => {
    const { doc } = await openSample("look");
    const head = Array.from(doc.querySelectorAll("td")).find((cell) => readShown(cell) === "표스타일의머리") as HTMLElement;
    expect([head.style.backgroundColor, head.style.paddingLeft]).toEqual(["rgb(0, 0, 128)", "5.4pt"]);
    const paragraph = head.querySelector("p") as HTMLElement;
    expect(doc.defaultView?.getComputedStyle(paragraph).fontSize).toMatch(/^\d/); // 그리개는 문단에 직접 적은 크기를 버린다 — 우리가 지은 스타일로 온다
    expect(doc.head.textContent).toMatch(/p\.ov_smde-p1 \{[^}]*font-size: [\d.]+pt/);
  });

  it("hides a paragraph Word does not show and dots what Word dotted", async () => {
    const { doc } = await openSample("look");
    const hidden = doc.querySelector("p.ov_smde-host") as HTMLElement;
    expect([readShown(hidden), doc.defaultView?.getComputedStyle(hidden).display]).toEqual(["", "none"]);
    expect(Array.from(doc.querySelectorAll(".ov_smde-dots"), readShown)).toEqual(["강조점"]);
    expect(doc.head.textContent).toContain(".ov_smde-dots { text-emphasis: filled dot;");
  });

  it("gives the drawing back when it closes, so the next frame does not draw again", async () => {
    const { doc, original, close } = await openSample("SHAPE_6_page_frame");
    expect(doc.body.contains(original.body)).toBe(true);
    expect(doc.head.querySelectorAll("style")).toHaveLength(1);
    close();
    expect(original.body.ownerDocument).toBe(document);
    expect(doc.body.childElementCount + doc.head.querySelectorAll("style").length).toBe(0);
  });

  it("fits every page to the pane on its own", async () => {
    const { doc } = await openSample("everything");
    Object.defineProperty(doc.documentElement, "clientWidth", { value: 32 + 397 });
    fitPages(doc);
    const zooms = Array.from(doc.querySelectorAll<HTMLElement>("section"), ({ style }) => Number(style.getPropertyValue("zoom")));
    expect(zooms.map((zoom) => zoom.toFixed(2))).toEqual(["0.35", "0.35", "0.50"]);
  });

  it("marks the paragraph, the whole table, or the box that stands for a shape — and one place at a time", async () => {
    const { doc } = await openSample("everything");
    const { paragraphs } = samples.find(({ name }) => name === "everything") as Sample;
    const find = (text: string) => paragraphs.find((paragraph) => paragraph.text === text)?.mark ?? 0;
    const describeMark = (element: HTMLElement | null) => element && `${element.localName} ${readShown(element).slice(0, 12)}`;
    expect(describeMark(markTarget(doc, { paragraph: find("2)둘째항목"), isTable: false, note: null }))).toBe("p 2)둘째항목");
    expect(describeMark(markTarget(doc, { paragraph: find("묶은머리"), isTable: true, note: null }))).toMatch(/^table 묶은머리/);
    expect(describeMark(markTarget(doc, { paragraph: find("오른쪽1"), isTable: false, note: null }))).toBe("p 오른쪽1");
    expect(describeMark(markTarget(doc, { paragraph: find("이상있음?"), isTable: false, note: null }))).toMatch(/^table 시작/); // 도형은 상자째
    expect(describeMark(markTarget(doc, { paragraph: find("글상자의글"), isTable: false, note: null }))).toBe("p 글상자의글");
    expect(doc.querySelectorAll(".original-picked")).toHaveLength(1);
    expect(markTarget(doc, { paragraph: 9999, isTable: false, note: null })).toBeNull();
    expect(markTarget(doc, null)).toBeNull();
    expect(doc.querySelectorAll(".original-picked")).toHaveLength(0);
  });

  it("marks a paragraph that only stands near the block in another way, and takes it back", async () => {
    const { doc } = await openSample("everything");
    const { paragraphs } = samples.find(({ name }) => name === "everything") as Sample;
    const paragraph = paragraphs.find(({ text }) => text === "2)둘째항목")?.mark ?? 0;
    const describeMark = () => Array.from(doc.querySelectorAll<HTMLElement>(".original-picked, .original-near"), ({ className, title }) => [className.includes("original-near"), title]);
    markTarget(doc, { paragraph, isTable: false, note: "바로 앞 문단" });
    expect(describeMark()).toEqual([[true, "바로 앞 문단"]]);
    markTarget(doc, { paragraph, isTable: false, note: null });
    expect(describeMark()).toEqual([[false, ""]]);
    markTarget(doc, { paragraph, isTable: false, note: "바로 앞 문단" });
    markTarget(doc, null);
    expect(describeMark()).toEqual([]);
    expect(doc.querySelectorAll("[title]")).toHaveLength(0);
  });

  it("knows which paragraph was pressed — also beside the text of a cell, but not in a header or a note", async () => {
    const { doc } = await openSample("everything");
    const { paragraphs } = samples.find(({ name }) => name === "everything") as Sample;
    const mark = paragraphs.find(({ text }) => text === "오른쪽1")?.mark;
    const cell = doc.getElementById(`p${mark}`)?.closest("td") as Element;
    expect(readPressed(cell)?.paragraph).toBe(mark);
    expect(readPressed(cell.querySelector("p > span:last-child") as Element)?.paragraph).toBe(mark);
    expect(readPressed(doc.querySelector("header p") as Element)).toBeNull();
    expect(readPressed(doc.querySelector("li p") as Element)).toBeNull();
    const lone = paragraphs.find(({ text }) => text === "홀로선글상자")?.mark;
    expect(readPressed(doc.getElementById(`p${lone}`)?.closest("td") as Element)?.paragraph).toBe(lone); // 감춘 문단이 아니라 보이는 글
  });

  it("tells the paragraphs of a table inside the pressed one — they come before, but are another block", async () => {
    const { doc } = await openSample("look");
    const { paragraphs } = samples.find(({ name }) => name === "look") as Sample;
    const find = (text: string) => paragraphs.find((paragraph) => paragraph.text === text)?.mark ?? 0;
    const press = (text: string) => readPressed(doc.getElementById(`p${find(text)}`) as Element);
    const nested = ["탱크", "용량", "A", "300L"].map(find);
    expect(press("없음")).toEqual({ paragraph: find("없음"), inner: new Set(nested) });
    expect(press("탱크")).toEqual({ paragraph: find("탱크"), inner: new Set() }); // 안쪽 표를 누르면 그 표다
    expect(press("표뒤의글")).toEqual({ paragraph: find("표뒤의글"), inner: new Set() });
  });
});
