// 점검 보고서의 수정 추천 — 눌러야 묻고(1~2분), 어디부터 할지 한두 문장과 수정안 · 두 가지로 옮긴 용어를 보인다. 제안만 한다: 넣는 것은 사람이 "적용"을 눌러야 하고, 그 글은 확인 전 초안이 아니라 사람이 쓴 글로 저장된다.
// 수정안은 앱이 얹어 보고 문제가 사라진 것만 온다. 그사이 글이 바뀌었으면 서버가 쓰지 않고, 다른 길로 이미 고친 것은 "해결됨"으로 접힌다.
"use client";

import Link from "next/link";
import { useRef, useState } from "react";

import { DiffText } from "@/components/diff-text";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { IconTile } from "@/components/ui/icon-tile";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { describeAiError } from "@/lib/ai-run-model";
import { askReportHelp, type ReportFix } from "@/lib/api-ai";
import type { DocLang } from "@/lib/api-documents";
import { savePieces, type ReportItem, type RevisionReport } from "@/lib/api-report";
import { useLang, useT } from "@/lib/i18n";
import type { Lang } from "@/lib/i18n-messages";
import { buildPairsHref } from "@/lib/lang-switch-model";
import { readPieceText } from "@/lib/piece-text";
import { keepHelp, readHelp, type KeptHelp } from "@/lib/report-help-store";
import { describePlace, findPlace, isFixPending } from "@/lib/report-model";
import { diffWords } from "@/lib/review-model";
import { useAbortOnUnmount } from "@/lib/use-abort-on-unmount";

type FixState = "saving" | "applied" | "changed"; // changed: 그사이 글이 바뀌어 쓰지 않았다

function pickText(texts: { ko: string; en: string }, lang: Lang): string {
  return texts[lang] || texts.en || texts.ko;
}

interface ReportHelpPanelProps {
  documentId: string;
  revisionId: number;
  report: RevisionReport;
  writable: readonly DocLang[]; // 고친 글을 넣을 수 있는 언어(서버 AiState.drafts)
  onChanged: () => void; // 글을 고쳤다 — 다시 점검한다
}

