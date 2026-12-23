// 문서 목록 화면의 순수 판정 — 만들기 입력 검증 · 판 이름표 · 찾기 · 사람 이름 표시(서버 판정은 여기서 되풀이하지 않는다).
import type { CreateDocumentInput, Department, DocKind, DocLang, DocumentRow, RevisionState, RevisionSummary, TemplateView } from "./api-documents";
import type { Translate } from "./i18n-messages";

export const MAX_TITLE_LENGTH = 300; // backend CreateDocumentIn.title max_length

export interface NewDocumentForm {
  kind: string;
  lang: DocLang | null; // 기본값 없음(D21) — 만드는 사람이 고른다
  title: string;
  deptCode: string; // "" = 부서 없음
  docNo?: string;
  rev?: string;
}

export type CreateInputError = "kind" | "lang" | "title";

export function buildCreateInput(form: NewDocumentForm): { input: CreateDocumentInput } | { error: CreateInputError } {
  if (!form.kind) return { error: "kind" };
  if (form.lang === null) return { error: "lang" };
  const title = form.title.trim();
  if (title.length < 1 || title.length > MAX_TITLE_LENGTH) return { error: "title" };
  const docNo = form.docNo?.trim();
  return { input: { kind: form.kind, lang: form.lang, title, dept_code: form.deptCode || null, ...(docNo ? { doc_no: docNo } : {}), ...(form.rev ? { rev: form.rev } : {}) } };
}

/** 이름으로 적힌 부서(EQUIS · 직원 행) → 부서 목록의 코드 — 두 언어 어느 이름이든 똑같을 때만. 없으면 빈 글 */
export function findDeptCode(departments: readonly Department[], name: string): string {
  const wanted = name.trim().toLowerCase();
  return wanted === "" ? "" : (departments.find((dept) => [dept.name, dept.name_ko].some((each) => each.trim().toLowerCase() === wanted))?.dept_code ?? "");
}

/** 좁은 칸의 제목 — 끝의 괄호에 든 다른 언어의 이름("목적 (Purpose)")을 뗀다 */
export function dropOtherName(name: string): string {
  return name.trim().replace(/\s*\([^()]*\)$/, "") || name.trim();
}

/** 새 문서에 먼저 골라 둘 종류 — 설정에서 고른 것이 목록에 있으면 그것, 아니면 SOP, 그것도 없으면 첫 종류 */
export function pickStartKind(kinds: readonly DocKind[], preferred: string | null | undefined): string {
  const has = (kind: string | null | undefined) => kinds.some((entry) => entry.kind === kind);
  return [preferred, "SOP"].find(has) ?? kinds[0]?.kind ?? "";
}

/** 새 문서에 먼저 골라 둘 부서의 코드 — 설정에서 고른 것이 아직 있으면 그것, 아니면 내 부서, 그것도 없으면 빈 글 */
export function pickStartDept(departments: readonly Department[], preferred: string | null | undefined, myDepartment: string): string {
  return departments.find((dept) => dept.dept_code === preferred)?.dept_code ?? findDeptCode(departments, myDepartment);
}

/** 화면 언어의 부서 이름 — 그 언어의 이름이 없으면 다른 언어의 것 */
export function pickDepartmentName(department: Pick<Department, "name" | "name_ko"> | undefined, lang: "en" | "ko"): string | null {
  if (!department) return null;
  return (lang === "ko" ? department.name_ko || department.name : department.name || department.name_ko) || null;
}

export interface StartChapter {
  number: string; // 번호 없는 제목(WI의 부분 제목)이면 빈 글
  name: string;
  guide: string;
}

/** 새 문서가 시작할 장들 — 뼈대의 1단계 제목과 그 장의 안내 글. 보여 주기만 한다: 진짜 원문은 서버가 만든다 */
export function listStartChapters(template: TemplateView, lang: DocLang): StartChapter[] {
  const items = template.rules.sections?.items ?? [];
  let count = 0;
  return Array.from((template.skeleton[lang] ?? "").matchAll(/^# (?:\d+\.? )?(.+?)[ \t]*(\{#[^}]*\})?[ \t]*$/gm), ([, name, marker = ""]) => {
    const isNumbered = !marker.includes(".no-number");
    if (isNumbered) count += 1;
    return { number: isNumbered ? String(count) : "", name, guide: items.find((item) => item.names[lang] === name)?.guide?.[lang] ?? "" };
  });
}

export function formatRevisionLabel(rev: Pick<RevisionSummary, "rev">, t: Translate): string {
  return t("revision.label", { rev: rev.rev ?? "-" }); // 상태는 옆의 StatusChip이 보인다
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

/** 내 문서만 — 마지막 판의 어느 언어든 내가 작성자인 것 */
export function filterMyDocuments(rows: readonly DocumentRow[], loginId: string | null): DocumentRow[] {
  return loginId === null ? [...rows] : rows.filter((row) => row.revision.authors.some((author) => author.login_id === loginId));
}

export type StateFilter = "all" | RevisionState;

/** 상태마다의 수 — 다른 거르기를 지난 줄로 센다(누르면 보일 수와 같게) */
export function countByState(rows: readonly DocumentRow[]): Record<StateFilter, number> {
  const counts: Record<StateFilter, number> = { all: rows.length, draft: 0, frozen: 0, published: 0 };
  for (const row of rows) counts[row.revision.state] += 1;
  return counts;
}

export type DocumentSort = "updated" | "number" | "title";

/** 서버가 준 차례(고친 때, 새것부터)가 기본 — 번호는 숫자를 수로 견준다(SOP-2가 SOP-10보다 먼저), 번호 없는 문서는 뒤로 */
export function sortDocuments(rows: readonly DocumentRow[], sort: DocumentSort): DocumentRow[] {
  if (sort === "updated") return [...rows];
  const compare = new Intl.Collator("ko", { numeric: true, sensitivity: "base" }).compare;
  if (sort === "title") return [...rows].sort((a, b) => compare(a.title, b.title));
  return [...rows].sort((a, b) => Number(a.doc_no === null) - Number(b.doc_no === null) || compare(a.doc_no ?? "", b.doc_no ?? ""));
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

/** 목록 · 카드의 짧은 때 — 오늘 · 어제는 시각까지, 올해면 월-일, 그 앞은 온전한 날짜. 온전한 꼴은 툴팁(title)으로 함께 준다. today는 KST의 YYYY-MM-DD */
export function describeListTime(iso: string, today: string, t: Translate): string {
  const [day, time] = formatDateTime(iso).split(" ");
  if (day === today) return t("time.today", { time });
  const yesterday = new Date(Date.parse(`${today}T00:00:00Z`) - 86_400_000).toISOString().slice(0, 10);
  if (day === yesterday) return t("time.yesterday", { time });
  return day.slice(0, 4) === today.slice(0, 4) ? day.slice(5) : day;
}

/** 앞으로 올 때 — 오늘 · 내일은 시각까지, 그 뒤는 월-일과 시각 */
export function describeNextTime(iso: string, today: string, t: Translate): string {
  const [day, time] = formatDateTime(iso).split(" ");
  if (day === today) return t("time.today", { time });
  const tomorrow = new Date(Date.parse(`${today}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
  return day === tomorrow ? t("time.tomorrow", { time }) : `${day.slice(5)} ${time}`;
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
