// 원래 Word 그리기 — 서버가 만든 보기용 사본(app/word/view_copy.py)을 docx-preview로 그려 거르고, 스크립트와 바깥 요청이 막힌 틀(iframe)의 문서에 넣는다. React 없음.
// 거름은 셋이 겹친다: 서버가 아는 요소 · 값만 새로 짓고, 여기서 그린 요소 · CSS · 주소를 아는 것만 남기고, 틀이 스크립트(sandbox)와 바깥 요청(CSP)을 통째로 막는다.
// 그리개는 import()로만 부른다 — 이 칸을 처음 열 때 받는다(편집 화면 묶음에 들어가지 않게, eslint.config.mjs가 막는다).
// 출처: sop-archivist frontend/src/components/original/original-render.ts의 CSS · 링크 거르기 (2026-12-23 복사 후 수정 — 막을 것을 고르는 대신 아는 것만 남기고, 그림자 뿌리 대신 틀에 그린다)
import type { Options } from "docx-preview";

import { addFallbacks } from "./original-fonts";
import { holdMetafile, isTicket, type Metafiles } from "./original-metafiles";
import { fitPaper, pickInk, readColor, readPaperWidth, type Rgb } from "./original-model";
import { layOutTabs } from "./original-tabs";

const PAPER_CLASS = "ov"; // 그리개가 붙이는 클래스의 머리 — 스타일은 `ov_<id>`
// 사본이 붙인 이름(서버 view_copy.py의 상수, 계약 word-import-api.md "보기용 사본")
const SHAPE_CLASS = `${PAPER_CLASS}_smde-shape`; // 그리지 못한 도형 · 차트의 상자
const HOST_CLASS = `${PAPER_CLASS}_smde-host`; // 상자만 든 문단 · 줄째 숨긴 문단 — 책갈피만 남기고 감춘다
const NOTE_CLASS = `${PAPER_CLASS}_smde-note`; // 그리개가 쪽마다 새로 센 각주 번호 — 맞는 번호가 바로 앞에 글로 있다
const ALTERED_CLASS = `${PAPER_CLASS}_smde-altered`; // Word에서 자르거나 돌린 그림 — 그 전 그림이 그대로 있다
const DOTS_CLASS = `${PAPER_CLASS}_smde-dots`; // 강조점이 찍힌 글
const NOTED_CLASS = "original-noted"; // 그림에 대한 말을 적을 만큼 큰 그림
const MISSING_CLASS = "original-missing"; // 브라우저가 그리지 못하는 그림의 자리
const REDRAWN_CLASS = "original-redrawn"; // 그 자리에 우리가 그려 넣은 EMF · WMF — 원래와 다르게 그려졌을 수 있다
const PICKED_CLASS = "original-picked"; // 커서가 선 블록의 문단
const NEAR_CLASS = "original-near"; // 그 블록이 온 문단이 없어 대신 표시한 바로 앞 문단
const SHAPE_LABEL = "--original-shape"; // 상자에 적는 말 — 화면 언어가 바뀌어도 다시 그리지 않게 CSS 변수로 넣는다
const PICTURE_LABEL = "--original-picture";
const ALTERED_LABEL = "--original-altered";
const REDRAWN_LABEL = "--original-redrawn";
const NOTED_WIDTH = 100; // pt — 이보다 좁은 그림(글 속 아이콘)에는 말이 들어갈 자리가 없어 테두리와 툴팁만 둔다
const REDRAWN_NOTED_SIZE = { width: 150, height: 60 }; // pt — 다시 그린 그림의 말은 그림 자리 안에 한 줄로 적는다(아래 글이 밀리지 않게). 이보다 작으면 그림이 눌린다
const PAGE_GAP = 16; // px — 종이 둘레. 출력물 칸(print-model)과 같게 — 두 보기를 오가도 종이가 제자리다

/** 스크립트를 켜지 않는다 — allow-same-origin은 이 화면이 틀 안을 채우고 굴리기 위한 것이다. 둘을 함께 주면 틀이 스스로 벗어날 수 있다 */
export const FRAME_SANDBOX = "allow-same-origin";
const FRAME_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src blob: data:; font-src blob: data:";
export const FRAME_HTML = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${FRAME_CSP}"></head><body></body></html>`;

