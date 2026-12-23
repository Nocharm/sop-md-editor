// 쓰는 칸의 켬 · 끔 둘(설계 §15 S30) — 줄 번호와, 미리보기가 커서를 따라오는지.
import { createKeptChoice } from "./kept-choice";

const SWITCH = ["on", "off"] as const;
export type SwitchValue = (typeof SWITCH)[number];

export const lineNumbersChoice = createKeptChoice<SwitchValue>({ key: "smde.lineNumbers", values: SWITCH, fallback: "on" });
export const cursorFollowChoice = createKeptChoice<SwitchValue>({ key: "smde.cursorFollow", values: SWITCH, fallback: "on" });
