// 머리 칸 — 언어마다 번호 · 제목 · Rev. · 적힌 부서(읽은 자리를 작은 글로), 종류 · 부서 · 목록에 보일 언어. 고친 것만 edits에 두고 안 고친 칸은 서버가 읽은 값을 그린다.
"use client";

import { NumberTaken } from "@/components/documents/number-notice";
import { Select } from "@/components/ui/select";
import { describeApiError } from "@/lib/api";
import type { DocLang, Department, DocumentRow } from "@/lib/api-documents";
import type { HeadName, ImportView } from "@/lib/api-imports";
import { pickDepartmentName } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { HEAD_FIELDS, readHeadValue, type CreateError, type HeadField, type MetaEdits } from "@/lib/import-model";

const FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";

interface MetaFormProps {
  view: Pick<ImportView, "langs" | "head">;
  edits: MetaEdits;
  kind: string;
  deptCode: string;
  createdLang: DocLang;
  kinds: readonly string[];
  departments: readonly Department[];
  error: CreateError | null;
  owner: DocumentRow | null; // 목록에 보일 언어의 번호를 이미 쓰는 문서 — 있으면 만들 수 없다
  isLinked: boolean; // 번호 · Rev.를 두 언어가 함께 고친다
  listError: unknown; // 종류 · 부서 목록을 못 읽은 까닭 — 있으면 만들 수 없다
  onLinked: (isLinked: boolean) => void;
  onEditHead: (lang: DocLang, field: HeadField, value: string) => void;
  onKind: (kind: string) => void;
  onDeptCode: (deptCode: string) => void;
  onCreatedLang: (lang: DocLang) => void;
}

export function MetaForm({ view, edits, kind, deptCode, createdLang, kinds, departments, error, owner, isLinked, listError, onLinked, onEditHead, onKind, onDeptCode, onCreatedLang }: MetaFormProps) {
  const t = useT();
  const [uiLang] = useLang();
  return (
    <section data-testid="import-meta" aria-labelledby="import-meta-title" className="flex flex-col gap-3">
      <h2 id="import-meta-title" className="text-sm font-semibold">
        {t("imports.meta.title")}
      </h2>
      {listError ? (
        <p data-testid="import-meta-list-error" role="alert" className="text-xs text-danger">
          {t("imports.meta.list-error", { reason: describeApiError(listError, t) })}
        </p>
      ) : null}
      {view.langs.length > 1 ? (
        <label className="flex items-center gap-1.5 text-xs">
          <input type="checkbox" data-testid="import-meta-linked" checked={isLinked} onChange={(event) => onLinked(event.target.checked)} />
          {t("imports.meta.linked")}
        </label>
      ) : null}
      <label className="flex flex-col gap-1 text-xs">
        {t("imports.meta.kind")}
        <Select data-testid="import-meta-kind" value={kind} onChange={onKind} options={[{ value: "", label: t("imports.meta.kind.placeholder") }, ...kinds.map((item) => ({ value: item, label: item.toUpperCase() }))]} />
      </label>
      <label className="flex flex-col gap-1 text-xs">
        {t("imports.meta.dept-code")}
        <Select
          data-testid="import-meta-dept-code"
          value={deptCode}
          onChange={onDeptCode}
          options={[{ value: "", label: t("imports.meta.dept-none") }, ...departments.map((dept) => ({ value: dept.dept_code, label: pickDepartmentName(dept, uiLang) ?? dept.dept_code }))]}
        />
      </label>
      {view.langs.length > 1 ? (
        <fieldset className="flex flex-col gap-1 text-xs">
          <legend className="mb-1">{t("imports.meta.created-lang")}</legend>
          <span className="flex gap-4">
            {view.langs.map((lang) => (
              <label key={lang} className="flex items-center gap-1">
                <input type="radio" name="import-created-lang" data-testid={`import-meta-created-lang-${lang}`} checked={createdLang === lang} onChange={() => onCreatedLang(lang)} />
                {t(`lang.${lang}`)}
              </label>
            ))}
          </span>
        </fieldset>
      ) : null}
      {view.langs.map((lang) => (
        <fieldset key={lang} data-testid={`import-meta-${lang}`} className="flex flex-col gap-2 rounded-md border border-line p-2">
          <legend className="px-1 text-xs font-medium">{t(`lang.${lang}`)}</legend>
          {HEAD_FIELDS.map((field) => {
            const read = view.head[lang]?.[field as HeadName];
            return (
              <label key={field} className="flex flex-col gap-0.5 text-xs">
                {t(`imports.meta.field.${field}`)}
                <input
                  data-testid={`import-meta-${lang}-${field}`}
                  className={FIELD_CLASS}
                  value={readHeadValue(view, edits, lang, field)}
                  onChange={(event) => onEditHead(lang, field, event.target.value)}
                />
                <span data-testid={`import-meta-${lang}-${field}-origin`} className="text-[11px] text-ink-3">
                  {read && read.origin !== "" && read.value !== "" ? t(`imports.meta.origin.${read.origin}`) : t("imports.meta.not-read")}
                </span>
              </label>
            );
          })}
        </fieldset>
      ))}
      {owner ? <NumberTaken owner={owner} note={t("imports.meta.taken")} /> : null}
      <p className="text-[11px] text-ink-3">{t("imports.meta.rev-note")}</p>
      {error ? (
        <p data-testid="import-meta-error" role="alert" className="text-xs text-danger">
          {t(`imports.meta.error.${error}`)}
        </p>
      ) : null}
    </section>
  );
}
