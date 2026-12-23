// 점검 보고서의 AI 도움을 이 탭에 둔다 — 답까지 1~2분이라, 수정안을 보고 편집 화면에 다녀와도 다시 묻지 않게. 새로 고치면 없어진다(판의 글이라 저장소에는 두지 않는다).
import type { ReportHelp } from "./api-ai";

const helps = new Map<number, ReportHelp>();

export function readHelp(revisionId: number): ReportHelp | null {
  return helps.get(revisionId) ?? null;
}

export function keepHelp(revisionId: number, help: ReportHelp): void {
  helps.set(revisionId, help);
}
