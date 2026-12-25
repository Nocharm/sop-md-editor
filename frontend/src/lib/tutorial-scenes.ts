// 튜토리얼의 장면(설계 §15 S36) — 단계마다 어느 화면에서, 어디를 밝히고, 무엇이 되면 넘어가는지. 순수: 화면은 use-tutorial.ts가 읽어 넘기고, 글은 i18n의 tutorial.<역할>.<장면>.<단계>.do | 1 | 2 | 3.
// 연습 문서에 심어 둔 것(backend/app/practice/content.py)과 짝이다 — 표지 id · 심은 오류 · 의견을 바꾸면 여기도. 누를 곳은 화면의 testid라 화면을 바꾸면 tutorial-scenes.test.ts가 잡는다.
import type { TutorialPlace } from "./api-me";
import type { DocLang } from "./api-documents";
import type { PracticeRole } from "./api-practice";
import type { IconName } from "@/components/ui/icons";

export type StepScreen = "source" | "drafts" | "review";

/** 지금 화면에서 읽은 것 */
export interface ScreenFacts {
  screen: StepScreen | null; // 연습 문서의 다른 화면이면 null
  lang: DocLang | null;
  isReady: boolean; // 그 화면의 글이 떴나
  source: string; // 편집기의 글 — 편집 화면이 아니면 빈 글
  cards: number; // 보이는 의견 카드의 수
  isSaved: boolean;
  has: (selector: string) => boolean;
  wasClicked: (selector: string) => boolean; // 이 단계에서 눌렀나
}

/** 단계를 열 때의 것 — 늘었나, 바뀌었나를 본다 */
export type StepStart = Pick<ScreenFacts, "source" | "cards">;

export type StepTarget = { css: string } | { block: string } | { caret: true }; // 화면의 요소 · 원문의 그 표지 줄 · 커서가 있는 줄

export interface StepLine {
  icon: IconName;
  tone?: "ok" | "warn";
}

export interface TutorialStep {
  id: string;
  screen: StepScreen;
  isOther?: boolean; // 다른 언어의 원문에서
  targets: readonly StepTarget[]; // 앞의 것부터 화면에 있는 것 하나를 밝힌다
  lines: readonly StepLine[]; // 셋까지
  cursor?: string; // 단계가 열릴 때 커서를 이 표지의 글 끝에 — 넣는 자리가 늘 맞게
  hasSpace?: boolean; // 커서 앞에 빈칸을 하나 — 문장 끝에 넣은 링크가 마침표에 붙지 않게
  show?: string; // 단계가 열릴 때 이 표지를 보이는 곳으로만
  isDone?: (facts: ScreenFacts, start: StepStart) => boolean; // 되면 저절로 넘어간다. 없으면 "다음"
  leadsTo?: { screen: StepScreen; isOther: boolean }; // 이 화면에 닿으면 된 것이다
  detour?: { id: string; css: string; lines: readonly StepLine[]; action: "settle" }; // css가 화면에 있는 동안 대신 서는 카드
  isEnd?: boolean; // 마지막 카드
}

export interface TutorialScene {
  id: string;
  steps: readonly TutorialStep[];
}

const testId = (id: string): StepTarget => ({ css: `[data-testid="${id}"]` });
const css = (selector: string): StepTarget => ({ css: selector });
const seen = (id: string) => `[data-testid="${id}"]`;

const PREVIEW = testId("preview-pane");
const PILL = testId("check-pill");
const PANEL = seen("check-panel");
const previewBlock = (id: string): StepTarget => css(`[data-testid="preview-pane"] [data-block-id="${id}"]`);
const previewClause = (id: string): StepTarget => css(`[data-testid="preview-pane"] .md-clause:has([data-block-id="${id}"])`); // 번호까지
const checkRow = (code: string) => `${PANEL} [data-code="${code}"]`;
const openCard = (kind: string) => `[data-thread-id][data-kind="${kind}"][data-state="open"]`;

