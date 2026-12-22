// 원래 Word 칸의 순수 계산 — 블록 ↔ 문단 번호, 종이를 칸 폭에 맞추는 배율. 번호는 서버가 센 것(보기용 사본의 책갈피 p<n>)이라 여기서 세지 않는다.
import type { DocLang } from "./api-documents";

/** 언어마다 블록 표지 → 문단 번호 — 들여온 때의 것이라 그 뒤에 쓴 블록은 없다 */
export type OriginalMarks = Record<DocLang, Record<string, number>>;

function pickOther(lang: DocLang): DocLang {
  return lang === "ko" ? "en" : "ko";
}

/** 이 블록이 온 문단 — 이 언어의 것이 먼저, 없으면 다른 언어의 것(들여온 뒤에 더한 언어는 표지째 베낀 글이다) */
export function findParagraph(marks: OriginalMarks, lang: DocLang, blockId: string): number | null {
  return marks[lang][blockId] ?? marks[pickOther(lang)][blockId] ?? null;
}

/**
 * 누른 문단에서 온 블록 — 바로 그 문단의 것, 없으면(빈 줄 · 옆 칸에 합친 번호 · 지운 블록) 바로 앞 문단의 것.
 * 두 언어가 한 Word에 있으면 다른 언어의 문단도 센다 — 번역은 표지가 같아, 영문 문단을 누르면 지금 고치는 국문의 그 블록으로 간다.
 */
export function findBlock(marks: OriginalMarks, lang: DocLang, blockIds: readonly string[], paragraph: number): string | null {
  let found: string | null = null;
  let nearest = 0;
  for (const id of blockIds) {
    for (const number of [marks[lang][id], marks[pickOther(lang)][id]]) {
      if (number !== undefined && number <= paragraph && number > nearest) {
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
