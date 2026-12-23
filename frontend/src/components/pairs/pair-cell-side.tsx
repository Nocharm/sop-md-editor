// 나란히 보기 한 칸의 오른쪽 자리 — 무엇이 다른지의 칩, 제안된 번역이면 표지와 확인 · 버리기, 번역이 없으면 번역 제안. 단추는 줄에 올리거나 글쇠로 왔을 때 표지가 있던 바로 그 자리에 뜬다(설계 S25 · S32) —
// 두 글 칸이 넓게 남고, 단추가 나타나거나 확인해 사라져도 글이 다시 흐르지 않는다(자리의 폭이 늘 같다). 글쇠 Enter는 pair-table이 듣는다.
"use client";

import { Button } from "@/components/ui/button";
import { Tag } from "@/components/ui/tag";
import type { DocLang } from "@/lib/api-documents";
import type { PairSide } from "@/lib/api-pairs";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";
import type { IssueChip } from "@/lib/pair-progress";
import type { PairRequest, RowWork } from "@/lib/pairs-model";

const SLOT_CLASS = "grid w-39 justify-items-end [&>*]:[grid-area:1/1]"; // 표지와 단추가 같은 자리에 겹친다 — 단추 둘(영어의 "Confirm ↵ Discard")이 드는 폭

interface PairCellSideProps {
  blockId: string;
  index: number;
  lang: DocLang;
  side: PairSide | null;
  chips: readonly IssueChip[]; // 이 칸에 다는 것
  isWritable: boolean; // 내가 확인하거나 버릴 수 있는 언어
  work: RowWork;
  canTab: boolean; // 글쇠가 서는 행 — 다른 행의 단추는 Tab이 지나친다
  onRequest: (request: PairRequest) => void;
}

export function PairCellSide({ blockId, index, lang, side, chips, isWritable, work, canTab, onRequest }: PairCellSideProps) {
  const t = useT();
  const { makeLang, makeState, isSettling, ask } = work;
  const isDraft = side?.is_draft === true;
  const isConfirmed = work.confirmed.includes(lang);
  const canMake = makeLang === lang;
  const tabIndex = canTab ? 0 : -1;
  if (chips.length === 0 && !isDraft && !isConfirmed && !canMake) return null;

  const draftTag = (
    <Tag tone="accent" icon="translate" testId={`pairs-draft-${index}-${lang}`} title={t("pairs.ai.tag-hint")} className={isWritable ? "reveal-rest" : ""}>
      {t("pairs.ai.label")}
      <span className="sr-only"> - {t("pairs.ai.tag-hint")}</span>
    </Tag>
  );

  return (
    // 두 번 누름이 칸까지 올라가면 편집 화면으로 간다 — 단추를 잇달아 누른 것이다
    <div onDoubleClick={(event) => event.stopPropagation()} className={`flex shrink-0 flex-col items-end gap-1 ${canTab ? "sticky top-24 self-start" : ""}`}>
      {isDraft && isWritable ? (
        <div className={SLOT_CLASS}>
          {draftTag}
          <span className="reveal flex items-center gap-0.5">
            <Button
              size="sm"
              variant="primary"
              data-testid={`pairs-confirm-${index}-${lang}`}
              aria-label={`${t("pairs.ai.confirm")} - ${t(`lang.${lang}`)}`} // 두 칸 모두 초안이면 같은 이름의 단추가 둘이다
              data-confirm={lang} // 여기서 친 Enter는 행에서 친 것처럼 다음 초안으로 간다 — 스페이스와 마우스는 이 행에 머문다
              title={t("pairs.ai.confirm-hint")}
              aria-keyshortcuts={canTab ? "Enter" : undefined}
              tabIndex={tabIndex}
              disabled={isSettling}
              onClick={(event) => onRequest({ type: "confirm", blockId, lang, isMovingOn: false, pressedAt: event.timeStamp })}
            >
              {t("pairs.ai.confirm")}
              {/* 지금 친 Enter가 이것을 확인할 때만(포커스가 행이나 이 단추에) — 자리는 늘 있어 옆 단추가 밀리지 않는다 */}
              <span aria-hidden="true" className="invisible in-focus:visible">
                ↵
              </span>
            </Button>
            <Button
              size="sm"
              variant="ghost"
              data-testid={`pairs-discard-${index}-${lang}`}
              data-asks={`discard-${lang}`} // 묻는 동안에도 꺼지지 않는다 — 취소하면 포커스가 여기로 돌아온다
              aria-label={`${t("pairs.ai.discard")} - ${t(`lang.${lang}`)}`}
              aria-expanded={ask?.trigger === `discard-${lang}`}
              tabIndex={tabIndex}
              disabled={isSettling}
              onClick={() => onRequest({ type: "ask-discard", blockId, lang })}
            >
              {t("pairs.ai.discard")}
            </Button>
          </span>
        </div>
      ) : null}
      {isDraft && !isWritable ? draftTag : null}
      {isConfirmed ? (
        <div className={SLOT_CLASS}>
          <Tag tone="ok" icon="check" testId={`pairs-confirmed-${index}-${lang}`}>
            {t("pairs.ai.confirmed")}
          </Tag>
        </div>
      ) : null}
      {chips.map(({ topic, icon, tone, values, issue }) => (
        <Tag key={topic} tone={tone} icon={icon} testId={`pairs-chip-${index}-${topic}`} title={describeCheck(issue, t)} className="tabular-nums">
          {values === null ? t(`pairs.topic.${topic}`) : `${t(`pairs.topic.${topic}`)} ${values}`}
        </Tag>
      ))}
      {canMake && makeState === "making" ? (
        <span data-testid={`pairs-making-${index}`} className="inline-flex h-7 items-center text-xs text-ink-3">
          {t("pairs.ai.making")}
        </span>
      ) : null}
      {canMake && makeState !== "making" ? (
        <Button size="sm" data-testid={`pairs-make-${index}`} tabIndex={tabIndex} disabled={makeState === "blocked"} onClick={() => onRequest({ type: "make", blockId, lang })} className="reveal">
          {t("pairs.ai.make")}
        </Button>
      ) : null}
    </div>
  );
}
