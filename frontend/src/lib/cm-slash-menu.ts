// 줄 첫머리 / 메뉴 — 넣기 막대와 같은 항목을 글자로 걸러 고른다. 상자 · ↑↓ Enter Esc는 basicSetup에 든 CodeMirror 자동 완성이 그린다.
// 고르면 "/…"를 지우고 막대와 같은 넣기를 한 거래로(되돌리기 한 번) 한다. 표 · 흐름도 · 그림 · 아이콘 · 링크는 부르는 쪽이 창을 연다.
import { ChangeSet, EditorState, type Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";

import { buildIconUrl } from "@/components/ui/icons";

import { buildInsertion, filterInsertItems, INSERT_ITEMS, readInsertContext, type InsertItem, type InsertKind } from "./insert-model";

/** 사람이 넣기 도우미로 넣은 글 — 저장할 글 · 되돌리기에 든다. "input"이라 줄 끝 표지 옮기기(cm-markers)가 한 줄 넣기를 표지 앞으로 옮긴다 */
export const INSERT_EVENT = "input.insert";

const SLASH_RE = /^( *)\/([^\s/]*)$/; // 줄 머리(앞에는 들여쓰기만) "/" + 거를 글

export interface SlashQuery {
  offset: number; // 줄 안 "/"의 자리
  query: string;
}

export interface SlashMenuOptions {
  readItems: () => readonly InsertItem[]; // 지금 넣을 수 있는 항목(그림은 작성자만)
  readLabel: (item: InsertItem) => string; // 지금 화면 언어의 이름
  onPick: (view: EditorView, item: InsertItem, slash: { from: number; to: number }) => void; // slash는 지울 "/…"
}

export interface InsertOptions {
  level?: number;
  payload?: string;
  at?: number; // 이 자리의 줄에 넣는다 — 없으면 지금 고른 범위
  over?: { from: number; to: number }; // 이 범위를 갈음한다 — 고른 것보다 넓거나 좁게 바꿀 때
  remove?: { from: number; to: number }; // 넣기 전에 지울 글("/…") — 같은 거래에서
}

// @codemirror/autocomplete가 부르는 꼴 가운데 쓰는 칸만 — 그 꾸러미를 따로 들이지 않고 basicSetup의 자동 완성에 languageData로 건넨다
interface SlashContext {
  state: EditorState;
  pos: number;
}

interface SlashOption {
  label: string;
  detail: string;
  type: string; // 그림의 이름 — cm-completionIcon-<이름>에 가면으로 그린다
  apply: (view: EditorView, completion: unknown, from: number, to: number) => void;
}

interface SlashResult {
  from: number;
  to: number;
  options: SlashOption[];
  filter: false; // 거르기 · 차례는 filterInsertItems가 한다(두 언어 이름 · id)
}

/** 커서 앞 줄 글이 "/" + 거를 글이면 그 자리와 글 */
export function readSlashQuery(textBefore: string): SlashQuery | null {
  const found = SLASH_RE.exec(textBefore);
  return found ? { offset: found[1].length, query: found[2] } : null;
}

/** 넣기 하나를 한 거래로 얹는다. 읽기 전용이면 넣지 않고 false — CodeMirror readOnly는 사람의 입력만 막아서 여기서 본다 */
export function dispatchInsertion(view: EditorView, kind: InsertKind, { level, payload, at, over, remove }: InsertOptions = {}): boolean {
  if (view.state.readOnly) return false;
  const removal = ChangeSet.of(remove ? [{ from: remove.from, to: remove.to }] : [], view.state.doc.length);
  const state = removal.empty ? view.state : view.state.update({ changes: removal, filter: false }).state;
  const { from, to } = over ?? (at === undefined ? view.state.selection.main : { from: at, to: at });
  const selection = { from: removal.mapPos(from), to: removal.mapPos(to) };
  const insertion = buildInsertion(kind, { ...readInsertContext(state.doc, selection), level, payload });
  view.dispatch({
    changes: removal.compose(ChangeSet.of(insertion.changes, state.doc.length)),
    selection: { anchor: insertion.selection.anchor },
    userEvent: INSERT_EVENT,
    scrollIntoView: true,
  });
  return true;
}

// 자동 완성의 기본 꼴(파란 바탕 · 기운 글자)이 앱의 메뉴와 따로 논다 — components/ui/menu.tsx와 같은 꼴로
const menuTheme = EditorView.theme({
  ".cm-tooltip.cm-tooltip-autocomplete": { border: "1px solid var(--line-2)", borderRadius: "var(--radius)", backgroundColor: "var(--surface)", boxShadow: "0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)" },
  ".cm-tooltip.cm-tooltip-autocomplete > ul": { minWidth: "15rem", maxHeight: "24rem", padding: "4px", fontFamily: "var(--font-ui)", fontSize: "13px" },
  ".cm-tooltip.cm-tooltip-autocomplete > ul > li": { display: "flex", alignItems: "center", gap: "10px", padding: "5px 8px", borderRadius: "3px", color: "var(--ink)", lineHeight: "1.4" },
  ".cm-tooltip.cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "var(--accent-soft)", color: "var(--accent-soft-ink)" },
  ".cm-completionIcon": { flex: "none", width: "16px", height: "16px", padding: "0", backgroundColor: "var(--ink-3)", opacity: "1" },
  ".cm-completionIcon::after": { display: "none" }, // CodeMirror의 기본 글자 그림
  ...Object.fromEntries(INSERT_ITEMS.map(({ icon }) => [`.cm-completionIcon-${icon}`, { maskImage: buildIconUrl(icon), WebkitMaskImage: buildIconUrl(icon) }])),
  ".cm-completionLabel": { flex: "1" },
  ".cm-completionDetail": { marginLeft: "0", color: "var(--ink-3)", fontFamily: "var(--font-mono)", fontSize: "11px", fontStyle: "normal" },
});

export function slashMenuExtension({ readItems, readLabel, onPick }: SlashMenuOptions): Extension {
  function complete(context: SlashContext): SlashResult | null {
    if (context.state.readOnly) return null;
    const line = context.state.doc.lineAt(context.pos);
    const found = readSlashQuery(line.text.slice(0, context.pos - line.from));
    if (!found) return null;
    const items = filterInsertItems(readItems(), found.query);
    if (items.length === 0) return null;
    return {
      from: line.from + found.offset,
      to: context.pos,
      filter: false,
      options: items.map((item) => ({
        label: readLabel(item),
        detail: `/${item.id}`,
        type: item.icon,
        apply: (view, _completion, from, to) => onPick(view, item, { from, to }),
      })),
    };
  }
  return [EditorState.languageData.of(() => [{ autocomplete: complete }]), menuTheme];
}
