// 차수 요약 — 의견 칸 맨 위에 지금 차수(번호 · 마감 · 검토자 칩 — 끝낸 사람은 초록 체크)와 서버 actions의 단추(고치기 · 보내기 · 닫기 · 버리기), 차수가 없으면 "검토 부탁". 두세 줄을 넘지 않게 사람이 많으면 접는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { closeRound, discardRound, sendRound, type ActiveRound, type ReviewAction, type RoundView } from "@/lib/api-review";
import { displayPersonNameForLang, formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";

import { RoundChip } from "./round-chip";

const FOLDED_PEOPLE = 6; // 명 — 넘으면 접는다. 480px 칸에서 두 줄 안에 드는 수
const LINK_CLASS = "rounded-sm text-ink-3 underline hover:text-ink";

interface RoundSummaryProps {
  round: (RoundView & ActiveRound) | null;
  actions: readonly ReviewAction[];
  error: unknown; // 차수를 읽지 못했다
  isMailOn: boolean; // 꺼졌으면 보내도 아무에게도 알려지지 않는다 — "보내기"가 직접 알릴 링크가 있는 차수 창을 연다
  onEdit: () => void; // 차수 창 — 차수가 없으면 새로, 있으면 그것을
  onChanged: (round: RoundView) => void;
  onReload: () => void; // 초안을 버렸거나, 남이 먼저 바꿔 거절됐다 — 차수를 다시 읽는다
}

/** 거절된 까닭과 그때의 차수 — 그 뒤 차수가 바뀌었으면(차수 창에서 고쳐 보냄 등) 낡은 말이다 */
interface Refusal {
  error: unknown;
  roundText: string;
}

export function RoundSummary({ round, actions, error, isMailOn, onEdit, onChanged, onReload }: RoundSummaryProps) {
  const t = useT();
  const [lang] = useLang();
  const [isExpanded, setIsExpanded] = useState(false);
  const [confirming, setConfirming] = useState<"close" | "discard" | null>(null); // 되돌릴 수 없는 둘은 한 번 묻는다
  const [isBusy, setIsBusy] = useState(false);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const roundText = JSON.stringify(round);
  const shownError = (refusal?.roundText === roundText ? refusal.error : null) ?? error;
  if (!round && !actions.includes("open_round") && !shownError) return null; // 검토를 연 적도, 열 수도 없는 사람

  async function run(request: () => Promise<RoundView | null>) {
    setIsBusy(true);
    setRefusal(null);
    try {
      const changed = await request();
      if (changed) onChanged(changed);
      else onReload();
    } catch (caught) {
      setRefusal({ error: caught, roundText });
      onReload();
    } finally {
      setIsBusy(false);
      setConfirming(null);
    }
  }

  function handleConfirm(roundId: number) {
    void run(async () => {
      if (confirming === "close") return closeRound(roundId);
      await discardRound(roundId);
      return null;
    });
  }

  const people = round?.reviewers ?? [];
  const isFolded = !isExpanded && people.length > FOLDED_PEOPLE;
  const shownPeople = isFolded ? people.slice(0, FOLDED_PEOPLE - 1) : people;

  return (
    <section data-testid="round-summary" aria-label={t("review.title")} className="flex flex-col gap-1.5 border-b border-line bg-sunken px-3 py-2 text-xs text-ink-2">
      {round ? (
        <div className="flex items-start gap-1.5">
          <div className="flex min-h-7 min-w-0 flex-1 flex-wrap items-center gap-1">
            <RoundChip round={round} testId="round-summary-chip" />
            {people.length === 0 ? <span className="ml-1">{t("review.no-reviewers")}</span> : null}
            {shownPeople.map(({ person, done_at: doneAt }) => (
              <Tag
                key={person.login_id}
                tone={doneAt ? "ok" : "plain"}
                icon={doneAt ? "check" : "clock"}
                testId={`round-person-${person.login_id}`}
                data-done={doneAt ? "true" : "false"}
                title={doneAt ? `${t("review.done-mark")} · ${formatDateTime(doneAt)}` : t("review.not-done-mark")}
              >
                {displayPersonNameForLang(person, lang)}
                {doneAt ? <span className="sr-only"> {t("review.done-mark")}</span> : null}
              </Tag>
            ))}
            {people.length > FOLDED_PEOPLE ? (
              <button type="button" data-testid="round-people-toggle" aria-expanded={isExpanded} onClick={() => setIsExpanded((isOpen) => !isOpen)} className={LINK_CLASS}>
                {isFolded ? t("review.more-people", { n: people.length - shownPeople.length }) : t("review.fewer-people")}
              </button>
            ) : null}
          </div>
          {confirming ? null : (
            <div className="flex shrink-0 items-center gap-1">
              {round.actions.includes("send") ? (
                <Button size="sm" variant="primary" data-testid="round-send" disabled={isBusy} aria-busy={isBusy} onClick={() => (isMailOn ? void run(() => sendRound(round.id)) : onEdit())}>
                  {t("review.round-send")}
                </Button>
              ) : null}
              {round.actions.includes("edit") ? <IconButton icon="edit" label={t("review.round-edit")} tipSide="left" data-testid="round-edit" disabled={isBusy} onClick={onEdit} /> : null}
              {round.actions.includes("close") ? (
                <Button size="sm" data-testid="round-close" disabled={isBusy} onClick={() => setConfirming("close")}>
                  {t("review.round-close")}
                </Button>
              ) : null}
              {round.actions.includes("discard") ? <IconButton icon="trash" label={t("review.round-discard")} tipSide="left" data-testid="round-discard" disabled={isBusy} onClick={() => setConfirming("discard")} /> : null}
            </div>
          )}
        </div>
      ) : null}
      {round && confirming ? (
        <p className="flex flex-wrap items-center gap-1.5">
          <span>{t(`review.round-${confirming}-confirm`)}</span>
          <Button size="sm" autoFocus data-testid={`round-${confirming}-confirm`} disabled={isBusy} onClick={() => handleConfirm(round.id)}>
            {t(`review.round-${confirming}`)}
          </Button>
          <Button size="sm" variant="ghost" data-testid="round-confirm-cancel" disabled={isBusy} onClick={() => setConfirming(null)}>
            {t("common.cancel")}
          </Button>
        </p>
      ) : null}
      {!round && actions.includes("open_round") ? (
        <p className="flex flex-wrap items-center gap-2">
          <span>{t("review.no-round")}</span>
          <Button size="sm" data-testid="round-open" onClick={onEdit} className="ml-auto">
            <Icon name="people" className="size-3.5" />
            {t("review.ask")}
          </Button>
        </p>
      ) : null}
      {shownError ? (
        <p data-testid="round-summary-error" role="alert" className="text-danger">
          {describeApiError(shownError, t)}
        </p>
      ) : null}
    </section>
  );
}
