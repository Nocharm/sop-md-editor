// 비교 화면의 순수 판단 — 같은 블록 접기 · 낱말을 쪽별로 가르기 · 비교 주소. 블록 비교 자체는 서버(app/documents/compare.py)가 한다.
import type { DocLang, RevisionDetail } from "./api-documents";
import type { BlockDiff, Word } from "./api-revisions";
import { MESSAGES, type Translate } from "./i18n-messages";

export type FoldedRun = { folded: number };
export type GroupedBlock = BlockDiff | FoldedRun;

export function isFolded(item: GroupedBlock): item is FoldedRun {
  return "folded" in item;
}

/** 같은 블록이 이어지면 앞뒤 keep개만 남기고 가운데를 {folded: 개수}로 접는다. 접어 봐야 줄어들지 않는 짧은 줄은 그대로 둔다 */
export function groupUnchanged(blocks: readonly BlockDiff[], keep = 1): GroupedBlock[] {
  const grouped: GroupedBlock[] = [];
  let index = 0;
  while (index < blocks.length) {
    if (blocks[index].status !== "same") {
      grouped.push(blocks[index]);
      index += 1;
      continue;
    }
    let end = index;
    while (end < blocks.length && blocks[end].status === "same") end += 1;
    const run = blocks.slice(index, end);
    if (run.length > keep * 2) {
      grouped.push(...run.slice(0, keep), { folded: run.length - keep * 2 }, ...run.slice(run.length - keep));
    } else {
      grouped.push(...run);
    }
    index = end;
  }
  return grouped;
}

/** 접힌 뒤 목록의 항목마다 원래 목록에서 첫 블록의 자리(접힌 덩어리를 펴려면 이 자리부터 folded개) */
export function locateGroups(grouped: readonly GroupedBlock[]): { item: GroupedBlock; start: number }[] {
  let start = 0;
  return grouped.map((item) => {
    const entry = { item, start };
    start += isFolded(item) ? item.folded : 1;
    return entry;
  });
}

/** 옛 쪽은 같은 낱말 + 지운 낱말, 새 쪽은 같은 낱말 + 더한 낱말 */
export function pickWordsForSide(words: readonly Word[], side: "old" | "new"): Word[] {
  const skipped = side === "old" ? "add" : "del";
  return words.filter(([op]) => op !== skipped);
}

export function buildCompareHref(documentId: number, lang: DocLang, oldRef: string, newRef: string): string {
  return `/documents/${documentId}/compare?lang=${lang}&old=${oldRef}&new=${newRef}`;
}

/** 바로 앞 판과의 비교 — 두 판에 다 있는 언어 가운데 바라는 것을 먼저. 앞 판이 없거나 겹치는 언어가 없으면 null */
export function buildPreviousCompareHref(revision: Pick<RevisionDetail, "id" | "document" | "sources" | "previous">, wanted: DocLang): string | null {
  const { previous } = revision;
  if (!previous) return null;
  const shared = revision.sources.map(({ lang }) => lang).filter((lang) => previous.langs.includes(lang));
  const lang = shared.find((each) => each === wanted) ?? shared.at(0);
  return lang === undefined ? null : buildCompareHref(revision.document.id, lang, `rev-${previous.id}`, `rev-${revision.id}`);
}

/** 문서 정보 블록인가 — 본문의 블록은 "---" 다음 줄로 이어지지 않는다 */
export function isFrontMatter({ old_source: before, new_source: after }: Pick<BlockDiff, "old_source" | "new_source">): boolean {
  return (after ?? before ?? "").startsWith("---\n");
}

/** 문서 정보의 칸 이름(doc_no …)을 화면 말로 — 줄 첫머리의 것만, 모르는 이름은 그대로 */
export function nameFieldKeys(text: string, t: Translate): string {
  return text.replace(/^(\w+)(?=:)/gm, (key) => (`front-matter.${key}` in MESSAGES.en ? t(`front-matter.${key}`) : key));
}
