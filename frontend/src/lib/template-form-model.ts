// 템플릿 양식의 순수 규칙 — 규칙 JSON · 뼈대 글 ↔ 양식(장마다 이름 둘 · 꼭 있어야 함 · 안내 글, 확정할 때 있어야 하는 정보), 파일로 내보내고 읽기. 뜻이 맞는지는 서버가 본다(422 rules_invalid).
// 뼈대는 장 이름의 제목과 그 아래 글이다 — 양식에서 장을 옮기거나 이름을 바꾸면 그 장의 글이 함께 간다. 양식이 모르는 칸(심각도 · 번호 규칙 등)은 읽은 그대로 돌려준다.
export const TEMPLATE_LANGS = ["ko", "en"] as const;
export type TemplateLang = (typeof TEMPLATE_LANGS)[number];
type LangText = Record<TemplateLang, string>;

/** 번호 목록에 붙는 번호 — 조항 번호를 잇거나(4.1.1, 4.1.2) 목록마다 1부터. backend rules.py numbering.steps, 없으면 clause */
export const STEP_NUMBERS = ["clause", "plain"] as const;
export type StepNumbers = (typeof STEP_NUMBERS)[number];

/** 확정할 때 있어야 하는지 고르는 문서 정보 — 원문 머리의 칸 이름 그대로 */
export const FRONT_FIELDS = ["doc_no", "title", "rev", "dept"] as const;
export const MAX_GUIDE_CHARS = 200; // backend rules.py MAX_GUIDE_CHARS

export interface ChapterForm {
  id: number; // 화면에서만 쓰는 이름표 — 이름을 비워도, 자리를 옮겨도 같은 장이다
  key: string; // 규칙의 열쇠 — 새 장이면 빈 글이고 저장할 때 정한다
  names: LangText;
  required: boolean;
  guide: LangText;
  start: Record<TemplateLang, string | null>; // 새 문서에서 이 장 아래에 놓일 글. null이면 새 문서에 이 장이 없다
  rest: Record<string, unknown>; // 양식이 모르는 칸
}

export interface TemplateForm {
  chapters: ChapterForm[];
  required: string[]; // 확정할 때 있어야 하는 정보
  steps: StepNumbers;
  rules: Record<string, unknown>; // 읽은 규칙 — 양식이 다루지 않는 칸의 원본
  heads: LangText; // 뼈대의 첫 장 앞(문서 머리 · 규칙에 없는 제목)
  tails: LangText; // 장들 뒤에 남은, 규칙에 없는 제목
}

export interface TemplateContent {
  rules: Record<string, unknown>;
  skeleton: Record<string, unknown>;
}

const HEADING_RE = /^#[ \t]+(.*)$/;
const NUMBER_RE = /^\d+(?:\.\d+)*\.?[ \t]+/; // 옛 뼈대는 제목에 번호를 적었다("1 목적")
const MARKER_RE = /[ \t]*\{#[^}]*\}[ \t]*$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function readText(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function foldName(name: string): string {
  return name.replace(NUMBER_RE, "").replace(MARKER_RE, "").trim().replace(/\s+/g, " ").toLowerCase();
}

interface SkeletonBlock {
  heading: string; // 제목 줄 그대로
  name: string;
  body: string;
}

/** 규칙에 없는 제목의 덩이(WI의 "작업 지시" 같은 부분 제목) — 양식에는 보이지 않지만 버리지 않는다. 장보다 앞에 있던 것은 머리에, 나머지는 끝에 둔다 */
function keepUnknown({ head, blocks }: { head: string; blocks: SkeletonBlock[] }, known: ReadonlySet<string>): { head: string; tail: string } {
  const write = (kept: readonly SkeletonBlock[]) => kept.filter(({ name }) => !known.has(name)).map(({ heading, body }) => (body ? `${heading}\n\n${body}` : heading));
  const first = blocks.findIndex(({ name }) => known.has(name));
  const cut = first === -1 ? blocks.length : first;
  return { head: [head, ...write(blocks.slice(0, cut))].filter(Boolean).join("\n\n"), tail: write(blocks.slice(cut)).join("\n\n") };
}

