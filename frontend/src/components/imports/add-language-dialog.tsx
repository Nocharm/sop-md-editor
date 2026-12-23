// 언어가 새로 생기는 적용 앞의 물음 — 더한 언어는 뺄 수 없다. 잘못 올린 파일이나 잘못 읽은 배치 하나로 판에 언어가 영영 늘지 않게, 다시 들여올 때만 한 번 묻는다(새 문서는 묻지 않는다).
"use client";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { DocLang } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

interface AddLanguageDialogProps {
  added: DocLang; // 이번 Word로 처음 생기는 언어 — 문서 언어는 둘이라 하나뿐이다
  current: DocLang; // 지금 판의 언어 — 이것만 남기는 배치를 권한다
  onConfirm: () => void;
  onClose: () => void;
}

export function AddLanguageDialog({ added, current, onConfirm, onClose }: AddLanguageDialogProps) {
  const t = useT();
  const lang = t(`lang.${added}`);
  return (
    <Modal
      title={t("imports.reimport.add.title")}
      onClose={onClose}
      testId="reimport-add-dialog"
      footer={
        <>
          <Button data-testid="reimport-add-cancel" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button variant="primary" data-testid="reimport-add-confirm" onClick={onConfirm}>
            {t("imports.reimport.add.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-2 text-sm">
        <p data-testid="reimport-add-what">{t("imports.reimport.add.what", { lang })}</p>
        <p className="text-warn">{t("imports.reimport.add.for-good")}</p>
        <p className="text-ink-2">{t("imports.reimport.add.instead", { layout: t(`imports.layout.${current}_only`) })}</p>
      </div>
    </Modal>
  );
}
