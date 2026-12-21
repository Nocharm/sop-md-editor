// 새 문서 창 — 종류 · 언어(기본값 없음) · 제목 · 부서(선택). 만들면 그 판의 편집 화면으로 간다.
"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { createDocument, listDepartments, listDocKinds, type DocLang } from "@/lib/api-documents";
import { buildCreateInput, MAX_TITLE_LENGTH, type CreateInputError } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

const FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";
const DOC_LANGS: DocLang[] = ["ko", "en"];

interface NewDocumentModalProps {
  onClose: () => void;
}

export function NewDocumentModal({ onClose }: NewDocumentModalProps) {
  const t = useT();
  const [uiLang] = useLang();
  const router = useRouter();
  const kinds = useApiResource("doc-kinds", listDocKinds);
  const departments = useApiResource("departments", listDepartments);
  const [kind, setKind] = useState("");
  const [lang, setLang] = useState<DocLang | null>(null);
  const [title, setTitle] = useState("");
  const [deptCode, setDeptCode] = useState("");
  const [fieldError, setFieldError] = useState<CreateInputError | null>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit() {
    const built = buildCreateInput({ kind, lang, title, deptCode });
    if ("error" in built) {
      setFieldError(built.error);
      return;
    }
    setFieldError(null);
    setSubmitError(null);
    setIsSubmitting(true);
    try {
      const created = await createDocument(built.input);
      router.push(`/documents/${created.document_id}/revisions/${created.revision_id}`);
    } catch (error) {
      setSubmitError(error);
      setIsSubmitting(false);
    }
  }

  const loadError = kinds.error ?? departments.error;

  return (
    <Modal
      title={t("new-doc.title")}
      onClose={onClose}
      testId="new-doc-modal"
      footer={
        <>
          <Button variant="ghost" onClick={onClose} data-testid="new-doc-cancel">{t("common.cancel")}</Button>
          <Button variant="primary" onClick={handleSubmit} disabled={isSubmitting} data-testid="new-doc-submit">
            {t("new-doc.submit")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3 text-sm">
        <label className="flex flex-col gap-1">
          {t("new-doc.kind")}
          <select data-testid="new-doc-kind" className={FIELD_CLASS} value={kind} onChange={(event) => setKind(event.target.value)}>
            <option value="">{t("new-doc.kind.placeholder")}</option>
            {(kinds.data ?? []).map((item) => (
              <option key={item.kind} value={item.kind}>{item.kind.toUpperCase()}</option>
            ))}
          </select>
        </label>
        <fieldset className="flex flex-col gap-1">
          <legend className="mb-1">{t("new-doc.lang")}</legend>
          <span className="flex gap-4">
            {DOC_LANGS.map((option) => (
              <label key={option} className="flex items-center gap-1">
                <input
                  type="radio"
                  name="new-doc-lang"
                  data-testid={`new-doc-lang-${option}`}
                  checked={lang === option}
                  onChange={() => setLang(option)}
                />
                {t(`lang.${option}`)}
              </label>
            ))}
          </span>
        </fieldset>
        <label className="flex flex-col gap-1">
          {t("new-doc.title-field")}
          <input
            data-testid="new-doc-title"
            className={FIELD_CLASS}
            value={title}
            maxLength={MAX_TITLE_LENGTH}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1">
          {t("new-doc.dept")}
          <select data-testid="new-doc-dept" className={FIELD_CLASS} value={deptCode} onChange={(event) => setDeptCode(event.target.value)}>
            <option value="">{t("new-doc.dept.none")}</option>
            {(departments.data ?? []).map((dept) => (
              <option key={dept.dept_code} value={dept.dept_code}>
                {uiLang === "ko" && dept.name_ko ? dept.name_ko : dept.name}
              </option>
            ))}
          </select>
        </label>
        {fieldError ? <p data-testid="new-doc-field-error" className="text-danger">{t(`new-doc.error.${fieldError}`)}</p> : null}
        {submitError || loadError ? (
          <p data-testid="new-doc-error" className="text-danger">{describeApiError(submitError ?? loadError, t)}</p>
        ) : null}
      </div>
    </Modal>
  );
}
