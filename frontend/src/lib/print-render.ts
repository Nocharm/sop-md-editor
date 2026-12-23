// 출력물(PDF) 그리기 — pdf.js로 종이를 캔버스에 그리고, 종이마다 찍힌 글과 그 자리를 읽는다. React 없음.
// pdf.js는 import()로만 부른다 — 출력물 칸을 처음 열 때 받는다(편집 화면 묶음에 들어가지 않게, eslint.config.mjs가 막는다). 일꾼(Web Worker)도 꾸러미의 것을 우리 묶음에 담아 쓴다: 회사 망에는
// 인터넷이 없다. legacy 묶음인 까닭: 보통 묶음은 갓 나온 브라우저의 기능(Map.getOrInsertComputed · Math.sumPrecise)을 그대로 불러, 몇 달 묵은 회사 브라우저에서는 열리지도 않는다.
// 올린 파일은 믿지 않는다 — 스크립트 · 양식 · 첨부는 부르지 않고(annotationMode, XFA 끔), 이 판의 pdf.js에는 글을 코드로 바꿔 돌리는 길(eval)이 아예 없다. 바깥 링크는 누를 수 없다.
import type { PDFDocumentLoadingTask, PDFDocumentProxy, PDFPageProxy, PDFWorker } from "pdfjs-dist";

import type { PaperItem, PaperPage } from "./print-match";
import { CSS_PER_POINT, pickPixelRatio, type PaperSize } from "./print-model";

/** 열지 못한 까닭 — 암호가 걸렸거나, 깨졌거나 PDF가 아니다 */
export type PrintProblem = "locked" | "broken";

export class UnreadablePrintError extends Error {
  constructor(readonly problem: PrintProblem) {
    super(`the PDF could not be opened: ${problem}`); // 파일 이름 · 내용은 싣지 않는다
    this.name = "UnreadablePrintError";
  }
}

/** 연 출력물 하나 — 쓰지 않게 되면 close(일꾼째 놓는다) */
export interface PrintDocument {
  pages: readonly PaperSize[];
  /** 종이 하나를 그 배율로 그린 새 캔버스 — signal이 끊으면 그리다 만 것은 버리고 던진다 */
  drawPage: (page: number, scale: number, signal: AbortSignal) => Promise<HTMLCanvasElement>;
  /** 멀어진 종이의 재료(글꼴 · 그림 목록)를 놓는다 — 다시 그리면 다시 읽는다 */
  releasePage: (page: number) => void;
  /** 종이마다 찍힌 글 — PDF에 적힌 차례 */
  readPages: () => Promise<PaperPage[]>;
  /** 그 자리(pt)의 문서 안 링크가 가리키는 종이 — 링크가 아니거나 바깥으로 가는 것이면 null */
  findLinkedPage: (page: number, left: number, top: number) => Promise<number | null>;
  close: () => void;
}

const MAX_PAGES = 3_000; // Word 문서로는 나올 수 없는 수 — 빈 쪽 수십만 장을 압축해 담은 파일 하나가 보는 사람의 탭을 멈추지 않게
const READ_AT_ONCE = 4; // 글을 함께 읽는 종이 수 — 늘리면 일꾼이 하나라 빨라지지 않고 그리기가 밀린다
const NO_ANNOTATIONS = 0; // pdf.js AnnotationMode.DISABLE — 메모 · 양식 · 도장은 종이에 그리지 않는다

type PdfLibrary = typeof import("pdfjs-dist/legacy/build/pdf.mjs");

function createWorker({ PDFWorker }: PdfLibrary): { port: Worker; worker: PDFWorker } | null {
  if (typeof Worker === "undefined") return null; // 시험(jsdom) — pdf.js가 같은 스레드에서 돈다
  const port = new Worker(new URL("pdfjs-dist/legacy/build/pdf.worker.min.mjs", import.meta.url), { type: "module" });
  return { port, worker: PDFWorker.create({ port }) };
}

function describeProblem(error: unknown): PrintProblem {
  return error instanceof Error && error.name === "PasswordException" ? "locked" : "broken";
}

/** 글 조각 하나의 자리 — 돌려 찍은 글과 돌린 종이까지 네 귀퉁이로 잰다 */
function placeItem(page: PDFPageProxy, transform: readonly number[], width: number, height: number, { ascent, descent }: { ascent: number; descent: number }): Omit<PaperItem, "text"> {
  const [a, b, c, d, x, y] = transform;
  const along = Math.hypot(a, b) || 1;
  const up = Math.hypot(c, d) || 1;
  const viewport = page.getViewport({ scale: 1 });
  const corners = [0, width].flatMap((ahead) =>
    [descent * height, ascent * height].map((above) => viewport.convertToViewportPoint(x + (a / along) * ahead + (c / up) * above, y + (b / along) * ahead + (d / up) * above)),
  );
  const [lefts, tops] = [corners.map(([left]) => left), corners.map(([, top]) => top)];
  const [left, top] = [Math.min(...lefts), Math.min(...tops)];
  return { left, top, width: Math.max(...lefts) - left, height: Math.max(...tops) - top };
}

