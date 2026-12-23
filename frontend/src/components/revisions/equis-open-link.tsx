// EQUIS 열기 — 할 일이나 볼 것이 EQUIS에 있는 단계(등록 · 승인 대기 · 발행 표시)에만. EQUIS가 아는 문서면 그 문서로, 아직 등록되지 않았으면 첫 화면으로.
"use client";

import { buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import type { RevisionDetail } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { findNextStep, type NextStep } from "@/lib/next-step-model";
import { useMe } from "@/lib/use-me";

const AT_EQUIS: ReadonlySet<NextStep> = new Set(["register", "wait-approval", "publish"]);

function OpenLink({ url }: { url: string | null }) {
  const t = useT();
  const { me } = useMe();
  const href = url ?? me?.equis_url ?? null;
  if (!href) return null; // EQUIS 주소를 적지 않은 서버
  return (
    <a href={href} target="_blank" rel="noreferrer" data-testid="equis-open-app" className={buttonClass()}>
      <Icon name="external" />
      {t("equis.open-app")}
    </a>
  );
}

export function EquisOpenLink({ revision }: { revision: RevisionDetail }) {
  return AT_EQUIS.has(findNextStep(revision)) ? <OpenLink url={revision.equis?.url ?? null} /> : null;
}
