// 검사 판 맨 위의 "AI 초안 n개 확인하기" — 확인하지 않은 AI 초안은 다른 언어와 나란히 읽어야 확인할 수 있다(D74). 초안 확인 화면의 첫 초안으로 간다. 초안이 없거나 한 언어뿐인 판이면 아무것도 없다.
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import type { Issue } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";

interface DraftsNoticeProps {
  checks: readonly Issue[];
  onOpen: ((blockId: string) => void) | null; // 한 언어뿐인 판이면 null
}

export function DraftsNotice({ checks, onOpen }: DraftsNoticeProps) {
  const t = useT();
  const blockIds = checks.flatMap((issue) => (issue.code === "ai_draft" && issue.block_id !== null ? [issue.block_id] : []));
  if (!onOpen || blockIds.length === 0) return null;
  return (
    <p className="border-b border-line px-3 py-2">
      <Button size="sm" variant="accent" data-testid="check-open-drafts" onClick={() => onOpen(blockIds[0])}>
        <Icon name="translate" />
        {t("drafts.open", { n: blockIds.length })}
      </Button>
    </p>
  );
}
