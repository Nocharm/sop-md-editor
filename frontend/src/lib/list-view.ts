// 문서 목록을 보던 모습 — 찾기 · 거르기 · 차례와 보고 온 줄. 문서에 다녀와도 그대로이게 이 창에 둔다(설계 §15 S37). 새로 고치면 처음부터.
import type { DocumentSort, StateFilter } from "./documents-model";

export interface ListView {
  query: string;
  state: StateFilter;
  kind: string; // "" = 모든 종류
  isMine: boolean;
  sort: DocumentSort;
}

export interface SeenRow {
  id: number; // 문서
  box: Pick<DOMRect, "top" | "height">; // 누를 때 줄이 보이던 자리 — 굴린 만큼(scrollTop)이 아니라 이것으로 돌아온다: 위의 카드가 접히거나 줄어도 줄은 제자리다
}

export const FIRST_VIEW: ListView = { query: "", state: "all", kind: "", isMine: false, sort: "updated" };

let kept: { owner: string; view: ListView } | null = null;
let seen: SeenRow | null = null;

export function readListView(owner: string): ListView {
  return kept?.owner === owner ? kept.view : FIRST_VIEW; // 다른 사람이 찾던 글은 보이지 않는다
}

export function keepListView(owner: string, view: ListView): void {
  kept = { owner, view };
}

export function keepSeenRow(row: SeenRow): void {
  seen = row;
}

export function readSeenRow(): SeenRow | null {
  return seen;
}

/** 돌아와 표시했다 — 다음에 올 때는 새로 보고 온 줄만 */
export function forgetSeenRow(): void {
  seen = null;
}

export function forgetListView(): void {
  kept = null;
  seen = null;
}
