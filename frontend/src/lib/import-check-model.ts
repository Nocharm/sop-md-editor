// 확인 목록의 순수 계산 — 보고를 볼 차례로 놓고, 누르면 갈 자리와 블록이 그 뒤 어떻게 됐는지(그대로 · 고쳐짐 · 지워짐)를 정한다.
// 지금 여는 언어는 화면이 가진 미리보기의 블록이 가장 새롭고(저장 안 된 글까지), 다른 언어는 서버가 저장된 원문에서 찾아 준 것을 쓴다.
import type { DocLang } from "./api-documents";
import type { BlockState, ReportItem } from "./api-imports";
import type { BlockInfo } from "./api-preview";
import { buildCheckId } from "./import-checks";

export interface CheckItem {
  id: string; // "봄" 표시의 열쇠
  item: ReportItem;
  place: { lang: DocLang; line: number } | null; // 없으면 누를 곳이 없다 — 문서 전체의 보고이거나 지워진 블록
  state: BlockState | null;
}

/** 꼭 볼 것 → 알림. 같은 단계 안은 서버 차례 그대로 — 표시의 열쇠는 서버가 준 순번이라 놓는 차례와 상관없다 */
export function listCheckItems(report: readonly ReportItem[], lang: DocLang, blocks: readonly BlockInfo[] | null): CheckItem[] {
  const items = report.map((item, index): CheckItem => {
    const id = buildCheckId(item, index);
    if (item.lang === null || item.block_id === null) return { id, item, place: null, state: null };
    if (item.lang === lang && blocks !== null) {
      const block = blocks.find((found) => found.id === item.block_id);
      if (!block) return { id, item, place: null, state: "gone" };
      return { id, item, place: { lang, line: block.line_start }, state: item.block_state === "edited" ? "edited" : "same" };
    }
    const place = item.line === null ? null : { lang: item.lang, line: item.line };
    return { id, item, place, state: item.block_state ?? null };
  });
  return [...items.filter(({ item }) => item.level === "must"), ...items.filter(({ item }) => item.level !== "must")];
}

export interface CheckProgress {
  mustTotal: number;
  mustSeen: number;
  noteCount: number;
}

export function countChecks(items: readonly CheckItem[], seen: ReadonlySet<string>): CheckProgress {
  const must = items.filter(({ item }) => item.level === "must");
  return { mustTotal: must.length, mustSeen: must.filter(({ id }) => seen.has(id)).length, noteCount: items.length - must.length };
}
