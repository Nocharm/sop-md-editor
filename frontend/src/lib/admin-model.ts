// 관리 화면 모델(순수) — 아이콘 거르기 · 합치기 대상 · 규칙 JSON 읽기 · 종류별 판 묶기.
import type { RuleSetEntry } from "./api-admin";
import type { IconEntry, IconStatus } from "./api-media";

export type IconStatusFilter = IconStatus | "all";

export interface IconFilter {
  q: string;
  status: IconStatusFilter;
}

/** 상태가 맞고, 글(키 · 이름 둘 · 만든 사람)에 찾는 말이 들어 있는 아이콘 */
export function filterIcons(icons: IconEntry[], { q, status }: IconFilter): IconEntry[] {
  const needle = q.trim().toLowerCase();
  return icons.filter((icon) => {
    if (status !== "all" && icon.status !== status) return false;
    if (!needle) return true;
    return [icon.key, icon.name_ko, icon.name_en, icon.created_by].some((text) => text.toLowerCase().includes(needle));
  });
}

/** 합칠 수 있는 대상 — 정식(official)만, 자기는 뺀다. 서버가 같은 것을 다시 본다 */
export function listMergeTargets(icons: IconEntry[], key: string): IconEntry[] {
  return icons.filter((icon) => icon.status === "official" && icon.key !== key);
}

export type ParsedJson = { ok: true; value: Record<string, unknown> } | { ok: false; message: string };

/** 글 상자의 JSON 읽기 — 규칙 · 뼈대는 둘 다 객체여야 한다(뜻은 서버가 본다) */
export function parseRulesJson(text: string): ParsedJson {
  if (!text.trim()) return { ok: false, message: "empty" };
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    return { ok: false, message: error instanceof Error ? error.message : "invalid JSON" };
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) return { ok: false, message: "not an object" };
  return { ok: true, value: value as Record<string, unknown> };
}

export interface RuleSetGroup {
  kind: string;
  versions: RuleSetEntry[]; // 새 판이 앞
}

/** 새 판의 번호 — 서버는 보고 있는 판이 아니라 가장 새 판 + 1로 매긴다(service.py) */
export function getNextVersion(versions: RuleSetEntry[]): number {
  return Math.max(0, ...versions.map((set) => set.version)) + 1;
}

export function groupRuleSetsByKind(sets: RuleSetEntry[]): RuleSetGroup[] {
  const groups = new Map<string, RuleSetEntry[]>();
  for (const set of sets) groups.set(set.kind, [...(groups.get(set.kind) ?? []), set]);
  return [...groups].map(([kind, versions]) => ({ kind, versions: versions.sort((a, b) => b.version - a.version) }));
}
