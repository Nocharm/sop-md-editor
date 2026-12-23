// 언어 탭 — 화면 머리 메타 줄 오른쪽의 작은 분할 단추 [English | 한국어 | 짝 보기 | 점검 보고서](D26 · U16 · S16)와 더할 수 있는 언어의 흐린 "+ 한국어". 검토 화면은 언어만 보인다(hasWork).
// 있는 언어 · 더할 언어는 서버 값(sources · addable_langs)을 그리기만 한다. Alt+L은 부르는 쪽이 듣고(use-lang-shortcut), 여기는 탭 묶음의 툴팁 · aria-keyshortcuts로 알린다.
import type { DocLang } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { orderLangs } from "@/lib/lang-switch-model";

export type LangTabTarget = DocLang | "pairs" | "report";

interface LangTabsProps {
  langs: DocLang[]; // 판에 있는 원문의 언어(서버 차례 그대로 받아 영어 먼저 놓는다)
  addable: DocLang[]; // 서버 판정(addable_langs) — 이 사람이 지금 더할 수 있는 언어
  current: LangTabTarget;
  busy: boolean; // 바꾸는 중(두 번 옮기지 않게)이거나 판을 얼리는 중 — 모든 단추를 막는다
  hasWork?: boolean; // 짝 보기(두 언어일 때) · 점검 보고서 — 검토 화면에는 없다
  openCounts?: Partial<Record<DocLang, number>>; // 언어마다 열린 의견 — 지금 보지 않는 언어의 탭에 적는다(한국어에서 받은 고침이 영어의 할 일로 남는데 한국어 화면에서는 보이지 않는다)
  onSelect: (target: LangTabTarget) => void; // 지금 탭은 부르지 않는다
  onAdd: (lang: DocLang) => void;
}

// 고른 탭은 soft 바탕(설계 개편 6.2 — 검정은 주 단추에만)
const TAB_CLASS =
  "inline-flex h-7 items-center px-2.5 text-xs whitespace-nowrap text-ink-2 hover:bg-hover disabled:opacity-50 aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-soft-ink";

export function LangTabs({ langs, addable, current, busy, hasWork = true, openCounts = {}, onSelect, onAdd }: LangTabsProps) {
  const t = useT();
  const ordered = orderLangs(langs);
  const canSwitch = ordered.length > 1; // Alt+L · 짝 보기는 두 언어일 때만
  const tabs: LangTabTarget[] = hasWork ? [...ordered, ...(canSwitch ? (["pairs"] as const) : []), "report"] : ordered;
  return (
    <div
      data-testid="lang-tabs"
      role="group"
      aria-label={t("lang-tabs.label")}
      title={canSwitch ? t("lang-tabs.shortcut") : undefined}
      aria-keyshortcuts={canSwitch ? "Alt+L" : undefined}
      className="ml-2 flex flex-wrap items-center gap-1"
    >
      <div className="inline-flex divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface">
        {tabs.map((tab) => (
          <button
            key={tab}
            type="button"
            data-testid={`lang-tab-${tab}`}
            aria-current={tab === current ? "page" : undefined}
            disabled={busy}
            onClick={() => {
              if (tab !== current) onSelect(tab);
            }}
            className={TAB_CLASS}
          >
            {tab === "pairs" || tab === "report" ? t(`lang-tabs.${tab}`) : t(`lang.${tab}`)}
            {tab !== "pairs" && tab !== "report" && tab !== current && (openCounts[tab] ?? 0) > 0 ? (
              <span data-testid={`lang-tab-open-${tab}`} title={t("lang-tabs.open-comments", { n: openCounts[tab] ?? 0 })} className="ml-1.5 rounded-full bg-accent-soft px-1.5 font-medium text-accent-soft-ink tabular-nums">
                {openCounts[tab]}
                <span className="sr-only"> {t("lang-tabs.open-comments", { n: openCounts[tab] ?? 0 })}</span>
              </span>
            ) : null}
          </button>
        ))}
      </div>
      {orderLangs(addable).map((lang) => (
        <button
          key={lang}
          type="button"
          data-testid={`lang-add-${lang}`}
          disabled={busy}
          onClick={() => onAdd(lang)}
          className="inline-flex h-7 items-center rounded-md px-2 text-xs whitespace-nowrap text-ink-3 hover:bg-hover hover:text-ink disabled:opacity-50"
        >
          {t("lang-tabs.add", { lang: t(`lang.${lang}`) })}
        </button>
      ))}
    </div>
  );
}
