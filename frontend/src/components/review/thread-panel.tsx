// 의견 칸 — 열린 수 · 거르기(열린 것/모두 · 사람 · 이 문단만)와 카드 목록. 자료 · 고른 카드 · 처리기는 부르는 쪽(검토 화면 · 편집 화면)이 주고, 거르기와 쓰던 답글만 여기서 든다.
// 고른 카드와 답글을 쓰던 카드는 거르기에 걸려도 남기고, 밖에서 고르면(미리보기의 칠한 글 · 주소의 ?thread) 그 카드로 굴린다.
"use client";

import { useMemo, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { ThreadAction, ThreadView } from "@/lib/api-review";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { countOpen, displayDepartmentForLang, filterThreads, listThreadPeople, type ThreadRequest } from "@/lib/review-model";
import { useReveal } from "@/lib/use-reveal";

import { ThreadCard } from "./thread-card";

const SELECT_CLASS = "h-7 w-full min-w-0 rounded-md border border-line-2 bg-surface px-1.5 text-xs text-ink-2";

interface ThreadPanelProps {
  threads: readonly ThreadView[] | null; // null = 아직 못 읽음
  error: unknown; // 다시 읽기가 실패해도 목록은 지난 것을 둔다
  selectedId: number | null;
  revealKey: string | null; // 고를 때마다 새 값 — 이 값이 바뀌면 고른 카드로 굴린다
  focusBlockId: string | null; // "이 문단만"의 문단 — 고른 의견 · 누른 문단(편집 화면이면 커서의 블록), 없으면 단추가 꺼진다
  canWrite: boolean; // 새 의견을 남길 수 있는가 — 빈 목록의 안내 글만 가른다
  hiddenActions?: readonly ThreadAction[];
  buildOpenHref?: (thread: ThreadView) => string;
  top?: ReactNode; // 거르기 위 — 편집 화면의 차수 요약 자리
  composer?: ReactNode; // 목록 맨 위 — 새 의견 쓰기
  onSelect: (thread: ThreadView) => void;
  onRequest: (thread: ThreadView, request: ThreadRequest) => Promise<void>;
}

export function ThreadPanel({
  threads,
  error,
  selectedId,
  revealKey,
  focusBlockId,
  canWrite,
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
  const [replyDrafts, setReplyDrafts] = useState<Readonly<Record<number, string>>>({});
  const [list, setList] = useState<HTMLDivElement | null>(null);

  const people = useMemo(() => listThreadPeople(threads ?? []), [threads]);
  const shownPerson = people.some((person) => person.login_id === personId) ? personId : null; // 그 사람의 의견이 모두 지워졌으면 모두로
  const isBlockFiltered = isBlockOnly && focusBlockId !== null;
  const keepIds = new Set(Object.entries(replyDrafts).flatMap(([id, text]) => (text ? [Number(id)] : [])));
  if (selectedId !== null) keepIds.add(selectedId);
  const visible = filterThreads(threads ?? [], { state: scope, personId: shownPerson, blockId: isBlockFiltered ? focusBlockId : null }, keepIds);
  useReveal(list, revealKey, (pane) => pane.querySelector(`[data-thread-id="${selectedId}"]`), "nearest");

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
            replyDraft={replyDrafts[thread.id] ?? ""}
            hiddenActions={hiddenActions}
            openHref={buildOpenHref?.(thread)}
            onSelect={onSelect}
            onReplyDraftChange={(text) => setReplyDrafts((drafts) => ({ ...drafts, [thread.id]: text }))}
            onRequest={onRequest}
          />
        ))}
      </div>
    </section>
  );
}
