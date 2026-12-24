// 매뉴얼 — Markdown 한 벌(public/manual/user-manual.md)을 묶음(#)과 절(##)로 나누고, 화면마다 어느 절을 여는지 정한다. 순수 — 화면과 내용 시험이 같은 것을 본다.
// 출처: sop-archivist frontend/src/lib/manual.ts (2026-12-24 참고해 새로 씀 — 한 번에 절 하나만 보이고 읽음 표시는 없다)

export const MANUAL_PATH = "/manual";
export const MANUAL_LANG = "ko"; // 글은 한국어 한 벌 — 화면 언어가 영어여도 낭독과 줄 바꿈이 한국어를 따르게
const ADMIN_SECTION = "admin"; // 관리자에게만 보이는 절

export type ManualBlock =
  | { kind: "heading"; text: string }
  | { kind: "text"; text: string }
  | { kind: "note"; text: string }
  | { kind: "list"; isOrdered: boolean; items: string[] }
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "image"; name: string; alt: string };

/** 그림 이름 → CSS 화소 크기 — 그림이 늦게 와도 글이 밀리지 않게 */
export type ManualImageSizes = Readonly<Record<string, { width: number; height: number }>>;

export interface ManualSection {
  id: string;
  title: string;
  group: string;
  blocks: ManualBlock[];
  searchText: string; // 소문자 — 제목과 본문
}

const SECTION_RE = /^## (.+?) \{#([a-z][a-z0-9-]*)\}$/;
const ORDERED_RE = /^\d+\. (.+)$/;
const IMAGE_RE = /^!\[([^\]]+)\]\(img\/([a-z0-9-]+)\.webp\)$/;
const DIVIDER_RE = /^\|(?:-{3,}\|)+$/;

const splitCells = (line: string) => line.slice(1, -1).split("|").map((cell) => cell.trim());

/** 이 매뉴얼이 쓰는 꼴만 읽는다 — 작은 제목 · 문단 · 알림(>) · 목록 · 표 · 그림. 모르는 꼴은 문단으로 남아 내용 시험이 잡는다 */
export function parseBlocks(lines: readonly string[]): ManualBlock[] {
  const blocks: ManualBlock[] = [];
  let previous = "";
  for (const line of lines) {
    const last = blocks.at(-1);
    const isJoined = previous !== ""; // 빈 줄 없이 이어진 줄은 앞 덩이의 것이다
    const ordered = ORDERED_RE.exec(line);
    const image = IMAGE_RE.exec(line);
    if (line === "") {
      previous = line;
      continue;
    }
    if (image) blocks.push({ kind: "image", alt: image[1], name: image[2] });
    else if (line.startsWith("### ")) blocks.push({ kind: "heading", text: line.slice(4) });
    else if (line.startsWith("> ")) blocks.push({ kind: "note", text: line.slice(2) });
    else if (ordered || line.startsWith("- ")) {
      const text = ordered ? ordered[1] : line.slice(2);
      const isOrdered = ordered !== null;
      if (isJoined && last?.kind === "list" && last.isOrdered === isOrdered) last.items.push(text);
      else blocks.push({ kind: "list", isOrdered, items: [text] });
    } else if (line.startsWith("|") && line.endsWith("|")) {
      if (isJoined && last?.kind === "table") {
        if (!DIVIDER_RE.test(line)) last.rows.push(splitCells(line));
      } else blocks.push({ kind: "table", head: splitCells(line), rows: [] });
    } else blocks.push({ kind: "text", text: line });
    previous = line;
  }
  return blocks;
}

export function parseManual(source: string): ManualSection[] {
  const drafts: { id: string; title: string; group: string; lines: string[] }[] = [];
  let group = "";
  for (const raw of source.split(/\r?\n/)) {
    const line = raw.trimEnd();
    const section = SECTION_RE.exec(line);
    if (section) drafts.push({ id: section[2], title: section[1], group, lines: [] });
    else if (line.startsWith("# ")) group = line.slice(2);
    else drafts.at(-1)?.lines.push(line);
  }
  return drafts.map(({ lines, ...rest }) => ({ ...rest, blocks: parseBlocks(lines), searchText: `${rest.title}\n${lines.join("\n")}`.replace(/\*\*|\]\([^)]*\)|!?\[/g, "").toLowerCase() }));
}

export function getImageUrl(name: string): string {
  return `${MANUAL_PATH}/img/${name}.webp`;
}

export function listImageNames(sections: readonly ManualSection[]): string[] {
  return sections.flatMap(({ blocks }) => blocks.flatMap((block) => (block.kind === "image" ? [block.name] : [])));
}

/** 이 사람이 볼 절 — 관리 절은 관리자에게만 */
export function listVisibleSections(sections: readonly ManualSection[], isAdmin: boolean): ManualSection[] {
  return sections.filter(({ id }) => isAdmin || id !== ADMIN_SECTION);
}

/** 띄어 쓴 낱말이 모두 든 절 — 제목에 든 것을 먼저 */
export function findSections(sections: readonly ManualSection[], query: string): ManualSection[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const found = sections.filter(({ searchText }) => words.every((word) => searchText.includes(word)));
  if (words.length === 0) return found;
  const isTitled = ({ title }: ManualSection) => words.every((word) => title.toLowerCase().includes(word));
  return [...found.filter(isTitled), ...found.filter((section) => !isTitled(section))];
}

// 화면 → 그 화면을 설명하는 절. 위에서부터 처음 맞는 것 — 판의 하위 화면이 판 화면보다 먼저다
const SCREEN_SECTIONS: readonly [RegExp, string][] = [
  [/^\/$/, "list"],
  [/^\/documents\/new$/, "new"],
  [/^\/import\//, "word"],
  [/^\/documents\/[^/]+\/compare$/, "next"],
  [/^\/documents\/[^/]+\/revisions\/[^/]+\/pairs$/, "pairs"],
  [/^\/documents\/[^/]+\/revisions\/[^/]+\/drafts$/, "drafts"],
  [/^\/documents\/[^/]+\/revisions\/[^/]+\/report$/, "report"],
  [/^\/documents\/[^/]+\/revisions\/[^/]+\/review$/, "comment"],
  [/^\/documents\/[^/]+\/revisions\/[^/]+$/, "write"],
  [/^\/documents\/[^/]+$/, "publish"],
  [/^\/settings$/, "settings"],
  [/^\/admin$/, ADMIN_SECTION],
];

export const SCREEN_SECTION_IDS: readonly string[] = SCREEN_SECTIONS.map(([, id]) => id);

export function getManualHref(pathname: string): string {
  const id = SCREEN_SECTIONS.find(([screen]) => screen.test(pathname))?.[1];
  return id ? `${MANUAL_PATH}#${id}` : MANUAL_PATH;
}
