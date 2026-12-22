// 그린 흐름도를 사람이 읽는 목록으로(순수) — 서버에 닿지 못해 흐름도 글을 쓰지 못할 때 복사할 것. 흐름도 문법이 아니다: 그 문법은 서버만 쓴다(docs/architecture/flowchart-api.md).
import type { FlowGraph } from "./api-flowchart";
import type { Translate } from "./i18n-messages";

/** 상자마다 "번호. 종류: 글", 그 아래 나가는 화살표마다 "→ 번호. 도착 상자 (화살표 글)". 글 안의 줄바꿈은 " / " */
export function describeFlowchart({ boxes, arrows }: FlowGraph, t: Translate): string {
  const joinLines = (text: string) => text.split("\n").map((line) => line.trim()).filter(Boolean).join(" / ");
  const names = new Map(boxes.map(({ id, text }) => [id, joinLines(text) || t("flow.no-text")]));
  const numbers = new Map(boxes.map(({ id }, index) => [id, index + 1]));
  return boxes
    .flatMap(({ id, kind }) => [
      `${numbers.get(id)}. ${t(`flow.kind.${kind}`)}: ${names.get(id)}`,
      ...arrows.flatMap(({ source, target, text }) => {
        if (source !== id) return [];
        const label = joinLines(text);
        return [`   → ${numbers.get(target)}. ${names.get(target)}${label ? ` (${label})` : ""}`];
      }),
    ])
    .join("\n");
}
