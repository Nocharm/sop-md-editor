// 관리 · 템플릿 — 종류 하나의 규칙과 뼈대를 양식이나 글(JSON)로 고쳐 새 버전으로 저장한다(설계 S19). 파일로 내보내고 가져오며, 옛 버전을 불러와 다시 저장할 수 있다. 오른쪽은 그대로 저장하면 새 문서가 어떻게 시작하는지다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Segmented } from "@/components/ui/segmented";
import { Select } from "@/components/ui/select";
import { Tag } from "@/components/ui/tag";
import { getNextVersion, type RuleSetGroup } from "@/lib/admin-model";
import { createRuleSetVersion, type RuleSetEntry } from "@/lib/api-admin";
import { describeListTime, formatDateTime } from "@/lib/documents-model";
import { useT, type Translate } from "@/lib/i18n";
import { FRONT_FIELDS, STEP_NUMBERS, buildTemplateContent, findBadNames, readTemplateForm, readTemplateText, toggleFrontField, writeTemplateText, type ReadTemplate, type TemplateContent, type TemplateForm } from "@/lib/template-form-model";
import { useFileSave } from "@/lib/use-file-save";
import { useKstToday } from "@/lib/use-kst-today";

import { AreaHeader } from "./area-header";
import { TemplateChapters } from "./template-chapters";
import { TemplatePreview, describeRulesError } from "./template-preview";

type EditorMode = "form" | "text";

function describeReadFailure(read: Extract<ReadTemplate, { ok: false }>, t: Translate): string {
  return read.reason === "json" ? t("admin.json-invalid", { message: read.detail }) : t("admin.template.bad-shape");
}

/** 양식을 거친 꼴 — 옛 뼈대의 번호를 떼는 것처럼 사람이 고치지 않은 차이를 "바뀐 것"으로 치지 않게 견줄 때 쓴다 */
function normalize(content: TemplateContent): string {
  return writeTemplateText(buildTemplateContent(readTemplateForm(content)));
}

interface TemplateEditorProps {
  group: RuleSetGroup;
  kinds: string[];
  onPickKind: (kind: string) => void;
  onSaved: () => void;
}

