// 들여온 초안의 확인(D66) — 머리 아래 한 줄(꼭 볼 것 몇 개를 봤나)과 펼치는 목록: 꼭 볼 것 → 알림, 누르면 그 블록으로(언어도 바꿔서), 목록 끝의 "대조 끝"이 얼림의 막음을 푼다.
// 검사 알약처럼 떠 있는 판이 아니라 두 칸 위의 띠다 — 목록을 하나씩 짚으며 원문 · 미리보기 · 원래 Word(오른쪽 칸)를 함께 견주는 일이라, 떠 있는 판은 견줄 글을 가린다. 접으면 한 줄만 쓴다.
// 본 것 표시는 이 브라우저에만 둔다. 다 보지 않아도 끝낼 수 있되 몇 개가 남았는지 한 번 묻는다 — 정하는 것은 사람이다.
// 접은 띠는 아무것도 읽지 않는다 — 수는 판이 준 것(must_count)과 이 브라우저의 표시로 안다. 보고는 서버가 두 원문을 읽어 자리를 찾는 일이라 편집기를 열 때마다 시키지 않는다.
"use client";

import { useId, useState, type ReactNode, type Ref } from "react";

import { Button } from "@/components/ui/button";
import { IconTile } from "@/components/ui/icon-tile";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang, RevisionImport } from "@/lib/api-documents";
import { confirmImport, getImport, type ImportView } from "@/lib/api-imports";
import type { BlockInfo } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { listCheckItems, type CheckItem } from "@/lib/import-check-model";
import { countSeenMust } from "@/lib/import-checks";
import { describeReportItem, shouldShowCountBadge } from "@/lib/import-model";
import { isAnswerLost } from "@/lib/review-errors";
import { useImportChecks } from "@/lib/use-import-checks";
import { useKeptResource, useRereadUntilReached, type KeptResource } from "@/lib/use-kept-resource";
import { useOnVisible } from "@/lib/use-on-visible";

import { CopyCounts } from "./copy-counts";

/** 끝내기 앞의 준비 — 친 글을 먼저 저장하고, 이 사람이 본 원문들의 version을 낸다(열어 보지 않은 언어는 0) */
export type ConfirmPreparation = { ok: true; versions: Partial<Record<DocLang, number>> } | { ok: false; failure: unknown };

type Failure = { kind: "save" | "confirm"; error: unknown };

/** 보지 않은 글이 있는 언어 — 연 적이 없거나, 본 뒤에 바뀌었다. 그것 때문에 거절된 것이 아니면 null */
function readUnseenLang({ kind, error }: Failure): DocLang | null {
  if (kind !== "confirm" || !(error instanceof ApiError) || error.code !== "version_conflict") return null;
  const { lang } = error.context;
  return lang === "ko" || lang === "en" ? lang : null;
}

interface ImportCheckBarProps {
  imported: RevisionImport;
  lang: DocLang; // 지금 여는 원문 — 그 블록의 자리는 미리보기가 가장 새롭다
  blocks: readonly BlockInfo[] | null; // 보인 미리보기의 블록 — 아직 없으면 null
  isOpen: boolean; // 판 화면이 든다 — 언어를 바꿔 편집기가 새로 떠도 펼친 채다
  onToggle: (isOpen: boolean) => void;
  currentId: string | null; // 마지막으로 누른 줄 — 다른 언어로 옮기면 목록이 새로 서므로 판 화면이 든다
  onGo: (place: NonNullable<CheckItem["place"]>, id: string) => void;
  onOpenUnseen: (lang: DocLang) => void; // 아직 보지 않은 그 언어의 글을 연다
  prepareConfirm: () => Promise<ConfirmPreparation>;
  onChanged: () => void; // 끝냈거나, 남이 끝냈거나 다시 들여왔을 수 있다 — 판을 다시 읽는다
  ref?: Ref<HTMLElement>; // 얼리기가 막힌 자리에서 이리로 올 때 포커스를 받는다
}