const RENDER_OPTIONS: Partial<Options> = {
  className: PAPER_CLASS,
  inWrapper: false,
  ignoreFonts: true, // 붙은 글꼴 파일은 사본에 없다
  ignoreLastRenderedPageBreak: false, // 쪽은 Word가 마지막에 나눈 자리로
  renderAltChunks: false, // 끼운 HTML을 iframe으로 그리는 길을 끈다
  renderComments: false,
  renderChanges: false,
  experimental: false,
  useBase64URL: true, // 그림의 형식이 주소에 보이고, 놓아줄 object URL이 남지 않는다
};

// --- 거르기 ---

const HTML_TAGS = new Set("div section article header footer p span a table colgroup col tr td img br wbr sup sub ol li".split(" "));
const MATH_TAGS = new Set("math mrow mfrac msup msub msubsup msqrt mroot munder mover munderover mtable mtr mtd mo mn ms".split(" "));
const KEPT_TAGS: Record<string, ReadonlySet<string>> = { "http://www.w3.org/1999/xhtml": HTML_TAGS, "http://www.w3.org/1998/Math/MathML": MATH_TAGS };
const KEPT_ATTRIBUTES = new Set(["class", "style", "id", "href", "src", "colspan", "rowspan"]);
const PICTURE_RE = /^data:image\/(?:png|jpeg|gif|bmp);base64,/;
const LINK_RE = /^(?:https?|mailto):/i;
// 그리개가 쓰는 속성만 — 자리를 벗어나거나(position · z-index · inset) 감추는(display · visibility) 것은 여기 없다. 넘친 표를 자르는 overflow와, 낱말을 끊어 없는 줄표를 그리는 hyphens도 뺐다
const KEPT_PROPERTY =
  /^(?:--docx-[\w-]+|(?:background-color|border|clip-path|color|column|direction|font|height|line-height|margin|min-height|overflow-wrap|padding|table-layout|text|transform|vertical-align|white-space|width|writing-mode)(?:-[a-z-]+)?)$/;
const KEPT_FUNCTIONS = new Set(["calc", "var", "rgb", "rgba", "rotate", "scale", "rect"]); // url( · image-set( 같은 주소를 품는 함수는 없다

function isPlainValue(value: string): boolean {
  if (/[\\@{}<>]/.test(value)) return false; // 이스케이프로 숨긴 이름 · 규칙을 여닫는 글자
  return Array.from(value.matchAll(/([\w-]*)\(/g), ([, name]) => name).every((name) => KEPT_FUNCTIONS.has(name));
}

function isKeptDeclaration(name: string, value: string): boolean {
  if (name === "display") return value === "inline-block"; // 글 가운데의 그림을 줄 안에 두는 것 하나 — 감추기(none)는 옮기지 않는다
  return KEPT_PROPERTY.test(name) && isPlainValue(value);
}

function cleanDeclarations(style: CSSStyleDeclaration): void {
  for (const name of Array.from(style)) {
    if (!isKeptDeclaration(name, style.getPropertyValue(name))) style.removeProperty(name);
  }
  const fonts = style.getPropertyValue("font-family");
  if (fonts) style.setProperty("font-family", addFallbacks(fonts));
}

/** CSS 글을 문서에 붙이지 않고 규칙으로 — 만든 시트는 @import를 받으러 가지 않는다. 없는 환경(jsdom)은 창이 없는 문서에서 읽는다 */
function readRules(text: string): CSSRule[] {
  if ("replaceSync" in CSSStyleSheet.prototype) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(text);
    return Array.from(sheet.cssRules);
  }
  const inert = document.implementation.createHTMLDocument("");
  const probe = inert.createElement("style");
  probe.textContent = text;
  inert.head.append(probe);
  return Array.from(probe.sheet?.cssRules ?? []);
}

/** 그리개가 만든 CSS에서 여느 규칙의 아는 속성만 — @import · @font-face 같은 @규칙과 규칙 안의 규칙은 통째로 버린다 */
export function filterStyles(text: string): string {
  return readRules(text)
    .filter((rule): rule is CSSStyleRule => "selectorText" in rule && "style" in rule)
    .flatMap((rule) => {
      cleanDeclarations(rule.style);
      return rule.style.length > 0 ? [`${rule.selectorText} { ${rule.style.cssText} }`] : []; // rule.cssText에는 안에 든 규칙까지 있다
    })
    .join("\n");
}

