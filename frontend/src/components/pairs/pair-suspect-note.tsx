// 짝 보기 행 아래의 AI 의심 한 줄 — 다른 낱말 둘을 나란히, 까닭 한 문장(화면 언어), "문제없음"(누가 · 언제가 닫은 뒤에 보이고 그 자리에서 되돌린다). 의심이 없는 짝에는 이 줄이 없다(D81).
// 경고 · 막음과 색이 아니라 모양과 말로 가른다 — 점선 상자 · "?" 꼬리표 · "AI가 보기에"로 시작하는 말. 까닭 글은 글로만 그린다(서버가 HTML을 걷었어도 HTML로 넣지 않는다).
"use client";

import { Button } from "@/components/ui/button";
import type { PairSuspect } from "@/lib/api-pairs";
import { displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import type { PairRequest } from "@/lib/pairs-model";

interface PairSuspectNoteProps {
  blockId: string;
  index: number;
  suspect: PairSuspect;
  canDismiss: boolean; // 서버 can_check — 읽기만 하는 사람은 닫지 못한다
  isClosing: boolean;
  canTab: boolean; // Tab이 서는 행 — 다른 행의 단추는 Tab이 지나친다(1,700행의 단추를 하나씩 지나지 않게)
  onRequest: (request: PairRequest) => void;
}

export function PairSuspectNote({ blockId, index, suspect, canDismiss, isClosing, canTab, onRequest }: PairSuspectNoteProps) {
  const t = useT();
  const [lang] = useLang();
  const { dismissed_by: closer, dismissed_at: closedAt } = suspect;

  if (closer !== null) {
    return (
      <p data-testid={`pairs-suspect-${index}`} data-state="dismissed" className="mx-3 mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
        <span>
          {t("pairs.suspect.dismissed", { who: displayPersonNameForLang(closer, lang), when: closedAt ? formatDateTime(closedAt, lang) : "" })}
        </span>
        {canDismiss ? (
          <Button size="sm" variant="ghost" data-testid={`pairs-suspect-undo-${index}`} tabIndex={canTab ? 0 : -1} disabled={isClosing} onClick={() => onRequest({ type: "dismiss", blockId, checkId: suspect.id, isDismissed: false })}>
            {t("pairs.suspect.undo")}
          </Button>
        ) : null}
      </p>
    );
  }

  const words = [suspect.en, suspect.ko].filter((word) => word !== "").map((word) => `“${word}”`).join(" ≠ ");
  const note = lang === "ko" ? suspect.note_ko || suspect.note_en : suspect.note_en || suspect.note_ko;
  return (
    <div
      data-testid={`pairs-suspect-${index}`}
      data-state="open"
      data-verdict={suspect.verdict}
      className="mx-3 mb-2 flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded-sm border border-dashed border-ink-2 px-2 py-1 text-sm"
    >
      <span className="shrink-0 rounded-sm border border-dashed border-ink-2 px-1 text-xs font-semibold">
        <span aria-hidden="true">? </span>
        {t(`pairs.suspect.verdict.${suspect.verdict}`)}
      </span>
      {words ? (
        <span data-testid={`pairs-suspect-words-${index}`} className="max-w-full min-w-0 font-medium [overflow-wrap:anywhere]">
          {words}
        </span>
      ) : null}
      {note ? (
        <span data-testid={`pairs-suspect-note-${index}`} className="min-w-0 flex-[1_1_16rem] text-ink-2 [overflow-wrap:anywhere]">
          {note}
        </span>
      ) : null}
      {canDismiss ? (
        <Button
          size="sm"
          data-testid={`pairs-suspect-dismiss-${index}`}
          tabIndex={canTab ? 0 : -1}
          title={t("pairs.suspect.dismiss-hint")}
          disabled={isClosing}
          onClick={() => onRequest({ type: "dismiss", blockId, checkId: suspect.id, isDismissed: true })}
        >
          {t("pairs.suspect.dismiss")}
        </Button>
      ) : null}
    </div>
  );
}