const MARKER_RE = /\s*\{#b-[a-z0-9]+[^}]*\}/g;
const DELIMITER_RE = /^\|(?:[ \t]*:?-{3,}:?[ \t]*\|)+[ \t]*$/gm; // 표마다 한 줄

export function count(text: string, pattern: RegExp): number {
  return text.match(pattern)?.length ?? 0;
}

/** 표지가 달린 줄 */
export function readBlockLine(source: string, blockId: string): string | null {
  return source.split("\n").find((line) => line.includes(`{#${blockId}`)) ?? null;
}

/** 그 제목 아래, 다음 제목 앞까지의 글 — 표지와 빈칸은 뺀다 */
export function readChapterText(source: string, headingId: string): string {
  const lines = source.split("\n");
  const start = lines.findIndex((line) => line.includes(`{#${headingId}`));
  if (start === -1) return "";
  const rest = lines.slice(start + 1);
  const end = rest.findIndex((line) => /^#{1,6} /.test(line));
  return (end === -1 ? rest : rest.slice(0, end)).join("\n").replace(MARKER_RE, "").trim();
}

const readDelimiters = (source: string) => (source.match(DELIMITER_RE) ?? []).join("\n");
const countClauses = (source: string) => count(source, /^## /gm);
const isNamed = (source: string) => source.split("\n").every((line) => !/^##(?:\s|$)/.test(line) || line.replace(MARKER_RE, "").replace(/^##\s*/, "").trim().length >= 2);
const MIN_SENTENCE = 5; // 글자 — 한 낱말만 친 것은 아직 쓰는 중이다

const AUTHOR_SCENES: readonly TutorialScene[] = [
  {
    id: "look",
    steps: [
      { id: "source", screen: "source", targets: [testId("editor-source")], lines: [{ icon: "edit" }, { icon: "hint" }] },
      { id: "preview", screen: "source", targets: [PREVIEW], lines: [{ icon: "list-numbered" }, { icon: "arrow-right" }] },
      { id: "threads", screen: "source", targets: [testId("editor-side-threads")], lines: [{ icon: "chat" }] },
      { id: "checks", screen: "source", targets: [PILL], lines: [{ icon: "warning", tone: "warn" }, { icon: "note" }] },
    ],
  },
  {
    id: "write",
    steps: [
      {
        id: "type",
        screen: "source",
        targets: [css(`${seen("editor-source")} .cm-guide`), { block: "b-gen1" }],
        lines: [{ icon: "edit" }, { icon: "note" }, { icon: "clock" }],
        show: "b-gen1",
        isDone: ({ source, isSaved }) => isSaved && readChapterText(source, "b-gen1").length >= MIN_SENTENCE,
      },
      { id: "look", screen: "source", targets: [previewClause("b-gen1"), PREVIEW], lines: [{ icon: "check", tone: "ok" }, { icon: "clock" }] },
    ],
  },
  {
    id: "number",
    steps: [
      {
        id: "insert",
        screen: "source",
        targets: [testId("insert-heading")],
        lines: [{ icon: "plus" }, { icon: "heading" }],
        cursor: "b-rdy3",
        isDone: ({ source }, start) => countClauses(source) > countClauses(start.source),
      },
      {
        id: "name",
        screen: "source",
        targets: [{ caret: true }],
        lines: [{ icon: "edit" }, { icon: "list-numbered" }],
        isDone: ({ source, isSaved }) => isSaved && isNamed(source),
      },
      { id: "look", screen: "source", targets: [previewClause("b-zer1"), PREVIEW], lines: [{ icon: "check", tone: "ok" }, { icon: "link" }] },
    ],
  },
  {
    id: "table",
    steps: [
      { id: "open", screen: "source", targets: [testId("insert-table")], lines: [{ icon: "plus" }], cursor: "b-wgt2", isDone: ({ has }) => has(seen("table-grid")) },
      {
        id: "fill",
        screen: "source",
        targets: [testId("table-grid"), testId("insert-table")],
        lines: [{ icon: "edit" }, { icon: "check" }, { icon: "table" }],
        isDone: ({ source }, start) => count(source, DELIMITER_RE) > count(start.source, DELIMITER_RE),
      },
      {
        id: "width",
        screen: "source",
        targets: [css(`${seen("preview-pane")} [data-delimiter-line]:last-of-type`), PREVIEW],
        lines: [{ icon: "eye" }, { icon: "undo" }],
        show: "b-wgt2",
        isDone: ({ source }, start) => readDelimiters(source) !== readDelimiters(start.source),
      },
    ],
  },
  {
    id: "link",
    steps: [
      { id: "open", screen: "source", targets: [testId("insert-link")], lines: [{ icon: "plus" }], cursor: "b-zer2", hasSpace: true, isDone: ({ has }) => has(seen("doc-link-picker")) },
      {
        id: "pick",
        screen: "source",
        targets: [testId("doc-link-option-b-rdy1"), testId("insert-link")],
        lines: [{ icon: "search" }],
        isDone: ({ source }, start) => count(source, /\]\(#b-rdy1\)/g) > count(start.source, /\]\(#b-rdy1\)/g),
      },
      { id: "look", screen: "source", targets: [previewBlock("b-zer2"), PREVIEW], lines: [{ icon: "check", tone: "ok" }, { icon: "arrow-right" }] },
    ],
  },
  {
    id: "check",
    steps: [
      { id: "open", screen: "source", targets: [PILL], lines: [{ icon: "warning", tone: "warn" }], isDone: ({ has }) => has(PANEL) },
      {
        id: "fix",
        screen: "source",
        targets: [css(checkRow("typed_numbers")), PILL],
        lines: [{ icon: "eye" }, { icon: "arrow-right" }],
        isDone: ({ source }) => !/^## *\d/.test(readBlockLine(source, "b-out1") ?? ""),
      },
      { id: "look", screen: "source", targets: [PILL], lines: [{ icon: "check", tone: "ok" }, { icon: "warning", tone: "warn" }] },
    ],
  },
  {
    id: "langs",
    steps: [
      { id: "switch", screen: "source", targets: [testId("lang-tabs")], lines: [{ icon: "translate" }, { icon: "arrow-right" }], show: "b-scp2", leadsTo: { screen: "source", isOther: true } },
      {
        id: "number",
        screen: "source",
        isOther: true,
        targets: [{ block: "b-scp2" }],
        lines: [{ icon: "warning", tone: "warn" }, { icon: "compare" }],
        cursor: "b-scp2",
        isDone: ({ source }) => /(?<!\d)4(?!\d)/.test((readBlockLine(source, "b-scp2") ?? "").replace(MARKER_RE, "")) && !/5/.test((readBlockLine(source, "b-scp2") ?? "").replace(MARKER_RE, "")),
      },
      {
        id: "copy",
        screen: "source",
        isOther: true,
        targets: [css(checkRow("pair_missing")), PILL],
        lines: [{ icon: "warning", tone: "warn" }, { icon: "plus" }, { icon: "translate" }],
        isDone: ({ has, isSaved }) => isSaved && has(PANEL) && !has(checkRow("pair_missing")),
      },
    ],
  },
  {
    id: "drafts",
    steps: [
      { id: "open", screen: "source", isOther: true, targets: [testId("check-open-drafts"), PILL], lines: [{ icon: "translate" }], leadsTo: { screen: "drafts", isOther: false } },
      { id: "confirm", screen: "drafts", targets: [testId("draft-confirm")], lines: [{ icon: "check", tone: "ok" }, { icon: "edit" }], isDone: ({ has }) => has(seen("drafts-done")) },
      { id: "look", screen: "drafts", targets: [testId("drafts-done")], lines: [{ icon: "warning", tone: "warn" }] },
    ],
  },
  {
    id: "threads",
    steps: [
      { id: "open", screen: "source", targets: [testId("editor-side-threads")], lines: [{ icon: "chat" }], isDone: ({ has }) => has(`${seen("editor-side-threads")}[aria-pressed="true"]`) },
      { id: "accept", screen: "source", targets: [css(openCard("suggestion")), testId("editor-side-threads")], lines: [{ icon: "check", tone: "ok" }, { icon: "translate" }], isDone: ({ has }) => has("[data-thread-id]") && !has(openCard("suggestion")) },
      { id: "reply", screen: "source", targets: [css(openCard("comment")), testId("editor-side-threads")], lines: [{ icon: "chat" }, { icon: "undo" }], isDone: ({ has }) => has("[data-thread-id]") && !has(openCard("comment")) },
    ],
  },
  {
    id: "confirm",
    steps: [
      {
        id: "confirm",
        screen: "source",
        targets: [testId("freeze-open-threads-confirm"), testId("revision-action-freeze")],
        lines: [{ icon: "lock" }, { icon: "chat" }, { icon: "undo" }],
        isDone: ({ has }) => has(seen("revision-action-publish")),
        detour: { id: "settle", css: seen("freeze-blocked"), lines: [{ icon: "warning", tone: "warn" }, { icon: "check" }], action: "settle" },
      },
      { id: "pdf", screen: "source", targets: [testId("pdf-download")], lines: [{ icon: "pdf" }, { icon: "upload" }], isDone: ({ wasClicked }) => wasClicked(seen("pdf-download")) },
      { id: "publish", screen: "source", targets: [testId("revision-action-publish")], lines: [{ icon: "clock" }, { icon: "calendar" }] },
      { id: "end", screen: "source", targets: [], lines: [{ icon: "help" }, { icon: "refresh" }], isEnd: true },
    ],
  },
];

const reviewBlock = (id: string): StepTarget => css(`[data-testid="review-doc"] [data-block-id="${id}"]`);
const TOOLBAR = seen("review-toolbar");
const COMPOSER = testId("review-compose");

const REVIEWER_SCENES: readonly TutorialScene[] = [
  {
    id: "comment",
    steps: [
      { id: "pick", screen: "review", targets: [reviewBlock("b-wgt2")], lines: [{ icon: "lock" }, { icon: "eye" }], isDone: ({ has }) => has(TOOLBAR) },
      { id: "write", screen: "review", targets: [COMPOSER, css(TOOLBAR), reviewBlock("b-wgt2")], lines: [{ icon: "chat" }, { icon: "clock" }], isDone: ({ cards }, start) => cards > start.cards },
    ],
  },
  {
    id: "suggest",
    steps: [
      { id: "pick", screen: "review", targets: [reviewBlock("b-rdy3")], lines: [{ icon: "edit" }], isDone: ({ has }) => has(TOOLBAR) },
      {
        id: "write",
        screen: "review",
        targets: [COMPOSER, css(TOOLBAR), reviewBlock("b-rdy3")],
        lines: [{ icon: "edit" }, { icon: "chat" }, { icon: "check", tone: "ok" }],
        isDone: ({ has, cards }, start) => cards > start.cards && has(openCard("suggestion")),
      },
    ],
  },
  {
    id: "finish",
    steps: [
      { id: "pick", screen: "review", targets: [reviewBlock("b-out2")], lines: [{ icon: "flowchart" }], isDone: ({ has }) => has(TOOLBAR) },
      { id: "write", screen: "review", targets: [COMPOSER, css(TOOLBAR), reviewBlock("b-out2")], lines: [{ icon: "chat" }], isDone: ({ cards }, start) => cards > start.cards },
      { id: "done", screen: "review", targets: [testId("review-done")], lines: [{ icon: "people" }, { icon: "undo" }], isDone: ({ has }) => has(seen("review-undo-done")) },
      { id: "end", screen: "review", targets: [], lines: [{ icon: "mail" }, { icon: "help" }], isEnd: true },
    ],
  },
];

const TUTORIAL_SCENES: Record<PracticeRole, readonly TutorialScene[]> = { author: AUTHOR_SCENES, reviewer: REVIEWER_SCENES };
export const TUTORIAL_ROLES: readonly PracticeRole[] = ["author", "reviewer"];

export function listScenes(role: PracticeRole): readonly TutorialScene[] {
  return TUTORIAL_SCENES[role];
}

type PracticeDocument = Pick<TutorialPlace, "document_id" | "revision_id">;

export function getStepLang(step: TutorialStep, lang: DocLang): DocLang {
  return step.isOther ? (lang === "ko" ? "en" : "ko") : lang;
}

/** 이 단계를 하는 화면의 주소 */
export function buildStepHref(step: TutorialStep, place: PracticeDocument & Pick<TutorialPlace, "lang">): string {
  const base = `/documents/${place.document_id}/revisions/${place.revision_id}`;
  if (step.screen === "drafts") return `${base}/drafts`;
  return `${base}${step.screen === "review" ? "/review" : ""}?lang=${getStepLang(step, place.lang)}`;
}

/** 주소가 연습 문서의 어느 화면인가 */
export function readStepScreen(pathname: string, place: PracticeDocument): StepScreen | null {
  const base = `/documents/${place.document_id}/revisions/${place.revision_id}`;
  if (pathname === base) return "source";
  return (["drafts", "review"] as const).find((screen) => pathname === `${base}/${screen}`) ?? null;
}

export function isInPractice(pathname: string, place: PracticeDocument): boolean {
  return pathname === `/documents/${place.document_id}` || pathname.startsWith(`/documents/${place.document_id}/`);
}

/** 화면이 그 자리인가 — 제안된 번역 확인에는 언어가 없다 */
export function isAt(facts: Pick<ScreenFacts, "screen" | "lang">, at: { screen: StepScreen; lang: DocLang }): boolean {
  return facts.screen === at.screen && (at.screen === "drafts" || facts.lang === at.lang);
}
