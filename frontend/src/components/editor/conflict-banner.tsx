// 충돌 막대 — 다른 곳에서 원문을 고쳐 자동 저장이 멈췄다. 서버 글로 다시 열기(내 글은 버림 — 확인 창) · 내 글 복사.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { copyText } from "@/lib/clipboard";
import { useT } from "@/lib/i18n";

type CopyResult = "copied" | "failed";

interface ConflictBannerProps {
  currentVersion: number | null;
  onReload: () => void;
  readText: () => string; // 지금 편집기 글 — 누를 때 읽는다
}

export function ConflictBanner({ currentVersion, onReload, readText }: ConflictBannerProps) {
  const t = useT();
  const [isConfirming, setIsConfirming] = useState(false);
  const [copyResult, setCopyResult] = useState<CopyResult | null>(null);

  async function handleCopy() {
    // copyText는 첫 await 앞에서 복사한다 — 평문 HTTP의 execCommand 폴백은 누른 그 순간에만 된다
    setCopyResult((await copyText(readText())) ? "copied" : "failed");
  }

  function handleReload() {
    setIsConfirming(false);
    onReload();
  }

  return (
    <div data-testid="editor-conflict" role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-line-2 bg-surface px-3 py-2 text-sm">
      <span className="flex-1 text-danger">{t("editor.conflict.message", { version: currentVersion ?? "—" })}</span>
      {copyResult ? (
        <span data-testid="editor-conflict-copy-result" className="text-xs text-ink-3">
          {t(copyResult === "copied" ? "editor.conflict.copied" : "editor.conflict.copy-failed")}
        </span>
      ) : null}
      <Button data-testid="editor-conflict-copy" onClick={handleCopy}>
        {t("editor.conflict.copy")}
      </Button>
      <Button variant="primary" data-testid="editor-conflict-reload" onClick={() => setIsConfirming(true)}>
        {t("editor.conflict.reload")}
      </Button>
      {isConfirming ? (
        <Modal
          title={t("editor.conflict.confirm-title")}
          testId="editor-conflict-confirm"
          onClose={() => setIsConfirming(false)}
          footer={
            <>
              <Button data-testid="editor-conflict-confirm-cancel" onClick={() => setIsConfirming(false)}>
                {t("common.cancel")}
              </Button>
              <Button variant="primary" data-testid="editor-conflict-confirm-ok" onClick={handleReload}>
                {t("editor.conflict.confirm")}
              </Button>
            </>
          }
        >
          <p className="text-sm">{t("editor.conflict.confirm-body")}</p>
        </Modal>
      ) : null}
    </div>
  );
}
