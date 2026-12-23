// 고른 글 도구 — 고른 글 옆에 떠 있는 "의견" · "고침 제안", 링크가 있는 흐름도 상자면 그리로 가기도. 할 수 있는 것만(서버 actions), 바깥 누름 · Escape로 닫는다(고르기가 풀릴 때는 부르는 쪽이 거둔다). 자리는 lib/reveal-model의 placeToolbar가 정한다.
// 글쇠로 고른 흐름도의 것이면 포커스를 받아 이어 쓰게 하고, Escape로 닫으면 그리로 돌려준다.
"use client";

import { useRef, type ReactNode } from "react";

import { Icon } from "@/components/ui/icons";
import { useT } from "@/lib/i18n";
import type { Placement } from "@/lib/reveal-model";
import { isFocusInside, useDismiss } from "@/lib/use-dismiss";
import { useMountFocus } from "@/lib/use-mount-focus";

/** 가장 클 때의 크기(px, 영어 단추 둘과 링크 그림) — 그리기 전이라 잴 수 없다. 자리는 이 크기로 잡고 폭은 이것을 넘지 않는다 */
export const TOOLBAR_SIZE = { width: 292, height: 34 };

interface SelectionToolbarProps {
  place: Placement; // 굴림 칸 내용의 왼쪽 위에서 px — 글과 함께 굴러간다
  canComment: boolean;
  canSuggest: boolean;
  isTooLong: boolean; // 서버 한도를 넘게 골랐다 — 단추 대신 까닭
  takesFocus?: boolean; // 뜰 때 첫 단추로 포커스를 — 글쇠로 골랐다
  isLate?: boolean; // 두 번 누를 수 있는 것을 눌러 골랐다 — 둘째 누름이 올 만큼 기다렸다가 보인다(번쩍이지도, 둘째 누름을 가로채지도 않게)
  onComment: () => void;
  onSuggest: () => void;
  linkTo?: string | null; // 고른 상자의 링크가 가리킨 블록 — 있을 때만 가는 단추가 뜬다
  onFollow?: (blockId: string) => void;
  onClose: () => void;
}

function ToolButton({ testId, onClick, children }: { testId: string; onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" data-testid={testId} onClick={onClick} className="px-3 text-sm whitespace-nowrap text-ink hover:bg-hover">
      {children}
    </button>
  );
}

/** 다른 글을 고르면 부르는 쪽이 key를 바꿔 새로 띄운다 — 포커스 · 기다림은 뜰 때 한 번이다 */
export function SelectionToolbar({ place, canComment, canSuggest, isTooLong, takesFocus = false, isLate = false, onComment, onSuggest, linkTo = null, onFollow, onClose }: SelectionToolbarProps) {
  const t = useT();
  const boxRef = useRef<HTMLDivElement | null>(null);
  const openerRef = useRef<Element | null>(null); // 글쇠로 고른 것(SVG의 <g>나 그림)
  useMountFocus(() => {
    if (!takesFocus) return;
    if (!isFocusInside(boxRef.current)) openerRef.current = document.activeElement; // 개발 모드(StrictMode)는 두 번 부른다 — 둘째에는 포커스가 이미 이 단추다
    boxRef.current?.querySelector("button")?.focus();
  });
  useDismiss(boxRef, true, (reason) => {
    const opener = openerRef.current;
    const isLeaving = reason === "escape" && isFocusInside(boxRef.current); // 닫기 전에 — 닫히면 포커스가 페이지로 떨어진다
    onClose();
    if (isLeaving && opener instanceof SVGElement) opener.focus();
  });
  return (
    <div
      ref={boxRef}
      role="group"
      aria-label={t("review.toolbar")}
      data-testid="review-toolbar"
      data-selection-tool="" // use-text-selection이 여기를 누르는 것은 고르기로 보지 않는다
      onMouseDown={(event) => event.preventDefault()} // 단추를 누를 때 고르기가 풀려 도구가 먼저 사라지지 않게
      style={{ top: place.top, left: place.center, maxWidth: TOOLBAR_SIZE.width }}
      className={`absolute z-20 flex min-h-8 w-max -translate-x-1/2 divide-x divide-line-2 overflow-hidden rounded-md border border-ink bg-surface shadow-lg select-none ${isLate ? "review-toolbar-late" : ""}`}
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
      {linkTo !== null ? (
        <button type="button" data-testid="review-toolbar-follow" title={t("doc-link.follow")} aria-label={t("doc-link.follow")} onClick={() => onFollow?.(linkTo)} className="flex w-9 items-center justify-center text-ink-2 hover:bg-hover">
          <Icon name="link" />
        </button>
      ) : null}
    </div>
  );
}
