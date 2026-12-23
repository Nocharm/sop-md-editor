// 홈의 "내 할 일" — 서버가 정한 할 일(GET /api/me/todos)을 온 차례로 카드 한 줄에. 카드 전체가 그 일을 할 화면으로 가는 고리이고, 셋이 넘으면 접어 둔다. 없으면 아무것도 보이지 않는다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { listTodos, type Todo } from "@/lib/api-documents";
import { describeListTime, displayPersonNameForLang, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT, type Lang, type Translate } from "@/lib/i18n";
import { buildImportCheckHref, buildThreadHref } from "@/lib/lang-switch-model";
import { buildReviewHref, countDaysLeft, describeDaysLeft, formatShortDate, pickReviewLang } from "@/lib/review-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useKstToday } from "@/lib/use-kst-today";

const SHOWN = 3; // 한 줄 — 더 있으면 "n개 더 보기"
const ICONS: Record<Todo["kind"], IconName> = { review: "people", publish: "check", threads: "edit", import_check: "compare", register: "upload" };

function buildHref(todo: Todo, lang: Lang): string {
  const { document: doc, revision_id: revisionId } = todo;
  if (todo.kind === "review") return buildReviewHref(doc.id, revisionId, pickReviewLang(todo.langs, null, lang) ?? undefined);
  if (todo.kind === "threads" && todo.lang !== null && todo.thread_id !== null) return buildThreadHref(doc.id, revisionId, todo.lang, todo.thread_id);
  if (todo.kind === "import_check") return buildImportCheckHref(doc.id, revisionId);
  return `/documents/${doc.id}`;
}

function describeKind(todo: Todo, t: Translate): string {
  if (todo.kind !== "threads") return t(`home.todo.${todo.kind}`);
  const parts = { suggestions: todo.suggestions, comments: todo.count - todo.suggestions - todo.follow_ups, "follow-ups": todo.follow_ups };
  return Object.entries(parts)
    .filter(([, n]) => n > 0)
    .map(([name, n]) => t(`home.todo.${name}`, { n }))
    .join(" · ");
}

function describeLine(todo: Todo, t: Translate, lang: Lang, today: string): string[] {
  const name = todo.person ? displayPersonNameForLang(todo.person, lang) : null;
  if (todo.kind === "review" && name !== null && todo.due_on !== null) {
    const days = describeDaysLeft(countDaysLeft(todo.due_on, today));
    return [t("review.requested-by", { name }), countDaysLeft(todo.due_on, today) === 0 ? t(days.key) : `${t("review.due", { due: formatShortDate(todo.due_on, today) })} ${t(days.key, days.args)}`];
  }
  if (todo.kind === "threads" && todo.at !== null) return [name === null ? t(`lang.${todo.lang}`) : t("home.todo.left-by", { name }), describeListTime(todo.at, today, t)];
  if (todo.kind === "import_check") return [t("home.todo.import_check.line", { n: todo.count })];
  const rev = formatRevisionLabel(todo, t);
  if (todo.kind === "publish") return [rev, t("home.todo.publish.line")];
  return todo.at === null ? [rev] : [rev, t("home.todo.register.line", { when: describeListTime(todo.at, today, t) })];
}

function TodoCard({ todo }: { todo: Todo }) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const isLate = todo.kind === "review" && todo.due_on !== null && countDaysLeft(todo.due_on, today) < 0;
  return (
    <li className="group relative flex min-w-0 flex-col gap-0.5 rounded-md border border-line-2 bg-surface px-4 pt-3 pb-3.5 hover:border-ink-4 focus-within:border-ink-4">
      <span className={`flex items-center gap-1.5 text-xs font-semibold ${isLate ? "text-warn" : "text-accent-soft-ink"}`}>
        <Icon name={ICONS[todo.kind]} className="size-3.5" />
        {describeKind(todo, t)}
      </span>
      <Link
        href={buildHref(todo, lang)}
        data-testid={`todo-${todo.kind}-${todo.revision_id}`}
        className="mt-0.5 truncate text-base font-semibold tracking-tight after:absolute after:inset-0 after:content-['']"
        title={todo.document.title}
      >
        {todo.document.title}
      </Link>
      <span className="truncate text-sm text-ink-2" title={todo.at ? formatDateTime(todo.at) : undefined}>
        {describeLine(todo, t, lang, today).join(" · ")}
      </span>
      <span className="mt-1.5 flex items-center gap-0.5 text-sm font-semibold group-hover:underline group-hover:underline-offset-4">
        {t(`home.todo.${todo.kind}.action`)}
        <Icon name="chevron-right" className="size-3.5" />
      </span>
    </li>
  );
}

export function TodoCards() {
  const t = useT();
  const { data, error } = useApiResource("todos", listTodos);
  const [isOpen, setIsOpen] = useState(false);

  if (error) {
    return (
      <p data-testid="todos-error" role="status" className="text-xs text-warn">
        {t("home.todos-error", { reason: describeApiError(error, t) })}
      </p>
    );
  }
  if (!data || data.length === 0) return null; // 읽는 동안에도 자리를 잡지 않는다 — 할 일이 없는 사람이 대부분이다
  const hidden = data.length - SHOWN;
  return (
    <section data-testid="todos" aria-label={t("home.todos")} className="flex flex-col gap-2">
      <div className="flex h-7 items-center gap-2">
        <h2 className="text-sm font-semibold">
          {t("home.todos")} <span className="font-normal text-ink-3 tabular-nums">{data.length}</span>
        </h2>
        {hidden > 0 ? (
          <Button size="sm" variant="ghost" data-testid="todos-more" aria-expanded={isOpen} onClick={() => setIsOpen((open) => !open)}>
            {isOpen ? t("home.todos.less") : t("home.todos.more", { n: hidden })}
          </Button>
        ) : null}
      </div>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {(isOpen ? data : data.slice(0, SHOWN)).map((todo) => (
          <TodoCard key={`${todo.kind}-${todo.revision_id}-${todo.lang ?? ""}`} todo={todo} />
        ))}
      </ul>
    </section>
  );
}
