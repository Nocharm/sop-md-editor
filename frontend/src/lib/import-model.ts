// Word 들여오기 화면의 순수 판정 — 올리기 앞 검사 · 보고 차례 · 아이콘 고름 · 만들기 입력 · "수만 복사" 글. 서버 판정(배치 · 검사 · 만들 수 있는지)은 되풀이하지 않는다.
import type { DocLang } from "./api-documents";
import type { CreateImportDocumentInput, HeadName, IconChoice, ImportLayout, ImportView, ReportItem, UnknownIcon } from "./api-imports";
import type { Translate } from "./i18n-messages";

export const MAX_IMPORT_MB = 25; // 계약의 파일 한도 — 서버 import_too_large가 다시 본다
export const MAX_IMPORT_BYTES = MAX_IMPORT_MB * 1024 * 1024;
export const IMPORT_LAYOUTS: readonly ImportLayout[] = ["ko_only", "en_only", "sets_ko_en", "sets_en_ko", "interleaved", "columns"];
export const HEAD_FIELDS = ["doc_no", "title", "rev", "dept"] as const;
export type HeadField = (typeof HEAD_FIELDS)[number];
export const MAX_ICON_KEY_LENGTH = 64; // 입력칸 길이만 — 키 꼴은 서버(icon_key_invalid)가 본다

export type FileProblem = "doc" | "pdf" | "other" | "too_large" | "empty";

/** 올리기 전에 눈에 보이는 잘못만 거른다 — 진짜 docx인지는 서버가 안다(.docx 이름이어도 거절할 수 있다) */
export function checkImportFile(file: Pick<File, "name" | "size">): FileProblem | null {
  const name = file.name.trim().toLowerCase();
  if (name.endsWith(".doc")) return "doc";
  if (name.endsWith(".pdf")) return "pdf";
  if (!name.endsWith(".docx")) return "other";
  if (file.size <= 0) return "empty";
  if (file.size > MAX_IMPORT_BYTES) return "too_large";
  return null;
}

/** 서버 거절과 같은 문구 — rule.import_* */
export function describeFileProblem(problem: FileProblem, t: Translate): string {
  switch (problem) {
    case "doc":
      return t("rule.import_not_docx.doc");
    case "pdf":
      return t("rule.import_not_docx.pdf");
    case "other":
      return t("rule.import_not_docx.other");
    case "too_large":
      return t("rule.import_too_large.file", { max: MAX_IMPORT_MB });
    case "empty":
      return t("rule.import_empty");
  }
}

export type PrintFileProblem = "other" | "too_large";

export const PDF_ACCEPT = ".pdf,application/pdf"; // 고르기 창의 거름일 뿐 — 판정은 서버

/** 출력물 PDF를 올리기 전에 눈에 보이는 잘못만 — 진짜 PDF인지는 서버가 안다(회사 문서 보안이 감싼 파일도 이름은 .pdf다) */
export function checkPrintFile(file: Pick<File, "name" | "size">): PrintFileProblem | null {
  if (!isPdfName(file.name) || file.size <= 0) return "other";
  return file.size > MAX_IMPORT_BYTES ? "too_large" : null;
}

export function isPdfName(name: string): boolean {
  return name.trim().toLowerCase().endsWith(".pdf");
}

/** 서버 거절과 같은 문구 — rule.print_* */
export function describePrintProblem(problem: PrintFileProblem, t: Translate): string {
  return problem === "too_large" ? t("rule.print_too_large", { max: MAX_IMPORT_MB }) : t("rule.print_not_pdf");
}

