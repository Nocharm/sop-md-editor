// 앱이 먼저 견준 것 — 숫자 · 단위 · 이 문서의 용어. 검사가 아니라 눈을 덜어 주는 표시라 아무것도 막지 않는다. 어긋난 것이 앞에 선다.
import { Icon } from "@/components/ui/icons";
import type { PairFact } from "@/lib/api-report";
import { sortFacts } from "@/lib/draft-focus-model";
import { useT } from "@/lib/i18n";

interface DraftFactsProps {
  facts: readonly PairFact[];
  isStale: boolean; // 글을 고쳤다 — 고치기 전의 글을 견준 것이다
}

export function DraftFacts({ facts, isStale }: DraftFactsProps) {
  const t = useT();
  if (facts.length === 0) return null;
  const nameSide = (side: string) => side || t("drafts.fact.none");
  return (
    <ul data-testid="draft-facts" className={`flex flex-wrap gap-2 ${isStale ? "opacity-50" : ""}`}>
      {sortFacts(facts).map((fact, index) => (
        <li
          key={index}
          data-testid={`draft-fact-${index}`}
          data-same={fact.is_same}
          className={`inline-flex min-h-8 items-center gap-1.5 rounded-md border px-2.5 py-1 text-sm ${fact.is_same ? "border-status-published-line bg-status-published-bg text-status-published-ink" : "border-status-draft-line bg-status-draft-bg text-status-draft-ink"}`}
        >
          <Icon name={fact.is_same ? "check" : "warning"} />
          <span className="[overflow-wrap:anywhere]">
            {t(`drafts.fact.${fact.kind}`)} {fact.is_same && fact.ko === fact.en ? fact.ko : `${nameSide(fact.ko)} ${fact.is_same ? "=" : "≠"} ${nameSide(fact.en)}`}
          </span>
        </li>
      ))}
    </ul>
  );
}