export function TemplateEditor({ group, kinds, onPickKind, onSaved }: TemplateEditorProps) {
  const t = useT();
  const saveFile = useFileSave();
  const today = useKstToday();
  const { kind, versions } = group;
  const [base, setBase] = useState<RuleSetEntry>(versions[0]); // 새 판이 앞 — 화면은 가장 새 판에서 시작한다
  const [form, setForm] = useState(() => readTemplateForm(versions[0]));
  const [mode, setMode] = useState<EditorMode>("form");
  const [text, setText] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const read: ReadTemplate = mode === "text" ? readTemplateText(text) : { ok: true, content: buildTemplateContent(form), kind };
  const isChanged = !read.ok || normalize(read.content) !== normalize(versions[0]); // 견줄 것은 지금 쓰는 판이다 — 옛 판을 불러왔으면 그것도 바뀐 것이다
  const canSave = isChanged && !isSaving && (mode === "text" || findBadNames(form).size === 0);

  function place(content: TemplateContent) {
    setForm(readTemplateForm(content));
    setText(writeTemplateText(content));
    setProblem(null);
  }

  function handleMode(next: EditorMode) {
    if (next === mode) return;
    if (!read.ok) {
      setProblem(describeReadFailure(read, t)); // 읽을 수 없는 글을 두고 양식으로 가면 고친 것이 사라진다
      return;
    }
    if (next === "text") setText(writeTemplateText(read.content));
    else setForm(readTemplateForm(read.content));
    setProblem(null);
    setMode(next);
  }

  function handleVersion(version: string) {
    const picked = versions.find((each) => String(each.version) === version);
    if (!picked) return;
    setBase(picked);
    place(picked);
  }

  async function handleImport(file: File | undefined) {
    if (!file) return;
    const found = readTemplateText(await file.text());
    if (!found.ok) setProblem(describeReadFailure(found, t));
    else if (found.kind !== null && found.kind !== kind) setProblem(t("admin.template.other-kind", { found: found.kind, kind }));
    else place(found.content);
  }

  async function handleSave() {
    if (!read.ok) {
      setProblem(describeReadFailure(read, t));
      return;
    }
    setProblem(null);
    setIsSaving(true);
    try {
      await createRuleSetVersion(kind, read.content);
      onSaved();
    } catch (error) {
      setProblem(describeRulesError(error, t));
      setIsSaving(false);
    }
  }

  return (
    <div data-testid={`admin-kind-${kind}`} className="flex flex-col gap-4">
      <AreaHeader
        area="templates"
        title={t("admin.template.title", { kind })}
        meta={
          <>
            <Tag>{t("admin.templates.version", { version: base.version })}</Tag>
            {base.version === versions[0].version ? (
              <Tag tone="ok" icon="check">
                {t("admin.template.in-use")}
              </Tag>
            ) : (
              <Tag tone="off">{t("admin.template.older")}</Tag>
            )}
            {isChanged ? (
              <Tag tone="warn" icon="edit" testId="template-changed">
                {t("admin.template.changed")}
              </Tag>
            ) : null}
            <span data-testid={`admin-template-made-${kind}`} title={formatDateTime(base.created_at)}>
              {t("admin.templates.made", { name: base.created_by === "seed" ? t("admin.templates.seed") : base.created_by_name || base.created_by, at: describeListTime(base.created_at, today, t) })}
            </span>
          </>
        }
        actions={
          <>
            <label className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 rounded-md border border-line-2 bg-surface px-3.5 text-sm hover:bg-hover focus-within:outline-2 focus-within:outline-accent">
              <Icon name="upload" />
              {t("admin.template.import")}
              <input
                type="file"
                accept=".json,application/json"
                data-testid="template-import"
                className="sr-only"
                onChange={(event) => {
                  void handleImport(event.target.files?.[0]);
                  event.target.value = ""; // 같은 파일을 고쳐 다시 골라도 읽게
                }}
              />
            </label>
            <Button
              data-testid="template-export"
              disabled={!read.ok}
              onClick={() => {
                if (read.ok) saveFile(new Blob([writeTemplateText(read.content) + "\n"], { type: "application/json" }), `${kind.toLowerCase()}-template-v${base.version}.json`);
              }}
            >
              <Icon name="download" />
              {t("admin.template.export")}
            </Button>
            {isChanged ? (
              <Button
                data-testid="template-reset"
                onClick={() => {
                  setBase(versions[0]);
                  place(versions[0]);
                }}
              >
                {t("admin.template.reset")}
              </Button>
            ) : null}
            <Button variant="primary" data-testid="admin-template-save" disabled={!canSave} aria-busy={isSaving} onClick={handleSave}>
              {t("admin.template.save", { version: getNextVersion(versions) })}
            </Button>
          </>
        }
      />
      {problem ? (
        <p data-testid="admin-template-error" role="alert" className="text-sm text-danger">
          {problem}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-3">
        {kinds.length > 1 ? <Segmented label={t("admin.template.kind")} value={kind} onChange={onPickKind} items={kinds.map((each) => ({ value: each, label: each, testId: `template-kind-${each}` }))} /> : null}
        <Segmented
          label={t("admin.template.mode")}
          value={mode}
          onChange={handleMode}
          items={(["form", "text"] as const).map((value) => ({ value, label: t(`admin.template.mode.${value}`), testId: `template-mode-${value}` }))}
        />
        <span className="flex-1" />
        <Select
          data-testid="template-version"
          aria-label={t("admin.template.versions")}
          value={String(base.version)}
          onChange={handleVersion}
          options={versions.map((each, index) => ({ value: String(each.version), label: t("admin.templates.version", { version: each.version }), hint: index === 0 ? t("admin.template.in-use") : formatDateTime(each.created_at).slice(0, 10) }))}
        />
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_24rem]">
        {mode === "text" ? (
          <textarea
            data-testid="template-text"
            aria-label={t("admin.template.mode.text")}
            value={text}
            spellCheck={false}
            onChange={(event) => setText(event.target.value)}
            className="h-[40rem] w-full rounded-md border border-line-2 bg-surface p-3 font-mono text-xs leading-relaxed"
          />
        ) : (
          <TemplateChapters form={form} defaultGuide={base.default_guide ?? {}} onChange={setForm} />
        )}
        <aside className="flex min-w-0 flex-col gap-3 xl:sticky xl:top-6">
          <TemplatePreview kind={kind} content={read.ok ? read.content : null} />
          {mode === "form" && base.default_guide ? (
            <p className="flex items-start gap-1.5 text-xs text-ink-2">
              <Icon name="hint" className="mt-0.5 size-3.5 text-accent" />
              {t("admin.template.guide-note", base.default_guide)}
            </p>
          ) : null}
          {mode === "form" ? <TemplateOptions form={form} onChange={setForm} /> : null}
          <p className="text-sm text-ink-2">{t("admin.template.note")}</p>
        </aside>
      </div>
    </div>
  );
}

interface TemplateOptionsProps {
  form: TemplateForm;
  onChange: (form: TemplateForm) => void;
}

function TemplateOptions({ form, onChange }: TemplateOptionsProps) {
  const t = useT();
  return (
    <>
      <fieldset className="flex flex-wrap gap-x-5 gap-y-2.5 rounded-md border border-line bg-surface px-4 py-3.5 text-sm">
        <legend className="float-left mb-1 w-full font-semibold">{t("admin.template.front")}</legend>
        {FRONT_FIELDS.map((field) => (
          <label key={field} className="flex items-center gap-2">
            <input
              type="checkbox"
              data-testid={`template-front-${field}`}
              checked={form.required.includes(field)}
              onChange={(event) => onChange(toggleFrontField(form, field, event.target.checked))}
              className="size-4"
            />
            {t(`admin.template.front.${field}`)}
          </label>
        ))}
      </fieldset>
      <fieldset className="flex flex-col gap-2.5 rounded-md border border-line bg-surface px-4 py-3.5 text-sm">
        <legend className="float-left mb-1 font-semibold">{t("admin.template.steps")}</legend>
        {STEP_NUMBERS.map((steps) => (
          <label key={steps} className="flex items-center gap-2">
            <input type="radio" name="template-steps" data-testid={`template-steps-${steps}`} checked={form.steps === steps} onChange={() => onChange({ ...form, steps })} className="size-4" />
            {t(`admin.template.steps.${steps}`)}
          </label>
        ))}
      </fieldset>
    </>
  );
}
