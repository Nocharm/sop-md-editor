// 닫힌 편집기가 마지막으로 보낸 저장과 짝 보기가 원문에 쓰는 일(초안의 확인 · 버리기 · 만들기) — 판 · 언어마다 그 답이 올 때까지(답이 없으면 보낸 쪽이 정한 때까지). 곧바로 연 화면이 그 앞의 글을 읽으면, 이미 들어간 글을 남긴 글로 보이고 다음 저장이 스스로와 부딪친다.
import type { DocLang } from "./api-documents";
import { LANG_ORDER } from "./lang-switch-model";

let endings = new Map<string, Promise<void>>(); // 보낸 것들의 끝 — 끝난 것을 기다리는 데는 시간이 들지 않아 지우지 않는다

function buildKey(revisionId: number, lang: DocLang): string {
  return `${revisionId}.${lang}`;
}

export function trackLastSave(revisionId: number, lang: DocLang, ended: Promise<void>): void {
  const key = buildKey(revisionId, lang);
  endings.set(key, Promise.all([endings.get(key), ended]).then(() => {}));
}

/** 판이나 원문을 읽기 전에 — 되든 안 되든 답이 온 뒤에 돌아온다. 언어를 주지 않으면 그 판의 모든 원문(문서 번호 · 제목은 원문의 머리 칸에서 온다) */
export async function waitForLastSaves(revisionId: number, langs: readonly DocLang[] = LANG_ORDER): Promise<void> {
  const waited = endings;
  await Promise.all(langs.map((lang) => endings.get(buildKey(revisionId, lang))));
  if (waited !== endings) await new Promise<never>(() => {}); // 시험에서만 — 끝난 시험의 화면이 늦게 깨어나 다음 시험의 가짜 서버에 요청을 보내지 않게
}

/** 답하지 않고 끝난 시험이 다음 시험을 붙들지 않게, 기다리던 것도 다음 시험에서 깨어나지 않게. 시험에서만 부른다 */
export function forgetLastSaves(): void {
  endings = new Map();
}
