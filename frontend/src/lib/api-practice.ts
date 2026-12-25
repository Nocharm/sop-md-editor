// 튜토리얼의 연습 문서 — API 호출과 꼴(docs/architecture/practice-api.md). 시작은 늘 새로 만들기다.
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";

export type PracticeRole = "author" | "reviewer";

export interface StartedPractice {
  document_id: number;
  revision_id: number;
}

export function startPractice(role: PracticeRole, lang: DocLang): Promise<StartedPractice> {
  return apiFetch<StartedPractice>("/api/practice", { method: "POST", body: JSON.stringify({ role, lang }) });
}

/** 확정을 막는 것을 서버가 모두 정리한다 — 두 언어의 원문이 바뀌니 판을 다시 열어야 한다 */
export function settlePractice(): Promise<void> {
  return apiFetch<void>("/api/practice/settle", { method: "POST" });
}