/** 뼈대 글 → 머리와 제목마다의 덩이 */
function splitSkeleton(text: string): { head: string; blocks: SkeletonBlock[] } {
  const blocks: { heading: string; name: string; lines: string[] }[] = [];
  const head: string[] = [];
  let isFenced = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("```")) isFenced = !isFenced;
    const heading = isFenced ? null : HEADING_RE.exec(line);
    if (heading) blocks.push({ heading: line.trimEnd(), name: foldName(heading[1]), lines: [] });
    else (blocks.at(-1)?.lines ?? head).push(line);
  }
  return { head: head.join("\n").trim(), blocks: blocks.map(({ heading, name, lines }) => ({ heading, name, body: lines.join("\n").trim() })) };
}

/** 규칙과 뼈대를 양식으로 — 꼴이 다른 칸은 빈 것으로 읽는다(저장할 때 서버가 까닭을 말한다) */
export function readTemplateForm(content: TemplateContent): TemplateForm {
  const sections = isRecord(content.rules.sections) ? content.rules.sections : {};
  const items = Array.isArray(sections.items) ? sections.items.filter(isRecord) : [];
  const front = isRecord(content.rules.front_matter) ? content.rules.front_matter : {};
  const numbering = isRecord(content.rules.numbering) ? content.rules.numbering : {};
  const split = { ko: splitSkeleton(readText(content.skeleton.ko)), en: splitSkeleton(readText(content.skeleton.en)) };
  const chapters = items.map((item, index): ChapterForm => {
    const { key, names, required, guide, ...rest } = item;
    const nameOf = isRecord(names) ? names : {};
    const guideOf = isRecord(guide) ? guide : {};
    const known = TEMPLATE_LANGS.map((lang) => foldName(readText(nameOf[lang])));
    const findStart = (lang: TemplateLang) => split[lang].blocks.find((block) => known.includes(block.name))?.body ?? null;
    return {
      id: index + 1,
      key: readText(key),
      names: { ko: readText(nameOf.ko), en: readText(nameOf.en) },
      required: required === true,
      guide: { ko: readText(guideOf.ko), en: readText(guideOf.en) },
      start: { ko: findStart("ko"), en: findStart("en") },
      rest,
    };
  });
  const listNames = (lang: TemplateLang) => new Set(chapters.flatMap((chapter) => TEMPLATE_LANGS.map((each) => foldName(chapter.names[each]))).filter((name) => split[lang].blocks.some((block) => block.name === name)));
  const kept = { ko: keepUnknown(split.ko, listNames("ko")), en: keepUnknown(split.en, listNames("en")) };
  return {
    chapters,
    required: Array.isArray(front.required) ? front.required.filter((field) => typeof field === "string") : [],
    steps: numbering.steps === "plain" ? "plain" : "clause",
    rules: content.rules,
    heads: { ko: kept.ko.head, en: kept.en.head },
    tails: { ko: kept.ko.tail, en: kept.en.tail },
  };
}

function pickKey(chapter: ChapterForm, taken: ReadonlySet<string>): string {
  if (chapter.key) return chapter.key;
  const base = chapter.names.en.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "") || "chapter";
  let key = base;
  for (let count = 2; taken.has(key); count += 1) key = `${base}_${count}`;
  return key;
}

function writeSkeleton(form: TemplateForm, lang: TemplateLang): string {
  const blocks = form.chapters.flatMap((chapter) => {
    const start = chapter.start[lang];
    if (start === null) return [];
    return [start === "" ? `# ${chapter.names[lang].trim()}` : `# ${chapter.names[lang].trim()}\n\n${start}`];
  });
  return `${[form.heads[lang], ...blocks, form.tails[lang]].filter(Boolean).join("\n\n")}\n`;
}

/** 양식을 저장할 꼴로 */
export function buildTemplateContent(form: TemplateForm): TemplateContent {
  const taken = new Set(form.chapters.map((chapter) => chapter.key).filter(Boolean));
  const items = form.chapters.map((chapter) => {
    const key = pickKey(chapter, taken);
    taken.add(key);
    const guide = Object.fromEntries(TEMPLATE_LANGS.flatMap((lang) => (chapter.guide[lang].trim() ? [[lang, chapter.guide[lang].trim()]] : [])));
    return {
      ...chapter.rest,
      key,
      names: { en: chapter.names.en.trim(), ko: chapter.names.ko.trim() },
      required: chapter.required,
      ...(Object.keys(guide).length > 0 ? { guide } : {}),
    };
  });
  const sections = isRecord(form.rules.sections) ? form.rules.sections : { severity: "block" };
  const front = isRecord(form.rules.front_matter) ? form.rules.front_matter : { severity: "block" };
  const numbering = isRecord(form.rules.numbering) ? form.rules.numbering : { severity: "block" };
  return {
    rules: { ...form.rules, front_matter: { ...front, required: form.required }, sections: { ...sections, items }, numbering: { ...numbering, steps: form.steps } },
    skeleton: { en: writeSkeleton(form, "en"), ko: writeSkeleton(form, "ko") },
  };
}