/** 편집기에 놓은 파일이 Word 파일인가 — 놓은 곳이 이름 · 종류만 알아서 .doc도 이 창으로 보내 까닭을 알린다 */
export function isWordFile(file: Pick<File, "name" | "type">): boolean {
  const name = file.name.trim().toLowerCase();
  return name.endsWith(".docx") || name.endsWith(".doc") || file.type === "application/vnd.openxmlformats-officedocument.wordprocessingml.document" || file.type === "application/msword";
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** 꼭 볼 것이 알림보다 앞 — 같은 단계 안은 서버 차례(문서 차례) 그대로 */
export function sortReport(items: readonly ReportItem[]): ReportItem[] {
  return [...items.filter((item) => item.level === "must"), ...items.filter((item) => item.level !== "must")];
}

export function countReportLevels(items: readonly ReportItem[]): { must: number; note: number } {
  const must = items.filter((item) => item.level === "must").length;
  return { must, note: items.length - must };
}

/** 보고 글 — 모르는 코드는 코드 글자 그대로. {lang}은 그 항목의 언어 이름 */
export function describeReportItem(item: ReportItem, t: Translate): string {
  const key = `import.${item.code}`;
  const text = t(key, { text: item.text, count: item.count, lang: item.lang === null ? "" : t(`imports.lang.${item.lang}`) });
  return text === key ? item.code : text;
}

/** 문구에 {count}가 없고 수가 2 이상이면 수를 따로 보여야 한다 */
export function shouldShowCountBadge(item: ReportItem, t: Translate): boolean {
  if (item.count <= 1) return false;
  const probe = -987654;
  return !t(`import.${item.code}`, { text: "", count: probe }).includes(String(probe));
}

// ---- 아이콘 고르기 ----

export type IconAction = IconChoice["action"];
export const ICON_ACTIONS: readonly IconAction[] = ["link", "new", "image", "drop"];

/** 고르는 중인 것 — key는 link · new일 때만 뜻이 있다 */
export interface IconDraft {
  action: IconAction;
  key: string;
}

/** 사람이 고른 것 가운데 아직 서버에 없는 것 — 만들기가 먼저 보낸다. 고르지 않았거나(키가 빈 잇기) 서버의 고름과 같으면 뺀다 */
export function collectPendingIconChoices(icons: readonly UnknownIcon[], drafts: Readonly<Record<string, IconDraft>>): Record<string, IconChoice> {
  const pending: Record<string, IconChoice> = {};
  for (const icon of icons) {
    const draft = drafts[icon.sha256];
    const choice = draft === undefined ? null : buildIconChoice(draft);
    if (choice !== null && !isSameIconChoice(choice, icon.choice)) pending[icon.sha256] = choice;
  }
  return pending;
}

export function readIconDraft(icon: Pick<UnknownIcon, "choice">): IconDraft {
  const choice = icon.choice;
  if (choice === null) return { action: "link", key: "" };
  return { action: choice.action, key: "key" in choice ? choice.key : "" };
}

/** 서버로 보낼 고름 — link · new는 키가 있어야 한다. 키 꼴은 서버가 본다 */
export function buildIconChoice(draft: IconDraft): IconChoice | null {
  if (draft.action === "image") return { action: "image" };
  if (draft.action === "drop") return { action: "drop" };
  const key = draft.key.trim();
  return key === "" ? null : { action: draft.action, key };
}

export function isSameIconChoice(a: IconChoice | null, b: IconChoice | null): boolean {
  if (a === null || b === null) return a === b;
  return a.action === b.action && ("key" in a ? "key" in b && a.key === b.key : !("key" in b));
}

// ---- 만들기 ----

export interface MetaEdits {
  kind: string | null; // null = 읽은 종류로 짐작한 것
  deptCode: string | null;
  createdLang: DocLang | null;
  isLinked: boolean | null; // 번호 · Rev.를 두 언어가 함께 고치나 — null이면 읽은 값이 같을 때만
  head: Partial<Record<DocLang, Partial<Record<HeadField, string>>>>;
}

export const EMPTY_META_EDITS: MetaEdits = { kind: null, deptCode: null, createdLang: null, isLinked: null, head: {} };

const LINKED_FIELDS: readonly HeadField[] = ["doc_no", "rev"]; // 두 언어가 같은 값을 갖는 칸 — 다르면 짝 검사 막음(pair_front_matter)으로 시작한다

function areLinkedValuesEqual(view: Pick<ImportView, "langs" | "head">, edits: MetaEdits): boolean {
  const [first, ...others] = view.langs;
  if (first === undefined) return true;
  return LINKED_FIELDS.every((field) => others.every((lang) => readHeadValue(view, edits, lang, field) === readHeadValue(view, edits, first, field)));
}

/** 번호 · Rev.를 두 언어가 함께 고치는 중인가 — 고르지 않았으면 지금 두 값이 같을 때 */
export function isHeadLinked(view: Pick<ImportView, "langs" | "head">, edits: MetaEdits): boolean {
  return view.langs.length > 1 && (edits.isLinked ?? areLinkedValuesEqual(view, edits));
}

/** 머리 칸 하나를 고친다 — 번호 · Rev.는 묶여 있으면 모든 언어에 */
export function applyHeadEdit(view: Pick<ImportView, "langs" | "head">, edits: MetaEdits, lang: DocLang, field: HeadField, value: string): MetaEdits {
  const targets = LINKED_FIELDS.includes(field) && isHeadLinked(view, edits) ? view.langs : [lang];
  const head = { ...edits.head };
  for (const target of targets) head[target] = { ...head[target], [field]: value };
  return { ...edits, head };
}

/** 묶기를 켜면 첫 언어의 값으로 맞춘다 — 끄면 그대로 두고 따로 고치게 */
export function setHeadLinked(view: Pick<ImportView, "langs" | "head">, edits: MetaEdits, isLinked: boolean): MetaEdits {
  if (!isLinked) return { ...edits, isLinked: false };
  const [first, ...others] = view.langs;
  const head = { ...edits.head };
  for (const lang of others) {
    for (const field of LINKED_FIELDS) head[lang] = { ...head[lang], [field]: first === undefined ? "" : readHeadValue(view, edits, first, field) };
  }
  return { ...edits, isLinked: true, head };
}

export function readHeadValue(view: Pick<ImportView, "head">, edits: MetaEdits, lang: DocLang, name: HeadName): string {
  const edited = name === "type" ? undefined : edits.head[lang]?.[name as HeadField];
  return edited ?? view.head[lang]?.[name]?.value ?? "";
}

/** 읽은 종류 글("SOP" · "wi")과 같은 문서 종류 — 없으면 "" (사람이 고른다) */
export function guessKind(view: Pick<ImportView, "head" | "langs">, kinds: readonly string[]): string {
  for (const lang of view.langs) {
    const typed = (view.head[lang]?.type.value ?? "").trim().toLowerCase();
    const found = kinds.find((kind) => kind.toLowerCase() === typed);
    if (found) return found;
  }
  return "";
}

/** 읽은 부서 글이 부서 코드나 이름과 같으면 그 부서 — 아니면 "" (부서 없음) */
export function guessDeptCode(view: Pick<ImportView, "head" | "langs">, departments: readonly { dept_code: string; name: string; name_ko: string }[]): string {
  for (const lang of view.langs) {
    const typed = (view.head[lang]?.dept.value ?? "").trim().toLowerCase();
    if (typed === "") continue;
    const found = departments.find((dept) => [dept.dept_code, dept.name, dept.name_ko].some((label) => label.trim().toLowerCase() === typed));
    if (found) return found.dept_code;
  }
  return "";
}

/** 목록에 보일 언어 — 고른 것 → 국문(기본) → 있는 첫 언어 */
export function pickCreatedLang(view: Pick<ImportView, "langs">, choice: DocLang | null): DocLang {
  if (choice !== null && view.langs.includes(choice)) return choice;
  return view.langs.includes("ko") ? "ko" : (view.langs[0] ?? "ko");
}

export type CreateError = "kind" | "title";

/** 입력칸을 만들기 본문으로 — 종류와 제목이 비었는지만 본다(나머지 판정은 서버) */
export function buildCreateBody(
  view: Pick<ImportView, "langs" | "head" | "layout">,
  edits: MetaEdits,
  kind: string,
  deptCode: string,
): { body: CreateImportDocumentInput } | { error: CreateError } {
  if (kind === "") return { error: "kind" };
  const head: CreateImportDocumentInput["head"] = {};
  for (const lang of view.langs) {
    const title = readHeadValue(view, edits, lang, "title").trim();
    if (title === "") return { error: "title" };
    head[lang] = {
      doc_no: readHeadValue(view, edits, lang, "doc_no").trim(),
      title,
      rev: readHeadValue(view, edits, lang, "rev").trim(),
      dept: readHeadValue(view, edits, lang, "dept").trim(),
    };
  }
  // layout은 화면이 본 배치 — 다른 탭에서 바뀌었으면 서버가 409 import_changed로 거절한다
  return { body: { kind, dept_code: deptCode === "" ? null : deptCode, created_lang: pickCreatedLang(view, edits.createdLang), layout: view.layout, head } };
}

// ---- 수만 복사 ----

// 서버가 보내는 고정 이름의 머리 — 그 밖의 이름(파일 이름이 새 낱말로 섞여 온 것까지)은 복사 글에 싣지 않는다. 서버가 세는 머리가 여기 없으면 backend tests/test_invariants.py가 막는다
const COUNT_NAME_PATTERN = /^(block|chars|flow|icon|image|lang|layout|pair|read|report|table)\.[a-z][a-z0-9_]{0,40}$/;
const CODE_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;

function isSafeCountName(name: string): boolean {
  return COUNT_NAME_PATTERN.test(name);
}

/**
 * "수만 복사" 글 — 배치 · 짝 · 표 갈래와 그 밖의 수(counts) · 보고 코드별 수 · 검사 수 · 그림과 아이콘 수 · 시간만.
 * 글 · 파일 이름 · 블록 id · 문서 제목은 싣지 않는다(실문서 정확도를 글 없이 이 저장소로 가져오는 길, D64).
 * 문서로 만든 뒤에는 서버가 검사 · 그림 · 아이콘 목록을 비워 보낸다 — 0으로 적으면 틀린 수라 뺀다(읽을 때의 수는 counts의 image.* · icon.unknown에 남아 있다).
 */
export function buildCountsText(view: ImportView, at: Date): string {
  const lines = ["sop-md-editor word import counts", `at: ${at.toISOString()}`, `state: ${view.state}`, `layout: ${view.layout}`, `layout_pinned: ${view.is_layout_pinned ? "yes" : "no"}`];
  lines.push(`langs: ${view.langs.join(",")}`);
  for (const lang of view.langs) {
    const checks = view.checks[lang];
    if (checks) lines.push(`checks.${lang}: block=${checks.block} warn=${checks.warn}`);
  }
  const byCode = new Map<string, { items: number; total: number }>();
  for (const item of view.report) {
    if (!CODE_PATTERN.test(item.code)) continue;
    const key = `${item.level === "must" ? "must" : "note"}.${item.code}`;
    const found = byCode.get(key) ?? { items: 0, total: 0 };
    found.items += 1;
    found.total += Number.isFinite(item.count) ? item.count : 0;
    byCode.set(key, found);
  }
  for (const key of [...byCode.keys()].sort()) {
    const { items, total } = byCode.get(key) ?? { items: 0, total: 0 };
    lines.push(`report.${key}: items=${items} count=${total}`);
  }
  for (const name of Object.keys(view.counts).sort()) {
    const value = view.counts[name];
    if (isSafeCountName(name) && Number.isFinite(value)) lines.push(`counts.${name}: ${value}`);
  }
  if (view.state === "read") lines.push(`unknown_icons: ${view.icons.length}`, `images: ${view.images.length}`, `images_pending: ${view.images_pending}`);
  return `${lines.join("\n")}\n`;
}

// ---- 미리보기 굴림 ----

/** 보고의 줄에 가장 가까운(그 줄이거나 앞의) data-line 블록 — 줄이 문단 가운데여도 그 블록으로 */
export function findBlockForLine(blocks: readonly { line: number; element: HTMLElement }[], line: number): HTMLElement | null {
  let best: { line: number; element: HTMLElement } | null = null;
  for (const block of blocks) {
    if (block.line <= line && (best === null || block.line >= best.line)) best = block;
  }
  return best?.element ?? blocks[0]?.element ?? null;
}
