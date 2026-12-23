// 점검 보고서와 한 문단 보기 API 호출과 응답 꼴 — backend app/checks/report_schemas.py · app/pairs/schemas.py 그대로(tests/checks/test_report_contract.py가 칸 이름을 대조한다). 막음은 확정이 거절하는 까닭과
// 같은 것이고, 수와 차례와 "맞다 · 다르다"는 서버가 정한다.
// 글 안의 자리(marks)는 그 text 기준 UTF-16이라 브라우저 문자열 색인과 같다. 줄은 0부터.
import { apiFetch } from "./api";
import type { SettleDraftsResult } from "./api-ai";
import type { DocLang } from "./api-documents";
import type { PairRow } from "./api-pairs";
import type { IssueSeverity } from "./api-preview";

export interface RevisionReport {
  made_at: string;
  versions: Partial<Record<DocLang, number>>; // 이 보고서가 본 원문의 version — 그 뒤 저장됐으면 낡은 보고서다
  counts: { block: number; warn: number; suspect: number }; // 묶음들의 count를 더한 것
  pairs: { total: number; both: number } | null; // 어느 언어에든 있는 문단과 두 언어에 다 있는 문단. 한 언어뿐이면 null
  chapters: ReportChapter[]; // 장 모두(0인 것까지), 영어 원문의 차례
  groups: ReportGroup[]; // 코드마다 하나 — 막음, 경고, 의심의 차례이고 그 안에서는 많은 것부터
}

export interface ReportChapter {
  id: string | null; // null은 문서 머리나 첫 장 앞에 선 것을 모은 줄 — 그런 것이 있을 때만 맨 앞에 온다
  number: string; // 문서를 만든 언어에서 센 번호 — 번역하는 동안 다른 언어의 번호는 빠진 조항만큼 당겨져 있다
  names: Partial<Record<DocLang, string>>; // 그 제목이 있는 언어만
  block: number;
  warn: number;
  suspect: number;
}

/** 검사 코드 하나의 묶음 — 문구는 check.<code>에 항목의 args를 끼운 것 */
export interface ReportGroup {
  code: string;
  severity: IssueSeverity;
  count: number; // 항목의 수 — items는 상한에서 잘릴 수 있다
  items: ReportItem[]; // 문서의 차례
}

export interface ReportItem {
  lang: DocLang | null; // 이 항목이 선 원문. 두 언어가 같은 짝에 함께 받은 것(항목은 하나)과 AI 의심은 null
  line: number; // lang의 원문에서, null이면 영어 원문에서
  args: Record<string, string | number>; // lang이 null이면 영어 쪽에서 본 것이다(mine = 영어, other = 한국어)
  block_id: string | null; // 문서 머리의 것(머리 칸 · 문서 번호 · 원본 대조)과 문단 밖의 줄(원시 HTML)은 null
  chapter: string | null; // ReportChapter.id
  place: { number: string; names: Partial<Record<DocLang, string>> }; // 든 조항 — 바로 위 제목(제목이면 제 자신). 첫 제목 앞이면 "" 와 {}
  en: ReportText | null; // 그 문단의 두 언어 글 — 그 언어에 없으면 null
  ko: ReportText | null;
  suspect: { id: number; note_en: string; note_ko: string } | null; // AI 의심만 — id는 setPairCheckDismissed에 보낸다
}

export interface ReportText {
  line: number; // 그 문단의 첫 줄
  text: string; // 보이는 글 한 줄, 300자까지(자른 쪽에 …). 표는 어긋난 칸이 든 줄 — 칸 사이 " | ", 줄 사이 " / "
  marks: [number, number][]; // text 안에서 칠할 곳 — 앞에서부터, 겹치지 않는다
}

/** 저장된 글로 낸다 — 부르기 전에 자동 저장을 flush한다. 로그인한 누구나, 어느 상태의 개정이든, 한 언어뿐이어도 */
export function getReport(revisionId: number): Promise<RevisionReport> {
  return apiFetch<RevisionReport>(`/api/revisions/${revisionId}/report`);
}

/** 글 조각 — 제목 · 문단 · 표의 칸 · 그림의 캡션 · 흐름도의 상자나 화살표 */
export type SegmentKind = "heading" | "text" | "cell" | "caption" | "label";

/** 한 문단을 크게(설계 §15 S17) */
export interface PairDetail {
  row: PairRow; // 짝 보기의 그 행과 같다
  place: ReportItem["place"];
  pieces: Partial<Record<DocLang, PairPiece[] | null>>; // 그 문단이 없는 언어는 칸이 없다. null은 여기서 고칠 수 없는 문단(코드 · 읽지 못한 흐름도 · 굳은 줄바꿈 · 문서 머리)
  facts: PairFact[]; // 숫자 → 단위 → 용어. 숫자와 단위는 어긋난 것이 먼저
}

/** 글만 떼어 온 것 — 조항 번호 · 표의 모양 · 상자 id는 들지 않는다. 굵게 · 아이콘 같은 인라인 표시는 글에 든 채다 */
export interface PairPiece {
  kind: SegmentKind;
  text: string; // 한 줄 — 칸과 상자 안의 줄바꿈은 <br>
  marks: [number, number][]; // 숫자마다, 붙은 단위까지
}

/** 사람이 읽기 전에 앱이 견준 것 — 검사가 아니라 아무것도 막지 않는다. 용어는 이 문서에서 사람이 쓰거나 확인한 짧은 짝뿐이다(여섯까지, 긴 것부터) */
export interface PairFact {
  kind: "number" | "unit" | "term";
  en: string; // 글에 적힌 그대로 — 한쪽에만 남은 것이면 다른 쪽은 ""
  ko: string;
  is_same: boolean;
}

/** texts는 그 언어의 pieces와 같은 차례로 하나씩 — 고치지 않은 조각도 온 그대로 보낸다 */
export interface PiecesInput {
  hash: string; // 화면에서 본 두 글의 해시(row의 두 칸에 있다) — 하나라도 바뀌었으면 쓰지 않고 changed에
  partner_hash: string | null;
  texts: string[];
  confirm: boolean; // 참이면 확인 안 한 AI 초안을 확인까지 한다. 거짓이면 고쳐도 초안으로 남는다
}

/** 404 pair_block_gone(그사이 지워졌다), 409 pairs_need_two_langs. 로그인한 누구나 */
export function getPairDetail(revisionId: number, blockId: string): Promise<PairDetail> {
  return apiFetch<PairDetail>(`/api/revisions/${revisionId}/pairs/${blockId}`);
}

/** 고친 조각을 제자리에 — 답은 초안 확인과 같다. 422 piece_text_invalid {reason}, 409 pieces_changed_shape · revision_not_draft, 403 not_author. 모델을 부르지 않아 AI가 꺼져도 된다 */
export function savePieces(revisionId: number, lang: DocLang, blockId: string, input: PiecesInput): Promise<SettleDraftsResult> {
  return apiFetch<SettleDraftsResult>(`/api/revisions/${revisionId}/sources/${lang}/blocks/${blockId}/pieces`, { method: "PUT", body: JSON.stringify(input) });
}