/** 그림을 같은 크기의 자리로 */
function replacePicture(picture: HTMLElement, className: string): HTMLElement {
  const box = document.createElement("span");
  box.className = className;
  box.style.width = picture.style.width;
  box.style.height = picture.style.height;
  picture.replaceWith(box);
  return box;
}

/** 그린 요소에서 아는 태그 · 속성 · 주소만 남긴다 — 문서에 붙이기 전에 */
export function cleanRendered(root: HTMLElement): void {
  for (const element of Array.from(root.querySelectorAll<HTMLElement>("*"))) {
    if (!KEPT_TAGS[element.namespaceURI ?? ""]?.has(element.localName)) {
      element.remove();
      continue;
    }
    for (const { name } of Array.from(element.attributes)) {
      if (!KEPT_ATTRIBUTES.has(name)) element.removeAttribute(name);
    }
    if (element.hasAttribute("style")) {
      if (element.localName === "td" && element.style.display === "none") element.dataset.merged = ""; // 세로로 묶인 칸의 둘째부터 — Word도 보이지 않는 자리다
      cleanDeclarations(element.style);
    }
    if (!LINK_RE.test(element.getAttribute("href") ?? "")) element.removeAttribute("href");
    else element.setAttribute("target", "_blank"); // 여는 일은 화면이 맡는다(use-original-frame) — 못 맡아도 틀이 그 자리에서 옮겨 가지는 않게
    const source = element.getAttribute("src") ?? "";
    if (element.localName !== "img" || PICTURE_RE.test(source)) continue;
    const place = replacePicture(element, MISSING_CLASS); // EMF · WMF · TIFF · 바깥에 연결된 것
    if (isTicket(source)) place.dataset.metafile = source;
  }
}

// --- 그리기 ---

/** 그려 거른 원래 Word — 어느 문서에도 붙지 않은 채라 틀이 새로 떠도 옮겨 붙이기만 한다 */
export interface DrawnOriginal {
  styles: string;
  body: HTMLElement;
  metafiles: Metafiles; // 아직 그려 넣지 않은 EMF · WMF — 자리는 이미 body에 있다
}

/** 그리개가 읽은 문서에서 그림을 읽는 길 — 형이 없는 꾸러미라(any) 쓰는 것만 적는다 */
interface PaintedWord {
  documentPart: unknown;
  getPathById(part: unknown, id: string): string | null;
  loadDocumentImage(id: string, part: unknown): Promise<string | null>;
}

/** 같은 그림은 한 번만 읽어 나눠 쓴다 — 그리개는 머리말의 로고를 쪽마다 새로 읽어, 200쪽이면 500 KB 그림 하나가 글자 1억 자가 넘는 주소가 된다 */
function sharePictures(word: PaintedWord, metafiles: Metafiles): void {
  const load = word.loadDocumentImage.bind(word);
  const kept = new Map<string | null, Promise<string | null>>();
  word.loadDocumentImage = (id, part) => {
    const path = word.getPathById(part ?? word.documentPart, id);
    const known = kept.get(path) ?? load(id, part).then((url) => holdMetafile(metafiles, url));
    kept.set(path, known);
    return known;
  };
}

function markWidePictures(body: HTMLElement): void {
  for (const holder of body.querySelectorAll<HTMLElement>(`.${ALTERED_CLASS}`)) {
    const width = Number.parseFloat(holder.querySelector<HTMLElement>("div")?.style.width ?? "");
    holder.classList.toggle(NOTED_CLASS, width >= NOTED_WIDTH);
  }
}

export async function drawOriginal(file: Blob): Promise<DrawnOriginal> {
  const [{ parseAsync, renderDocument }, data] = await Promise.all([import("docx-preview"), file.arrayBuffer()]);
  const word = await parseAsync(data, RENDER_OPTIONS);
  const metafiles: Metafiles = new Map();
  sharePictures(word as PaintedWord, metafiles);
  const body = document.createElement("div");
  const styles: string[] = [];
  for (const node of await renderDocument(word, RENDER_OPTIONS)) {
    if (node.nodeName === "STYLE") styles.push(filterStyles(node.textContent ?? "")); // 거르기 전의 CSS는 어느 문서에도 붙이지 않는다
    else if (node.nodeType === Node.ELEMENT_NODE) body.append(node);
  }
  cleanRendered(body);
  markWidePictures(body);
  return { styles: styles.join("\n"), body, metafiles };
}

