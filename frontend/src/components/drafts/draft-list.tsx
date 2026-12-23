// AI 초안의 목록 — 장마다 묶고, 확인한 것은 체크로 남아 어디까지 왔는지 보인다. 장의 초안을 한꺼번에 확인할 때는 한 번 묻는다.
"use client";

import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { readRowLabel, type DraftChapter, type DraftItem, type DraftStatus } from "@/lib/draft-focus-model";
import { useT } from "@/lib/i18n";
import { LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";

interface StatusDotProps {
  status: DraftStatus;
  isCurrent: boolean;
}

function StatusDot({ status, isCurrent }: StatusDotProps) {
  if (status === "confirmed") {
    return (
      <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-status-published-ink text-on-primary">
        <Icon name="check" className="size-3" />
      </span>
    );
  }
  const look = isCurrent ? "border-6 border-accent" : status === "making" ? "animate-pulse border border-accent bg-accent-soft" : "border border-line-2";
  return <span className={`size-5 shrink-0 rounded-full ${look}`} />;
}

interface DraftRowProps {
  item: DraftItem;
  isCurrent: boolean;
  onPick: (key: string) => void;
}

function DraftRow({ item, isCurrent, onPick }: DraftRowProps) {
  const t = useT();
  const partner = pickOtherLang(LANG_ORDER, item.lang) ?? item.lang;
  const html = (item.row[partner] ?? item.row[item.lang])?.html ?? "";
  const { number, kind, text } = useMemo(() => readRowLabel(html), [html]);
  const head = kind ? t(`insert.${kind}`) : number;
  return (
    <li>
      <button
        type="button"
        data-testid={`draft-item-${item.key}`}
        data-status={item.status}
        aria-current={isCurrent ? "true" : undefined}
        onClick={() => onPick(item.key)}
        className={`flex w-full items-center gap-3 border-t border-line px-4 py-2.5 text-left text-sm hover:bg-hover aria-[current=true]:bg-accent-soft ${item.status === "confirmed" ? "text-ink-3" : ""}`}
      >
        <StatusDot status={item.status} isCurrent={isCurrent} />
        <span className={`min-w-0 flex-1 truncate ${isCurrent ? "font-semibold" : ""}`}>
          {head ? <span className="mr-1.5 font-semibold tabular-nums">{head}</span> : null}
          {text}
        </span>
        <span className="sr-only">{t(`drafts.status.${item.status}`)}</span>
      </button>
    </li>
  );
}

/** 장 하나를 한꺼번에 확인하려는 것 — 두 글의 해시까지 물을 때의 것이라, 그사이 바뀐 글은 서버가 건너뛴다 */
export interface ConfirmAsk {
  items: readonly DraftItem[];
  changedCount: number; // 글이 바뀌었는데 아직 다시 읽지 않은 것
}

interface DraftListProps {
  chapters: readonly DraftChapter[];
  current: string | null;
  onPick: (key: string) => void;
  listConfirmable: (items: readonly DraftItem[]) => ConfirmAsk; // 한꺼번에 확인해도 되는 것 — 고치는 중인 것은 뺀다
  onConfirmAll: (items: readonly DraftItem[]) => void;
}

export function DraftList({ chapters, current, onPick, listConfirmable, onConfirmAll }: DraftListProps) {
  const t = useT();
  const [asked, setAsked] = useState<({ id: string } & ConfirmAsk) | null>(null); // 모두 확인할지 묻고 있는 장 — 물을 때 화면에 있던 것 그대로다: 묻는 사이 들어온 초안이나 바뀐 글을 읽지 않은 채 확인하지 않게
  return (
    <nav aria-label={t("drafts.list")} data-testid="draft-list" className="min-h-0 overflow-auto rounded-md border border-line bg-surface">
      {chapters.map((chapter) => {
        const id = chapter.id ?? "front";
        const left = chapter.items.filter((item) => item.status === "draft");
        const heading = chapter.heading ? readRowLabel((chapter.heading.ko ?? chapter.heading.en)?.html ?? "") : null;
        return (
          <section key={id} data-testid={`draft-chapter-${id}`}>
            <div className="sticky top-0 z-10 flex min-h-11 items-center justify-between gap-3 border-t border-line bg-sunken px-4 py-1.5 text-sm">
              {asked?.id === id ? (
                <>
                  <span>
                    {t("drafts.confirm-chapter-ask", { n: asked.items.length })}
                    {asked.changedCount > 0 ? <span className="block text-xs text-warn">{t("drafts.confirm-chapter-changed", { n: asked.changedCount })}</span> : null}
                  </span>
                  <span className="flex shrink-0 gap-1.5">
                    <Button size="sm" data-testid={`draft-chapter-no-${id}`} onClick={() => setAsked(null)}>
                      {t("common.cancel")}
                    </Button>
                    <Button
                      size="sm"
                      variant="accent"
                      data-testid={`draft-chapter-yes-${id}`}
                      onClick={() => {
                        setAsked(null);
                        onConfirmAll(asked.items);
                      }}
                    >
                      {t("drafts.confirm-yes")}
                    </Button>
                  </span>
                </>
              ) : (
                <>
                  <h2 className="min-w-0 truncate font-semibold">{heading ? `${heading.number} ${heading.text}`.trim() : t("report.place.front")}</h2>
                  {left.length > 1 ? (
                    <button type="button" data-testid={`draft-chapter-all-${id}`} onClick={() => setAsked({ id, ...listConfirmable(left) })} className="shrink-0 text-accent-soft-ink hover:underline">
                      {t("drafts.confirm-chapter")}
                    </button>
                  ) : null}
                </>
              )}
            </div>
            <ul>
              {chapter.items.map((item) => (
                <DraftRow key={item.key} item={item} isCurrent={item.key === current} onPick={onPick} />
              ))}
            </ul>
          </section>
        );
      })}
    </nav>
  );
}
