// 그리던 흐름도 — 탭 하나의 sessionStorage에 사람 · 판 · 언어마다 한 벌(tab-storage.ts). 그리기 창이 고칠 때마다 남기고, 적용했거나 버리면 지운다 — 로그인이 끝나거나 새로 고쳐도 이어서 그리게.
// 어느 흐름도였는지는 블록 표지로, 표지가 아직 없으면 그리기를 시작한 때의 글로 안다. 표지는 같은데 글이 다르면 그사이 원문이 바뀐 것이다 — 창이 알리고, 덮기 전에 묻는다.
import type { DocLang } from "./api-documents";
import type { FlowGraph } from "./api-flowchart";
import { buildOwnedKey, keepInTab, listOwnKeys, readInTab, removeInTab, removeOthersInTab } from "./tab-storage";

const KEY_ROOT = "smde.keptFlow.";
const KEY_PREFIX = `${KEY_ROOT}2.`; // 남기는 꼴(KeptFlow)을 바꾸면 번호를 올린다 — 배포 뒤 새로 고친 탭에는 옛 꼴이 남아 있다

/** 그리기를 시작한 흐름도 — 새 흐름도면 둘 다 null */
export interface FlowOrigin {
  id: string | null; // 블록 표지 — 아직 저장되지 않은 흐름도는 null
  markdown: string | null; // 그때의 블록 글
}

export interface KeptFlow {
  origin: FlowOrigin;
  graph: FlowGraph;
}

const listeners = new Set<() => void>();

export function buildKeptFlowKey(loginId: string, revisionId: number, lang: DocLang): string {
  return buildOwnedKey(KEY_PREFIX, loginId, revisionId, lang);
}

export function readKeptFlows(key: string): KeptFlow[] {
  const text = readInTab(key);
  if (text === null) return [];
  try {
    return JSON.parse(text) as KeptFlow[];
  } catch (error) {
    // 읽을 수 없는 글이 남아 있으면 열 때마다 화면이 깨진다
    console.warn("kept flowchart: what this tab kept could not be read", { error: error instanceof Error ? error.name : typeof error });
    removeInTab(key);
    return [];
  }
}

function listOthers(key: string, { id, markdown }: FlowOrigin): KeptFlow[] {
  return readKeptFlows(key).filter(({ origin }) => origin.id !== id || origin.markdown !== markdown);
}

/** 같은 흐름도에 그리던 것이 있으면 갈아 끼운다. 남기지 못했으면 false */
export function keepFlow(key: string, flow: KeptFlow): boolean {
  const isInTab = keepInTab(key, JSON.stringify([...listOthers(key, flow.origin), flow]));
  listeners.forEach((notify) => notify());
  return isInTab;
}

export function dropFlow(key: string, origin: FlowOrigin): void {
  const others = listOthers(key, origin);
  if (others.length === 0) removeInTab(key);
  else keepInTab(key, JSON.stringify(others));
  listeners.forEach((notify) => notify());
}

export function subscribeKeptFlows(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** loginId가 그리던 흐름도가 어느 판 · 언어에든 있는가 — 창을 닫으면 사라진다 */
export function hasKeptFlow(loginId: string): boolean {
  return listOwnKeys(KEY_PREFIX, loginId).length > 0;
}

function isFrom({ origin }: KeptFlow, { id, markdown }: FlowOrigin): boolean {
  return origin.id !== null ? origin.id === id : origin.markdown === markdown;
}

/** 원문의 이 흐름도에 그리던 것 */
export function findKeptFlow(flows: readonly KeptFlow[], source: FlowOrigin): KeptFlow | null {
  return flows.find((flow) => isFrom(flow, source)) ?? null;
}

/** 원문에 없는 것 — 새로 그리던 것이 먼저, 없으면 고치던 흐름도가 원문에서 사라진 것. 새 흐름도를 넣을 때 내놓는다 */
export function findLooseFlow(flows: readonly KeptFlow[], { ids, text }: { ids: readonly (string | null)[]; text: string }): KeptFlow | null {
  const isInSource = ({ origin: { id, markdown } }: KeptFlow) => (id !== null ? ids.includes(id) : markdown !== null && text.includes(markdown));
  return flows.find(({ origin }) => origin.markdown === null) ?? flows.find((flow) => !isInSource(flow)) ?? null;
}

/** 그리던 것을 지금 여는 흐름도(새 흐름도면 null)에 이어 그리면 — changed: 그사이 원문의 글이 바뀌었다 · gone: 고치던 흐름도가 원문에 없다 */
export type KeptRelation = "same" | "changed" | "gone";

export function compareKept({ origin }: KeptFlow, source: Pick<FlowOrigin, "markdown"> | null): KeptRelation {
  if (source === null) return origin.markdown === null ? "same" : "gone";
  return origin.markdown === source.markdown ? "same" : "changed";
}

/** loginId가 이 탭에 로그인했다 — 다른 사람이 그리던 것을 지운다. 같은 사람이 다시 로그인한 것이면(세션이 끝난 뒤) 그대로 남는다 */
export function forgetOthersFlows(loginId: string): void {
  removeOthersInTab(KEY_ROOT, KEY_PREFIX, loginId);
}
