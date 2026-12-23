// 의견 칸 — 거르기 한 줄(열린 것/모두와 그 수 · 사람 · 이 문단만)과 카드 목록. 자료 · 고른 카드 · 처리기 · 카드마다 하던 일(쓰던 답글 · 고치던 글 · 보내는 중 · 안 된 까닭)은 부르는 쪽(검토 화면 · 편집 화면)이 주고, 여기서는 거르기만 든다.
// 고른 카드와 하던 일이 있는 카드는 거르기에 걸려도 남기고, 그 사이 지워진 의견에 쓰던 글은 목록 위에 까닭과 함께 남긴다. 밖에서 고르면(미리보기의 칠한 글 · 주소의 ?thread) 그 카드로 굴린다.
"use client";

import { useMemo, useState, type ReactNode } from "react";

import { IconButton } from "@/components/ui/icon-button";
import { IconTile } from "@/components/ui/icon-tile";
import { Select } from "@/components/ui/select";
import { Tag } from "@/components/ui/tag";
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
import { useFocusMove } from "@/lib/use-focus-move";
import { useReveal } from "@/lib/use-reveal";
import type { CardWorkStore } from "@/lib/use-unsent-work";

import { ThreadCard } from "./thread-card";
import { UnsentNote } from "./unsent-note";

interface ThreadPanelProps {
  threads: readonly ThreadView[] | null; // null = 아직 못 읽음
  error: unknown; // 다시 읽기가 실패해도 목록은 지난 것을 둔다
  selectedId: number | null;
  revealKey: string | null; // 고를 때마다 새 값 — 이 값이 바뀌면 고른 카드로 굴린다
  focusKey?: string | null; // 이 값이 바뀌면 고른 카드로 포커스를 — 방금 남긴 의견(쓰기 칸이 사라진 자리)
  focusBlockId: string | null; // "이 문단만"의 문단 — 고른 의견 · 누른 문단(편집 화면이면 커서의 블록), 없으면 단추가 꺼진다
  canWrite: boolean; // 새 의견을 남길 수 있는가 — 빈 목록의 안내 글만 가른다
  work: CardWorkStore; // 카드마다 하던 일(use-unsent-work) — 칸이 내려가도 남는다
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
  const { works, update } = work;

  const people = useMemo(() => listThreadPeople(threads ?? []), [threads]);
  const shownPerson = people.some((person) => person.login_id === personId) ? personId : null; // 그 사람의 의견이 모두 지워졌으면 모두로
  const isBlockFiltered = isBlockOnly && focusBlockId !== null;
  const shownCount = scope === "open" ? countOpen(threads ?? []) : (threads ?? []).length;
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
      <div className="flex flex-wrap items-center gap-x-1 gap-y-1 border-b border-line py-1.5 pr-2 pl-1">
        <Select
          size="sm"
          look="ghost"
          data-testid="review-filter-state"
          aria-label={t("review.filter.state")}
          value={scope}
          onChange={(value) => setScope(value === "all" ? "all" : "open")}
          options={[{ value: "open", label: t("review.filter.open") }, { value: "all", label: t("review.filter.all") }]}
          className="font-semibold"
        />
        <Tag tone={shownCount > 0 ? "accent" : "off"} testId="review-count" className="tabular-nums">
          {shownCount}
        </Tag>
        <Select
          size="sm"
          look="ghost"
          icon="person"
          data-testid="review-filter-person"
          aria-label={t("review.filter.person")}
          value={shownPerson ?? ""}
          onChange={(value) => setPersonId(value || null)}
          options={[{ value: "", label: t("review.filter.everyone") }, ...people.map((person) => ({ value: person.login_id, label: displayPersonNameForLang(person, lang), hint: displayDepartmentForLang(person, lang) || undefined }))]}
          className="ml-auto max-w-40"
        />
        <IconButton icon="filter" label={t("review.filter.block")} tipSide="left" data-testid="review-filter-block" aria-pressed={isBlockFiltered} disabled={focusBlockId === null} onClick={() => setIsBlockOnly((isOnly) => !isOnly)} />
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
          <div className="flex items-center gap-2.5 px-1 py-2 text-sm text-ink-3">
            <IconTile name="chat" size="sm" />
            <p data-testid="review-empty">{emptyText}</p>
          </div>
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
