// 사람이 쓴 글을 이 탭의 sessionStorage에 두는 바탕 — 다시 로그인 전 친 원문(kept-text.ts) · 그리던 흐름도(kept-flow.ts) · 보내지 않은 검토 글(unsent-work.ts)이 쓴다.
// 열쇠는 <머리><로그인 아이디>.<판 id>.<언어> — 같은 탭에 다른 사람이 로그인해도 앞사람이 쓴 글을 보지 않게. 사람이 쓴 글이라 로그에는 오류 이름만 남긴다.
import type { DocLang } from "./api-documents";

const OWNER_RE = /^(.+)\.\d+\.(?:en|ko)$/; // 머리를 뗀 열쇠에서 로그인 아이디(점이 들 수 있다)

/** prefix는 점으로 끝난다 */
export function buildOwnedKey(prefix: string, loginId: string, revisionId: number, lang: DocLang): string {
  return `${prefix}${loginId}.${revisionId}.${lang}`;
}

/** 주인이 적히지 않은 열쇠(옛 꼴)는 null */
export function readKeyOwner(prefix: string, key: string): string | null {
  return key.startsWith(prefix) ? (OWNER_RE.exec(key.slice(prefix.length))?.[1] ?? null) : null;
}

function readErrorName(error: unknown): string {
  return error instanceof Error || error instanceof DOMException ? error.name : typeof error;
}

// 저장소를 끈 브라우저는 sessionStorage를 읽기만 해도 던진다
function getStorage(): Storage {
  return window.sessionStorage;
}

/** 남겼으면 true — 저장소가 막혔거나 가득 차면 false */
export function keepInTab(key: string, text: string): boolean {
  try {
    getStorage().setItem(key, text);
    return true;
  } catch (error) {
    console.warn("kept text: could not keep the text in this tab", { error: readErrorName(error) });
    return false;
  }
}

export function readInTab(key: string): string | null {
  try {
    return getStorage().getItem(key);
  } catch (error) {
    console.warn("kept text: could not read this tab's storage", { error: readErrorName(error) });
    return null;
  }
}

export function removeInTab(key: string): void {
  try {
    getStorage().removeItem(key);
  } catch (error) {
    // 지우지 못하면 다음에 열 때 다시 보인다 — 글을 잃지는 않는다
    console.warn("kept text: could not remove the kept text", { error: readErrorName(error) });
  }
}

function listTabKeys(): string[] {
  try {
    return Object.keys(getStorage());
  } catch (error) {
    console.warn("kept text: could not read this tab's storage", { error: readErrorName(error) });
    return [];
  }
}

/** loginId가 둔 것들의 열쇠 — 어느 판 · 언어에든 */
export function listOwnKeys(prefix: string, loginId: string): string[] {
  return listTabKeys().filter((key) => readKeyOwner(prefix, key) === loginId);
}

/** root로 시작하는 것 가운데 loginId의 것만 남긴다 — 주인을 모르는 옛 꼴도 지운다. prefix는 지금 꼴의 머리(root로 시작한다) */
export function removeOthersInTab(root: string, prefix: string, loginId: string): void {
  for (const key of listTabKeys()) if (key.startsWith(root) && readKeyOwner(prefix, key) !== loginId) removeInTab(key);
}
