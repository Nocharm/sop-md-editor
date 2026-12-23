// 다시 들여오기 창(D66) — 무엇이 바뀌고 무엇이 지켜지는지 한 줄, 그 아래 Word 올리기(새 문서 창의 "Word에서"와 같은 부품). 읽고 나면 미리보기 화면에서 보고 고른 뒤 적용한다 — 여기서는 아무것도 바뀌지 않는다.
"use client";

import { UploadStep } from "@/components/imports/upload-step";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import type { ReimportMode } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

interface ReimportModalProps {
  revisionId: number;
  mode: ReimportMode; // 확정 전 초안이면 글을 바꾸고, 발행된 판이면 새 판 초안을 연다
  onClose: () => void;
}

export function ReimportModal({ revisionId, mode, onClose }: ReimportModalProps) {
  const t = useT();
  return (
    <Modal
      title={t("imports.reimport.title")}
      onClose={onClose} // 읽는 중에 닫으면 올리기 부품이 사라지며 요청을 끊는다
      testId="reimport-modal"
      footer={
        <Button variant="ghost" onClick={onClose} data-testid="reimport-cancel">
          {t("common.cancel")}
        </Button>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <p data-testid="reimport-what" data-mode={mode}>
          {t(`imports.reimport.${mode}`)}
        </p>
        <p className="text-ink-2">{t("imports.reimport.keeps")}</p>
        <UploadStep revisionId={revisionId} />
      </div>
    </Modal>
  );
}