/** 그린 EMF · WMF를 제자리마다 넣는다 — 자리의 크기는 그대로라 아래 글이 움직이지 않는다 */
export function placeMetafile({ body }: DrawnOriginal, ticket: string, url: string): void {
  for (const place of body.querySelectorAll<HTMLElement>(`[data-metafile="${ticket}"]`)) {
    const holder = replacePicture(place, REDRAWN_CLASS);
    const [width, height] = [holder.style.width, holder.style.height].map(Number.parseFloat);
    holder.classList.toggle(NOTED_CLASS, width >= REDRAWN_NOTED_SIZE.width && height >= REDRAWN_NOTED_SIZE.height);
    const picture = document.createElement("img");
    holder.append(picture); // 틀의 문서에 붙인 뒤 주소를 준다 — 앞뒤가 바뀌면 큰 그림을 두 번 푼다
    picture.src = url;
  }
}

// 색 · 글꼴은 앱의 토큰(FRAME_TOKENS로 틀에 옮긴다)만. 종이의 꼴은 그리개의 것이 거르기에서 빠져(display · overflow) 여기서 다시 적는다. 빈 문단(책갈피뿐인 것까지)에는 폭 없는 글자 하나를
// 넣는다 — 글이 없으면 CSS의 높이는 글자 크기뿐이라, 빈 줄로 띄운 서명란이 Word보다 눌려 보인다
const FRAME_CSS = `
html { background: var(--desk); }
body { margin: 0; padding: ${PAGE_GAP}px ${PAGE_GAP}px 1px; }
section.${PAPER_CLASS} { box-sizing: border-box; display: flex; flex-direction: column; margin: 0 auto ${PAGE_GAP}px; background: var(--surface); box-shadow: 0 0 0 1px var(--line-2), 0 2px 8px color-mix(in srgb, var(--scrim) 14%, transparent); }
section.${PAPER_CLASS} > article { flex: 1 0 auto; }
.${PAPER_CLASS} p:empty::before, .${PAPER_CLASS} p > span[id]:only-child:empty::before { content: "\\200B"; }
.${HOST_CLASS}, .${NOTE_CLASS}, td[data-merged] { display: none; }
.${PAPER_CLASS} ol { margin: 0; padding: 4px 0 0; border-top: 1px solid var(--line-2); list-style: none; }
a[href] { cursor: pointer; text-decoration: underline; }
.${DOTS_CLASS} { text-emphasis: filled dot; text-emphasis-position: over right; }
.${ALTERED_CLASS} > div { outline: 1px dashed var(--line-2); }
.${ALTERED_CLASS}.${NOTED_CLASS} { display: inline-block; }
.${ALTERED_CLASS}.${NOTED_CLASS}::after { display: block; content: var(${ALTERED_LABEL}); }
.${REDRAWN_CLASS} { display: inline-flex; flex-direction: column; box-sizing: border-box; max-width: 100%; border: 1px dashed var(--line-2); }
.${REDRAWN_CLASS} > img { flex: 1 1 auto; min-height: 0; width: 100%; object-fit: contain; }
.${REDRAWN_CLASS}.${NOTED_CLASS}::after { flex: none; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; content: var(${REDRAWN_LABEL}); }
table.${SHAPE_CLASS}::before { display: table-caption; content: var(${SHAPE_LABEL}); }
.${MISSING_CLASS} { display: inline-flex; align-items: center; justify-content: center; box-sizing: border-box; max-width: 100%; overflow: hidden; border: 1px dashed var(--line-2); }
.${MISSING_CLASS}::before { content: var(${PICTURE_LABEL}); }
table.${SHAPE_CLASS}::before, .${MISSING_CLASS}::before, .${NOTED_CLASS}::after { padding: 2px 6px; color: var(--ink-3); font: 12px var(--font-ui); }
.${PICKED_CLASS} { outline: 2px solid var(--accent); outline-offset: 2px; background-color: var(--accent-soft) !important; }
.${PICKED_CLASS}.${NEAR_CLASS} { outline-style: dashed; background-color: transparent !important; }
`;
const FRAME_TOKENS = ["--accent", "--accent-soft", "--desk", "--font-ui", "--ink-3", "--line-2", "--scrim", "--surface"]; // 틀은 다른 문서라 앱의 토큰을 물려받지 못한다

