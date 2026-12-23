// 문서 목록 화면의 순수 판정 — 만들기 입력 검증 · 판 이름표 · 찾기 · 사람 이름 표시(서버 판정은 여기서 되풀이하지 않는다).
import type { CreateDocumentInput, DocLang, DocumentRow, RevisionSummary } from "./api-documents";
import type { Translate } from "./i18n-messages";

export const MAX_TITLE_LENGTH = 300; // backend CreateDocumentIn.title max_length

export interface NewDocumentForm {
  kind: string;
  lang: DocLang | null; // 기본값 없음(D21) — 만드는 사람이 고른다
  title: string;
  deptCode: string; // "" = 부서 없음
}

export type CreateInputError = "kind" | "lang" | "title";

export function buildCreateInput(form: NewDocumentForm): { input: CreateDocumentInput } | { error: CreateInputError } {
  if (!form.kind) return { error: "kind" };
  if (form.lang === null) return { error: "lang" };
  const title = form.title.trim();
  if (title.length < 1 || title.length > MAX_TITLE_LENGTH) return { error: "title" };
  return { input: { kind: form.kind, lang: form.lang, title, dept_code: form.deptCode || null } };
}

export function formatRevisionLabel(rev: Pick<RevisionSummary, "rev">, t: Translate): string {
  return t("revision.label", { rev: rev.rev ?? "—" }); // 상태는 옆의 StatusChip이 보인다
}

export function filterDocuments(rows: DocumentRow[], query: string): DocumentRow[] {
  const needle = query.trim().toLowerCase();
  if (!needle) return rows;
  return rows.filter((row) => row.title.toLowerCase().includes(needle) || (row.doc_no ?? "").toLowerCase().includes(needle));
}

/** 종류 거르기 — null이면 모두. 화면 편의일 뿐 서버 판정이 아니다 */
export function filterDocumentsByKind(rows: readonly DocumentRow[], kind: string | null): DocumentRow[] {
  return kind === null ? [...rows] : rows.filter((row) => row.kind === kind);
}

// 숫자로만(en-CA는 YYYY-MM-DD) — 화면 언어를 따르면 "오후 2:33"과 저장 상태의 "14:33"이 한 화면에 섞인다
const DATE_TIME = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

/** 때를 적는 꼴 하나 — 2026-12-23 14:33. 서버는 KST로 보내지만 브라우저 시간대와 무관하게 Asia/Seoul로 못박는다 */
export function formatDateTime(iso: string): string {
  return DATE_TIME.format(new Date(iso)).replace(", ", " ");
}

/** 저장 상태의 때 — 오늘(KST)이면 시각만, 다른 날이면 날짜까지 */
export function formatRecentTime(iso: string, today: string): string {
  const text = formatDateTime(iso);
  return text.startsWith(today) ? text.slice(today.length + 1) : text;
}

/** 시각만(24시간) — 저장 상태 "Saved 13:05"처럼 같은 날 안의 표시에 쓴다. 날짜와 같이 Asia/Seoul로 못박는다 */
export function formatTime(iso: string, lang: "en" | "ko"): string {
  return new Intl.DateTimeFormat(lang === "ko" ? "ko-KR" : "en-GB", {
    timeZone: "Asia/Seoul",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(new Date(iso));
}

/** 사람 이름 — 직원 행이 없으면 서버가 이름 칸을 ""로 주므로 로그인 id까지 내려간다 */
export function displayPersonName(person: { korean_name: string; name: string; login_id: string }): string {
  return person.korean_name || person.name || person.login_id;
}

/** 화면 언어를 따르는 이름 — 한국어 화면은 한국어 이름, 영어 화면은 영어 이름을 먼저, 둘 다 비면 로그인 id */
export function displayPersonNameForLang(person: { korean_name: string; name: string; login_id: string }, lang: "en" | "ko"): string {
  const [first, second] = lang === "ko" ? [person.korean_name, person.name] : [person.name, person.korean_name];
  return first || second || person.login_id;
}
