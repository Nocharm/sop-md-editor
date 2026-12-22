// 원문 위 의견 표시 — 열린 의견의 글은 옅게, 고른 의견은 진하게(글 자리를 모르면 그 문단 첫 줄에). 보기일 뿐 판정이 아니다.
// 자리는 서버가 저장된 글에서 찾은 것이라 편집기 글이 그 글과 같을 때만 놓고(use-editor-review), 그 뒤 친 글은 표시가 따라 옮겨 간다.
import { EditorSelection, StateEffect, StateField, type ChangeDesc, type Extension, type Range as Placed, type Text } from "@codemirror/state";
import { Decoration, EditorView, type DecorationSet } from "@codemirror/view";

import type { ThreadView } from "./api-review";

const THREAD_ATTRIBUTE = "data-review-thread"; // 칠한 글에 의견 id — 누른 글이 어느 의견인지 읽는다
const REVEAL_MARGIN = 72; // px — 고른 의견을 보이게 굴릴 때 칸 끝에서 띄울 거리(세 줄 남짓 앞뒤 글이 함께 보인다)

/** 의견들을 서버가 준 자리에 새로 놓는다 — 편집기 글이 그 자리를 찾은 글과 같을 때만 보낸다 */
export const placeReviewThreads = StateEffect.define<readonly ThreadView[]>();
/** 진하게 보일 의견의 id, 없으면 null */
export const selectReviewThread = StateEffect.define<number | null>();

interface ReviewSpot {
  id: number;
  isOpen: boolean;
  from: number;
  to: number; // from과 같으면 글 자리를 모른다(낡음 · 서식에 걸림) — 그때 from은 문단 첫 줄 머리
}

interface ReviewMarks {
  spots: readonly ReviewSpot[];
  selectedId: number | null;
  decorations: DecorationSet;
}

const SELECTED_LINE = Decoration.line({ class: "cm-review-line" });

function buildMark(id: number, isSelected: boolean): Decoration {
  return Decoration.mark({ class: isSelected ? "cm-review-selected" : "cm-review-open", attributes: { [THREAD_ATTRIBUTE]: String(id) } });
}

/** 0부터 줄의 머리 — 줄이 글보다 많으면 마지막 줄 */
function findLineHead(doc: Text, line: number): number {
  return doc.line(Math.min(line + 1, doc.lines)).from;
}

function buildSpots(threads: readonly ThreadView[], doc: Text): ReviewSpot[] {
  return threads.flatMap(({ id, state, anchor }) => {
    const isOpen = state === "open";
    if (anchor.source_from !== null && anchor.source_to !== null) {
      // 글 밖의 자리에 칠하면 CodeMirror가 던져 편집 화면이 통째로 내려간다 — 끝으로 당긴다
      return [{ id, isOpen, from: Math.min(anchor.source_from, doc.length), to: Math.min(anchor.source_to, doc.length) }];
    }
    if (anchor.block_line === null) return []; // 문서 전체 의견 · 문단이 없어진 의견
    const head = findLineHead(doc, anchor.block_line);
    return [{ id, isOpen, from: head, to: head }];
  });
}

// 표시 양 끝에 붙여 친 글은 밖에 둔다. 글 자리를 모르는 것은 줄 머리에 친 글의 앞에 남는다(그 줄 안의 글이다)
function mapSpot(spot: ReviewSpot, changes: ChangeDesc): ReviewSpot {
  if (spot.from === spot.to) {
    const head = changes.mapPos(spot.from, -1);
    return { ...spot, from: head, to: head };
  }
  const from = changes.mapPos(spot.from, 1);
  return { ...spot, from, to: Math.max(from, changes.mapPos(spot.to, -1)) };
}

function buildDecorations(spots: readonly ReviewSpot[], selectedId: number | null, doc: Text): DecorationSet {
  const placed: Placed<Decoration>[] = [];
  for (const { id, isOpen, from, to } of spots) {
    const isSelected = id === selectedId;
    if (from < to && (isOpen || isSelected)) placed.push(buildMark(id, isSelected).range(from, to));
    else if (isSelected) placed.push(SELECTED_LINE.range(doc.lineAt(from).from));
  }
  return Decoration.set(placed, true);
}

const reviewMarks = StateField.define<ReviewMarks>({
  create: () => ({ spots: [], selectedId: null, decorations: Decoration.none }),
  update(marks, tr) {
    let { spots, selectedId } = marks;
    if (tr.docChanged && spots.length > 0) spots = spots.map((spot) => mapSpot(spot, tr.changes));
    for (const effect of tr.effects) {
      if (effect.is(placeReviewThreads)) spots = buildSpots(effect.value, tr.newDoc);
      else if (effect.is(selectReviewThread)) selectedId = effect.value;
    }
    if (spots === marks.spots && selectedId === marks.selectedId) return marks;
    return { spots, selectedId, decorations: buildDecorations(spots, selectedId, tr.newDoc) };
  },
  provide: (field) => EditorView.decorations.from(field, (marks) => marks.decorations),
});

// 바탕을 반쯤 비치게 — 고른 글(선택)의 바탕은 글 뒤 층이라, 불투명하면 의견을 단 글을 고를 때 선택이 보이지 않는다
const reviewTheme = EditorView.baseTheme({
  ".cm-review-open": { backgroundColor: "color-mix(in srgb, var(--review-mark) 75%, transparent)" },
  ".cm-review-selected, .cm-review-selected .cm-review-open": { backgroundColor: "color-mix(in srgb, var(--review-mark-strong) 75%, transparent)" },
  ".cm-review-line": {
    backgroundColor: "color-mix(in srgb, var(--review-mark) 75%, transparent)",
    boxShadow: "inset 3px 0 0 var(--review-mark-line)",
  },
});

export function reviewMarksExtension(): Extension {
  return [reviewMarks, reviewTheme];
}

/** 누른 글에 겹친 의견들의 id — 안쪽에 칠한 것부터, 의견을 단 글이 아니면 빈 목록 */
export function readMarkedThreads(target: Element): number[] {
  const ids: number[] = [];
  let mark = target.closest(`[${THREAD_ATTRIBUTE}]`);
  while (mark) {
    ids.push(Number(mark.getAttribute(THREAD_ATTRIBUTE)));
    mark = mark.parentElement?.closest(`[${THREAD_ATTRIBUTE}]`) ?? null;
  }
  return ids;
}

/** 그 의견의 자리가 보이게 굴린다(이미 보이면 그대로, 커서 · 포커스는 두고). 아직 놓지 못한 의견 — 저장 안 된 글이 있는 사이에 읽은 것 — 은 저장된 글의 줄로 어림한다 */
export function revealReviewThread(view: EditorView, { id, anchor }: ThreadView): void {
  const { doc } = view.state;
  const placed = view.state.field(reviewMarks).spots.find((spot) => spot.id === id);
  const head = anchor.block_line === null ? null : findLineHead(doc, anchor.block_line);
  const from = placed?.from ?? head;
  if (from === null) return;
  // 고르기의 머리를 앞 끝에 둔다 — 칸보다 긴 글이면 첫 줄부터 보인다
  const range = EditorSelection.range(placed?.to ?? from, from);
  view.dispatch({ effects: EditorView.scrollIntoView(range, { y: "nearest", yMargin: REVEAL_MARGIN }) });
}
