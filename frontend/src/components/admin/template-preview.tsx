// 템플릿의 미리보기 — 이대로 저장하면 새 문서가 어떻게 시작하는지 서버가 그린 모습(설계 S19). 치는 동안은 묻지 않고, 새 모습이 오거나 그릴 수 있을 때까지 앞의 것을 둔다.
"use client";

import { useMemo, useState } from "react";

import { PreviewHtml } from "@/components/preview-html";
import { Segmented } from "@/components/ui/segmented";
import { ApiError, describeApiError } from "@/lib/api";
import { previewRuleSet } from "@/lib/api-admin";
import type { PreviewOut } from "@/lib/api-preview";
import { useT, type Translate } from "@/lib/i18n";
import { placeGuides } from "@/lib/preview-html";
import { TEMPLATE_LANGS, type TemplateContent, type TemplateLang } from "@/lib/template-form-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useSettledValue } from "@/lib/use-settled-value";

const QUIET_MS = 500;

/** 저장 · 미리보기의 거절 — 규칙이 틀렸으면 어느 칸인지까지 */
export function describeRulesError(error: unknown, t: Translate): string {
  const detail = error instanceof ApiError && error.code === "rules_invalid" ? ` ${String(error.context.path ?? "")}: ${String(error.context.message ?? "")}` : "";
  return describeApiError(error, t) + detail;
}

interface TemplatePreviewProps {
  kind: string;
  content: TemplateContent | null; // 읽을 수 없는 글이면 null — 앞의 모습을 둔다
}

export function TemplatePreview({ kind, content }: TemplatePreviewProps) {
  const t = useT();
  const [lang, setLang] = useState<TemplateLang>("ko");
  const asked = useSettledValue(content === null ? "" : JSON.stringify(content), QUIET_MS);
  const { data, error } = useApiResource(`${kind}-${asked}`, async () => (asked === "" ? null : previewRuleSet(kind, JSON.parse(asked) as TemplateContent)));
  const [shown, setShown] = useState<Record<TemplateLang, PreviewOut> | null>(null);
  if (data !== null && data !== shown) setShown(data);
  const page = shown?.[lang];
  const html = useMemo(() => (page ? placeGuides(page.html, page.guides) : ""), [page]);

  return (
    <section aria-label={t("admin.template.preview")} data-testid="template-preview" className="flex flex-col rounded-md border border-line bg-surface">
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2">
        <h2 className="text-sm font-semibold">{t("admin.template.preview")}</h2>
        <Segmented
          size="sm"
          label={t("admin.template.preview-lang")}
          value={lang}
          onChange={setLang}
          items={TEMPLATE_LANGS.map((value) => ({ value, label: t(`lang.${value}`), testId: `template-preview-${value}` }))}
        />
      </div>
      {error ? (
        <p data-testid="template-preview-error" role="status" className="border-b border-line px-4 py-2 text-xs text-ink-2">
          {t("admin.template.preview-stale", { reason: describeRulesError(error, t) })}
        </p>
      ) : null}
      <div className={`max-h-[34rem] min-h-40 overflow-auto px-4 py-4 ${error || content === null ? "opacity-60" : ""}`}>
        {shown ? <PreviewHtml html={html} /> : <p className="text-sm text-ink-3">{error ? "" : t("common.loading")}</p>}
      </div>
    </section>
  );
}
