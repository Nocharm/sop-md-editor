// 원래 Word 칸의 순수 계산 — 블록 ↔ 문단 번호, 종이를 칸 폭에 맞추는 배율, 바탕에 묻히지 않는 글 색. 번호는 서버가 센 것(보기용 사본의 책갈피 p<n>)이라 여기서 세지 않는다.
import type { DocLang } from "./api-documents";
import type { BlockInfo } from "./api-preview";

/** 언어마다 블록 표지 → 문단 번호 — 들여온 때의 것이라 그 뒤에 쓴 블록은 없다 */
export type OriginalMarks = Record<DocLang, Record<string, number>>;

/** 지금 원문의 블록 표지를 차례대로 — 아직 저장하지 않아 표지가 없는 것은 뺀다 */
export function listBlockIds(blocks: readonly BlockInfo[]): string[] {
  return blocks.flatMap(({ id }) => (id === null ? [] : [id]));
}

/** 그 블록이 온 문단 — 이 언어로 들여왔으면 이 언어의 것만, 아니면(뒤에 더한 번역) 들여온 언어의 것. 두 언어가 앞뒤로 놓인 원본에서 굴림의 기준이 딴 벌로 튀지 않게 */
export function findOwnParagraph(marks: OriginalMarks, lang: DocLang, blockId: string): number | null {
  const own = Object.keys(marks[lang]).length > 0 ? marks[lang] : marks[pickOther(lang)];
  return own[blockId] ?? null;
}

function pickOther(lang: DocLang): DocLang {
  return lang === "ko" ? "en" : "ko";
}

/** 블록의 자리 — blockId는 그 문단에서 온 블록이다(물어본 블록이 아닐 수 있다) */
export interface OriginalPlace {
  paragraph: number;
  blockId: string;
}

/**
 * 이 블록이 온 문단 — 이 언어의 것이 먼저, 없으면 다른 언어의 것(들여온 뒤에 더한 언어는 표지째 베낀 글이다).
 * 들여온 뒤에 썼거나 갈라 낸 블록은 온 문단이 없으니 원문에서 바로 앞에 있는 블록의 것을 준다. 앞에도 없으면 null. blockIds는 지금 원문의 차례.
 * isShown은 그 문단을 보일 수 있나 — 출력물은 종이에서 찾지 못한 문단(글이 없는 그림 …)도 앞 블록으로 간다.
 */
export function findPlace(marks: OriginalMarks, lang: DocLang, blockIds: readonly string[], blockId: string, isShown: (paragraph: number) => boolean = () => true): OriginalPlace | null {
  for (let index = blockIds.indexOf(blockId); index >= 0; index -= 1) {
    const id = blockIds[index];
    const paragraph = marks[lang][id] ?? marks[pickOther(lang)][id];
    if (paragraph !== undefined && isShown(paragraph)) return { paragraph, blockId: id };
  }
  return null;
}

/**
 * 누른 문단에서 온 블록 — 바로 그 문단의 것, 없으면(빈 줄 · 옆 칸에 합친 번호 · 지운 블록) 바로 앞 문단의 것.
 * 두 언어가 한 Word에 있으면 다른 언어의 문단도 센다 — 번역은 표지가 같아, 영문 문단을 누르면 지금 고치는 국문의 그 블록으로 간다.
 * skipped는 앞에 있어도 건너뛸 문단(누른 글이 든 표 안의 딴 표) — 들여오면 그 표는 바깥 표 뒤의 딴 블록이 된다.
 */
export function findBlock(marks: OriginalMarks, lang: DocLang, blockIds: readonly string[], paragraph: number, skipped: ReadonlySet<number>): string | null {
  let found: string | null = null;
  let nearest = 0;
  for (const id of blockIds) {
    for (const number of [marks[lang][id], marks[pickOther(lang)][id]]) {
      if (number !== undefined && number <= paragraph && number > nearest && !skipped.has(number)) {
        found = id;
        nearest = number;
      }
    }
  }
  return found;
}

const PX_PER_PT = 96 / 72;

/** 종이 폭(그리개가 적은 "595.30pt")을 px로 — 읽지 못하면 0 */
export function readPaperWidth(cssWidth: string): number {
  const points = /^\d+(?:\.\d+)?(?=pt$)/.exec(cssWidth);
  return points ? Number(points[0]) * PX_PER_PT : 0;
}

/** 종이를 칸 폭에 맞추는 배율 — 칸이 넓어도 제 크기보다 키우지 않는다. 폭을 모르면 그대로 */
export function fitPaper(paperWidth: number, paneWidth: number): number {
  return paperWidth > 0 && paneWidth > 0 ? Math.min(1, paneWidth / paperWidth) : 1;
}

/** 빨강 · 초록 · 파랑(0 ~ 255) */
export type Rgb = readonly [number, number, number];

/** 브라우저가 계산해 준 색("rgb(…)" · "rgba(…)") — 비치거나 읽지 못하면 null */
export function readColor(css: string): Rgb | null {
  const found = /^rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)$/.exec(css);
  return found && Number(found[4] ?? 1) > 0.5 ? [Number(found[1]), Number(found[2]), Number(found[3])] : null;
}

/** WCAG의 밝기(0 ~ 1) */
function measureLuminance(color: Rgb): number {
  const [red, green, blue] = color.map((value) => (value <= 10 ? value / 3295 : ((value / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * red + 0.7152 * green + 0.0722 * blue;
}

function measureContrast(one: Rgb, other: Rgb): number {
  const [dark, light] = [measureLuminance(one), measureLuminance(other)].sort((a, b) => a - b);
  return (light + 0.05) / (dark + 0.05);
}

const HIDDEN_CONTRAST = 1.3; // 이 아래면 글이 있는지도 모른다 — 흰 종이의 흰 글(1.0) · 노란 글(1.07). 올리면 문서가 고른 옅은 색까지 바꾼다
const BLACK_CONTRAST = 3; // 검은 글은 문서가 고른 색이 아니라 "자동"일 때가 많고, Word는 짙은 바탕의 그 글을 희게 그린다
const BLACK: Rgb = [0, 0, 0];
const WHITE: Rgb = [255, 255, 255];

/** 바탕에 묻힌 글이면 대신 쓸 색(검정이나 흰색 가운데 잘 보이는 것), 보이면 null */
export function pickInk(ink: Rgb, ground: Rgb): "black" | "white" | null {
  const needed = ink.every((value) => value === 0) ? BLACK_CONTRAST : HIDDEN_CONTRAST;
  if (measureContrast(ink, ground) >= needed) return null;
  return measureContrast(BLACK, ground) >= measureContrast(WHITE, ground) ? "black" : "white";
}
