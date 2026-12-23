// 다시 들여오기의 미리보기에서 — 어느 판에 들어가고 무엇이 바뀌고 무엇이 지켜지는지, 지금 적용할 수 없으면 그 까닭. 모두 서버가 준 것(ImportView.target)이다: 머리 칸을 고르는 곳이 아니라
// 지금 판의 값이 지켜진다고 보이는 곳이라 입력은 없다.
"use client";

import type { DocLang, SourceMeta } from "@/lib/api-documents";
import type { ImportView, ReimportTarget } from "@/lib/api-imports";
import { displayPersonName, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";

interface ReimportPanelProps {
  target: ReimportTarget;
  langs: ImportView["langs"]; // 이번 Word에 있는 언어
}

export function ReimportPanel({ target, langs }: ReimportPanelProps) {
  const t = useT();
  const [uiLang] = useLang();
  const current = new Map(target.sources.map((source) => [source.lang, source]));

  function describeSource(lang: DocLang, source: SourceMeta): string {
    const name = displayPersonName({ korean_name: "", name: source.author_name, login_id: source.author_login });
    return t("imports.reimport.source", { lang: t(`lang.${lang}`), version: source.version, name, when: formatDateTime(source.updated_at, uiLang) });
  }

  return (
    <section data-testid="reimport-target" data-mode={target.mode} aria-labelledby="reimport-target-title" className="flex flex-col gap-2 rounded-md border border-line p-3 text-sm">
      <h2 id="reimport-target-title" className="font-semibold">
        {t("imports.reimport.title")}
      </h2>
      <p>{t(`imports.reimport.${target.mode}`)}</p>
      {target.edited_revs.length > 0 ? (
        <p data-testid="reimport-edited" className="text-warn">
          {t("imports.reimport.edited", { revs: target.edited_revs.join(", ") })}
        </p>
      ) : null}
      {target.refusal ? (
        <p data-testid="reimport-refusal" role="alert" className="text-danger">
          {t(`rule.${target.refusal}`)}
        </p>
      ) : null}
      <ul className="flex flex-col gap-0.5 text-xs text-ink-2">
        {langs.map((lang) => {
          const source = current.get(lang);
          return (
            <li key={lang} data-testid={`reimport-source-${lang}`} data-change={source ? "changed" : "added"}>
              {source ? describeSource(lang, source) : t("imports.reimport.added", { lang: t(`lang.${lang}`) })}
            </li>
          );
        })}
        {target.kept_langs.map((lang) => (
          <li key={lang} data-testid={`reimport-source-${lang}`} data-change="kept" className="text-warn">
            {t("imports.reimport.kept", { lang: t(`lang.${lang}`) })}
            {target.broken_pairs > 0 ? ` — ${t("imports.reimport.broken-pairs", { count: target.broken_pairs })}` : null}
          </li>
        ))}
      </ul>
      <p className="text-xs text-ink-2">{t("imports.reimport.keeps")}</p>
      {target.head.length > 0 ? (
        <table data-testid="reimport-head" className="w-full table-fixed text-xs">
          <caption className="mb-1 text-left text-ink-3">{t("imports.reimport.head")}</caption>
          <thead className="text-left text-ink-3">
            <tr>
              <th scope="col" className="w-24 pr-2 font-medium">
                {t("imports.reimport.head.field")}
              </th>
              <th scope="col" className="pr-2 font-medium">
                {t("imports.reimport.head.current")}
              </th>
              <th scope="col" className="font-medium">
                {t("imports.reimport.head.word")}
              </th>
            </tr>
          </thead>
          <tbody>
            {target.head.map(({ lang, name, current: kept, word }) => (
              <tr key={`${lang}-${name}`} data-testid={`reimport-head-${lang}-${name}`} className="border-t border-line align-top">
                <th scope="row" className="py-1 pr-2 text-left font-normal">
                  {t(`imports.meta.field.${name}`)} <span className="text-ink-3">{lang.toUpperCase()}</span>
                </th>
                <td className="py-1 pr-2 [overflow-wrap:anywhere]">{kept || "—"}</td>
                <td className="py-1 text-ink-3 [overflow-wrap:anywhere]">{word}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
