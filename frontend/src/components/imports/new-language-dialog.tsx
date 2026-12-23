// 지금 판에 없는 언어도 든 Word를 다시 들여올 때의 물음 — 있는 언어만 바꿀지(기본), 새 언어도 더할지. 더한 언어는 뺄 수 없어, 묻지 않고 더하는 길이 없다(서버도 고른 것이 없으면 거절한다).
// 배치를 바꾸라고 하지 않는다 — 배치 "한 언어"는 Word를 통째로 그 언어로 읽는 것이라 다른 언어의 글까지 그 원문에 들어간다. 새 문서를 만들 때는 묻지 않는다.
"use client";

import { useId, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { DocLang } from "@/lib/api-documents";
import type { NewLangChoice } from "@/lib/api-imports";
import { useT } from "@/lib/i18n";
import { useMountFocus } from "@/lib/use-mount-focus";

interface NewLanguageDialogProps {
  added: DocLang; // 이번 Word에만 있는 언어 — 문서 언어는 둘이라 하나뿐이다
  current: DocLang; // 지금 판의 언어
  onChoose: (choice: NewLangChoice) => void;
  onClose: () => void;
}

export function NewLanguageDialog({ added, current, onChoose, onClose }: NewLanguageDialogProps) {
  const t = useT();
  const textId = useId();
  const defaultRef = useRef<HTMLButtonElement>(null);
  useMountFocus(() => defaultRef.current?.focus()); // Enter는 되돌릴 수 있는 쪽 — 창의 첫 단추(닫기)가 아니라 기본 단추에 선다
  const names = { added: t(`imports.lang.${added}`), current: t(`imports.lang.${current}`) };
  return (
    <Modal
      title={t("imports.reimport.new-lang.title", names)}
      onClose={onClose}
      testId="reimport-new-lang"
      footer={
        <>
          <Button data-testid="reimport-new-lang-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button data-testid="reimport-new-lang-add" onClick={() => onChoose("add")}>
            {t("imports.reimport.new-lang.add", names)}
          </Button>
          <Button ref={defaultRef} variant="primary" data-testid="reimport-new-lang-leave-out" aria-describedby={textId} onClick={() => onChoose("leave_out")}>
            {t("imports.reimport.new-lang.leave-out", names)}
          </Button>
        </>
      }
    >
      <div id={textId} data-testid="reimport-new-lang-text" className="flex flex-col gap-2 text-sm">
        <p>{t("imports.reimport.new-lang.what", names)}</p>
        <p className="text-warn">{t("imports.reimport.new-lang.for-good")}</p>
      </div>
    </Modal>
  );
}
