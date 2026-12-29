// 블록 글(검토 계약) — 미리보기의 블록 요소([data-block-id])에서 서버(app/dialect/positions.py read_visible_text)와 같은 글을 모으고, 고른 글(DOM Range)과 블록 글 자리를 서로 옮긴다. 순수 DOM 함수.
// 규칙: 글 노드 그대로(<pre> 밖의 \n은 빈칸 하나) · <br>은 \n · 표는 칸 사이 \t, 줄 사이 \n · 그린 흐름도는 상자 · 화살표 글(<g>) 사이 \n이고 그 안의 \n은 그대로 · 사전에 없는 아이콘 · 빠진 그림 · 방언 밖 글은 건너뜀. 자리는 UTF-16. 규칙을 바꾸면 서버와 docs/architecture/review-api.md를 같은 커밋에서.
import type { AnchorInput } from "./api-review";
import { toSingleLine, type SelectedMark } from "./review-model";
import type { TextSpot } from "./text-places";

const BLOCK_SELECTOR = "[data-block-id]";
const SKIPPED_SELECTOR = ".md-icon-missing, .md-missing, .md-raw"; // 아이콘 등록 · 그림 올림에 따라 글이 달라지지 않게
const FLOW_TEXT_SELECTOR = "g.md-flow-box, g.md-flow-label"; // 그린 흐름도의 상자 · 화살표 글 하나(backend app/dialect/flowchart/svg.py)
const FLOW_DRAWING_SELECTOR = ".md-flow-figure[data-block-id] > svg.md-flow"; // 표지가 달린 흐름도의 그림 — 저장 전이라 표지가 없으면 의견을 달 수 없다
const BLOCK_ID_RE = /^[\w-]+$/; // 서버 표지 꼴(b-xxxx) — 선택자에 그대로 넣어도 되는 글자만
const CONTEXT_CHARS = 32; // 글자(이모지도 하나) — backend app/review/anchors.py CONTEXT_CHARS와 같게. 이보다 짧은 문맥을 서버는 블록의 처음 · 끝이었다고 읽는다
export const MAX_QUOTE_LENGTH = 2000; // 글자 — 서버 한도(검토 계약)

/** 블록 글의 한 토막 — 구분자(<br> · 칸 · 줄 사이)는 글 노드가 없어 여기에 없다 */
interface TextPiece {
  node: Text;
  start: number;
}

/** 닻 하나가 넘지 않는 글의 범위 — 그린 흐름도는 상자 · 화살표 글 하나, 다른 블록은 블록 글 전체 */
interface TextPart {
  start: number;
  end: number;
}

interface BlockReading {
  text: string;
  pieces: TextPiece[];
  parts: TextPart[];
}

type SpaceRule = "fold" | "pre" | "svg"; // 글 노드의 줄바꿈 — 빈칸 하나 · 그대로(맨 앞은 뺌) · 그대로(흐름도의 <br>. 서버가 나눈 줄 사이에는 줄바꿈이 없다)

function readBlock(block: Element): BlockReading {
  const pieces: TextPiece[] = [];
  const parts: TextPart[] = [];
  let text = "";
  let hasLine = false; // 표의 줄이나 흐름도의 글이 앞에 있었다 — 표 안의 표는 없다(방언), 블록 하나에 표나 흐름도는 하나

  function walk(node: Node, spaces: SpaceRule): void {
    if (node instanceof Text) {
      // 울타리 맨 앞의 빈 줄은 서버도 뺀다 — HTML은 읽을 때마다 <pre> 바로 뒤의 줄바꿈 하나를 버려(정화에서 한 번, 그릴 때 한 번) 남는 수가 일정하지 않다
      const skipped = spaces === "pre" && text === "" ? node.data.search(/[^\n]|$/) : 0;
      pieces.push({ node, start: text.length - skipped });
      text += spaces === "fold" ? node.data.replace(/[\n\r]/g, " ") : node.data.slice(skipped);
      return;
    }
    if (!(node instanceof Element) || node.matches(SKIPPED_SELECTOR)) return;
    if (node.tagName === "BR") {
      text += "\n";
      return;
    }
    const isFlowText = node.matches(FLOW_TEXT_SELECTOR);
    if (node.tagName === "TR" || isFlowText) {
      if (hasLine) text += "\n";
      hasLine = true;
    } else if ((node.tagName === "TD" || node.tagName === "TH") && node.previousElementSibling !== null) {
      text += "\t";
    }
    const start = text.length;
    const inner = node.tagName === "PRE" ? "pre" : node.tagName === "svg" ? "svg" : spaces;
    for (const child of node.childNodes) walk(child, inner);
    if (isFlowText) parts.push({ start, end: text.length });
  }

  walk(block, "fold");
  return { text, pieces, parts: parts.length > 0 ? parts : [{ start: 0, end: text.length }] };
}

