// 짝 줄 · 짝 행 API 호출과 응답 꼴 — backend app/pairs/router.py(PairLineOut · PairsOut · PairRowOut · PairSideOut · PairIssueOut) 그대로. 행의 AI 칸(해시 · 초안 · 장 · 의심)은 docs/architecture/ai-api.md.
// 줄은 0부터, 그 언어의 서버에 저장된 원문 기준(D25 — 친 글이 아니라 저장된 글이라 부르기 전에 자동 저장을 flush한다).
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";
import type { IssueSeverity } from "./api-preview";
import type { ReviewPerson } from "./api-review";

/** found가 거짓이면 그 언어에 짝 블록이 없다 — line은 그 블록을 넣을 자리(짝 없음 검사의 줄) */
export interface PairLine {
  line: number;
  found: boolean;
}

/** 한 행의 한 언어 — 그 블록의 첫 줄과 미리보기 HTML(목록 · 인용 · 상자 안이면 감싸개째) */
export interface PairSide {
  line: number;
  html: string;
  hash: string; // 그 블록 글의 해시 — 확인 · 버리기에 화면에서 본 것을 함께 보낸다
  is_draft: boolean; // AI가 쓰고 사람이 아직 확인하지 않았다(표지의 .ai-draft)
  can_draft: boolean; // 번역 안 한 블록이고 내가 쓸 수 있다. 빈 칸(null)은 적을 곳이 없어 AiState의 묶음에 그 표지가 있는지로 안다
}

/** 짝 검사 하나 — lang은 그 검사를 낸 쪽, line은 그 언어 원문의 줄 */
export interface PairIssue {
  lang: DocLang;
  code: string;
  severity: Exclude<IssueSeverity, "suspect">; // 의심은 짝 검사가 아니라 행의 suspect 칸
  line: number;
  args: Record<string, string | number>;
}

/** AI가 보기에 두 글의 뜻이 다르다 — 지금 두 글의 해시에 남은 것만 온다(한쪽이라도 바뀌면 저절로 없어진다) */
export interface PairSuspect {
  id: number;
  verdict: "meaning" | "missing";
  en: string; // 다른 낱말, 없으면 ""
  ko: string;
  note_en: string; // 까닭 한 문장 — 글로만 그린다(HTML 아님)
  note_ko: string;
  dismissed_by: ReviewPerson | null; // "문제없음"을 누른 사람 — 닫은 의심도 행에 남아 되돌릴 수 있다
  dismissed_at: string | null; // 닫은 때(ISO, KST)
}

/** 짝 보기 한 행 — 첫 행은 문서 머리(block_id "front-matter"), 그다음 영어 차례. 짝이 없는 쪽은 null */
export interface PairRow {
  block_id: string;
  en: PairSide | null;
  ko: PairSide | null;
  issues: PairIssue[];
  chapter: string | null; // 윗 1단계 제목의 표지 — "이 장 확인"이 이것으로 묶는다
  suspect: PairSuspect | null;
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
