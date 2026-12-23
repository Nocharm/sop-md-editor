// 원문의 문서 안 링크 [5.3.2](#b-…) — 이름표만 링크 색으로 보이고 대괄호와 주소는 숨겨 한 덩어리로 둔다(설계 S13). 올려놓으면 어디로 가는지, Ctrl/Cmd를 누른 채 누르면 그리로, 갈 곳이 없으면 막음 색.
// 이름표는 여느 글처럼 고친다. 숨긴 것의 반쪽만 지워지지 않게 한다 — 남은 "[" 하나가 글자로 드러나고 링크는 끊긴다. 번호뿐인 이름표는 한 글자를 지워도 저장이 번호를 되살리니 링크째 지운다.
// 보기 · 입력 도움일 뿐 판정이 아니다 — 갈 곳이 있는지는 미리보기 답의 블록(link-model.ts)이고, 검사는 backend link_target_missing.
import { syntaxTree } from "@codemirror/language";
import { EditorState, Prec, StateEffect, StateField, type ChangeSpec, type Extension, type Range } from "@codemirror/state";
import { Decoration, EditorView, keymap, ViewPlugin, type DecorationSet, type ViewUpdate } from "@codemirror/view";

import type { LinkTarget } from "./api-preview";
import { dispatchInsertion } from "./cm-slash-menu";
import { serverEditAnnotation } from "./editor-sync";
import type { Translate } from "./i18n-messages";
import { formatLinkMarkdown, NO_PLACES, NUMBER_LABEL_RE, type LinkPlaces } from "./link-model";

const ADDRESS_RE = /^<?#(b-[a-z0-9]{4,12})>?$/; // backend BLOCK_ID_PATTERN

/** 원문의 링크 하나 — [from, labelFrom)은 "[", [labelTo, to)는 "](#b-…)" */
export interface DocLinkSpot {
  from: number;
  labelFrom: number;
  labelTo: number;
  to: number;
  blockId: string;
}

/** 이 범위에 걸친 문서 안 링크, 앞에서부터 — 코드 글 · 울타리 안의 것은 글자다(마크다운 나무가 안다). 이름표가 빈 것은 뺀다: 숨기면 아무것도 남지 않는다 */
export function listDocLinks(state: EditorState, from: number, to: number): DocLinkSpot[] {
  const found: DocLinkSpot[] = [];
  syntaxTree(state).iterate({
    from,
    to,
    enter(ref) {
      if (ref.name !== "Link") return;
      const [open, close] = ref.node.getChildren("LinkMark");
      const url = ref.node.getChild("URL");
      const address = url && ADDRESS_RE.exec(state.sliceDoc(url.from, url.to));
      if (address && open.to < close.from) found.push({ from: ref.from, labelFrom: open.to, labelTo: close.from, to: ref.to, blockId: address[1] });
    },
  });
  return found;
}

/** 갈 수 있는 곳이 새로 왔다(use-doc-links.ts) */
export const setLinkPlaces = StateEffect.define<LinkPlaces>();

const placesField = StateField.define<LinkPlaces>({
  create: () => NO_PLACES,
  update: (places, tr) => tr.effects.reduce((known, effect) => (effect.is(setLinkPlaces) ? effect.value : known), places),
});

export interface DocLinkOptions {
  describe: (places: LinkPlaces, blockId: string) => { title: string; isMissing: boolean }; // 지금 화면 언어로
  onFollow: (view: EditorView, blockId: string) => void;
}

const hidden = Decoration.replace({});

interface LinkDecorations {
  shown: DecorationSet;
  hidden: DecorationSet; // 커서가 건너뛰고 지우기가 통째로 지우는 자리
}

function buildDecorations(view: EditorView, describe: DocLinkOptions["describe"]): LinkDecorations {
  const places = view.state.field(placesField);
  const labels: Range<Decoration>[] = [];
  const covers: Range<Decoration>[] = [];
  let last = -1; // 보이는 구간 둘에 걸친 링크를 두 번 그리지 않게
  for (const { from, to } of view.visibleRanges) {
    for (const link of listDocLinks(view.state, from, to)) {
      if (link.from <= last) continue;
      last = link.from;
      const { title, isMissing } = describe(places, link.blockId);
      labels.push(Decoration.mark({ class: `cm-doc-link${isMissing ? " cm-doc-link-missing" : ""}`, attributes: { title, "data-ref": link.blockId } }).range(link.labelFrom, link.labelTo));
      covers.push(hidden.range(link.from, link.labelFrom), hidden.range(link.labelTo, link.to));
    }
  }
  return { shown: Decoration.set([...labels, ...covers], true), hidden: Decoration.set(covers, true) };
}

function buildLinkPlugin({ describe }: DocLinkOptions) {
  return ViewPlugin.fromClass(
    class {
      decorations: LinkDecorations;

      constructor(view: EditorView) {
        this.decorations = buildDecorations(view, describe);
      }

      update(update: ViewUpdate) {
        const isParsed = syntaxTree(update.startState) !== syntaxTree(update.state); // 긴 원문은 나중에 마저 읽는다
        const isKnown = update.transactions.some((tr) => tr.effects.some((effect) => effect.is(setLinkPlaces)));
        if (update.docChanged || update.viewportChanged || isParsed || isKnown) this.decorations = buildDecorations(update.view, describe);
      }
    },
    {
      decorations: (plugin) => plugin.decorations.shown,
      provide: (plugin) => EditorView.atomicRanges.of((view) => view.plugin(plugin)?.decorations.hidden ?? Decoration.none),
    },
  );
}

