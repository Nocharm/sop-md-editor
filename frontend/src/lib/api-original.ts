// 원래 Word API — 보기용 사본 · 블록마다의 문단 번호 · 원래 파일. 꼴은 docs/architecture/word-import-api.md 그대로(backend app/imports/router.py).
// 대외비 원문이라 셋 다 브라우저 캐시에 남기지 않는다 — 서버도 no-store로 답하지만 보내는 쪽에서도 막는다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang } from "./api-documents";

const NO_STORE: RequestInit = { cache: "no-store" };

/** 보기용 사본 docx — 부를 때마다 서버가 격리 자식에서 만든다(몇 초). isPlain은 그리다 멈춘 문서의 둘째 길(수식은 글로, 스타일 없이) */
export async function fetchOriginalView(importId: number, { isPlain = false } = {}): Promise<Blob> {
  return (await apiFetchBlob(`/api/imports/${importId}/view${isPlain ? "?plain=true" : ""}`, NO_STORE)).blob;
}

/** 블록 표지 → 보기용 사본의 문단 번호. 들여오지 않은 언어면 비어 있다 */
export async function fetchOriginalMarks(importId: number, lang: DocLang): Promise<Record<string, number>> {
  return (await apiFetch<{ marks: Record<string, number> }>(`/api/imports/${importId}/marks?lang=${lang}`, NO_STORE)).marks;
}

/** 이 판에 넣은 원래 Word를 모두 지운다(갈음된 것까지) — 되돌릴 수 없다. 보고 · 이름은 남는다 */
export function deleteOriginalFile(importId: number): Promise<void> {
  return apiFetch<void>(`/api/imports/${importId}/file`, { method: "DELETE" });
}

export function fetchOriginalFile(importId: number): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(`/api/imports/${importId}/file`, NO_STORE);
}