/** 블록에서 보이는 글 — 서버의 블록 글과 같다(두 쪽 시험이 backend/tests/review/block_text_cases.json을 같이 본다) */
export function readBlockText(block: Element): string {
  return readBlock(block).text;
}

/** 블록 안 DOM 경계의 블록 글 자리. 구분자는 모두 공백이라 다듬을 때 빠지니 글 노드만 본다 */
function findTextOffset({ pieces }: BlockReading, container: Node, offset: number): number {
  const own = pieces.find((piece) => piece.node === container);
  if (own) return Math.max(0, own.start + offset);
  const boundary = document.createRange();
  boundary.setStart(container, offset);
  let found = 0;
  for (const { node, start } of pieces) {
    if (boundary.comparePoint(node, 0) >= 0) break; // 여기부터는 경계 뒤의 글
    found = start + node.length;
  }
  return found;
}

/** 대리쌍(이모지 등)의 가운데인가 — 여기서 자르면 깨진 글자가 간다 */
function isInsidePair(text: string, index: number): boolean {
  const before = text.charCodeAt(index - 1); // 글 밖이면 NaN — 아래 비교가 모두 거짓
  const after = text.charCodeAt(index);
  return before >= 0xd800 && before <= 0xdbff && after >= 0xdc00 && after <= 0xdfff;
}

/** 이 마디가 든 흐름도의 글(상자나 화살표 글의 <g>) — 흐름도 밖이거나 상자 사이면 null */
export function findFlowText(node: EventTarget | null): SVGElement | null {
  const element = node instanceof Element ? node : node instanceof Node ? node.parentElement : null;
  return element?.closest<SVGElement>(FLOW_TEXT_SELECTOR) ?? null;
}

/** 흐름도 하나(svg)나 미리보기 전체의 상자 · 화살표 글 — 글이 없는 상자는 고를 것이 없어 뺀다 */
export function listFlowTexts(root: Element): SVGElement[] {
  return Array.from(root.querySelectorAll<SVGElement>(FLOW_TEXT_SELECTOR)).filter((item) => (item.textContent ?? "").trim() !== "");
}

/** 이 요소가 든 흐름도의 그림(<svg>) — 의견을 달 수 있는 흐름도가 아니면 null */
export function findFlowDrawing(element: Element): SVGElement | null {
  return element.closest<SVGElement>(FLOW_DRAWING_SELECTOR);
}

export function listFlowDrawings(root: Element): SVGElement[] {
  return Array.from(root.querySelectorAll<SVGElement>(FLOW_DRAWING_SELECTOR));
}

/** 고른 것이 흐름도의 것이면 그 상자 · 화살표 글(<g>), 흐름도 전체면 그림(<svg>), 흐름도가 아니면 null */
export function findFlowPart(root: Element, { block_id: blockId, start, quote }: Pick<AnchorInput, "block_id" | "start" | "quote">): SVGElement | null {
  if (quote === "") return findBlock(root, blockId)?.querySelector<SVGElement>(FLOW_DRAWING_SELECTOR) ?? null;
  const range = findBlockRange(root, blockId, start, start + quote.length);
  return range && findFlowText(range.startContainer);
}

/** 흐름도 전체를 고른 범위인가 — 글이 아니라 그림째다(picked-text.ts selectFlowPart). 글을 끌어 고르면 양 끝이 글 노드다 */
function isWholeDrawing({ startContainer, endContainer }: Range, block: Element): boolean {
  return startContainer === block && endContainer === block && listFlowDrawings(block).length > 0;
}

