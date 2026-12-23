// 편집기에 Word 파일을 놓았을 때의 창 — 그 파일로 새 문서를 만들지 묻는다. 지금 문서는 바뀌지 않는다. 새 문서를 고르는 화면은 /documents/new(new-document-screen).
"use client";

import { UploadStep } from "@/components/imports/upload-step";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { useT } from "@/lib/i18n";
import type { PickedFile } from "@/lib/picked-file";

interface WordDropModalProps {
  file: PickedFile; // 놓는 순간 바이트 읽기를 시작한 것
  onClose: () => void;
}

export function WordDropModal({ file, onClose }: WordDropModalProps) {
  const t = useT();
  return (
    <Modal
      title={t("docs.new")}
      onClose={onClose} // 읽는 중에 닫으면 UploadStep이 사라지며 요청을 끊는다
      testId="new-doc-modal"
      footer={
        <Button variant="ghost" onClick={onClose} data-testid="new-doc-cancel">
          {t("common.cancel")}
        </Button>
      }
    >
      <UploadStep initialFile={file} isFromEditor />
    </Modal>
  );
}