export function ImportCheckBar({ imported, lang, blocks, isOpen, onToggle, currentId, onGo, onOpenUnseen, prepareConfirm, onChanged, ref }: ImportCheckBarProps) {
  const t = useT();
  const listId = useId();
  const importId = imported.import_id;
  const canConfirm = imported.actions.includes("confirm");
  const checks = useImportChecks(importId);
  useOnVisible(onChanged); // 다른 탭에 있던 사이 남이 대조를 끝냈을 수 있다 — 판을 다시 읽으면 이 띠가 사라진다
  const [isAsking, setIsAsking] = useState(false);
  const [hasAsked, setHasAsked] = useState(false); // 물음을 거두면 "대조 끝"으로 포커스를 돌린다 — 물은 단추가 사라지며 포커스가 화면 밖으로 간다
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<Failure | null>(null);

  const mustTotal = imported.must_count;
  const mustSeen = countSeenMust(checks.seen.marks);
  const unseen = mustTotal - mustSeen;

  function handleToggle() {
    setIsAsking(false);
    onToggle(!isOpen);
  }

  async function handleConfirm(rereadReport: () => void) {
    setIsAsking(false);
    setIsBusy(true);
    setFailure(null);
    const prepared = await prepareConfirm();
    if (!prepared.ok) {
      setFailure({ kind: "save", error: prepared.failure });
      setIsBusy(false);
      return;
    }
    try {
      await confirmImport(importId, prepared.versions);
      checks.forget();
      onChanged(); // 판을 다시 읽으면 이 띠는 사라진다 — 그때까지 바쁜 채로 둔다
    } catch (error) {
      setFailure({ kind: "confirm", error });
      setIsBusy(false);
      // 서버가 하지 않았다고 말했으면 화면이 낡은 것이고(남이 고침 · 다시 들여옴 · 얼림), 답이 끊겼으면 이미 됐을 수 있다 — 어느 쪽이든 다시 읽는다
      if (isAnswerLost(error) || (error instanceof ApiError && error.code !== null)) {
        rereadReport();
        onChanged();
      }
    }
  }

  const unseenLang = failure ? readUnseenLang(failure) : null;

  function renderList({ data, error }: KeptResource<ImportView>): ReactNode {
    if (data === null) {
      return error ? (
        <p data-testid="import-check-error" role="alert" className="px-3 py-2 text-xs text-danger">
          {t("imports.check.not-loaded", { reason: describeApiError(error, t) })}
        </p>
      ) : (
        <p data-testid="import-check-loading" className="px-3 py-2 text-xs text-ink-3">
          {t("common.loading")}
        </p>
      );
    }
    if (data.report.length === 0) {
      return (
        <p data-testid="import-check-empty" className="px-3 py-2 text-xs text-ink-3">
          {t("imports.check.empty")}
        </p>
      );
    }
    return (
      // 노트북 높이(850px)에서는 네 줄, 높은 화면에서는 창의 삼분의 일까지 — 아래 두 칸이 견줄 만큼 남는다. 넘으면 목록 안에서 굴린다
      <ul data-testid="import-check-list" className="max-h-[clamp(7rem,calc(100dvh-46rem),30vh)] divide-y divide-line overflow-auto">
        {listCheckItems(data.report, lang, blocks).map((entry, index) => (
          <CheckRow key={entry.id} entry={entry} index={index} isSeen={checks.seen.marks.has(entry.id)} isCurrent={entry.id === currentId} onSeen={(isSeen) => checks.set(entry.id, isSeen)} onGo={onGo} />
        ))}
      </ul>
    );
  }

  function renderFinish({ data, reload }: KeptResource<ImportView>): ReactNode {
    return (
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-3 py-2 text-xs">
        {!canConfirm ? <p className="text-ink-3">{t("imports.check.readonly")}</p> : null}
        {canConfirm && isAsking ? (
          <p data-testid="import-check-ask" className="flex flex-wrap items-center gap-2">
            <span className="text-warn">{t("imports.check.ask", { count: unseen })}</span>
            <Button size="sm" data-testid="import-check-confirm" onClick={() => void handleConfirm(reload)}>
              {t("imports.check.finish-anyway")}
            </Button>
            <Button size="sm" variant="ghost" autoFocus data-testid="import-check-cancel" onClick={() => setIsAsking(false)}>
              {t("imports.check.keep-looking")}
            </Button>
          </p>
        ) : null}
        {canConfirm && !isAsking ? (
          <>
            <Button
              size="sm"
              variant="primary"
              autoFocus={hasAsked && !isBusy}
              data-testid="import-check-finish"
              disabled={isBusy || data === null}
              aria-busy={isBusy}
              onClick={() => {
                if (unseen === 0) void handleConfirm(reload);
                else {
                  setHasAsked(true);
                  setIsAsking(true);
                }
              }}
            >
              {t(isBusy ? "imports.check.finishing" : "imports.check.finish")}
            </Button>
            <span className="text-ink-3">{t("imports.check.finish-help")}</span>
          </>
        ) : null}
        {data ? <CopyCounts view={data} isInline /> : null}
        {failure ? (
          <div className="flex basis-full flex-wrap items-center gap-2">
            <p data-testid="import-check-failure" role="alert" className="text-danger">
              {describeFailure(failure)}
            </p>
            {unseenLang ? (
              <Button size="sm" data-testid="import-check-open-unseen" onClick={() => onOpenUnseen(unseenLang)}>
                {t("imports.check.open-unseen", { lang: t(`lang.${unseenLang}`) })}
              </Button>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }

  function describeFailure({ kind, error }: Failure): string {
    if (kind === "save") return t("revision.action.save-failed", { reason: describeApiError(error, t) });
    if (!unseenLang) return describeApiError(error, t);
    return t(checks.seen.versions[unseenLang] === undefined ? "imports.check.unopened" : "imports.check.changed", { lang: t(`lang.${unseenLang}`) });
  }

  return (
    <section ref={ref} tabIndex={-1} data-testid="import-check" aria-label={t("imports.check.title")} className="flex flex-col overflow-hidden rounded-md border border-status-draft-line bg-surface text-sm focus:outline-none">
      <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1 bg-status-draft-bg/50 px-3.5 py-2">
        <IconTile name="compare" tone="warn" size="sm" />
        <span className="font-semibold">{t("imports.check.title")}</span>
        <span data-testid="import-check-progress" className="text-ink-2 tabular-nums">
          {t(mustTotal > 0 ? "imports.check.progress" : "imports.check.no-must", { seen: mustSeen, total: mustTotal })}
        </span>
        {mustTotal > 0 ? <StepBar done={mustSeen} total={mustTotal} /> : null}
        <Button size="sm" className="ml-auto" data-testid="import-check-toggle" aria-expanded={isOpen} aria-controls={isOpen ? listId : undefined} onClick={handleToggle}>
          {isOpen ? t("imports.check.close") : unseen > 0 ? t("imports.check.open-left", { n: unseen }) : t("imports.check.open")}
          <Icon name={isOpen ? "chevron-up" : "chevron-down"} className="size-3.5" />
        </Button>
      </div>
      {isOpen ? (
        <CheckReport importId={importId}>
          {(kept) => (
            <div id={listId} className="enter-fade flex flex-col border-t border-line">
              {renderList(kept)}
              {renderFinish(kept)}
            </div>
          )}
        </CheckReport>
      ) : null}
    </section>
  );
}

const MAX_STEPS = 24; // 이보다 많으면 칸이 실처럼 가늘다 — 이어진 막대 하나로

/** 확인한 만큼 채운 칸들 — 수는 곁의 글이 말한다 */
function StepBar({ done, total }: { done: number; total: number }) {
  if (total > MAX_STEPS) {
    return (
      <span aria-hidden="true" className="h-2 w-56 overflow-hidden rounded-full bg-status-draft-line/60">
        <span className="block h-full bg-warn-mark" style={{ width: `${(done / total) * 100}%` }} />
      </span>
    );
  }
  return (
    <span aria-hidden="true" className="flex h-2 w-56 gap-0.5 overflow-hidden rounded-full">
      {Array.from({ length: total }, (_, index) => (
        <span key={index} className={`flex-1 ${index < done ? "bg-warn-mark" : "bg-status-draft-line/60"}`} />
      ))}
    </span>
  );
}

/** 보고는 목록을 펼친 동안만 읽는다 — 다른 탭에 다녀온 사이 남이 다른 언어를 고쳤을 수 있어 돌아오면 자리를 다시 읽는다 */
function CheckReport({ importId, children }: { importId: number; children: (kept: KeptResource<ImportView>) => ReactNode }) {
  const kept = useKeptResource(`import-check-${importId}`, () => getImport(importId));
  useRereadUntilReached(kept, { withFirst: true });
  useOnVisible(kept.reload);
  return children(kept);
}

interface CheckRowProps {
  entry: CheckItem;
  index: number;
  isSeen: boolean;
  isCurrent: boolean;
  onSeen: (isSeen: boolean) => void;
  onGo: (place: NonNullable<CheckItem["place"]>, id: string) => void;
}

// 다른 언어의 줄을 누르면 편집기째 새로 떠 목록이 맨 위로 돌아간다 — 누른 줄에서 이어 가게
function showRow(row: HTMLLIElement | null) {
  row?.scrollIntoView({ block: "nearest" });
}

function CheckRow({ entry: { id, item, place, state }, index, isSeen, isCurrent, onSeen, onGo }: CheckRowProps) {
  const t = useT();
  const label = describeReportItem(item, t);
  const text = (
    <>
      {label}
      {shouldShowCountBadge(item, t) ? <span className="ml-1 text-ink-3">×{item.count}</span> : null}
    </>
  );
  return (
    <li
      ref={isCurrent ? showRow : undefined}
      aria-current={isCurrent || undefined}
      data-testid={`import-check-item-${index}`}
      data-code={item.code}
      data-level={item.level}
      data-state={state ?? "none"}
      data-seen={isSeen}
      className={`flex items-center gap-2 border-l-2 px-3 py-1 text-xs hover:bg-hover ${isCurrent ? "border-l-accent bg-hover" : "border-l-transparent"}`} // 바탕은 accent-soft가 아니라 hover — 포인트 색에 따라 흐린 글이 4.5:1 아래로 내려간다
    >
      <input
        type="checkbox"
        data-testid={`import-check-mark-${index}`}
        checked={isSeen}
        aria-label={t("imports.check.mark", { n: index + 1 })}
        title={t("imports.check.mark", { n: index + 1 })}
        onChange={(event) => onSeen(event.target.checked)}
        className="shrink-0 accent-primary"
      />
      <span className="w-19 shrink-0">
        <Tag tone={item.level === "must" ? "bad" : "off"}>{t(item.level === "must" ? "imports.report.level.must" : "imports.check.level.note")}</Tag>
      </span>
      <span className="w-6 shrink-0 font-semibold text-ink-3">{item.lang?.toUpperCase() ?? ""}</span>
      {place ? (
        <button type="button" data-testid={`import-check-go-${index}`} onClick={() => onGo(place, id)} className={`min-w-0 flex-1 text-left [overflow-wrap:anywhere] hover:underline ${isSeen ? "text-ink-3" : ""}`}>
          {text}
        </button>
      ) : (
        <span className={`min-w-0 flex-1 [overflow-wrap:anywhere] ${isSeen ? "text-ink-3" : ""}`}>{text}</span>
      )}
      {state === "gone" || state === "edited" ? (
        <span data-testid={`import-check-state-${index}`} className="shrink-0 text-ink-3">
          {t(`imports.check.state.${state}`)}
        </span>
      ) : null}
    </li>
  );
}
