// 새 문서의 문서 번호 아래 — EQUIS가 아는 것(제목 · 현행 버전 · 부서)과 채우기 단추, 그리고 이 앱에 이미 있는 번호라는 알림. 번호를 치고 잠시 멈추면 묻는다.
// EQUIS 조회가 꺼졌거나(503) 문서 번호 꼴이 아니면(422) 아무 말도 하지 않는다 — 번호는 없어도 되는 칸이다.
"use client";

import Link from "next/link";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { ApiError } from "@/lib/api";
import { listDocuments, lookUpEquis, type EquisLookup } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useSettledValue } from "@/lib/use-settled-value";

const SETTLE_MS = 500;
const MIN_LENGTH = 5; // 이보다 짧으면 아직 치는 중이다

async function readEquis(number: string): Promise<EquisLookup | null> {
  try {
    return await lookUpEquis(number);
  } catch (error) {
    if (error instanceof ApiError && (error.status === 503 || error.status === 422)) return null;
    throw error;
  }
}

async function findTaken(number: string) {
  const rows = await listDocuments({ q: number });
  return rows.find((row) => row.doc_no?.trim().toLowerCase() === number.toLowerCase()) ?? null;
}

interface NumberLookupProps {
  number: string;
  isUsed: boolean; // 채우기를 눌러 그 값이 칸에 있다
  onUse: (found: EquisLookup) => void;
}

export function NumberLookup({ number, isUsed, onUse }: NumberLookupProps) {
  const t = useT();
  const typed = number.trim();
  const settled = useSettledValue(typed, SETTLE_MS);
  const asked = settled.length >= MIN_LENGTH ? settled : "";
  const equis = useApiResource(`equis-${asked}`, async () => (asked ? readEquis(asked) : null));
  const taken = useApiResource(`taken-${asked}`, async () => (asked ? findTaken(asked) : null));
  if (typed.length < MIN_LENGTH) return <p className="text-xs text-ink-3">{t("new-doc.doc-no.hint")}</p>;

  const isStale = typed !== asked;
  const info = isStale ? null : equis.data;
  const shown = info?.current ?? info?.retired ?? info?.next ?? null;
  return (
    <>
      {isStale || equis.isLoading ? (
        <p data-testid="new-doc-equis-checking" className="text-xs text-ink-3">
          {t("new-doc.equis.checking")}
        </p>
      ) : null}
      {info && shown ? (
        <div data-testid="new-doc-equis" className="flex flex-col gap-1 rounded-md border border-line-2 bg-sunken px-3 py-2.5">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <span className="inline-flex h-5.5 items-center gap-1 rounded-md border border-status-published-line bg-status-published-bg px-2 text-xs font-medium text-status-published-ink">
              <Icon name="check" className="size-3" />
              {t("new-doc.equis.found")}
            </span>
            <span className="min-w-0 flex-1 text-sm [overflow-wrap:anywhere]">
              {info.title ? <b className="font-semibold">{info.title}</b> : null}
              <span className="text-ink-2">
                {" · "}
                {info.current ? t("new-doc.equis.current", { version: shown.version, status: shown.status }) : t("new-doc.equis.retired", { version: shown.version, status: shown.status })}
                {info.department ? ` · ${info.department}` : ""}
              </span>
            </span>
            <Button size="sm" data-testid="new-doc-equis-use" disabled={isUsed} onClick={() => onUse(info)}>
              {isUsed ? t("new-doc.equis.filled") : t("new-doc.equis.fill")}
            </Button>
          </div>
          {info.current && info.next ? <p className="text-xs text-warn">{t("new-doc.equis.next", { version: info.next.version, status: info.next.status })}</p> : null}
          {isUsed && info.current && info.next_rev ? (
            <p data-testid="new-doc-equis-rev" className="text-xs text-ink-2">
              {t("new-doc.equis.rev", { rev: info.next_rev, current: info.current.version })}
            </p>
          ) : null}
        </div>
      ) : null}
      {info?.state === "not_found" ? (
        <p data-testid="new-doc-equis-none" className="text-xs text-ink-2">
          {t("new-doc.equis.none")}
        </p>
      ) : null}
      {!isStale && taken.data ? (
        <p data-testid="new-doc-taken" role="status" className="flex flex-wrap items-center gap-1.5 text-sm text-warn">
          <Icon name="warning" className="size-3.5" />
          {t("new-doc.taken")}
          <Link href={`/documents/${taken.data.id}`} className="font-medium underline underline-offset-2">
            {t("new-doc.taken.open", { title: taken.data.title })}
          </Link>
        </p>
      ) : null}
    </>
  );
}
