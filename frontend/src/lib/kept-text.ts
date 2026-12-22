// 저장하지 못한 원문 — 사람 · 판 · 언어마다. 다시 로그인하러 갈 때와 서버에 없는 글을 둔 채 편집 화면을 떠날 때 남기고, 같은 사람이 돌아온 편집 화면에서 서버 글과 다르면 복사하도록 보인다. 편집기에는 넣지 않는다 — 서버 글이 기준이고, 그 사이 남이 고쳤을 수 있다.
// 여럿일 수 있다: 아직 복사하지 않은 글이 있는데 또 떠나면 함께 둔다(새 글이 앞의 글을 말없이 덮지 않게). 이 모듈이 들고, 새로 고침 · 다시 로그인 뒤에도 남게 이 탭의 sessionStorage에도 둔다(tab-storage.ts).
import type { DocLang } from "./api-documents";
import { LANG_ORDER } from "./lang-switch-model";
import { buildOwnedKey, keepInTab, listOwnKeys, readInTab, readKeyOwner, removeInTab, removeOthersInTab } from "./tab-storage";

const KEY_ROOT = "smde.keptText.";
const KEY_PREFIX = `${KEY_ROOT}1.`; // 남기는 꼴(글 목록)을 바꾸면 번호를 올린다 — 배포 뒤 새로 고친 탭에는 옛 꼴이 남아 있다

type KeptTexts = readonly string[]; // 새것부터
export const NO_KEPT_TEXTS: KeptTexts = [];

const texts = new Map<string, KeptTexts>(); // sessionStorage와 같은 열쇠
const listeners = new Set<() => void>();

export function buildKeptTextKey(loginId: string, revisionId: number, lang: DocLang): string {
  return buildOwnedKey(KEY_PREFIX, loginId, revisionId, lang);
}

function restoreTexts(key: string): KeptTexts {
  const kept = readInTab(key);
  if (kept === null) return NO_KEPT_TEXTS;
  try {
    return JSON.parse(kept) as KeptTexts;
  } catch (error) {
    // 읽을 수 없는 글이 남아 있으면 열 때마다 화면이 깨진다
    console.warn("kept text: what this tab kept could not be read", { error: error instanceof Error ? error.name : typeof error });
    removeInTab(key);
    return NO_KEPT_TEXTS;
  }
}

/** 바뀌지 않았으면 같은 객체 — useSyncExternalStore가 이것으로 다시 그릴지 정한다 */
export function readKeptTexts(key: string): KeptTexts {
  const known = texts.get(key);
  if (known) return known;
  const restored = restoreTexts(key);
  texts.set(key, restored);
  return restored;
}

/** 탭에도 두었으면(새로 고쳐도 남으면) true. 같은 글은 한 번만 둔다 */
export function keepText(key: string, text: string): boolean {
  const next = [text, ...readKeptTexts(key).filter((other) => other !== text)];
  texts.set(key, next);
  const isInTab = keepInTab(key, JSON.stringify(next));
  listeners.forEach((notify) => notify());
  return isInTab;
}

/** 그 글만 지운다 — 함께 남긴 다른 글은 그대로 */
export function forgetText(key: string, text: string): void {
  const next = readKeptTexts(key).filter((other) => other !== text);
  texts.set(key, next);
  if (next.length === 0) removeInTab(key);
  else keepInTab(key, JSON.stringify(next));
  listeners.forEach((notify) => notify());
}

export function subscribeKeptText(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** loginId가 남긴 글이 어느 판 · 언어에든 있는가 — 창을 닫으면 사라진다 */
export function hasKeptText(loginId: string): boolean {
  const isMine = ([key, kept]: [string, KeptTexts]) => kept.length > 0 && readKeyOwner(KEY_PREFIX, key) === loginId; // 탭에 두지 못한 것은 여기에만 있다
  return [...texts].some(isMine) || listOwnKeys(KEY_PREFIX, loginId).length > 0;
}

/** loginId가 이 판에 남긴 글이 있는 언어 — 그 언어의 편집 화면을 열어야 보인다 */
export function listKeptLangs(loginId: string, revisionId: number): DocLang[] {
  return LANG_ORDER.filter((lang) => readKeptTexts(buildKeptTextKey(loginId, revisionId, lang)).length > 0);
}

/** loginId가 이 탭에 로그인했다 — 다른 사람이 친 글을 지운다. 같은 사람이 다시 로그인한 것이면(세션이 끝난 뒤) 그대로 남는다 */
export function forgetOthersText(loginId: string): void {
  removeOthersInTab(KEY_ROOT, KEY_PREFIX, loginId);
  for (const key of [...texts.keys()]) if (readKeyOwner(KEY_PREFIX, key) !== loginId) texts.delete(key);
}

/** 보일 남긴 글 — 서버 글과 같으면 이미 서버에 있어 보일 것이 없다 */
export function listOfferedTexts(kept: KeptTexts, serverText: string): string[] {
  return kept.filter((text) => text !== serverText);
}

/** 새로 고친 것처럼 — 이 모듈이 든 것만 잊는다(탭에 남긴 글은 그대로). 시험에서만 부른다 */
export function forgetKeptTexts(): void {
  texts.clear();
}
