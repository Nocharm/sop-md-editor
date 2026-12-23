// 출력물 PDF의 ⋯ 메뉴 — 다른 PDF로 바꾸기 · 삭제(한 번 묻는다). 원본 Word 칸 머리에, 바꿀 수 있는 사람에게만(서버 판정 change_print).
"use client";

import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import type { PrintFile } from "@/lib/api-documents";
import { deletePrint } from "@/lib/api-original";
import { useT } from "@/lib/i18n";
import { formatFileSize, PDF_ACCEPT } from "@/lib/import-model";
import { usePrintUpload } from "@/lib/use-print-upload";

import { describePrintFailure } from "./print-upload";

const ITEM_CLASS = "flex w-full rounded-md px-2 py-1.5 text-left hover:bg-hover";

interface PrintMenuProps {
  importId: number;
  print: PrintFile;
  onChanged: (print: PrintFile | null) => void; // 바꾼 것 · 지웠으면 null
}

export function PrintMenu({ importId, print, onChanged }: PrintMenuProps) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  const { isBusy, failure, upload } = usePrintUpload(importId, onChanged);
  const [isAsking, setIsAsking] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<unknown>(null);

  async function handleDelete() {
    setIsDeleting(true);
    setDeleteError(null);
    try {
      await deletePrint(importId);
      onChanged(null);
    } catch (error) {
      setDeleteError(error);
      setIsDeleting(false);
    }
  }

  return (
    <>
      {isBusy ? (
        <span data-testid="print-replacing" role="status" className="text-xs text-ink-3">
          {t("print.uploading")}
        </span>
      ) : null}
      {failure ? (
        <span data-testid="print-replace-error" role="alert" className="text-xs text-danger">
          {describePrintFailure(failure, t)}
        </span>
      ) : null}
      <input
        ref={inputRef}
        type="file"
        hidden
        accept={PDF_ACCEPT}
        data-testid="print-replace-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void upload(file);
          event.target.value = "";
        }}
      />
      <Menu
        label={t("print.menu")}
        testId="print-menu"
        align="end"
        trigger={(props) => (
          <Button {...props} size="sm" variant="ghost" data-testid="print-more" aria-label={t("print.menu")} title={t("print.menu")} disabled={isBusy}>
            <Icon name="more" />
          </Button>
        )}
      >
        {(close) => (
          <>
            <p data-testid="print-name" className="max-w-64 px-2 py-1 text-xs text-ink-3 [overflow-wrap:anywhere]">
              {print.name} ({formatFileSize(print.size)})
            </p>
            <button
              type="button"
              data-testid="print-replace"
              className={ITEM_CLASS}
              onClick={() => {
                close();
                inputRef.current?.click();
              }}
            >
              {t("print.replace")}
            </button>
            <button
              type="button"
              data-testid="print-delete"
              className={ITEM_CLASS}
              onClick={() => {
                close();
                setIsAsking(true);
              }}
            >
              {t("print.delete")}
            </button>
          </>
        )}
      </Menu>
      {isAsking ? (
        <Modal
          title={t("print.delete.title")}
          onClose={() => setIsAsking(false)}
          testId="print-delete-dialog"
          footer={
            <>
              <Button data-testid="print-delete-cancel" onClick={() => setIsAsking(false)}>
                {t("common.cancel")}
              </Button>
              <Button variant="primary" data-testid="print-delete-confirm" disabled={isDeleting} aria-busy={isDeleting} onClick={() => void handleDelete()}>
                {t("print.delete.confirm")}
              </Button>
            </>
          }
        >
          <div className="flex flex-col gap-2 text-sm">
            <p>{t("print.delete.body")}</p>
            {deleteError ? (
              <p data-testid="print-delete-error" role="alert" className="text-danger">
                {describeApiError(deleteError, t)}
              </p>
            ) : null}
          </div>
        </Modal>
      ) : null}
    </>
  );
}
