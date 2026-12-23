// 화면 언어의 저장 — 문구를 고르는 것은 i18n.tsx다. <html lang>을 함께 맞춘다.
import type { Lang } from "./i18n-messages";
import { createKeptChoice } from "./kept-choice";

export const langChoice = createKeptChoice<Lang>({ key: "smde.lang", values: ["en", "ko"], fallback: "en", attribute: "lang" });
