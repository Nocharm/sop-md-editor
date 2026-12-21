// 로그인 끝 막대 — 세션이 끝나(조용한 갱신도 실패) 저장이 401이다. 내 글 복사 · 다시 로그인(글을 이 탭에 남긴 뒤 로그인 화면으로, 돌아오면 남긴 글을 보인다).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";

import { CopyTextButton } from "./copy-text-button";

interface AuthBannerProps {
  readText: () => string; // 지금 편집기 글 — 누를 때 읽는다
  onSignIn: (() => boolean) | null; // 글을 남기고 로그인하러 간다, 남기지 못하면 false(떠나지 않는다). 로그인이 없는 dev 모드는 null
}

export function AuthBanner({ readText, onSignIn }: AuthBannerProps) {
  const t = useT();
  const [isKeepFailed, setIsKeepFailed] = useState(false);

  function handleSignIn() {
    if (onSignIn && !onSignIn()) setIsKeepFailed(true);
  }

  return (
    <div data-testid="editor-auth" role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-line-2 bg-surface px-3 py-2 text-sm">
      <span className="flex-1 text-danger">{t("editor.auth.message")}</span>
      {isKeepFailed ? (
        <span data-testid="editor-auth-keep-failed" className="text-xs text-danger">
          {t("editor.auth.keep-failed")}
        </span>
      ) : null}
      <CopyTextButton testId="editor-auth-copy" readText={readText} />
      {onSignIn ? (
        <Button variant="primary" data-testid="editor-auth-signin" onClick={handleSignIn}>
          {t("editor.auth.signin")}
        </Button>
      ) : null}
    </div>
  );
}
