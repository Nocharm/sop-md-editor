// 목록이 읽어 둔 그 문서의 줄 — 문서 · 편집 화면이 제 답을 기다리는 동안 제목을 먼저 세운다. 목록을 거치지 않고 왔으면 null.
"use client";

import type { DocumentRow } from "./api-documents";
import { readKeptAnswer } from "./kept-answers";
import { useLoginId } from "./signed-in-user";

export const DOCUMENTS_KEY = "documents"; // 목록이 읽는 key — document-list.tsx와 같은 것

export function useKnownDocument(id: number): DocumentRow | null {
  const loginId = useLoginId();
  return readKeptAnswer<DocumentRow[]>(loginId, DOCUMENTS_KEY)?.find((row) => row.id === id) ?? null;
}