/** 한 글자를 지우는 것이 뜻이 없는 이름표 — 번호뿐이면 저장이 되살리고, 하나 남은 글자를 지우면 이름표가 빈다 */
function isWhole(state: EditorState, { labelFrom, labelTo }: DocLinkSpot): boolean {
  const label = state.sliceDoc(labelFrom, labelTo);
  return NUMBER_LABEL_RE.test(label) || Array.from(label).length === 1;
}

// 숨긴 것 바로 곁의 Backspace · Delete — 숨긴 것을 지우는 대신 커서를 그 너머로 옮겨 원래 글쇠(낱말 단위도)가 보이는 글자를 지우게 한다
function handleLinkKey(view: EditorView, event: KeyboardEvent): boolean {
  const isBack = event.key === "Backspace";
  if ((!isBack && event.key !== "Delete") || event.isComposing || view.state.readOnly || (!isBack && event.shiftKey)) return false; // Shift+Delete는 윈도우의 잘라내기
  const { ranges, main } = view.state.selection;
  if (ranges.length !== 1 || !main.empty) return false;
  for (const link of listDocLinks(view.state, main.head, main.head)) {
    if (main.head === (isBack ? link.to : link.from)) {
      if (isWhole(view.state, link)) {
        view.dispatch({ changes: { from: link.from, to: link.to }, userEvent: isBack ? "delete.backward" : "delete.forward", scrollIntoView: true });
        return true;
      }
      view.dispatch({ selection: { anchor: isBack ? link.labelTo : link.labelFrom } });
    } else if (main.head === (isBack ? link.labelFrom : link.labelTo)) {
      view.dispatch({ selection: { anchor: isBack ? link.from : link.to } });
    } else continue;
    return false;
  }
  return false;
}

// 고른 글을 지우거나 갈아 쓸 때 링크의 반쪽만 걸렸으면 나머지 숨긴 것도 함께 — 남은 이름표는 여느 글이 된다. 이름표를 다 지웠으면 링크째. IME 조합 중에는 손대지 않는다(cm-markers와 같은 까닭)
const keepLinksWhole = EditorState.transactionFilter.of((tr) => {
  const isByHand = tr.isUserEvent("input") || tr.isUserEvent("delete");
  if (!tr.docChanged || !isByHand || tr.isUserEvent("input.type.compose") || tr.annotation(serverEditAnnotation)) return tr;
  const left: ChangeSpec[] = [];
  tr.changes.iterChanges((from, to, _fromB, _toB, inserted) => {
    if (from === to) return;
    for (const link of listDocLinks(tr.startState, from, to)) {
      const cutsOpen = from < link.labelFrom && to > link.from;
      const cutsClose = from < link.to && to > link.labelTo;
      const isEmptied = inserted.length === 0 && from <= link.labelFrom && to >= link.labelTo;
      if (!cutsOpen && (cutsClose || isEmptied)) left.push({ from: link.from, to: link.labelFrom });
      if (!cutsClose && (cutsOpen || isEmptied)) left.push({ from: link.labelTo, to: link.to });
    }
  });
  return left.length > 0 ? [tr, { changes: left }] : tr;
});

const linkTheme = EditorView.baseTheme({
  ".cm-doc-link, .cm-doc-link *": { color: "var(--accent-soft-ink)" },
  ".cm-doc-link": { textDecoration: "underline", textDecorationColor: "color-mix(in srgb, currentColor 45%, transparent)", textDecorationThickness: "1px", textUnderlineOffset: "3px" },
  ".cm-doc-link-missing, .cm-doc-link-missing *": { color: "var(--danger-ink)" },
});

export function docLinkExtension(options: DocLinkOptions): Extension {
  const follow = EditorView.domEventHandlers({
    mousedown(event, view) {
      const link = event.target instanceof Element ? event.target.closest<HTMLElement>(".cm-doc-link") : null;
      if (!link || event.button !== 0 || !(event.ctrlKey || event.metaKey)) return false;
      event.preventDefault(); // 두면 CodeMirror가 커서를 하나 더 만든다
      options.onFollow(view, link.dataset.ref ?? "");
      return true;
    },
  });
  // Prec.highest — markdown()의 Backspace보다 먼저. 표지의 글쇠(cm-markers)가 앞이라, 표지 뒤에서 누르면 커서가 글 끝으로 온 다음 여기가 본다
  return [placesField, buildLinkPlugin(options), linkTheme, follow, keepLinksWhole, Prec.highest(keymap.of([{ any: handleLinkKey }]))];
}

/** 커서나 고른 글이 그 안에 있는 링크 — 바로 앞뒤는 밖이다 */
function findLinkAround(state: EditorState, from: number, to: number): DocLinkSpot | null {
  return listDocLinks(state, from, to).find((link) => link.from < from && to < link.to) ?? null;
}

/** 링크를 넣는다 — 고른 글이 있으면 그것이 이름표, 링크 안이면 그 링크가 갈 곳만 바꾼다(번호뿐인 이름표는 새 번호로). 이름표가 될 수 없는 글을 골랐으면 지우지 않고 그 뒤에. 읽기 전용이면 false */
export function insertDocLink(view: EditorView, target: LinkTarget, t: Translate): boolean {
  const { state } = view;
  const { from, to } = state.selection.main;
  const around = findLinkAround(state, from, to);
  const label = around ? state.sliceDoc(around.labelFrom, around.labelTo) : state.sliceDoc(from, to);
  const payload = formatLinkMarkdown(target, around && NUMBER_LABEL_RE.test(label) ? "" : label, t);
  if (payload === null) return dispatchInsertion(view, "link", { payload: formatLinkMarkdown(target, "", t) ?? "", over: { from: to, to } });
  return dispatchInsertion(view, "link", { payload, over: around ?? { from, to } });
}
