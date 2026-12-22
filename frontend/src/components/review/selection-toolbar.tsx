// 고른 글 도구 — 고른 글 옆에 떠 있는 "의견" · "고침 제안". 할 수 있는 것만(서버 actions), 바깥 누름 · Escape로 닫는다(고르기가 풀릴 때는 부르는 쪽이 거둔다). 자리는 lib/reveal-model의 placeToolbar가 정한다.
"use client";

import { useRef, type ReactNode } from "react";

import { useT } from "@/lib/i18n";
import type { Placement } from "@/lib/reveal-model";
import { useDismiss } from "@/lib/use-dismiss";

/** 가장 클 때의 크기(px, 영어 단추 둘) — 그리기 전이라 잴 수 없다. 자리는 이 크기로 잡고 폭은 이것을 넘지 않는다 */
export const TOOLBAR_SIZE = { width: 256, height: 34 };

interface SelectionToolbarProps {
  place: Placement; // 굴림 칸 내용의 왼쪽 위에서 px — 글과 함께 굴러간다
  canComment: boolean;
  canSuggest: boolean;
  isTooLong: boolean; // 서버 한도를 넘게 골랐다 — 단추 대신 까닭
  onComment: () => void;
  onSuggest: () => void;
  onClose: () => void;
}

function ToolButton({ testId, onClick, children }: { testId: string; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" data-testid={testId} onClick={onClick} className="px-3 text-sm whitespace-nowrap text-ink hover:bg-hover">
      {children}
    </button>
  );
}

export function SelectionToolbar({ place, canComment, canSuggest, isTooLong, onComment, onSuggest, onClose }: SelectionToolbarProps) {
  const t = useT();
  const boxRef = useRef<HTMLDivElement | null>(null);
  useDismiss(boxRef, true, onClose);
  return (
    <div
      ref={boxRef}
      role="group"
      aria-label={t("review.toolbar")}
      data-testid="review-toolbar"
      data-selection-tool="" // use-text-selection이 여기를 누르는 것은 고르기로 보지 않는다
      onMouseDown={(event) => event.preventDefault()} // 단추를 누를 때 고르기가 풀려 도구가 먼저 사라지지 않게
      style={{ top: place.top, left: place.center, maxWidth: TOOLBAR_SIZE.width }}
      className="absolute z-20 flex min-h-8 w-max -translate-x-1/2 divide-x divide-line-2 overflow-hidden rounded-md border border-ink bg-surface shadow-lg select-none"
    >
      {isTooLong ? <p className="px-3 py-1.5 text-xs text-warn">{t("review.toolbar.too-long")}</p> : null}
      {canComment && !isTooLong ? (
        <ToolButton testId="review-toolbar-comment" onClick={onComment}>
          {t("review.comment")}
        </ToolButton>
      ) : null}
      {canSuggest && !isTooLong ? (
        <ToolButton testId="review-toolbar-suggest" onClick={onSuggest}>
          {t("review.suggest")}
        </ToolButton>
      ) : null}
    </div>
  );
}
