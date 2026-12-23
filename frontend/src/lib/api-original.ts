// 원래 Word와 그 출력물 API — 보기용 사본 · 블록마다의 문단 번호 · 원래 파일 · 출력물 PDF. 꼴은 docs/architecture/word-import-api.md 그대로(backend app/imports/router.py).
// 대외비 원문이라 모두 브라우저 캐시에 남기지 않는다 — 서버도 no-store로 답하지만 보내는 쪽에서도 막는다.
import { apiFetch, apiFetchBlob } from "./api";
import type { DocLang, PrintFile } from "./api-documents";
import type { OriginalMarks } from "./original-model";

const NO_STORE: RequestInit = { cache: "no-store" };

/** 보기용 사본 docx — 부를 때마다 서버가 격리 자식에서 만든다(몇 초). isPlain은 그리다 멈춘 문서의 둘째 길(수식은 글로, 스타일 없이) */
export async function fetchOriginalView(importId: number, { isPlain = false } = {}): Promise<Blob> {
  return (await apiFetchBlob(`/api/imports/${importId}/view${isPlain ? "?plain=true" : ""}`, NO_STORE)).blob;
}

/** 블록 표지 → 보기용 사본의 문단 번호. 들여오지 않은 언어면 비어 있다 */
export async function fetchOriginalMarks(importId: number, lang: DocLang): Promise<Record<string, number>> {
  return (await apiFetch<{ marks: Record<string, number> }>(`/api/imports/${importId}/marks?lang=${lang}`, NO_STORE)).marks;
}

/** 두 언어의 표를 함께 — 번역은 표지가 같아 다른 언어의 자리로도 찾는다 */
export async function fetchAllMarks(importId: number): Promise<OriginalMarks> {
  const [en, ko] = await Promise.all([fetchOriginalMarks(importId, "en"), fetchOriginalMarks(importId, "ko")]);
  return { en, ko };
}

/** 이 판에 넣은 원래 Word와 출력물을 모두 지운다(갈음된 것까지) — 되돌릴 수 없다. 보고 · Word의 이름은 남는다 */
export function deleteOriginalFile(importId: number): Promise<void> {
  return apiFetch<void>(`/api/imports/${importId}/file`, { method: "DELETE" });
}

export function fetchOriginalFile(importId: number): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(`/api/imports/${importId}/file`, NO_STORE);
}

/** 출력물 PDF의 바이트 — 만들기 전의 들여오기는 올린 사람만 */
export async function fetchPrint(importId: number): Promise<Blob> {
  return (await apiFetchBlob(`/api/imports/${importId}/print`, NO_STORE)).blob;
}

/** 출력물을 올린다(앞의 것은 갈음) — 이름은 머리로 보낸다: 주소에 실으면 서버의 접속 로그에 남는다 */
export function putPrint(importId: number, name: string, bytes: ArrayBuffer, signal?: AbortSignal): Promise<PrintFile> {
  const headers = { "Content-Type": "application/pdf", "X-File-Name": encodeURIComponent(name) };
  return apiFetch<PrintFile>(`/api/imports/${importId}/print`, { method: "PUT", body: bytes, headers, signal });
}

export function deletePrint(importId: number): Promise<void> {
  return apiFetch<void>(`/api/imports/${importId}/print`, { method: "DELETE" });
}
