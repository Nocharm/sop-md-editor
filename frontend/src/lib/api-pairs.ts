// 짝 줄 · 짝 행 API 호출과 응답 꼴 — backend app/pairs/router.py(PairLineOut · PairsOut · PairRowOut · PairSideOut · PairIssueOut) 그대로.
// 줄은 0부터, 그 언어의 서버에 저장된 원문 기준(D25 — 친 글이 아니라 저장된 글이라 부르기 전에 자동 저장을 flush한다).
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";
import type { IssueSeverity } from "./api-preview";

/** found가 거짓이면 그 언어에 짝 블록이 없다 — line은 그 블록을 넣을 자리(짝 없음 검사의 줄) */
export interface PairLine {
  line: number;
  found: boolean;
}

/** 한 행의 한 언어 — 그 블록의 첫 줄과 미리보기 HTML(목록 · 인용 · 상자 안이면 감싸개째) */
export interface PairSide {
  line: number;
  html: string;
}

/** 짝 검사 하나 — lang은 그 검사를 낸 쪽, line은 그 언어 원문의 줄 */
export interface PairIssue {
  lang: DocLang;
  code: string;
  severity: IssueSeverity;
  line: number;
  args: Record<string, string | number>;
}

/** 짝 보기 한 행 — 첫 행은 문서 머리(block_id "front-matter"), 그다음 영어 차례. 짝이 없는 쪽은 null */
export interface PairRow {
  block_id: string;
  en: PairSide | null;
  ko: PairSide | null;
  issues: PairIssue[];
}

export interface PairsResult {
  rows: PairRow[];
}

/** 한 언어의 그 줄이 든 블록의 다른 언어 짝 첫 줄(D26). from == to는 422 pair_same_lang, 원문이 하나면 409 pairs_need_two_langs */
export function getPairLine(revisionId: number, from: DocLang, to: DocLang, line: number): Promise<PairLine> {
  const query = new URLSearchParams({ from, to, line: String(line) });
  return apiFetch<PairLine>(`/api/revisions/${revisionId}/pair-line?${query.toString()}`);
}

/** 짝 보기 행(D27) — 원문이 하나면 409 pairs_need_two_langs */
export function getPairs(revisionId: number): Promise<PairsResult> {
  return apiFetch<PairsResult>(`/api/revisions/${revisionId}/pairs`);
}