const LETTER_TOP = 0.85; // 글자 크기의 몇 배까지 올라가나 — 글꼴이 알려 주지 않을 때
const LETTER_BOTTOM = -0.2;

async function readPage(page: PDFPageProxy): Promise<PaperPage> {
  const { items, styles } = await page.getTextContent();
  const { width, height } = page.getViewport({ scale: 1 });
  const found: PaperItem[] = [];
  for (const item of items) {
    if (!("str" in item) || item.str.trim() === "") continue;
    const style = styles[item.fontName];
    const reach = { ascent: Math.min(style?.ascent || LETTER_TOP, 1), descent: Math.max(style?.descent || LETTER_BOTTOM, -0.35) }; // 글꼴이 줄 간격까지 적은 큰 값이면 표시가 윗줄을 덮는다
    found.push({ text: item.str, ...placeItem(page, item.transform as number[], item.width, item.height, reach) });
  }
  return { width, height, items: found };
}

/** PDF 안의 자리(이름이거나 배열) → 종이 번호 */
async function findDestination(document: PDFDocumentProxy, destination: unknown): Promise<number | null> {
  const place: unknown = typeof destination === "string" ? await document.getDestination(destination) : destination;
  const target: unknown = Array.isArray(place) ? place[0] : null;
  if (typeof target === "number") return target;
  return typeof target === "object" && target !== null && "num" in target ? document.getPageIndex(target as Parameters<PDFDocumentProxy["getPageIndex"]>[0]) : null;
}

async function drawOn(page: PDFPageProxy, scale: number, signal: AbortSignal): Promise<HTMLCanvasElement> {
  signal.throwIfAborted();
  const shown = page.getViewport({ scale: scale * CSS_PER_POINT });
  const viewport = page.getViewport({ scale: scale * CSS_PER_POINT * pickPixelRatio(shown.width, shown.height, window.devicePixelRatio || 1) });
  const canvas = document.createElement("canvas");
  canvas.width = Math.floor(viewport.width);
  canvas.height = Math.floor(viewport.height);
  const task = page.render({ canvas, viewport, annotationMode: NO_ANNOTATIONS });
  const cancel = () => task.cancel();
  signal.addEventListener("abort", cancel);
  try {
    await task.promise;
    return canvas;
  } catch (error) {
    releaseCanvas(canvas);
    throw error;
  } finally {
    signal.removeEventListener("abort", cancel);
  }
}

/** 화소를 바로 놓는다 — 떼어 낸 캔버스의 메모리는 브라우저가 치울 때까지 남는다 */
export function releaseCanvas(canvas: HTMLCanvasElement): void {
  canvas.width = 0;
  canvas.height = 0;
}

async function openPages(task: PDFDocumentLoadingTask): Promise<{ document: PDFDocumentProxy; pages: PDFPageProxy[] }> {
  try {
    const document = await task.promise;
    return { document, pages: await Promise.all(Array.from({ length: Math.min(document.numPages, MAX_PAGES) }, (_, index) => document.getPage(index + 1))) };
  } catch (error) {
    throw new UnreadablePrintError(describeProblem(error));
  }
}

/** PDF 바이트를 연다 — 열지 못하면 UnreadablePrintError */
export async function openPrint(file: Blob): Promise<PrintDocument> {
  const [library, data] = await Promise.all([import("pdfjs-dist/legacy/build/pdf.mjs"), file.arrayBuffer()]);
  const own = createWorker(library);
  const task = library.getDocument({
    data: new Uint8Array(data),
    ...(own ? { worker: own.worker } : {}),
    verbosity: 0, // 경고에 문서의 글이 실릴 수 있다
    enableXfa: false,
    useWasm: false, // JPEG 2000 · ICC용 — 파일을 따로 두어야 하고, Word가 저장한 PDF의 그림은 JPEG · PNG 꼴이다
  });
  const close = () => {
    void task.destroy().finally(() => own?.port.terminate());
  };
  const { document, pages } = await openPages(task).catch((error: unknown) => {
    close();
    throw error;
  });
  return {
    pages: pages.map((page) => {
      const { width, height } = page.getViewport({ scale: 1 });
      return { width, height };
    }),
    drawPage: (page, scale, signal) => drawOn(pages[page], scale, signal),
    releasePage: (page) => void pages[page].cleanup(),
    async readPages() {
      const read: PaperPage[] = [];
      for (let start = 0; start < pages.length; start += READ_AT_ONCE) read.push(...(await Promise.all(pages.slice(start, start + READ_AT_ONCE).map(readPage))));
      return read;
    },
    async findLinkedPage(page, left, top) {
      const [x, y] = pages[page].getViewport({ scale: 1 }).convertToPdfPoint(left, top);
      const links = (await pages[page].getAnnotations()) as { subtype?: string; rect?: number[]; dest?: unknown }[];
      const link = links.find(({ subtype, rect, dest }) => subtype === "Link" && dest && rect && x >= rect[0] && x <= rect[2] && y >= rect[1] && y <= rect[3]);
      return link ? findDestination(document, link.dest) : null;
    },
    close,
  };
}
