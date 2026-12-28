// 홈의 "내 할 일" — 서버가 정한 할 일(GET /api/me/todos)을 온 차례로 카드 한 줄에: 그림과 왼쪽 띠의 색이 종류를, 오른쪽 칩이 기한이나 때를 말한다. 카드 전체가 그 일을 할 화면으로 가는 고리이고, 셋이 넘으면 접어 둔다. 없으면 아무것도 보이지 않는다.
"use client";

import Link from "next/link";
import { useState } from "react";

import { Button, buttonClass } from "@/components/ui/button";
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { listTodos, type Todo } from "@/lib/api-documents";
import { describeListTime, displayPersonNameForLang, formatDateTime, formatRevisionLabel } from "@/lib/documents-model";
import { useLang, useT, type Lang, type Translate } from "@/lib/i18n";
import { buildImportCheckHref, buildThreadHref } from "@/lib/lang-switch-model";
import { buildReviewHref, countDaysLeft, describeDaysLeft, formatShortDate, pickReviewLang } from "@/lib/review-model";
import { useLoginId } from "@/lib/signed-in-user";
import { useApiResource } from "@/lib/use-api-resource";
import { useKstToday } from "@/lib/use-kst-today";

const SHOWN = 3; // 한 줄 — 더 있으면 "n개 더 보기"

interface TodoLook {
  icon: IconName;
  tone: TileTone;
  bar: string; // 왼쪽 띠 — 띠 쪽 모서리는 직각
}

const LOOKS: Record<Todo["kind"], TodoLook> = {
  review: { icon: "people", tone: "accent", bar: "border-l-accent" },
  threads: { icon: "chat", tone: "accent", bar: "border-l-accent" },
  import_check: { icon: "compare", tone: "warn", bar: "border-l-warn-mark" },
  register: { icon: "upload", tone: "warn", bar: "border-l-warn-mark" },
  publish: { icon: "check", tone: "ok", bar: "border-l-status-published-ink" },
};
const LATE_LOOK = { tone: "bad", bar: "border-l-danger" } as const;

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

interface TodoFact {
  text: string;
  tone: TagTone;
  title?: string;
}

/** 오른쪽 칩 하나 — 검토면 기한(하루 안이면 눈에 띄게), 나머지는 언제부터 기다리는지나 얼마나 남았는지 */
function describeFact(todo: Todo, t: Translate, today: string): TodoFact | null {
  if (todo.kind === "review") {
    if (todo.due_on === null) return null;
    const left = countDaysLeft(todo.due_on, today);
    const days = describeDaysLeft(left);
    return { text: t(days.key, days.args), tone: left < 0 ? "bad" : left <= 1 ? "warn" : "accent", title: t("review.due", { due: formatShortDate(todo.due_on, today) }) };
  }
  if (todo.kind === "import_check") return { text: t("home.todo.import_check.line", { n: todo.count }), tone: "warn" };
  if (todo.kind === "publish") return { text: t("home.todo.publish.line"), tone: "ok" };
  if (todo.at === null) return null;
  const when = describeListTime(todo.at, today, t);
  return { text: todo.kind === "register" ? t("home.todo.register.line", { when }) : when, tone: "plain", title: formatDateTime(todo.at) };
}

function describeFrom(todo: Todo, t: Translate, lang: Lang): string {
  const name = todo.person ? displayPersonNameForLang(todo.person, lang) : null;
  if (todo.kind === "review" && name !== null) return t("review.requested-by", { name });
  if (todo.kind === "threads") return name === null ? t(`lang.${todo.lang}`) : t("home.todo.left-by", { name });
  return formatRevisionLabel(todo, t);
}

function TodoCard({ todo }: { todo: Todo }) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const fact = describeFact(todo, t, today);
  const { icon, tone, bar } = fact?.tone === "bad" ? { ...LOOKS[todo.kind], ...LATE_LOOK } : LOOKS[todo.kind];
  return (
    <li className={`group relative grid min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3.5 rounded-r-md border border-l-3 border-line-2 bg-surface px-4 py-3 hover:bg-hover/60 ${bar}`}>
      <IconTile name={icon} tone={tone} />
      <span className="flex min-w-0 flex-col">
        <span className="truncate text-xs text-ink-2">{describeKind(todo, t)}</span>
        <Link
          href={buildHref(todo, lang)}
          data-testid={`todo-${todo.kind}-${todo.revision_id}`}
          className="truncate text-base leading-snug font-semibold tracking-tight after:absolute after:inset-0 after:content-['']"
          title={todo.document.title}
        >
          {todo.document.title}
        </Link>
        <span className="truncate text-xs text-ink-2">{describeFrom(todo, t, lang)}</span>
      </span>
      <span className="flex flex-col items-end gap-1.5">
        {fact ? (
          <Tag tone={fact.tone} title={fact.title} className="relative">
            {fact.text}
          </Tag>
        ) : null}
        <span className={`${buttonClass("secondary", "sm")} group-hover:border-ink-4`}>
          {t(`home.todo.${todo.kind}.action`)}
          <Icon name="chevron-right" className="size-3" />
        </span>
      </span>
    </li>
  );
}

export function TodoCards() {
  const t = useT();
  const { data, error } = useApiResource("todos", listTodos, { keepFor: useLoginId() });
  const [isOpen, setIsOpen] = useState(false);

  const errorLine = error ? (
    <p data-testid="todos-error" role="status" className="text-xs text-warn">
      {t("home.todos-error", { reason: describeApiError(error, t) })}
    </p>
  ) : null;
  if (!data || data.length === 0) return errorLine; // 읽는 동안에도 자리를 잡지 않는다 — 할 일이 없는 사람이 대부분이다
  const hidden = data.length - SHOWN;
  return (
    <section data-testid="todos" aria-label={t("home.todos")} className="flex flex-col gap-2">
      <div className="flex h-7 items-center gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          {t("home.todos")}
          <Tag tone="accent" className="tabular-nums">
            {data.length}
          </Tag>
        </h2>
        {hidden > 0 ? (
          <Button size="sm" variant="ghost" data-testid="todos-more" aria-expanded={isOpen} onClick={() => setIsOpen((open) => !open)}>
            {isOpen ? t("home.todos.less") : t("home.todos.more", { n: hidden })}
          </Button>
        ) : null}
        {errorLine}
      </div>
      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {(isOpen ? data : data.slice(0, SHOWN)).map((todo) => (
          <TodoCard key={`${todo.kind}-${todo.revision_id}-${todo.lang ?? ""}`} todo={todo} />
        ))}
      </ul>
    </section>
  );
}
