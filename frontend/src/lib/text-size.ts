// 글자 크기(설계 §15 S30) — 쓰는 칸과 미리보기의 글자만 커지고 작아진다. 앱의 나머지와 PDF는 그대로다. <html data-text-size>가 배율(tokens.css --text-scale)을 고른다.
import { createKeptChoice } from "./kept-choice";

export const TEXT_SIZES = ["small", "normal", "large"] as const; // backend app/preferences.py TextSize와 같은 값
export type TextSize = (typeof TEXT_SIZES)[number];

export const textSizeChoice = createKeptChoice<TextSize>({ key: "smde.textSize", values: TEXT_SIZES, fallback: "normal", attribute: "data-text-size" });

/** 글자 크기를 따르는 길이 — 편집기의 꼴(cm-*.ts)이 쓴다. 미리보기는 preview.css가 같은 배율을 곱한다 */
export function scaleText(length: string): string {
  return `calc(${length} * var(--text-scale))`;
}
