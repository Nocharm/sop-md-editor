// 다시 로그인하기 전 친 글 — 탭 하나의 sessionStorage에 판 · 언어마다 한 벌. 로그인 뒤 돌아온 편집 화면이 서버 글과 다르면 복사하도록 보인다.
// 편집기에는 넣지 않는다 — 서버 글이 기준이고, 그 사이 남이 고쳤을 수 있다. 사람이 쓴 글이라 로그에는 오류 이름만 남긴다. 보내지 않은 검토 글(unsent-work.ts)도 이 길로 남긴다.
import type { DocLang } from "./api-documents";

const KEY_PREFIX = "smde.keptText";

export function buildKeptTextKey(revisionId: number, lang: DocLang): string {
  return `${KEY_PREFIX}.${revisionId}.${lang}`;
}

function readErrorName(error: unknown): string {
  return error instanceof Error || error instanceof DOMException ? error.name : typeof error;
}

// 저장소를 끈 브라우저는 sessionStorage를 읽기만 해도 던진다
function getStorage(): Storage {
  return window.sessionStorage;
}

/** 이 탭에 남겼으면 true — 저장소가 막혔거나 가득 차면 false */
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

export function listTabKeys(): string[] {
  try {
    return Object.keys(getStorage());
  } catch (error) {
    console.warn("kept text: could not read this tab's storage", { error: readErrorName(error) });
    return [];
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

/** 남기지 못했으면 false — 부르는 쪽이 복사하라고 알리고 떠나지 않는다 */
export function keepText(revisionId: number, lang: DocLang, text: string): boolean {
  return keepInTab(buildKeptTextKey(revisionId, lang), text);
}

export function readKeptText(revisionId: number, lang: DocLang): string | null {
  return readInTab(buildKeptTextKey(revisionId, lang));
}

export function removeKeptText(revisionId: number, lang: DocLang): void {
  removeInTab(buildKeptTextKey(revisionId, lang));
}

/** 보일 남긴 글 — 서버 글과 같으면 이미 서버에 있어 보일 것이 없다 */
export function pickOfferedText(kept: string | null, serverText: string): string | null {
  return kept !== null && kept !== serverText ? kept : null;
}
