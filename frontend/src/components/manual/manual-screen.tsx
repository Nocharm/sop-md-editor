// 매뉴얼 화면(/manual) — 왼쪽은 찾기와 차례, 오른쪽은 고른 절 하나. 어느 절인지는 주소의 #자리라 그대로 건넬 수 있고, 모르는 자리면 첫 절이다.
"use client";

import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Icon } from "@/components/ui/icons";
import { useLang, useT } from "@/lib/i18n";
import { findSections, listVisibleSections, MANUAL_LANG, type ManualImageSizes, type ManualSection } from "@/lib/manual";
import { useHash, useRevealCurrent, useScrollTopOnChange } from "@/lib/use-hash";
import { useMe } from "@/lib/use-me";

import { ManualText } from "./manual-text";

interface TocProps {
  sections: readonly ManualSection[];
  currentId: string;
}

function Toc({ sections, currentId }: TocProps) {
  const t = useT();
  const [query, setQuery] = useState("");
  const isSearching = query.trim() !== "";
  const found = findSections(sections, query);
  const listRef = useRevealCurrent(currentId);
  const link = (section: ManualSection) => (
    <a
      key={section.id}
      href={`#${section.id}`}
      data-testid={`manual-toc-${section.id}`}
      aria-current={section.id === currentId ? "page" : undefined}
      className={`block rounded-md px-2.5 py-1.5 text-sm ${section.id === currentId ? "bg-accent-soft font-semibold text-accent-soft-ink" : "text-ink-2 hover:bg-hover"}`}
    >
      {section.title}
    </a>
  );
  return (
    <div className="flex flex-col gap-3 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] print:hidden">
      <label className="relative block">
        <Icon name="search" className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-ink-3" />
        <input
          type="search"
          data-testid="manual-search"
          aria-label={t("manual.search")}
          placeholder={t("manual.search")}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="h-9 w-full rounded-md border border-line-2 bg-surface pr-2 pl-8 text-sm placeholder:text-ink-3"
        />
      </label>
      <nav ref={listRef} aria-label={t("manual.contents")} lang={MANUAL_LANG} className="flex max-h-56 flex-col overflow-y-auto p-0.5 lg:max-h-none">
        {isSearching
          ? found.map(link)
          : sections.map((section, index) => (
              <div key={section.id} className="contents">
                {section.group !== sections[index - 1]?.group ? <p className={`mb-1 px-2.5 text-xs font-medium text-ink-3 ${index === 0 ? "" : "mt-4"}`}>{section.group}</p> : null}
                {link(section)}
              </div>
            ))}
      </nav>
      <p role="status" data-testid="manual-search-status" className="px-2.5 text-sm text-ink-3 empty:sr-only">
        {isSearching && found.length === 0 ? t("manual.no-match") : ""}
      </p>
    </div>
  );
}

interface StepLinkProps {
  section: ManualSection | undefined;
  direction: "previous" | "next";
}

function StepLink({ section, direction }: StepLinkProps) {
  const t = useT();
  if (!section) return <span />;
  return (
    <a href={`#${section.id}`} data-testid={`manual-${direction}`} className={`flex flex-col gap-0.5 rounded-md border border-line px-4 py-2.5 hover:bg-hover ${direction === "next" ? "items-end text-right" : ""}`}>
      <span className="text-xs text-ink-3">{t(`manual.${direction}`)}</span>
      <span lang={MANUAL_LANG} className="text-sm font-medium">
        {section.title}
      </span>
    </a>
  );
}

interface ManualScreenProps {
  sections: readonly ManualSection[];
  imageSizes: ManualImageSizes;
}

export function ManualScreen({ sections, imageSizes }: ManualScreenProps) {
  const t = useT();
  const [lang] = useLang();
  const { me } = useMe();
  const hash = useHash();
  const visible = listVisibleSections(sections, me?.is_sysadmin ?? false);
  const at = Math.max(0, visible.findIndex(({ id }) => id === hash));
  const current = visible[at];
  useScrollTopOnChange(current.id);
  return (
    <div className="mx-auto grid max-w-5xl items-start gap-x-10 gap-y-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <Toc sections={visible} currentId={current.id} />
      <article data-testid="manual-section" data-section={current.id} className="flex min-w-0 max-w-3xl flex-col gap-5">
        {lang === MANUAL_LANG ? null : (
          <p data-testid="manual-korean-only" className="text-sm text-ink-3">
            {t("manual.korean-only")}
          </p>
        )}
        <div lang={MANUAL_LANG} className="flex flex-col gap-5">
          <PageHeader crumbs={[{ label: t("manual.title") }, { label: current.group }]} title={current.title} />
          <ManualText key={current.id} blocks={current.blocks} imageSizes={imageSizes} />
        </div>
        <nav aria-label={t("manual.steps")} className="mt-6 grid grid-cols-2 gap-3 border-t border-line pt-5 print:hidden">
          <StepLink section={visible[at - 1]} direction="previous" />
          <StepLink section={visible[at + 1]} direction="next" />
        </nav>
      </article>
    </div>
  );
}
