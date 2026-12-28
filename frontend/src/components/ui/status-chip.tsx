// 판 상태 칩 — Draft · Frozen · Published를 흐린 바탕 · 진한 글 · 1px 테두리로(설계 6.5). 색은 tokens.css status-* 토큰, 포인트 색과 따로.
import type { RevisionState } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

const STATE_CLASS: Record<RevisionState, string> = {
  draft: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  frozen: "border-status-frozen-line bg-status-frozen-bg text-status-frozen-ink",
  published: "border-status-published-line bg-status-published-bg text-status-published-ink",
};

interface StatusChipProps {
  state: RevisionState;
  testId?: string;
  isNew?: boolean; // 방금 바뀌었다 — 옅게 나타난다
}

export function StatusChip({ state, testId, isNew = false }: StatusChipProps) {
  const t = useT();
  return (
    <span data-testid={testId} data-state={state} className={`${isNew ? "enter-fade " : ""}inline-flex h-5.5 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap before:size-1.5 before:rounded-full before:bg-current ${STATE_CLASS[state]}`}>
      {t(`revision.state.${state}`)}
    </span>
  );
}
