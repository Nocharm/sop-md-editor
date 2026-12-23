// 점검 보고서의 AI 도움을 이 탭에 둔다 — 답까지 1~2분이라, 수정안을 보고 편집 화면에 다녀와도 다시 묻지 않게. 새로 고치면 없어진다(판의 글이라 저장소에는 두지 않는다).
import type { ReportHelp } from "./api-ai";
import type { ReportItem } from "./api-report";

export interface KeptHelp {
  help: ReportHelp;
  items: ReadonlyMap<string, ReportItem>; // 수정안의 문단 → 물을 때의 항목. 고치고 나면 보고서에서 사라져 어느 조항이었는지 알 수 없다
}

const helps = new Map<number, KeptHelp>();

export function readHelp(revisionId: number): KeptHelp | null {
  return helps.get(revisionId) ?? null;
}

export function keepHelp(revisionId: number, help: KeptHelp): void {
  helps.set(revisionId, help);
}