/** 이 마디가 든 블록 — 번호(md-number)는 제목 · 단계의 글 밖에 따로 있어, 거기를 누르거나 거기서 끌기 시작하면 그 번호가 붙은 블록이다 */
export function findBlockAt(node: Node | null): HTMLElement | null {
  const element = node instanceof Element ? node : (node?.parentElement ?? null);
  const numbered = element?.closest(".md-number")?.parentElement?.querySelector<HTMLElement>(BLOCK_SELECTOR);
  return numbered ?? element?.closest<HTMLElement>(BLOCK_SELECTOR) ?? null;
}

/** 표지로 블록 찾기 — 같은 표지가 둘이면 먼저 나온 것(서버와 같게) */
export function findBlock(root: Element, blockId: string): HTMLElement | null {
  return BLOCK_ID_RE.test(blockId) ? root.querySelector<HTMLElement>(`[data-block-id="${blockId}"]`) : null;
}

/** 범위 가운데 이 블록에 든 글의 닻. 앞뒤 공백은 빼고, 남는 글이 없으면 null. 흐름도의 상자 여럿을 가로지르면 글이 있는 첫 상자의 끝까지 — 서버는 상자 하나에만 단다. 그림째 골랐으면 글이 없는 닻(흐름도 전체) */
function buildBlockAnchor(root: Element, block: HTMLElement, range: Range): AnchorInput | null {
  const { startContainer, startOffset, endContainer, endOffset } = range;
  const { blockId } = block.dataset;
  if (!blockId || findBlock(root, blockId) !== block) return null; // 같은 표지의 둘째 블록(저장이 새 표지로 바꾸기 전)은 서버가 첫 블록에서 찾으니 닻이 되지 못한다
  if (isWholeDrawing(range, block)) return { block_id: blockId, quote: "", prefix: "", suffix: "", start: 0 };

  const reading = readBlock(block);
  const { text } = reading;
  let start = block.contains(startContainer) ? findTextOffset(reading, startContainer, startOffset) : 0;
  let end = block.contains(endContainer) ? findTextOffset(reading, endContainer, endOffset) : text.length;
  if (isInsidePair(text, start)) start -= 1;
  if (isInsidePair(text, end)) end += 1;
  for (const part of reading.parts) {
    const picked = trimSpaces(text, Math.max(start, part.start), Math.min(end, part.end));
    if (picked.start >= picked.end) continue;
    return {
      block_id: blockId,
      quote: text.slice(picked.start, picked.end),
      prefix: Array.from(text.slice(0, picked.start)).slice(-CONTEXT_CHARS).join(""),
      suffix: Array.from(text.slice(picked.end)).slice(0, CONTEXT_CHARS).join(""),
      start: picked.start,
    };
  }
  return null;
}

function trimSpaces(text: string, start: number, end: number): TextPart {
  while (start < end && /\s/.test(text.charAt(start))) start += 1;
  while (end > start && /\s/.test(text.charAt(end - 1))) end -= 1;
  return { start, end };
}

/** 고른 범위 → 닻. 고르기의 시작이 든 블록이 기준이고(블록 밖이면 null), 블록 둘을 가로지르면 첫 블록의 끝까지. 앞뒤 공백은 뺀다(윈도우는 낱말을 두 번 누르면 뒤 빈칸까지 골라진다).
 * 앞 문단의 맨 끝에서 끌기 시작하면 그 문단에는 고른 글이 없다 — 화면에 골라져 보이는 다음 블록으로 */
export function buildAnchorFromRange(root: Element, range: Range): AnchorInput | null {
  const first = findBlockAt(range.startContainer);
  if (!first || !root.contains(first)) return null;
  const blocks = Array.from(root.querySelectorAll<HTMLElement>(BLOCK_SELECTOR));
  for (const block of blocks.slice(blocks.indexOf(first))) {
    if (!range.intersectsNode(block)) return null;
    const anchor = buildBlockAnchor(root, block, range);
    if (anchor) return anchor;
  }
  return null;
}

