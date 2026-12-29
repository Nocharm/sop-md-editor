// 미리보기에서 바뀐 곳에 잠깐 얹는 표시(설계 §15 S40) — 더한 글에는 비스듬히 차는 형광펜과 빛 한 줄, 지운 글은 그 자리에서 줄어들며 사라지고, 문단의 왼쪽 여백에는 막대. 순수 DOM이고 꼴 · 시간은 app/motion.css에 있다.
// 글 요소는 건드리지 않고 미리보기 글 곁의 층에 얹는다 — 서버 HTML을 다시 넣어도(저장이 표지를 단 때) 표시가 끊기지 않고, 글은 1px도 움직이지 않는다.
import { findTextRange } from "./block-text";
import { listSpots, type BlockChange, type ChangeSpot } from "./preview-changes";

export const CHANGE_LAYER = "change-layer"; // 층의 클래스 — preview-pane이 미리보기 글 바로 뒤에 둔다

const MAX_SPOTS = 12; // 문단 하나에서 칠할 곳 — 넘는 것은 막대로만
const MAX_LINES = 24; // 더한 글 하나에서 칠할 줄 — 통째로 붙인 긴 글은 앞쪽만
const MAX_MARKS = 80; // 한꺼번에 떠 있을 표시 — 통째로 갈아 끼운 문서를 훑을 때도 굴림이 버벅이지 않게
const LINE_DELAY_MS = 90; // 여러 줄이면 윗줄부터 차례로
const BAR_GAP = 10; // px — 글 왼쪽 끝에서 막대까지(motion.ts의 여백 막대와 같은 자리)
const WIDE_CHAR = 0.87; // em — 한글 · 한자의 폭 어림
const NARROW_CHAR = 0.5; // em — 그 밖의 글자
const SPACE = 0.25; // em

interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

interface Mark {
  kind: "ink" | "gone" | "bar";
  box: Box; // 화면 기준 — 층에 놓을 때 옮긴다
  order: number; // 몇째 줄인가
  gone?: { text: string; fontSize: number };
}

/** 글 노드마다 나뉜 상자를 줄마다 하나로 — 굵은 글이 섞인 줄도 한 번에 칠한다. 표의 칸처럼 떨어진 것은 따로 둔다 */
export function joinLines(boxes: readonly Box[]): Box[] {
  const lines: Box[] = [];
  for (const box of boxes) {
    if (box.width < 1 || box.height < 1) continue;
    const last = lines.at(-1);
    const isSameLine = last !== undefined && Math.min(last.top + last.height, box.top + box.height) - Math.max(last.top, box.top) > Math.min(last.height, box.height) / 2;
    if (!last || !isSameLine || box.left - (last.left + last.width) > last.height || box.left < last.left) {
      lines.push({ left: box.left, top: box.top, width: box.width, height: box.height });
      continue;
    }
    const bottom = Math.max(last.top + last.height, box.top + box.height);
    last.top = Math.min(last.top, box.top);
    last.height = bottom - last.top;
    last.width = Math.max(last.left + last.width, box.left + box.width) - last.left;
  }
  return lines;
}

function measureText(text: string, fontSize: number): number {
  let width = 0;
  for (const char of text) width += char === " " ? SPACE : (char.codePointAt(0) ?? 0) >= 0x1100 ? WIDE_CHAR : NARROW_CHAR;
  return width * fontSize;
}

function readGone(block: Element, { at, text }: Extract<ChangeSpot, { kind: "gone" }>): Mark | null {
  const next = findTextRange(block, at, at + 1)?.getClientRects()[0];
  const before = next ? undefined : findTextRange(block, Math.max(0, at - 1), at)?.getClientRects()[0]; // 글의 끝에서 지웠다
  const place = next ?? before;
  if (!place) return null;
  const left = next ? next.left : place.right;
  const room = block.getBoundingClientRect().right - left;
  const fontSize = parseFloat(getComputedStyle(block).fontSize) || 15;
  const shown = text.replace(/\s+/g, " ").trim();
  return { kind: "gone", box: { left, top: place.top, width: Math.max(fontSize, Math.min(room, measureText(shown, fontSize))), height: place.height }, order: 0, gone: { text: shown, fontSize } };
}

function readMarks(block: Element, { pieces, isRemoved }: BlockChange, isAfterEnd: boolean): Mark[] {
  const box = block.getBoundingClientRect();
  if (box.height === 0) return [];
  if (isRemoved) {
    const fontSize = parseFloat(getComputedStyle(block).fontSize) || 15;
    const text = pieces[0].text.replace(/\s+/g, " ").trim();
    const height = fontSize * 1.6;
    return [{ kind: "gone", box: { left: box.left, top: isAfterEnd ? box.bottom : box.top - height / 2, width: Math.min(box.width, measureText(text, fontSize)), height }, order: 0, gone: { text, fontSize } }];
  }
  const marks: Mark[] = [{ kind: "bar", box: { left: 0, top: box.top, width: 0, height: box.height }, order: 0 }];
  if (block.matches("figure")) return marks; // 흐름도 — 그림은 글의 자리를 재는 것이 브라우저마다 다르다
  for (const spot of listSpots(pieces).slice(0, MAX_SPOTS)) {
    if (spot.kind === "gone") {
      const gone = readGone(block, spot);
      if (gone) marks.push(gone);
      continue;
    }
    const lines = joinLines(Array.from(findTextRange(block, spot.start, spot.end)?.getClientRects() ?? []));
    marks.push(...lines.slice(0, MAX_LINES).map((line, order): Mark => ({ kind: "ink", box: line, order })));
  }
  return marks;
}

function buildMark({ kind, box, order, gone }: Mark, origin: DOMRect, docLeft: number): HTMLElement {
  const element = document.createElement("span");
  element.className = `change-${kind}`;
  const left = kind === "bar" ? docLeft - BAR_GAP : box.left;
  Object.assign(element.style, { left: `${left - origin.left}px`, top: `${box.top - origin.top}px`, height: `${box.height}px` });
  if (kind !== "bar") element.style.width = `${box.width}px`;
  if (order > 0) element.style.setProperty("--change-wait", `${order * LINE_DELAY_MS}ms`);
  if (gone) {
    element.textContent = gone.text;
    Object.assign(element.style, { fontSize: `${gone.fontSize}px`, lineHeight: `${box.height}px` });
  }
  element.addEventListener("animationend", ({ animationName, target }) => {
    if (target === element && (animationName === "change-leave" || animationName === "change-collapse")) element.remove();
  });
  return element;
}

/** 블록 하나의 바뀐 곳을 층에 얹는다. 자리를 모두 잰 뒤에 놓는다 — 번갈아 하면 놓을 때마다 배치를 다시 한다 */
export function drawChange(layer: HTMLElement, block: Element, change: BlockChange, isAfterEnd = false): void {
  const room = MAX_MARKS - layer.childElementCount;
  if (room <= 0) return;
  const origin = layer.getBoundingClientRect();
  const docLeft = (block.closest(".md-doc") ?? block).getBoundingClientRect().left;
  layer.append(...readMarks(block, change, isAfterEnd).slice(0, room).map((mark) => buildMark(mark, origin, docLeft)));
}
