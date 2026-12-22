// 의견 칸 — 열린 수 · 거르기(열린 것/모두 · 사람 · 이 문단만)와 카드 목록. 자료 · 고른 카드 · 처리기는 부르는 쪽(검토 화면 · 편집 화면)이 주고, 여기서는 거르기와 카드마다 하던 일(쓰던 답글 · 고치던 글 · 보내는 중 · 안 된 까닭)을 든다.
// 고른 카드와 하던 일이 있는 카드는 거르기에 걸려도 남기고, 그 사이 지워진 의견에 쓰던 글은 목록 위에 까닭과 함께 남긴다. 밖에서 고르면(미리보기의 칠한 글 · 주소의 ?thread) 그 카드로 굴린다.
"use client";

import { useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { ThreadAction, ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import {
  clearSentWork,
  countOpen,
  displayDepartmentForLang,
  filterThreads,
  hasUnsentText,
  isCardInUse,
  listThreadPeople,
  NO_WORK,
  readUnsentText,
  type ThreadRequest,
} from "@/lib/review-model";
import { useCardWork, type CardWorkStore } from "@/lib/use-card-work";
import { useFocusMove } from "@/lib/use-focus-move";
import { useReveal } from "@/lib/use-reveal";

import { ThreadCard } from "./thread-card";
import { UnsentNote } from "./unsent-note";

const SELECT_CLASS = "h-7 w-full min-w-0 rounded-md border border-line-2 bg-surface px-1.5 text-xs text-ink-2";

interface ThreadPanelProps {
  threads: readonly ThreadView[] | null; // null = 아직 못 읽음
  error: unknown; // 다시 읽기가 실패해도 목록은 지난 것을 둔다
  selectedId: number | null;
  revealKey: string | null; // 고를 때마다 새 값 — 이 값이 바뀌면 고른 카드로 굴린다
  focusKey?: string | null; // 이 값이 바뀌면 고른 카드로 포커스를 — 방금 남긴 의견(쓰기 칸이 사라진 자리)
  focusBlockId: string | null; // "이 문단만"의 문단 — 고른 의견 · 누른 문단(편집 화면이면 커서의 블록), 없으면 단추가 꺼진다
  canWrite: boolean; // 새 의견을 남길 수 있는가 — 빈 목록의 안내 글만 가른다
  work?: CardWorkStore; // 카드마다 하던 일(use-card-work) — 칸이 내려가도 남겨야 하는 화면이 위에서 들고 넘긴다. 없으면 칸이 스스로 든다
  hiddenActions?: readonly ThreadAction[];
  buildOpenHref?: (thread: ThreadView) => string;
  top?: ReactNode; // 거르기 위 — 편집 화면의 차수 요약 자리
  composer?: ReactNode; // 목록 맨 위 — 새 의견 쓰기
  onSelect: (thread: ThreadView) => void;
  onRequest: (thread: ThreadView, request: ThreadRequest) => Promise<void>; // 못 하면 던진다 — 까닭은 카드가 보인다. thread는 누를 때 카드가 보이던 것
}

export function ThreadPanel({
  threads,
  error,
  selectedId,
  revealKey,
  focusKey = null,
  focusBlockId,
  canWrite,
  work,
  hiddenActions,
  buildOpenHref,
  top,
  composer,
  onSelect,
  onRequest,
}: ThreadPanelProps) {
  const t = useT();
  const [lang] = useLang();
  const [scope, setScope] = useState<"open" | "all">("open");
  const [personId, setPersonId] = useState<string | null>(null);
  const [isBlockOnly, setIsBlockOnly] = useState(false);
  const [list, setList] = useState<HTMLDivElement | null>(null);
  const ownWork = useCardWork();
  const { works, update } = work ?? ownWork;

  const people = useMemo(() => listThreadPeople(threads ?? []), [threads]);
  const shownPerson = people.some((person) => person.login_id === personId) ? personId : null; // 그 사람의 의견이 모두 지워졌으면 모두로
  const isBlockFiltered = isBlockOnly && focusBlockId !== null;
  const workEntries = Object.entries(works).map(([id, entry]) => ({ id: Number(id), entry }));
  const keepIds = new Set(workEntries.flatMap(({ id, entry }) => (isCardInUse(entry) ? [id] : [])));
  if (selectedId !== null) keepIds.add(selectedId);
  const visible = filterThreads(threads ?? [], { state: scope, personId: shownPerson, blockId: isBlockFiltered ? focusBlockId : null }, keepIds);
  const orphans = threads === null ? [] : workEntries.filter(({ id, entry }) => hasUnsentText(entry) && !threads.some((thread) => thread.id === id)); // 의견은 지워졌는데 거기 쓰던 글이 남았다
  useReveal(list, revealKey, (pane) => pane.querySelector(`[data-thread-id="${selectedId}"]`), "nearest");
  useFocusMove(list, focusKey, (pane) => pane.querySelector<HTMLElement>(`[data-thread-id="${selectedId}"]`));

  async function runRequest(thread: ThreadView, request: ThreadRequest): Promise<void> {
    update(thread.id, { isBusy: true, error: null });
    try {
      await onRequest(thread, request);
      update(thread.id, { isBusy: false, ...clearSentWork(thread, request) });
    } catch (caught) {
      update(thread.id, { isBusy: false, error: caught });
    }
  }

  let emptyText: string | null = null;
  if (threads !== null && visible.length === 0) {
    if (threads.length === 0) emptyText = t(canWrite ? "review.empty-hint" : "review.empty");
    else emptyText = t(shownPerson === null && !isBlockFiltered ? "review.empty-open" : "review.empty-filter");
  }

  return (
    <section data-testid="review-panel" aria-label={t("review.panel")} className="flex h-full min-h-0 min-w-0 flex-col rounded-md border border-line bg-surface">
      {top}
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-1.5 border-b border-line px-3 py-2">
        <h2 className="text-sm font-semibold">
          {t("review.open-comments")} <span data-testid="review-count">{countOpen(threads ?? [])}</span>
        </h2>
        <select
          data-testid="review-filter-state"
          aria-label={t("review.filter.state")}
          value={scope}
          onChange={(event) => setScope(event.target.value === "all" ? "all" : "open")}
          className={SELECT_CLASS}
        >
          <option value="open">{t("review.filter.open")}</option>
          <option value="all">{t("review.filter.all")}</option>
        </select>
        <select
          data-testid="review-filter-person"
          aria-label={t("review.filter.person")}
          value={shownPerson ?? ""}
          onChange={(event) => setPersonId(event.target.value || null)}
          className={SELECT_CLASS}
        >
          <option value="">{t("review.filter.everyone")}</option>
          {people.map((person) => (
            <option key={person.login_id} value={person.login_id}>
              {[displayPersonNameForLang(person, lang), displayDepartmentForLang(person, lang)].filter(Boolean).join(" · ")}
            </option>
          ))}
        </select>
        <Button
          size="sm"
          data-testid="review-filter-block"
          aria-pressed={isBlockFiltered}
          disabled={focusBlockId === null}
          className="aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink"
          onClick={() => setIsBlockOnly((isOnly) => !isOnly)}
        >
          {t("review.filter.block")}
        </Button>
      </div>
      <div ref={setList} className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-2">
        {composer ? <div className="rounded-md border border-ink bg-surface px-3 py-2.5">{composer}</div> : null}
        {error ? (
          <p data-testid="review-threads-error" role="alert" className="px-1 text-xs text-danger">
            {t("review.threads-error", { reason: describeApiError(error, t) })}
          </p>
        ) : null}
        {orphans.map(({ id, entry }) => (
          <div key={id} className="border-l-2 border-warn bg-sunken px-3 py-2">
            <UnsentNote testId={`review-orphan-${id}`} reason={t("review.text-orphaned")} text={readUnsentText(entry)} isTextShown onDiscard={() => update(id, NO_WORK)} />
          </div>
        ))}
        {threads === null && !error ? (
          <p data-testid="review-threads-loading" className="px-1 text-sm text-ink-3">
            {t("common.loading")}
          </p>
        ) : null}
        {emptyText ? (
          <p data-testid="review-empty" className="px-1 py-2 text-sm text-ink-3">
            {emptyText}
          </p>
        ) : null}
        {visible.map((thread) => (
          <ThreadCard
            key={thread.id}
            thread={thread}
            isSelected={thread.id === selectedId}
            work={works[thread.id] ?? NO_WORK}
            hiddenActions={hiddenActions}
            openHref={buildOpenHref?.(thread)}
            onSelect={onSelect}
            onWork={(change) => update(thread.id, change)}
            onRequest={(request) => runRequest(thread, request)}
          />
        ))}
      </div>
    </section>
  );
}
