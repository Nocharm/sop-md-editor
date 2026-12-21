// 붙여넣기 변환 — Word · 웹에서 복사한 서식 글(text/html)을 방언 마크다운으로(계획 D22). turndown(ATX 제목 · "-" 목록 · 울타리) + 표 규칙.
// 표 칸 줄바꿈은 <br>, 표 안 표는 칸 글을 " / "로 펴고 줄은 줄바꿈, 병합 칸은 첫 칸에만 글(다시 합치기는 표 창), 그림은 버리고 센다.
// 방언에 없는 태그는 글만 남는다. 방언 밖 문법의 판정은 서버 검사가 한다.
import TurndownService from "turndown";

const MERGE_UP = "^^"; // 방언의 위 칸 병합 표시 — 글이 이것뿐인 칸은 "\^^"로 써 병합으로 읽히지 않게
const NESTED_CELL_SEPARATOR = " / "; // 표 안 표의 칸 사이
const MAX_COLSPAN = 1_000; // HTML 표준의 colspan 상한 — 넘는 값은 표준처럼 줄인다
const REMOVED_TAGS: ReadonlySet<string> = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "SVG", "OBJECT", "IFRAME", "HEAD", "TITLE"]); // 글이 아닌 것
const CELL_TAGS: ReadonlySet<string> = new Set(["TD", "TH"]);
const ROW_GROUP_TAGS: ReadonlySet<string> = new Set(["THEAD", "TBODY", "TFOOT"]);

export interface PastedMarkdown {
  markdown: string;
  droppedImages: number;
}

/** 붙일 자리 — 그 줄에서 고른 범위 앞뒤 글과 위아래 줄(없으면 문서 끝) */
export interface PasteSpot {
  before: string;
  after: string;
  prevLineText?: string;
  nextLineText?: string;
}

