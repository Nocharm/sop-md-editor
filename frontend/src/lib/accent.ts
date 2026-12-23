// 사람마다 포인트 색(설계 6.2) — 견본 여섯 가운데 하나. <html data-accent>로 칠한다.
import { createKeptChoice } from "./kept-choice";

export const ACCENT_IDS = ["indigo", "green", "amber", "rose", "slate", "mono"] as const; // tokens.css의 [data-accent] 덩이와 같은 차례(tokens.test.ts가 대조) · backend app/preferences.py Accent와 같은 값
export type AccentId = (typeof ACCENT_IDS)[number];

export const accentChoice = createKeptChoice<AccentId>({ key: "smde.accent", values: ACCENT_IDS, fallback: "indigo", attribute: "data-accent" });
