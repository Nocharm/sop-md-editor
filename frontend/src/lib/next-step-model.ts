// 지금 할 일 — 판의 단계(서버 steps)를 카드의 말로 옮길 때 무엇을 고를지. 어느 단계인지는 서버가 정하고, 여기서는 그 단계 안에서 더 알려 줄 것(원본 대조 · 승인 대기)만 가른다.
import type { RevisionDetail, StepKey } from "./api-documents";

export type NextStep = StepKey | "check-word" | "wait-approval" | "done";

export function findNextStep(revision: Pick<RevisionDetail, "state" | "steps" | "imported" | "equis_match">): NextStep {
  const now = revision.steps.find((step) => step.state === "now")?.key ?? null;
  if (now === null) return "done";
  if (revision.state === "draft" && revision.imported && !revision.imported.is_confirmed) return "check-word"; // 대조를 끝내야 확정할 수 있다(D66)
  if (now === "register" && revision.equis_match?.state === "in_progress") return "wait-approval";
  return now;
}

/** 두 언어를 합친 열린 의견 수 */
export function countOpenThreads(revision: Pick<RevisionDetail, "review">): number {
  return Object.values(revision.review.open_counts).reduce((sum, count) => sum + count, 0);
}
