// 이 문서 번호를 이미 쓰는 문서를 치는 동안 찾는다(설계 S20) — 이 앱의 DB만 보니 EQUIS에 묻는 일이 아니다. 판정은 서버(GET /api/documents/by-number).
"use client";

import { getDocumentByNumber, type DocumentRow } from "./api-documents";
import { useApiResource } from "./use-api-resource";
import { useSettledValue } from "./use-settled-value";

const SETTLE_MS = 300;
const MIN_LENGTH = 3; // 이보다 짧으면 아직 치는 중이다

export function useNumberOwner(docNo: string): DocumentRow | null {
  const typed = docNo.trim();
  const settled = useSettledValue(typed, SETTLE_MS);
  const asked = settled.length >= MIN_LENGTH ? settled : "";
  const owner = useApiResource(`number-owner-${asked}`, async () => (asked ? getDocumentByNumber(asked) : null));
  return typed === asked ? owner.data : null; // 읽지 못했으면 모르는 것 — 만들기가 서버에서 다시 막힌다
}