export function changeChapter(form: TemplateForm, id: number, change: Partial<Pick<ChapterForm, "names" | "guide">>): TemplateForm {
  return { ...form, chapters: form.chapters.map((chapter) => (chapter.id === id ? { ...chapter, ...change } : chapter)) };
}

/** 꼭 있어야 하는 장은 새 문서에 들어가고, 아니게 되면 미리 넣어 둔 글이 없는 한 빠진다 */
export function setChapterRequired(form: TemplateForm, id: number, required: boolean): TemplateForm {
  const place = (start: string | null) => (required ? (start ?? "") : start === "" ? null : start);
  return { ...form, chapters: form.chapters.map((chapter) => (chapter.id === id ? { ...chapter, required, start: { ko: place(chapter.start.ko), en: place(chapter.start.en) } } : chapter)) };
}

export function addChapter(form: TemplateForm): TemplateForm {
  const id = Math.max(0, ...form.chapters.map((chapter) => chapter.id)) + 1;
  const added: ChapterForm = { id, key: "", names: { ko: "", en: "" }, required: false, guide: { ko: "", en: "" }, start: { ko: null, en: null }, rest: {} };
  return { ...form, chapters: [...form.chapters, added] };
}

export function removeChapter(form: TemplateForm, id: number): TemplateForm {
  return { ...form, chapters: form.chapters.filter((chapter) => chapter.id !== id) };
}

/** id의 장을 target 자리(0부터)로 — 밖이면 끝에 맞춘다 */
export function moveChapter(form: TemplateForm, id: number, target: number): TemplateForm {
  const from = form.chapters.findIndex((chapter) => chapter.id === id);
  const to = Math.min(Math.max(target, 0), form.chapters.length - 1);
  if (from === -1 || from === to) return form;
  const chapters = form.chapters.filter((chapter) => chapter.id !== id);
  chapters.splice(to, 0, form.chapters[from]);
  return { ...form, chapters };
}

export function toggleFrontField(form: TemplateForm, field: string, isRequired: boolean): TemplateForm {
  return { ...form, required: isRequired ? [...form.required.filter((each) => each !== field), field] : form.required.filter((each) => each !== field) };
}

/** 저장할 수 없는 이름 칸 — 비었거나 다른 장과 같다. "id-언어" */
export function findBadNames(form: TemplateForm): Set<string> {
  const bad = new Set<string>();
  for (const lang of TEMPLATE_LANGS) {
    const counts = new Map<string, number>();
    for (const chapter of form.chapters) counts.set(foldName(chapter.names[lang]), (counts.get(foldName(chapter.names[lang])) ?? 0) + 1);
    for (const chapter of form.chapters) if (foldName(chapter.names[lang]) === "" || (counts.get(foldName(chapter.names[lang])) ?? 0) > 1) bad.add(`${chapter.id}-${lang}`);
  }
  return bad;
}

// ── 글(JSON) · 파일

export function writeTemplateText(content: TemplateContent): string {
  return JSON.stringify({ rules: content.rules, skeleton: content.skeleton }, null, 2);
}

export type ReadTemplate = { ok: true; content: TemplateContent; kind: string | null } | { ok: false; reason: "json" | "shape"; detail: string };

/** 글 상자나 파일의 JSON — {rules, skeleton} 꼴만. 그 안의 뜻은 서버가 본다 */
export function readTemplateText(text: string): ReadTemplate {
  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    return { ok: false, reason: "json", detail: error instanceof Error ? error.message : "" };
  }
  if (!isRecord(value) || !isRecord(value.rules) || !isRecord(value.skeleton)) return { ok: false, reason: "shape", detail: "" };
  return { ok: true, content: { rules: value.rules, skeleton: value.skeleton }, kind: typeof value.rules.kind === "string" ? value.rules.kind : null };
}
