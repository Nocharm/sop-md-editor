// 문서 안 링크의 모양(순수, 설계 S13) — 고르는 창의 거르기 · 원문에 쓸 글 · 어디로 가는지 부르는 말. 갈 수 있는 곳과 번호는 미리보기 답(targets · blocks)에서 오고 여기서 세지 않는다.
import type { IconName } from "@/components/ui/icons";

import type { LinkTarget, PreviewOut } from "./api-preview";
import type { Translate } from "./i18n-messages";

/** 링크가 갈 수 있는 곳 — 보인 미리보기의 것. 답이 오기 전에는 ids가 null이라 "없는 곳"이라고 말하지 않는다 */
export interface LinkPlaces {
  targets: readonly LinkTarget[];
  ids: ReadonlySet<string> | null; // 표지가 있는 블록 모두 — 보통 문단은 고를 수는 없어도 있는 곳이다
}

export const NO_PLACES: LinkPlaces = { targets: [], ids: null };

export function buildLinkPlaces(preview: Pick<PreviewOut, "targets" | "blocks"> | null): LinkPlaces {
  if (!preview) return NO_PLACES;
  return { targets: preview.targets, ids: new Set(preview.blocks.flatMap(({ id }) => id ?? [])) };
}

export const TARGET_ICONS: Readonly<Record<LinkTarget["kind"], IconName>> = { heading: "heading", step: "list-numbered", table: "table", figure: "image", flowchart: "flowchart" };

/** 가는 곳을 부르는 말 — "5.3.2 세척액 순환", 이름이 없으면 그 종류로 */
export function describeTarget({ label, text, kind }: LinkTarget, t: Translate): string {
  return `${label} ${text}`.trim() || t(`doc-link.kind.${kind}`);
}

export function describePlace({ targets, ids }: LinkPlaces, blockId: string, t: Translate): { text: string; isMissing: boolean } {
  const target = targets.find(({ id }) => id === blockId);
  if (target) return { text: describeTarget(target, t), isMissing: false };
  const isMissing = ids !== null && !ids.has(blockId);
  return { text: t(isMissing ? "doc-link.missing" : "doc-link.paragraph"), isMissing };
}

/** 친 말이 모두 맞는 곳 — 번호의 앞부분이거나 글에 든 말. 친 번호와 똑같은 것, 그 번호로 시작하는 것, 글에만 든 것의 차례이고 그 안에서는 문서 차례 */
export function filterLinkTargets(targets: readonly LinkTarget[], query: string): LinkTarget[] {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return [...targets];
  const isNumbered = (word: string, { label }: LinkTarget) => label !== "" && label.startsWith(word);
  const found = targets.filter((target) => words.every((word) => isNumbered(word, target) || target.text.toLowerCase().includes(word)));
  const rank = (target: LinkTarget) => (words.includes(target.label) ? 0 : words.some((word) => isNumbered(word, target)) ? 1 : 2);
  return found.map((target) => ({ target, at: rank(target) })).sort((a, b) => a.at - b.at).map(({ target }) => target);
}

const MAX_LABEL_CHARS = 40; // 번호가 없는 곳의 이름표 — 문장 한가운데에 서는 글이라 짧게
const MARKUP_RE = /[\\[\]*_`<~|]/g; // 이름표에서 문법으로 읽히는 글자(칸을 가르는 |까지)
const BREAKS_LABEL_RE = /[[\]\n]/; // 이것이 든 글은 이름표가 되지 못한다 — 링크가 깨지거나 두 문단에 걸친다
export const NUMBER_LABEL_RE = /^\d+(?:\.\d+)*$/; // 번호뿐인 이름표 — 저장이 늘 가리킨 곳의 번호로 맞춘다

function buildLabel(target: LinkTarget, t: Translate): string {
  if (target.label !== "") return target.label;
  const text = Array.from(describeTarget(target, t));
  const cut = text.length > MAX_LABEL_CHARS ? `${text.slice(0, MAX_LABEL_CHARS).join("").trimEnd()}…` : text.join("");
  return cut.replace(MARKUP_RE, (char) => `\\${char}`);
}

/** 원문에 넣을 링크 — picked(고른 글)가 있으면 그것이 이름표다. 앞뒤 빈칸은 링크 밖에 남긴다. 이름표로 쓸 수 없는 글이면 null */
export function formatLinkMarkdown(target: LinkTarget, picked: string, t: Translate): string | null {
  const text = picked.trim();
  if (text === "") return `${picked}[${buildLabel(target, t)}](#${target.id})`;
  if (BREAKS_LABEL_RE.test(text)) return null;
  const at = picked.indexOf(text);
  return `${picked.slice(0, at)}[${text}](#${target.id})${picked.slice(at + text.length)}`;
}