// 블록을 여는 줄 — turndown이 낸 제목 · 목록 · 가로줄(* * *) · 인용 · 울타리와 이 파일의 표. 글 첫머리의 같은 글자는 turndown이 이스케이프한다
const BLOCK_START_RE = /^ {0,3}(?:#{1,6}(?:\s|$)|[-+*](?:\s|$)|\d{1,9}[.)](?:\s|$)|>|\||```|~~~)/;

let service: TurndownService | null = null;

// turndown 기본 목록 항목은 표시 뒤 3칸("-   x")이다 — 넣기 막대와 같은 꼴("- x" · "1. x")로 쓰고 이어지는 줄은 표시 너비만큼 들인다
function formatListItem(content: string, node: HTMLElement): string {
  const parent = node.parentElement;
  let prefix = "- ";
  if (parent?.nodeName === "OL") {
    const start = Number.parseInt(parent.getAttribute("start") ?? "", 10);
    prefix = `${(Number.isNaN(start) ? 1 : start) + Array.prototype.indexOf.call(parent.children, node)}. `;
  }
  const isLoose = /\n$/.test(content); // 문단을 품은 항목 — 다음 항목과 빈 줄로 가른다
  const indent = " ".repeat(prefix.length);
  const body = content
    .replace(/^\n+/, "")
    .replace(/\n+$/, "")
    .split("\n")
    .map((line, index) => (index === 0 || line === "" ? line : indent + line))
    .join("\n");
  return prefix + body + (node.nextSibling ? (isLoose ? "\n\n" : "\n") : "");
}

function readRows(table: HTMLElement): Element[][] {
  const rows: Element[] = [];
  for (const child of Array.from(table.children)) {
    if (child.nodeName === "TR") rows.push(child);
    else if (ROW_GROUP_TAGS.has(child.nodeName)) rows.push(...Array.from(child.children).filter((row) => row.nodeName === "TR"));
  }
  return rows.map((row) => Array.from(row.children).filter((cell) => CELL_TAGS.has(cell.nodeName)));
}

function readSpan(cell: Element, name: "colspan" | "rowspan"): number {
  const value = Number.parseInt(cell.getAttribute(name) ?? "", 10);
  return Number.isNaN(value) ? 1 : value;
}

function convertCell(converter: TurndownService, cell: Element): string {
  return converter.turndown(cell as HTMLElement).trim();
}

/** 표 칸 하나 — 줄바꿈은 <br>(D2), "|"는 "\|", 병합 표시로 읽힐 글은 이스케이프 */
function formatCellText(markdown: string): string {
  const text = markdown.replace(/[ \t]*\n+[ \t]*/g, "<br>").replace(/\|/g, "\\|");
  return text === MERGE_UP ? `\\${text}` : text;
}

/** 병합을 풀어 자리마다 글 — owner 자리에만 글, 덮인 자리는 빈 칸 */
function layoutCells(converter: TurndownService, rows: Element[][]): string[][] {
  const placed: string[][] = rows.map(() => []);
  rows.forEach((cells, r) => {
    let col = 0;
    for (const cell of cells) {
      while (placed[r][col] !== undefined) col += 1;
      const colspan = Math.min(Math.max(readSpan(cell, "colspan"), 1), MAX_COLSPAN);
      const rowSpan = readSpan(cell, "rowspan");
      const rowspan = Math.min(rowSpan === 0 ? rows.length - r : Math.max(rowSpan, 1), rows.length - r); // 0은 표 끝까지(HTML)
      const text = formatCellText(convertCell(converter, cell));
      for (let dr = 0; dr < rowspan; dr += 1) {
        for (let dc = 0; dc < colspan; dc += 1) placed[r + dr][col + dc] = dr === 0 && dc === 0 ? text : "";
      }
      col += colspan;
    }
  });
  return placed;
}

function formatTable(converter: TurndownService, table: HTMLElement): string {
  const rows = readRows(table);
  if (table.parentElement?.closest("td, th")) {
    // 표 안 표 — 방언에 없다(설계 §6.2). 칸 글을 펴서 바깥 칸의 글로
    const lines = rows
      .map((cells) =>
        cells
          .map((cell) => convertCell(converter, cell))
          .filter((text) => text !== "")
          .join(NESTED_CELL_SEPARATOR),
      )
      .filter((line) => line !== "");
    return `\n\n${lines.join("\n")}\n\n`;
  }
  const placed = layoutCells(converter, rows);
  const width = Math.max(1, ...placed.map((row) => row.length));
  const lines = placed.map((row) => `| ${Array.from({ length: width }, (_, col) => row[col] ?? "").join(" | ")} |`);
  lines.splice(1, 0, `|${" --- |".repeat(width)}`);
  return `\n\n${lines.join("\n")}\n\n`;
}

function createService(): TurndownService {
  const converter = new TurndownService({ headingStyle: "atx", bulletListMarker: "-", codeBlockStyle: "fenced" });
  converter.remove((node) => REMOVED_TAGS.has(node.nodeName.toUpperCase()));
  converter.addRule("droppedImage", { filter: "img", replacement: () => "" });
  converter.addRule("listItem", { filter: "li", replacement: (content, node) => formatListItem(content, node) });
  converter.addRule("table", { filter: "table", replacement: (_content, node) => formatTable(converter, node) });
  return converter;
}

function isBlockChunk(chunk: string): boolean {
  return BLOCK_START_RE.test(chunk.split("\n", 1)[0]);
}

function isFilledLine(text: string | undefined): boolean {
  return text !== undefined && text.trim() !== "";
}

/**
 * 바꾼 글을 놓을 글 — 블록으로 시작하거나 끝나면 그쪽을 앞뒤 글과 빈 줄로 가른다(줄 가운데면 줄을 나눈다). 붙으면 표가 다음 문단을 행으로 먹고
 * 제목이 앞 글에 이어져 표지(언어 짝 열쇠)가 칸 · 문단 가운데로 간다. 문단 글은 글만 붙일 때처럼 그 줄에 이어진다. cursor는 넣은 글 끝(뒤 빈 줄 앞)
 */
export function placePastedMarkdown(markdown: string, spot: PasteSpot): { text: string; cursor: number } {
  const chunks = markdown.split(/\n{2,}/);
  let lead = "";
  if (isBlockChunk(chunks[0])) lead = spot.before.trim() !== "" ? "\n\n" : isFilledLine(spot.prevLineText) ? "\n" : "";
  let trail = "";
  if (isBlockChunk(chunks[chunks.length - 1])) trail = spot.after.trim() !== "" ? "\n\n" : isFilledLine(spot.nextLineText) ? "\n" : "";
  return { text: lead + markdown + trail, cursor: lead.length + markdown.length };
}

/** 서식 글을 방언 마크다운으로 — 그림은 버린 수를 돌려준다(그림 파일은 자산으로 따로 올린다). 브라우저 DOMParser로 읽어 그림 주소를 부르지 않는다 */
export function convertPastedHtml(html: string): PastedMarkdown {
  const body = new DOMParser().parseFromString(html, "text/html").body;
  service ??= createService();
  return { markdown: service.turndown(body), droppedImages: body.querySelectorAll("img").length };
}
