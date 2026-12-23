// 관리 · 템플릿 탭 — 종류마다 판 목록 · 규칙 JSON · 뼈대 en/ko 보기, 새 판(지금 판을 복사한 글 상자 둘).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { ApiError, describeApiError } from "@/lib/api";
import { createRuleSetVersion, listRuleSets, type RuleSetEntry } from "@/lib/api-admin";
import { getNextVersion, groupRuleSetsByKind, parseRulesJson } from "@/lib/admin-model";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";

const TEXTAREA_CLASS = "h-56 w-full rounded-md border border-line-2 bg-surface p-2 font-mono text-xs";
const PRE_CLASS = "max-h-72 overflow-auto rounded-md border border-line bg-hover p-2 font-mono text-xs";

interface NewVersionModalProps {
  base: RuleSetEntry;
  nextVersion: number;
  onClose: () => void;
  onSaved: () => void;
}

function NewVersionModal({ base, nextVersion, onClose, onSaved }: NewVersionModalProps) {
  const t = useT();
  const [rulesText, setRulesText] = useState(() => JSON.stringify(base.rules, null, 2));
  const [skeletonText, setSkeletonText] = useState(() => JSON.stringify(base.skeleton, null, 2));
  const [error, setError] = useState<unknown>(null);
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function handleSave() {
    const rules = parseRulesJson(rulesText);
    const skeleton = parseRulesJson(skeletonText);
    if (!rules.ok || !skeleton.ok) {
      const failed = !rules.ok ? rules : skeleton;
      setError(null);
      setJsonError(t("admin.json-invalid", { message: failed.ok ? "" : failed.message }));
      return;
    }
    setJsonError(null);
    setError(null);
    setIsSaving(true);
    try {
      await createRuleSetVersion(base.kind, { rules: rules.value, skeleton: skeleton.value });
      onSaved();
    } catch (caught) {
      setError(caught);
      setIsSaving(false);
    }
  }

  const detail =
    error instanceof ApiError && error.code === "rules_invalid"
      ? `${String(error.context.path ?? "")}: ${String(error.context.message ?? "")}`
      : null;

  return (
    <Modal
      title={t("admin.templates.new-title", { kind: base.kind, version: nextVersion })}
      onClose={onClose}
      testId="admin-template-modal"
      size="wide"
      footer={
        <>
          <Button onClick={onClose} data-testid="admin-template-cancel">
            {t("common.cancel")}
          </Button>
          <Button variant="primary" onClick={handleSave} disabled={isSaving} data-testid="admin-template-save">
            {t("admin.templates.save")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        {jsonError ? <p data-testid="admin-template-json-error" role="alert" className="text-danger">{jsonError}</p> : null}
        {error ? (
          <p data-testid="admin-template-error" role="alert" className="text-danger">
            {describeApiError(error, t)}
            {detail ? <span className="block font-mono text-xs">{detail}</span> : null}
          </p>
        ) : null}
        <label className="flex flex-col gap-1 text-sm">
          {t("admin.templates.rules")}
          <textarea
            data-testid="admin-template-rules-input"
            className={TEXTAREA_CLASS}
            value={rulesText}
            spellCheck={false}
            onChange={(event) => setRulesText(event.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          {t("admin.templates.skeleton")}
          <textarea
            data-testid="admin-template-skeleton-input"
            className={TEXTAREA_CLASS}
            value={skeletonText}
            spellCheck={false}
            onChange={(event) => setSkeletonText(event.target.value)}
          />
        </label>
      </div>
    </Modal>
  );
}

export function TemplatesTab() {
  const t = useT();
  const { data, error, isLoading, reload } = useApiResource("admin-templates", listRuleSets);
  const [selected, setSelected] = useState<Record<string, number>>({}); // 종류 → 보는 판 번호(없으면 가장 새 판)
  const [editingKind, setEditingKind] = useState<string | null>(null);

  const groups = data ? groupRuleSetsByKind(data) : [];

  return (
    <div data-testid="admin-templates" className="flex flex-col gap-4">
      {error ? <p data-testid="admin-templates-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data && groups.length === 0 ? <p data-testid="admin-templates-empty" className="text-ink-3">{t("admin.templates.empty")}</p> : null}
      {groups.map((group) => {
        const current = group.versions.find((set) => set.version === selected[group.kind]) ?? group.versions[0];
        return (
          <section key={group.kind} data-testid={`admin-kind-${group.kind}`} className="flex flex-col gap-2 rounded-md border border-line bg-surface p-4">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold">{group.kind}</h2>
              <span className="flex-1" />
              {group.versions.map((set) => (
                <Button
                  key={set.id}
                  variant="ghost"
                  aria-pressed={set.id === current.id}
                  className="aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink" // 고른 판은 soft(설계 개편 6.2)
                  data-testid={`admin-version-${group.kind}-${set.version}`}
                  onClick={() => setSelected((prev) => ({ ...prev, [group.kind]: set.version }))}
                >
                  {t("admin.templates.version", { version: set.version })}
                </Button>
              ))}
              <Button
                data-testid={`admin-new-version-${group.kind}`}
                onClick={() => setEditingKind(group.kind)}
              >
                {t("admin.templates.new")}
              </Button>
            </div>
            <p className="text-xs text-ink-3">
              {t("admin.templates.made", { name: current.created_by === "seed" ? t("admin.templates.seed") : current.created_by_name || current.created_by, at: formatDateTime(current.created_at) })}
            </p>
            <h3 className="text-sm font-medium">{t("admin.templates.rules")}</h3>
            <pre data-testid={`admin-rules-${group.kind}`} className={PRE_CLASS}>{JSON.stringify(current.rules, null, 2)}</pre>
            <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
              {(["en", "ko"] as const).map((skeletonLang) => (
                <div key={skeletonLang} className="flex min-w-0 flex-col gap-1">
                  <h3 className="text-sm font-medium">{t(`admin.templates.skeleton-${skeletonLang}`)}</h3>
                  <pre data-testid={`admin-skeleton-${group.kind}-${skeletonLang}`} className={PRE_CLASS}>{current.skeleton[skeletonLang] ?? ""}</pre>
                </div>
              ))}
            </div>
          </section>
        );
      })}
      {editingKind
        ? (() => {
            const group = groups.find((item) => item.kind === editingKind);
            if (!group) return null;
            const base = group.versions.find((set) => set.version === selected[editingKind]) ?? group.versions[0];
            return (
              <NewVersionModal
                key={base.id}
                base={base}
                nextVersion={getNextVersion(group.versions)}
                onClose={() => setEditingKind(null)}
                onSaved={() => {
                  setEditingKind(null);
                  setSelected((prev) => ({ ...prev, [editingKind]: 0 })); // 0은 어느 판도 아니라 새로 읽은 가장 새 판을 보인다
                  reload();
                }}
              />
            );
          })()
        : null}
    </div>
  );
}
