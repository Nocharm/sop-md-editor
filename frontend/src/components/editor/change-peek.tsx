// 원본 위에 뜨는 작은 칸 — 방금 고친 문단이 어떻게 됐는지(설계 §15 S40). 원본에는 고친 글이 나오지 않으니 미리보기로 가지 않고도 알게 한다. 누르면 미리보기로, 두면 잠시 뒤 사라진다.
"use client";

import { DiffText } from "@/components/diff-text";
import { Icon } from "@/components/ui/icons";
import { useT } from "@/lib/i18n";
import { clipPieces, type BlockChange } from "@/lib/preview-changes";

interface ChangePeekProps {
  change: BlockChange;
  turn: number; // 바뀔 때마다 다르다 — 머무는 시간을 처음부터
  onOpen: () => void;
  onDone: () => void; // 옅어졌다
}

export function ChangePeek({ change, turn, onOpen, onDone }: ChangePeekProps) {
  const t = useT();
  return (
    <button
      type="button"
      data-testid="change-peek"
      data-again={turn % 2 === 1}
      title={t("editor.changes.open")}
      onClick={onOpen}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget && event.animationName.startsWith("change-peek")) onDone();
      }}
      className="change-peek block w-full rounded-md border border-line-2 bg-surface px-3 py-2 text-left shadow-lg hover:border-ink-4"
    >
      <span className="flex items-center gap-1.5 text-xs text-ink-3">
        <Icon name="eye" className="size-3.5" />
        {t("editor.changes.peek")}
      </span>
      <span className="mt-1 line-clamp-3 text-sm text-ink">
        <DiffText pieces={clipPieces(change.pieces)} />
      </span>
    </button>
  );
}
