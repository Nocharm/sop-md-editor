// 새 문서의 문서 번호 칸 — "조회"를 누를 때만 EQUIS에 묻고(설계 S21) 답을 칸 아래 상자로 보인다. 이 앱에 이미 있는 번호(owner, S20)는 부르는 쪽이 치는 동안 찾는다.
// 조회가 꺼진 서버에는 단추가 없다. 조회하지 않아도, 번호가 없어도 만들 수 있다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { ApiError } from "@/lib/api";
import { lookUpEquis, type DocumentRow, type EquisLookup } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

import { NumberBox, NumberNote, NumberTaken } from "./number-notice";

const MAX_NUMBER_LENGTH = 100; // backend CreateDocumentIn.doc_no max_length

type Asked = { number: string; state: "busy" | "failed" | "invalid" } | { number: string; state: "done"; found: EquisLookup };

async function ask(number: string): Promise<Asked> {
  try {
    const found = await lookUpEquis(number, { fresh: true });
    return found.state === "found" || found.state === "not_found" ? { number, state: "done", found } : { number, state: "failed" };
  } catch (error) {
    return { number, state: error instanceof ApiError && error.status === 422 ? "invalid" : "failed" };
  }
}

interface NumberFieldProps {
  id: string;
  value: string;
  owner: DocumentRow | null;
  isUsed: boolean; // 채우기를 눌러 그 값이 칸에 있다
  className: string;
  onChange: (value: string) => void;
  onAnswer: (found: EquisLookup) => void; // EQUIS가 답했다 — 있는 번호든 없는 번호든
  onUse: (found: EquisLookup) => void;
}

export function NumberField({ id, value, owner, isUsed, className, onChange, onAnswer, onUse }: NumberFieldProps) {
  const t = useT();
  const { me } = useMe();
  const [asked, setAsked] = useState<Asked | null>(null);
  const typed = value.trim();
  const now = asked?.number === typed ? asked : null; // 번호를 고치면 앞 답은 없는 것이다
  const canAsk = me?.is_equis_on === true && typed !== "" && now?.state !== "busy";

  async function handleAsk() {
    setAsked({ number: typed, state: "busy" });
    const answer = await ask(typed);
    setAsked((current) => (current?.number === typed ? answer : current)); // 기다리는 사이 다른 번호를 물었으면 그쪽이 이긴다
    if (answer.state === "done") onAnswer(answer.found);
  }

  return (
    <>
      <div className="flex w-full flex-wrap items-center gap-2">
        <input
          id={id}
          data-testid="new-doc-no"
          value={value}
          maxLength={MAX_NUMBER_LENGTH}
          autoComplete="off"
          placeholder="SOP-QA-0001"
          aria-invalid={owner !== null}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter" || event.nativeEvent.isComposing || !canAsk || now !== null) return; // 물은 번호면 Enter는 여느 칸처럼 만들기다
            event.preventDefault();
            void handleAsk();
          }}
          className={`${className} max-w-80 font-mono aria-invalid:border-danger`}
        />
        {me?.is_equis_on ? (
          <Button data-testid="new-doc-look-up" disabled={!canAsk} aria-busy={now?.state === "busy"} onClick={() => void handleAsk()}>
            <Icon name="search" className="size-3.5" />
            {now?.state === "busy" ? t("new-doc.look-up.busy") : t("new-doc.look-up")}
          </Button>
        ) : null}
      </div>
      {owner ? <NumberTaken owner={owner} /> : null}
      {!owner && now?.state === "done" ? <EquisAnswer found={now.found} isUsed={isUsed} onUse={onUse} /> : null}
      {!owner && (now?.state === "failed" || now?.state === "invalid") ? (
        <p data-testid="new-doc-equis-failed" role="alert" className="text-xs text-warn">
          {t(`new-doc.equis.${now.state}`)}
        </p>
      ) : null}
      {!owner && now === null ? <p className="text-xs text-ink-3">{t(me?.is_equis_on ? "new-doc.doc-no.hint-equis" : "new-doc.doc-no.hint")}</p> : null}
    </>
  );
}

function EquisAnswer({ found, isUsed, onUse }: { found: EquisLookup; isUsed: boolean; onUse: (found: EquisLookup) => void }) {
  const t = useT();
  const shown = found.current ?? found.retired ?? found.next;
  if (!shown) {
    return (
      <NumberBox tone="warn" testId="new-doc-equis-none">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
          <Tag tone="warn" icon="minus">
            {t("new-doc.equis.none")}
          </Tag>
          <b className="font-semibold">{t("new-doc.equis.none.start")}</b>
          {found.next_rev ? <span className="text-ink-2">Rev. {found.next_rev}</span> : null}
        </div>
        <NumberNote icon="clock">{t("new-doc.equis.none.late")}</NumberNote>
      </NumberBox>
    );
  }
  return (
    <NumberBox tone="ok" testId="new-doc-equis">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2">
        <Tag tone="ok" icon="check">
          {t("new-doc.equis.found")}
        </Tag>
        {found.title ? <b className="min-w-0 font-semibold [overflow-wrap:anywhere]">{found.title}</b> : null}
        <span className="text-ink-2">{t(found.current ? "new-doc.equis.current" : "new-doc.equis.retired", { version: shown.version, status: shown.status })}</span>
        <Button size="sm" data-testid="new-doc-equis-use" className="ml-auto" disabled={isUsed} onClick={() => onUse(found)}>
          {isUsed ? t("new-doc.equis.filled") : t("new-doc.equis.fill")}
        </Button>
      </div>
      {found.department || found.next_rev ? (
        <NumberNote icon="building">
          {found.department}
          {found.next_rev ? <span data-testid="new-doc-equis-rev">{`${found.department ? " · " : ""}${t("new-doc.equis.first-rev", { rev: found.next_rev })}`}</span> : null}
        </NumberNote>
      ) : null}
      {found.current && found.next ? <p className="text-xs text-warn">{t("new-doc.equis.next", { version: found.next.version, status: found.next.status })}</p> : null}
    </NumberBox>
  );
}
