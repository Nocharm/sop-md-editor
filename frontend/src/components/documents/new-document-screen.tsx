// 새 문서 화면(/documents/new) — 빈 문서와 Word 두 갈래, 문서 정보, 오른쪽에 만들면 보일 모습(설계 S8). 만들면 그 판의 편집 화면으로, Word는 읽은 뒤 미리보기 화면으로 간다.
// 종류 · 언어 · 부서는 미리 골라 둔다 — 설정에서 고른 것(S30), 고르지 않았으면 SOP · 화면 언어 · 내 부서(D21의 "기본값 없음"을 S8이 바꿨다: 처음 온 사람이 빈 칸에서 멈추지 않게).
"use client";

import { useRouter } from "next/navigation";
import { useState, type DragEvent, type ReactNode } from "react";

import { UploadStep } from "@/components/imports/upload-step";
import { PageHeader } from "@/components/page-header";
import { Button, buttonClass } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { describeApiError } from "@/lib/api";
import { createDocument, listDepartments, listDocKinds, type DocLang, type EquisLookup } from "@/lib/api-documents";
import { buildCreateInput, findDeptCode, MAX_TITLE_LENGTH, pickDepartmentName, pickStartDept, pickStartKind, type CreateInputError } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { pickFile, type PickedFile } from "@/lib/picked-file";
import { useApiResource } from "@/lib/use-api-resource";
import { useMe } from "@/lib/use-me";
import { useNumberOwner } from "@/lib/use-number-owner";

import { NumberField } from "./number-field";
import { StartPreview, WordSteps } from "./start-preview";

const DOC_LANGS: readonly DocLang[] = ["ko", "en"];
const FIELD_CLASS = "h-9 w-full rounded-md border border-line-2 bg-surface px-3 text-sm";
const KIND_ICONS: Record<string, IconName> = { SOP: "document", WI: "list-numbered" };

type StartMode = "blank" | "word";

interface StartCardProps {
  mode: StartMode;
  icon: IconName;
  isPicked: boolean;
  isOver?: boolean;
  onPick: () => void;
}

function StartCard({ mode, icon, isPicked, isOver = false, onPick }: StartCardProps) {
  const t = useT();
  return (
    <button
      type="button"
      data-testid={`new-doc-mode-${mode}`}
      aria-pressed={isPicked}
      onClick={onPick}
      className={`flex h-full w-full flex-col items-start gap-1.5 rounded-md border-2 px-5 py-4.5 text-left hover:border-ink-4 aria-pressed:border-accent aria-pressed:bg-accent-soft ${isOver ? "border-accent bg-accent-soft" : "border-line-2 bg-surface"}`}
    >
      <Icon name={icon} className={`mb-1 size-6 ${isPicked || isOver ? "text-accent" : "text-ink-2"}`} />
      <b className="text-base font-semibold">{t(`new-doc.mode.${mode}`)}</b>
      <span className="text-sm text-ink-2">{t(`new-doc.mode.${mode}.hint`)}</span>
    </button>
  );
}

interface FormRowProps {
  label: string;
  htmlFor?: string;
  isOptional?: boolean;
  children: ReactNode;
}

function FormRow({ label, htmlFor, isOptional = false, children }: FormRowProps) {
  const t = useT();
  const text = (
    <>
      {label} {isOptional ? <span className="text-xs text-ink-3">({t("new-doc.optional")})</span> : null}
    </>
  );
  const labelClass = "pt-2 text-sm text-ink-2";
  return (
    <div className="grid gap-x-4 gap-y-1.5 sm:grid-cols-[7.5rem_minmax(0,1fr)]">
      {htmlFor ? (
        <label htmlFor={htmlFor} className={labelClass}>
          {text}
        </label>
      ) : (
        <span className={labelClass}>{text}</span>
      )}
      <div className="flex min-w-0 flex-col items-start gap-2">{children}</div>
    </div>
  );
}