/** 칸 맨 위에 걸친 블록과 그 높이(칸 위에서 px, 위로 지나갔으면 음수) — 언어를 바꾸면 같은 표지(짝)의 블록을 같은 높이에 세운다(U16) */
export function readTopBlock(pane: Element): { block_id: string; top: number } | null {
  const { top } = pane.getBoundingClientRect();
  for (const block of pane.querySelectorAll<HTMLElement>(BLOCK_SELECTOR)) {
    const box = block.getBoundingClientRect();
    if (box.bottom > top && block.dataset.blockId) return { block_id: block.dataset.blockId, top: box.top - top };
  }
  return null;
}

function buildRange({ pieces }: BlockReading, start: number, end: number): Range | null {
  const first = pieces.find((piece) => piece.start + piece.node.length > start);
  const last = pieces.findLast((piece) => piece.start < end);
  if (!first || !last || first.start >= end) return null; // 글 노드가 없는 자리(구분자뿐)
  const range = document.createRange();
  range.setStart(first.node, Math.max(0, start - first.start));
  range.setEnd(last.node, Math.min(last.node.length, end - last.start));
  return range;
}

const LEAF_SELECTOR = ":is(p, h1, h2, h3, h4, h5, h6, table, pre, figure)[data-line]"; // 제 글이 있는 블록 — 품는 것(목록 · 인용 · 상자)과 표의 줄은 아니다

/** 글이 있는 블록 모두, 문서 차례 */
export function listTextBlocks(root: Element): HTMLElement[] {
  return Array.from(root.querySelectorAll<HTMLElement>(LEAF_SELECTOR));
}

/** 그린 글 위의 한 점 → 블록의 줄과 블록 글 자리. 글이 있는 블록 밖이면 null */
export function readTextSpot(node: Node, offset: number): TextSpot | null {
  const block = (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>(LEAF_SELECTOR);
  if (!block) return null;
  const reading = readBlock(block);
  return { line: Number(block.dataset.line), offset: findTextOffset(reading, node, offset), length: reading.text.length };
}

/** 블록 하나의 글 자리 → 범위 */
export function findTextRange(block: Element, start: number, end: number): Range | null {
  return buildRange(readBlock(block), start, end);
}

/** 블록 글 자리 → 미리보기의 범위 */
export function findBlockRange(root: Element, blockId: string, start: number, end: number): Range | null {
  const block = findBlock(root, blockId);
  return block ? buildRange(readBlock(block), start, end) : null;
}

/** 칠할 글의 범위 — 그 자리의 글이 quote와 같을 때만. 화면의 미리보기가 서버 원문보다 낡았으면 같은 자리에 다른 글이 있을 수 있다. 칸 경계 · 줄바꿈은 빈칸과 같다고 본다 — 받은 제안은 한 줄로 적은 글에 서버가 칸 경계를 되살려 넣은 것이다 */
export function findMarkRange(root: Element, { block_id: blockId, start, quote }: SelectedMark): Range | null {
  const block = findBlock(root, blockId);
  if (!block || start === null || quote === "") return null;
  const reading = readBlock(block);
  const end = start + quote.length;
  return toSingleLine(reading.text.slice(start, end)) === toSingleLine(quote) ? buildRange(reading, start, end) : null;
}

/** 고른 것이 보이게 굴릴 곳 — 그 글(흐름도면 그 상자째 — SVG 글의 범위는 브라우저마다 재는 것이 다르다), 자리를 모르면 블록 */
export function findMarkTarget(root: Element, mark: SelectedMark): Element | Range | null {
  const range = findMarkRange(root, mark);
  return range ? (findFlowText(range.startContainer) ?? range) : findBlock(root, mark.block_id);
}

/** 누른 점이 그 글 위인가 — 줄마다 상자가 하나라 여러 줄에 걸친 글의 줄 끝 빈 곳은 아니다 */
export function isPointInRange(range: Range, x: number, y: number): boolean {
  return Array.from(range.getClientRects()).some(({ left, right, top, bottom }) => x >= left && x <= right && y >= top && y <= bottom);
}