export function ReportHelpPanel({ documentId, revisionId, report, writable, onChanged }: ReportHelpPanelProps) {
  const t = useT();
  const [lang] = useLang();
  const [kept, setKept] = useState<KeptHelp | null>(() => readHelp(revisionId));
  const help = kept?.help ?? null;
  const [isAsking, setIsAsking] = useState(false);
  const [failure, setFailure] = useState<{ error: unknown } | null>(null);
  const [states, setStates] = useState<ReadonlyMap<string, FixState>>(new Map());
  const asking = useRef<AbortController | null>(null);
  useAbortOnUnmount(asking);

  async function handleAsk() {
    const controller = new AbortController();
    asking.current = controller;
    setIsAsking(true);
    setFailure(null);
    try {
      const answer = await askReportHelp(revisionId, controller.signal);
      const items = answer.fixes.flatMap(({ block_id: blockId }) => {
        const item = findPlace(report, blockId);
        return item ? [[blockId, item] as const] : [];
      });
      const next = { help: answer, items: new Map(items) };
      keepHelp(revisionId, next);
      setKept(next);
      setStates(new Map());
    } catch (error) {
      if (!controller.signal.aborted) setFailure({ error });
    } finally {
      if (asking.current === controller) setIsAsking(false);
    }
  }

  function handleStop() {
    asking.current?.abort();
    setIsAsking(false);
  }

  async function handleApply(fix: ReportFix) {
    const mark = (state: FixState | null) =>
      setStates((shown) => {
        const next = new Map(shown);
        if (state) next.set(fix.block_id, state);
        else next.delete(fix.block_id);
        return next;
      });
    mark("saving");
    setFailure(null);
    try {
      const answer = await savePieces(revisionId, fix.lang, fix.block_id, { hash: fix.hash, partner_hash: fix.partner_hash, texts: fix.texts, confirm: false });
      mark(answer.changed.includes(fix.block_id) ? "changed" : "applied");
      onChanged();
    } catch (error) {
      mark(null);
      setFailure({ error });
    }
  }

  return (
    <aside data-testid="report-help" aria-label={t("report.help.title")} className="flex flex-col gap-3.5 rounded-md border border-line bg-surface px-4 py-3.5 print:hidden">
      <h2 className="flex items-center gap-2.5 text-base font-semibold">
        <IconTile name="hint" tone="accent" />
        {t("report.help.title")}
        {help && !isAsking && help.fixes.length + help.terms.length > 0 ? <Tag tone="accent" className="tabular-nums">{help.fixes.length + help.terms.length}</Tag> : null}
        {help && !isAsking ? <IconButton icon="refresh" label={t("report.help.ask-again")} tipSide="left" data-testid="report-help-again" onClick={handleAsk} className="ml-auto" /> : null}
      </h2>
      {failure ? (
        <p role="alert" data-testid="report-help-error" className="text-sm text-danger">
          {describeAiError(failure.error, t)}
        </p>
      ) : null}
      {help === null || isAsking ? (
        <div className="flex flex-col items-start gap-3 text-sm text-ink-2">
          <p role="status">{t(isAsking ? "report.help.asking" : "report.help.intro")}</p>
          {isAsking ? (
            <Button size="sm" data-testid="report-help-stop" onClick={handleStop}>
              {t("report.help.stop")}
            </Button>
          ) : (
            <Button variant="accent" data-testid="report-help-ask" onClick={handleAsk}>
              {t("report.help.ask")}
            </Button>
          )}
        </div>
      ) : (
        <>
          {help.summary ? (
            <p data-testid="report-help-summary" className="text-sm leading-relaxed">
              {pickText(help.summary, lang)}
            </p>
          ) : null}
          {help.failed ? (
            <p data-testid="report-help-partial" className="text-xs text-warn">
              {t("report.help.partial", { reason: t(`rule.ai_unavailable.${help.failed}`) })}
            </p>
          ) : null}
          {help.fixes.length > 0 || help.terms.length > 0 ? (
            <ol className="flex flex-col gap-3">
              {help.fixes.map((fix) => (
                <FixCard
                  key={fix.block_id}
                  fix={fix}
                  report={report}
                  asked={kept?.items.get(fix.block_id) ?? null}
                  state={states.get(fix.block_id) ?? null}
                  pairsHref={buildPairsHref(documentId, revisionId, fix.block_id)}
                  canApply={writable.includes(fix.lang)}
                  onApply={() => void handleApply(fix)}
                />
              ))}
              {help.terms.map((term) => (
                <li key={term.ko} data-testid={`report-term-${term.ko}`} className="flex flex-col gap-1.5 rounded-md border border-line px-4 py-3 text-sm">
                  <h3 className="font-semibold">{t("report.help.term", { term: term.ko })}</h3>
                  <p className="text-ink-2">{t("report.help.term-body", { count: term.en.length, names: term.en.join(", ") })}</p>
                  <ul className="flex flex-wrap gap-x-3 gap-y-1">
                    {term.places.map((place) => (
                      <li key={place.block_id}>
                        <Link href={buildPairsHref(documentId, revisionId, place.block_id)} className="text-accent-soft-ink hover:underline">
                          {`${place.number} ${place.en}`.trim()}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-ink-3">{t("report.help.nothing")}</p>
          )}
        </>
      )}
      <p className="flex items-center gap-1.5 text-xs text-ink-3">
        <Icon name="person" className="size-3.5" />
        {t("report.help.note")}
      </p>
    </aside>
  );
}

interface FixCardProps {
  fix: ReportFix;
  report: RevisionReport;
  asked: ReportItem | null; // 물을 때의 항목 — 지금 보고서에 없으면 이것으로 어느 조항인지 적는다
  state: FixState | null;
  pairsHref: string;
  canApply: boolean;
  onApply: () => void;
}

function FixCard({ fix, report, asked, state, pairsHref, canApply, onApply }: FixCardProps) {
  const t = useT();
  const [lang] = useLang();
  const item = findPlace(report, fix.block_id) ?? asked;
  const place = item ? describePlace("", item, lang, t) : null;
  const isSolved = state === "applied" || (state === null && !isFixPending(report, fix.block_id));
  const changes = fix.texts.flatMap((text, index) => (text === fix.before[index] ? [] : [{ before: readPieceText(fix.before[index] ?? ""), after: readPieceText(text) }]));
  return (
    <li data-testid={`report-fix-${fix.block_id}`} data-state={isSolved ? "solved" : (state ?? "open")} className="flex flex-col gap-2 rounded-md border border-line px-4 py-3 text-sm">
      <h3 className="flex items-start gap-2 font-semibold">
        <span className="min-w-0 flex-1">{place ? `${place.number} ${place.name}`.trim() : t("report.help.fix")}</span>
        <Tag title={t("report.help.side", { lang: t(`lang.${fix.lang}`) })} className="shrink-0 uppercase">
          {fix.lang}
        </Tag>
      </h3>
      {isSolved ? (
        <p role="status" className="flex items-center gap-1.5 text-status-published-ink">
          <Icon name="check" />
          {t("report.help.solved")}
        </p>
      ) : (
        <>
          {pickText(fix.note, lang) ? <p className="text-ink-2">{pickText(fix.note, lang)}</p> : null}
          {changes.map((change, index) => (
            <p key={index} className="rounded-md bg-sunken px-3 py-2 [overflow-wrap:anywhere]">
              <DiffText pieces={diffWords(change.before, change.after)} />
            </p>
          ))}
          {state === "changed" ? (
            <p role="status" className="text-warn">
              {t("report.help.changed")}
            </p>
          ) : null}
          <span className="flex items-center gap-3">
            {canApply && state !== "changed" ? (
              <Button size="sm" variant="primary" data-testid={`report-fix-apply-${fix.block_id}`} disabled={state === "saving"} onClick={onApply}>
                <Icon name="check" className="size-3.5" />
                {t("report.help.apply")}
              </Button>
            ) : null}
            <Link href={pairsHref} className="text-accent-soft-ink hover:underline">
              {t("report.help.see")}
            </Link>
          </span>
        </>
      )}
    </li>
  );
}
