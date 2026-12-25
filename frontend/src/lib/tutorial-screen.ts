// 튜토리얼이 화면을 읽는 곳 — 편집기의 글, 켜진 언어, 밝힐 곳의 자리. 화면의 부품은 튜토리얼을 모른다: 여기서 testid와 편집기로만 읽어, 튜토리얼이 없을 때와 같은 화면이다.
import { EditorView } from "@codemirror/view";

import type { DocLang } from "./api-documents";
import { intersect, type Box } from "./tutorial-place";
import type { ScreenFacts, StepScreen, StepTarget } from "./tutorial-scenes";

const BLOCK_MARGIN = 4; // px — 원문의 줄을 밝힐 때 위아래로

export function findEditor(): EditorView | null {
  const element = document.querySelector<HTMLElement>('[data-testid="editor-source"] .cm-editor');
  return element ? EditorView.findFromDOM(element) : null;
}

function readShownLang(): DocLang | null {
  const id = document.querySelector('[data-testid^="lang-tab-"][aria-current="page"]')?.getAttribute("data-testid");
  return id === "lang-tab-ko" ? "ko" : id === "lang-tab-en" ? "en" : null;
}

export function readFacts(screen: StepScreen | null, clicked: ReadonlySet<Element>): ScreenFacts {
  const editor = screen === "source" ? findEditor() : null;
  return {
    screen,
    lang: readShownLang(),
    isReady: screen === "source" ? editor !== null : screen === "review" ? document.querySelector('[data-testid="review-doc"] [data-block-id]') !== null : screen !== null,
    source: editor?.state.doc.toString() ?? "",
    cards: document.querySelectorAll("[data-thread-id]").length,
    isSaved: document.querySelector('[data-testid="editor-save-status"][data-state="idle"]') !== null,
    has: (selector) => document.querySelector(selector) !== null,
    wasClicked: (selector) => [...clicked].some((element) => element.closest(selector) !== null),
  };
}

/** 표지가 달린 글의 끝(표지 앞) — 없으면 null */
export function findBlockEnd(source: string, blockId: string): number | null {
  const marker = source.indexOf(`{#${blockId}`);
  return marker === -1 ? null : source.slice(0, marker).trimEnd().length;
}

/** 원문의 그 글을 칸 가운데로 — 커서까지 두면 바로 이어서 칠 수 있다 */
export function showBlock(view: EditorView, blockId: string, { hasCursor, hasSpace }: { hasCursor: boolean; hasSpace: boolean }): void {
  const at = findBlockEnd(view.state.doc.toString(), blockId);
  if (at === null) return;
  const space = hasSpace ? " " : "";
  view.dispatch({
    ...(space ? { changes: { from: at, insert: space } } : {}),
    ...(hasCursor ? { selection: { anchor: at + space.length } } : {}),
    effects: EditorView.scrollIntoView(at, { y: "center" }),
  });
  if (hasCursor) view.focus();
}

const toBox = ({ left, top, width, height }: DOMRect): Box => ({ left, top, width, height });

/** 굴리는 칸에 잘린 만큼은 뺀 자리 — 다 잘렸으면 null */
function clipToScrollers(element: Element, box: Box): Box | null {
  let shown: Box | null = intersect(box, { left: 0, top: 0, width: window.innerWidth, height: window.innerHeight });
  for (let parent = element.parentElement; parent && shown; parent = parent.parentElement) {
    if (getComputedStyle(parent).overflowY !== "visible") shown = intersect(shown, toBox(parent.getBoundingClientRect()));
  }
  return shown;
}

function readLineBox(view: EditorView, pos: number): Box | null {
  const line = view.lineBlockAt(pos);
  const content = view.contentDOM.getBoundingClientRect();
  return clipToScrollers(view.contentDOM, { left: content.left, top: line.top + view.documentTop - BLOCK_MARGIN, width: content.width, height: line.height + BLOCK_MARGIN * 2 });
}

/** 밝힐 자리 — 화면에 없거나 가려졌으면 null */
export function findTarget(target: StepTarget): { box: Box; element: Element | null } | null {
  if ("css" in target) {
    const element = [...document.querySelectorAll(target.css)].find((each) => each.getClientRects().length > 0);
    const box = element && clipToScrollers(element, toBox(element.getBoundingClientRect()));
    return element && box ? { box, element } : null;
  }
  const view = findEditor();
  if (!view) return null;
  const pos = "caret" in target ? view.state.selection.main.head : findBlockEnd(view.state.doc.toString(), target.block);
  const box = pos === null ? null : readLineBox(view, pos);
  return box && { box, element: null };
}

/** 굴리는 칸 밖에 있는 것을 보이게 — 단계를 열 때 한 번 */
export function revealTargets(targets: readonly StepTarget[]): void {
  for (const target of targets) {
    if (!("css" in target)) continue;
    const element = document.querySelector(target.css);
    if (!element) continue;
    element.scrollIntoView({ block: "nearest" });
    return;
  }
}

/** 카드를 그릴 곳 — 창(dialog)이 열려 있으면 그 안이다: 밖은 inert라 눌리지 않는다 */
export function findHost(): Element {
  return [...document.querySelectorAll("dialog[open]")].at(-1) ?? document.body;
}
