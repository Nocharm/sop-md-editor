// 보낼 수 없게 된 글 — 판이 얼었거나 남이 먼저 처리했거나 의견이 지워졌을 때, 까닭과 함께 복사 · 버리기. 글이 읽기 전용 칸에 남아 있으면 까닭만, 담을 칸이 없으면(isTextShown) 글도 여기서 보인다.
"use client";

import { CopyTextButton } from "@/components/editor/copy-text-button";
import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";

interface UnsentNoteProps {
  testId: string; // 단추는 `<testId>-copy` · `<testId>-discard`
  reason: string;
  text: string;
  isTextShown?: boolean;
  onDiscard: () => void;
}

export function UnsentNote({ testId, reason, text, isTextShown = false, onDiscard }: UnsentNoteProps) {
  const t = useT();
  return (
    <div data-testid={testId} className="flex min-w-0 flex-col items-start gap-1.5">
      <p role="alert" className="text-xs text-warn">
        {reason}
      </p>
      {isTextShown ? <p className="max-h-40 w-full overflow-auto text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{text}</p> : null}
      <div className="flex flex-wrap items-center gap-1.5">
        <CopyTextButton size="sm" testId={`${testId}-copy`} readText={() => text} />
        <Button size="sm" data-testid={`${testId}-discard`} onClick={onDiscard}>
          {t("review.discard")}
        </Button>
      </div>
    </div>
  );
}
