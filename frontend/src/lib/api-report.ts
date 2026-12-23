// 점검 보고서 API 호출과 응답 꼴 — backend app/checks/report_schemas.py 그대로(tests/checks/test_report_contract.py가 칸 이름을 대조한다). 막음은 확정이 거절하는 까닭과 같은 것이고, 수와 차례는 서버가 정한다.
// 글 안의 자리(marks)는 그 text 기준 UTF-16이라 브라우저 문자열 색인과 같다. 줄은 0부터.
import { apiFetch } from "./api";
import type { DocLang } from "./api-documents";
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
