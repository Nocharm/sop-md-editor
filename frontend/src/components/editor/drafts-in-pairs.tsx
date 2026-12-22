// 검사 판 맨 위의 "짝 보기에서 보기 (n)" — 확인하지 않은 AI 초안은 다른 언어와 나란히 읽어야 확인할 수 있다(D74). 짝 보기의 첫 초안 행으로 간다. 초안이 없거나 한 언어뿐인 판이면 아무것도 없다.
import { Button } from "@/components/ui/button";
import type { Issue } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";

interface DraftsInPairsProps {
  checks: readonly Issue[];
  onOpen: ((blockId: string) => void) | null; // 짝 보기가 없는 판(한 언어)이면 null
}

export function DraftsInPairs({ checks, onOpen }: DraftsInPairsProps) {
  const t = useT();
  const blockIds = checks.flatMap((issue) => (issue.code === "ai_draft" && issue.block_id !== null ? [issue.block_id] : []));
  if (!onOpen || blockIds.length === 0) return null;
  return (
    <p className="border-b border-line px-3 py-1.5">
      <Button size="sm" data-testid="check-open-pairs" onClick={() => onOpen(blockIds[0])}>
        {t("check-panel.open-pairs", { n: blockIds.length })}
      </Button>
    </p>
  );
}