const PAPER: Rgb = [255, 255, 255];
const inked = new WeakSet<HTMLElement>(); // 글 색을 이미 본 것 — 틀을 옮길 때마다 모든 글을 다시 재지 않는다

/**
 * 바탕에 묻힌 글을 보이게 — 도형의 바탕을 모르거나 그리개가 칠하지 못하면 흰 종이에 흰 글이 남고, Word는 짙은 바탕의 "자동" 색 글을 희게 그리는데 그리개는 늘 검게 그린다.
 * 원문에는 있는 글이라 여기서 안 보이면 "원래 없던 글"로 읽힌다. 실제로 그려진 색으로 재므로 꼴이 어디서 왔는지(칸 · 표 스타일 · 도형) 묻지 않는다.
 */
function keepReadable(doc: Document, body: HTMLElement): void {
  const view = doc.defaultView;
  if (!view || inked.has(body)) return;
  const grounds = new Map<Element, Rgb>();
  function readGround(element: Element | null): Rgb {
    if (!element || !view) return PAPER;
    const known = grounds.get(element);
    if (known) return known;
    const ground = readColor(view.getComputedStyle(element).backgroundColor) ?? readGround(element.parentElement);
    grounds.set(element, ground);
    return ground;
  }
  const seen = new Set<Element>();
  const texts = doc.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  while (texts.nextNode()) {
    const parent = texts.currentNode.parentElement;
    const holder = parent?.closest("math")?.parentElement ?? parent; // 수식의 글은 문단의 색을 따른다
    if (!holder || seen.has(holder) || !texts.currentNode.nodeValue?.trim()) continue;
    seen.add(holder);
    const color = readColor(view.getComputedStyle(holder).color);
    if (!color) continue;
    inked.add(body); // 색을 잴 수 있었다 — 보이지 않는 틀이라 못 쟀으면 다음에 다시 본다
    const ink = pickInk(color, readGround(holder));
    if (ink) holder.style.color = ink;
  }
}

/** 틀의 문서에 채운다. 돌려주는 함수가 도로 가져온다 — 틀이 닫히며 안의 것을 비워도 그린 것이 남게, 그 문서가 사라지기 전에 부른다 */
export function openOriginal(doc: Document, { styles, body }: DrawnOriginal): () => void {
  const style = doc.createElement("style");
  style.textContent = `${styles}\n${FRAME_CSS}`; // 우리 것이 뒤 — 같은 무게면 이긴다
  const tokens = getComputedStyle(document.documentElement);
  for (const name of FRAME_TOKENS) doc.documentElement.style.setProperty(name, tokens.getPropertyValue(name));
  doc.head.append(style);
  doc.body.append(body);
  keepReadable(doc, body);
  layOutTabs(body);
  return () => {
    style.remove();
    document.adoptNode(body);
  };
}

/** 화면이 얹는 말 — 그리지 못한 도형, 그리지 못한 그림, 자르거나 돌린 그림, 다시 그린 그림 */
export interface OriginalLabels {
  shape: string;
  picture: string;
  altered: string;
  redrawn: string;
}

export function labelOriginal(doc: Document, { shape, picture, altered, redrawn }: OriginalLabels): void {
  const { style } = doc.documentElement;
  const labels = [[SHAPE_LABEL, shape], [PICTURE_LABEL, picture], [ALTERED_LABEL, altered], [REDRAWN_LABEL, redrawn]];
  for (const [name, text] of labels) style.setProperty(name, JSON.stringify(text));
  for (const [className, text] of [[ALTERED_CLASS, altered], [REDRAWN_CLASS, redrawn]]) {
    for (const holder of doc.querySelectorAll<HTMLElement>(`.${className}`)) holder.title = text;
  }
}

