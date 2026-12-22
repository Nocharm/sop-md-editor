// 남긴 글 막대 — 저장하지 못한 채 떠난 글(다시 로그인하기 전 · 다른 화면으로 가기 전)이 서버 글과 다르다. 편집기에는 넣지 않고(서버 글이 기준) 복사 · 버리기만. 여럿이면 새것부터 하나씩. 복사하지 않은 글은 한 번 묻고 버린다.
"use client";

import { useState, type MouseEvent } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";

import { CopyTextButton } from "./copy-text-button";

interface KeptTextBannerProps {
  text: string;
  olderCount: number; // 버리면 이어 보일 것의 수
  onDiscard: () => void;
}

/** 두 번 누름의 둘째는 듣지 않는다 — 첫째가 버린 글의 자리에 앞의 글이, 물을 때는 다른 단추가 와 있다 */
function onSinglePress(run: () => void) {
  return (event: MouseEvent) => {
    if (event.detail < 2) run(); // 글쇠로 누르면 0
  };
}

export function KeptTextBanner(props: KeptTextBannerProps) {
  return (
    <div data-testid="editor-kept-text" role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-line-2 bg-surface px-3 py-2 text-sm">
      {/* 글마다 새로 — 앞 글을 복사했다는 것이 다음 글의 것이 되지 않게 */}
      <KeptTextOffer key={props.text} {...props} />
    </div>
  );
}

function KeptTextOffer({ text, olderCount, onDiscard }: KeptTextBannerProps) {
  const t = useT();
  const [isCopied, setIsCopied] = useState(false);
  const [isAsking, setIsAsking] = useState(false);

  function handleCopied() {
    setIsCopied(true);
    setIsAsking(false);
  }

  return (
    <>
      <span className="flex-1 text-warn">
        {t(isAsking ? "editor.kept.discard-confirm" : "editor.kept.message")}
        {!isAsking && olderCount > 0 ? ` ${t("editor.kept.older", { count: olderCount })}` : null}
      </span>
      <CopyTextButton testId="editor-kept-text-copy" readText={() => text} onCopied={handleCopied} />
      {isAsking ? (
        <>
          <Button data-testid="editor-kept-text-discard-confirm" onClick={onSinglePress(onDiscard)}>
            {t("editor.kept.discard")}
          </Button>
          <Button autoFocus variant="ghost" data-testid="editor-kept-text-discard-cancel" onClick={onSinglePress(() => setIsAsking(false))}>
            {t("common.cancel")}
          </Button>
        </>
      ) : (
        <Button data-testid="editor-kept-text-discard" onClick={onSinglePress(isCopied ? onDiscard : () => setIsAsking(true))}>
          {t("editor.kept.discard")}
        </Button>
      )}
    </>
  );
}