export function NewDocumentScreen() {
  const t = useT();
  const [uiLang] = useLang();
  const router = useRouter();
  const { me } = useMe();
  const kinds = useApiResource("doc-kinds", listDocKinds);
  const departments = useApiResource("departments", listDepartments);
  const [mode, setMode] = useState<StartMode>("blank");
  const [dropped, setDropped] = useState<PickedFile | null>(null);
  const [isOver, setIsOver] = useState(false);
  const [pickedKind, setPickedKind] = useState<string | null>(null);
  const [pickedLang, setPickedLang] = useState<DocLang | null>(null);
  const [docNo, setDocNo] = useState("");
  const [title, setTitle] = useState("");
  const [pickedDept, setPickedDept] = useState<string | null>(null); // null = 아직 고르지 않음, "" = 부서 없음
  const [answer, setAnswer] = useState<EquisLookup | null>(null); // EQUIS가 지금 번호로 준 답 — 번호를 고치면 버린다
  const [isUsed, setIsUsed] = useState(false); // 채우기로 가져왔다
  const [fieldError, setFieldError] = useState<CreateInputError | null>(null);
  const [submitError, setSubmitError] = useState<unknown>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const preferences = me?.preferences;
  const kind = pickedKind ?? pickStartKind(kinds.data ?? [], preferences?.new_doc_kind);
  const lang = pickedLang ?? preferences?.new_doc_lang ?? uiLang;
  const deptCode = pickedDept ?? pickStartDept(departments.data ?? [], preferences?.new_doc_dept, me?.department ?? "");
  const owner = useNumberOwner(docNo);
  const rev = answer && (isUsed || answer.state === "not_found") ? (answer.next_rev ?? "") : ""; // EQUIS에 없는 번호면 처음 만드는 문서라 누르지 않아도 1.0
  const loadError = kinds.error ?? departments.error;

  function handleNumber(value: string) {
    setDocNo(value);
    setAnswer(null);
    setIsUsed(false);
  }

  function handleUse(found: EquisLookup) {
    if (found.title) setTitle(found.title);
    const code = findDeptCode(departments.data ?? [], found.department);
    if (code) setPickedDept(code);
    setIsUsed(true);
    setFieldError(null);
  }

  function handleDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setIsOver(false);
    const [file] = event.dataTransfer.files;
    if (!file) return;
    setDropped(pickFile(file)); // 놓는 순간 읽기를 시작한다 — 회사 문서 보안은 늦게 읽으면 거절한다
    setMode("word");
  }

  async function handleSubmit() {
    const built = buildCreateInput({ kind, lang, title, deptCode, docNo, rev });
    if ("error" in built) {
      setFieldError(built.error);
      document.getElementById("new-doc-title")?.focus();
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

  return (
    <section className="mx-auto flex max-w-6xl flex-col gap-6">
      <PageHeader testId="new-doc-header" crumbs={[{ label: t("docs.title"), href: "/" }, { label: t("docs.new") }]} title={t("docs.new")} />
      <div className="grid items-start gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_31.5rem]">
        <div className="flex min-w-0 flex-col gap-7">
          <section aria-labelledby="new-doc-start" className="flex flex-col gap-2.5">
            <h2 id="new-doc-start" className="text-base font-semibold">
              {t("new-doc.mode")}
            </h2>
            <div className="grid gap-3 sm:grid-cols-2">
              <StartCard mode="blank" icon="document" isPicked={mode === "blank"} onPick={() => setMode("blank")} />
              {/* 카드에 바로 놓을 수 있다 — 놓으면 Word 갈래로 넘어가 그 파일이 골라져 있다 */}
              <div
                data-testid="new-doc-word-drop"
                onDragOver={(event) => {
                  event.preventDefault();
                  setIsOver(true);
                }}
                onDragLeave={() => setIsOver(false)}
                onDrop={handleDrop}
              >
                <StartCard mode="word" icon="word" isPicked={mode === "word"} isOver={isOver} onPick={() => setMode("word")} />
              </div>
            </div>
          </section>
          {mode === "word" ? (
            <UploadStep key={dropped?.name ?? ""} initialFile={dropped} onCancel={() => router.push("/")} />
          ) : (
            <form
              className="flex flex-col gap-4"
              onSubmit={(event) => {
                event.preventDefault();
                void handleSubmit();
              }}
            >
              <h2 className="text-base font-semibold">{t("new-doc.info")}</h2>
              <FormRow label={t("new-doc.kind")}>
                <Segmented
                  label={t("new-doc.kind")}
                  value={kind}
                  onChange={setPickedKind}
                  items={(kinds.data ?? []).map((entry) => ({
                    value: entry.kind,
                    testId: `new-doc-kind-${entry.kind}`,
                    label: (
                      <>
                        <Icon name={KIND_ICONS[entry.kind] ?? "document"} className="size-3.5" />
                        {entry.kind}
                        {entry.kind === "SOP" || entry.kind === "WI" ? <span className="hidden text-xs font-normal opacity-75 sm:inline">{t(`docs.kind-hint.${entry.kind}`)}</span> : null}
                      </>
                    ),
                  }))}
                />
              </FormRow>
              <FormRow label={t("new-doc.lang")}>
                <Segmented label={t("new-doc.lang")} value={lang} onChange={setPickedLang} items={DOC_LANGS.map((each) => ({ value: each, label: t(`lang.${each}`), testId: `new-doc-lang-${each}` }))} />
              </FormRow>
              <FormRow label={t("new-doc.doc-no")} htmlFor="new-doc-no" isOptional>
                <NumberField id="new-doc-no" value={docNo} owner={owner} isUsed={isUsed} className={FIELD_CLASS} onChange={handleNumber} onAnswer={setAnswer} onUse={handleUse} />
              </FormRow>
              <FormRow label={t("new-doc.title-field")} htmlFor="new-doc-title">
                <input
                  id="new-doc-title"
                  data-testid="new-doc-title"
                  value={title}
                  maxLength={MAX_TITLE_LENGTH}
                  aria-invalid={fieldError === "title"}
                  onChange={(event) => setTitle(event.target.value)}
                  className={`${FIELD_CLASS} aria-invalid:border-danger`}
                />
                {fieldError ? (
                  <p data-testid="new-doc-field-error" role="alert" className="text-sm text-danger">
                    {t(`new-doc.error.${fieldError}`)}
                  </p>
                ) : null}
              </FormRow>
              <FormRow label={t("new-doc.dept")} htmlFor="new-doc-dept">
                <Select
                  id="new-doc-dept"
                  data-testid="new-doc-dept"
                  icon="building"
                  className="w-full max-w-80"
                  value={deptCode}
                  onChange={setPickedDept}
                  options={[{ value: "", label: t("new-doc.dept.none") }, ...(departments.data ?? []).map((dept) => ({ value: dept.dept_code, label: pickDepartmentName(dept, uiLang) ?? dept.dept_code }))]}
                />
              </FormRow>
              {submitError || loadError ? (
                <p data-testid="new-doc-error" role="alert" className="text-sm text-danger">
                  {describeApiError(submitError ?? loadError, t)}
                </p>
              ) : null}
              <div className="mt-1 flex flex-wrap items-center gap-3 border-t border-line pt-5">
                <button type="button" data-testid="new-doc-cancel" onClick={() => router.push("/")} className={buttonClass()}>
                  {t("common.cancel")}
                </button>
                <Button type="submit" variant="primary" data-testid="new-doc-submit" disabled={isSubmitting || !kind || owner !== null} className="ml-auto h-11 px-5 text-[15px]">
                  {t("new-doc.submit")}
                </Button>
              </div>
            </form>
          )}
        </div>
        {mode === "word" ? <WordSteps /> : <StartPreview kind={kind} lang={lang} docNo={docNo.trim()} title={title.trim()} rev={rev} />}
      </div>
    </section>
  );
}