/** 종이마다 칸 폭에 맞춘다 — 가로 종이 한 장 때문에 세로 종이까지 작아지지 않게 따로 잰다 */
export function fitPages(doc: Document): void {
  const room = doc.documentElement.clientWidth - PAGE_GAP * 2;
  for (const page of doc.querySelectorAll<HTMLElement>(`section.${PAPER_CLASS}`)) page.style.setProperty("zoom", String(fitPaper(readPaperWidth(page.style.width), room)));
}

// --- 자리 ---

/** 커서가 선 블록의 자리 — 표 블록은 첫 글의 문단을 가리키므로 표 전체를 본다 */
export interface OriginalTarget {
  paragraph: number;
  isTable: boolean;
  note: string | null; // 그 블록이 온 문단이 아니라 바로 앞 블록의 것일 때 그렇다는 말 — 옅게 표시하고 툴팁으로 보인다
}

/** 표시할 요소 — 감춰진 것(상자만 든 문단 · 세로로 묶인 칸의 둘째부터)이면 그것을 품은 보이는 것 */
function findTarget(doc: Document, { paragraph, isTable }: OriginalTarget): HTMLElement | null {
  const own = doc.getElementById(`p${paragraph}`)?.closest<HTMLElement>("p") ?? null;
  if (!own) return null;
  const merged = own.closest<HTMLElement>("td[data-merged]");
  if (merged) return merged.closest("tr");
  const isBox = isTable || own.classList.contains(HOST_CLASS);
  return own.closest<HTMLElement>(isBox ? "table" : `table.${SHAPE_CLASS}`) ?? own;
}

/** 틀의 굴림 칸 — 문서 전체가 굴러간다 */
export function findScroller(doc: Document): Element {
  return doc.scrollingElement ?? doc.documentElement;
}

/** 그 문단의 굴림 안 자리(px) — 감춰진 문단이면 그것을 품은 표나 행의 것. 없으면 null */
export function measureParagraphTop(doc: Document, paragraph: number): number | null {
  const element = findTarget(doc, { paragraph, isTable: false, note: null });
  return element ? element.getBoundingClientRect().top + findScroller(doc).scrollTop : null;
}

/** 그 자리를 표시하고 돌려준다 — 앞의 표시는 거둔다 */
export function markTarget(doc: Document, target: OriginalTarget | null): HTMLElement | null {
  for (const old of doc.querySelectorAll(`.${PICKED_CLASS}`)) {
    old.classList.remove(PICKED_CLASS, NEAR_CLASS);
    old.removeAttribute("title");
  }
  const element = target && findTarget(doc, target);
  if (!element) return null;
  element.classList.add(PICKED_CLASS);
  if (target.note !== null) {
    element.classList.add(NEAR_CLASS);
    element.title = target.note;
  }
  return element;
}

const MARK_SELECTOR = 'span[id^="p"]';

function readMark(mark: Element): number | null {
  const number = /^p(\d+)$/.exec(mark.id);
  return number ? Number(number[1]) : null;
}

/** 누른 곳 — inner는 누른 글이 든 표 안에 따로 놓인 표의 문단들. 번호로는 앞이지만 누른 글의 앞 블록이 아니다 */
export interface PressedPlace {
  paragraph: number;
  inner: ReadonlySet<number>;
}

function listInner(element: Element): ReadonlySet<number> {
  let outer = element.closest("table");
  for (let next = outer; next; next = next.parentElement?.closest("table") ?? null) outer = next;
  const others = Array.from(outer?.querySelectorAll("table") ?? []).filter((table) => !table.contains(element));
  return new Set(others.flatMap((table) => Array.from(table.querySelectorAll(MARK_SELECTOR), readMark)).filter((number) => number !== null));
}

/** 누른 곳의 문단 — 칸의 여백이면 그 칸의 첫 글, 책갈피가 없는 곳(머리말 · 꼬리말 · 각주)이면 null */
export function readPressed(element: Element): PressedPlace | null {
  const marks = Array.from((element.closest("p") ?? element.closest("td"))?.querySelectorAll(MARK_SELECTOR) ?? []);
  const mark = marks.find((candidate) => !candidate.closest(`.${HOST_CLASS}`)) ?? marks[0];
  const paragraph = mark ? readMark(mark) : null;
  return paragraph === null ? null : { paragraph, inner: listInner(element) };
}
