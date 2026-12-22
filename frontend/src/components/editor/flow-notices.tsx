// 흐름도 그리기 창의 알림 셋 — 지난번에 그리던 것(이어서 그리기 · 버리기), 읽지 못한 줄, 그리거나 적용하지 못한 까닭(다시 로그인 · 다시 그리기 · 복사). 판단과 상태는 flow-dialog가 든다.
"use client";

import { useId, useState, type Ref } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, describeApiError } from "@/lib/api";
import { isTooBigToDraw } from "@/lib/api-flowchart";
import type { Issue } from "@/lib/api-preview";
import { useT, type Translate } from "@/lib/i18n";
import type { KeptRelation } from "@/lib/kept-flow";

import { CopyTextButton } from "./copy-text-button";

const OFFER_KEYS: Readonly<Record<KeptRelation, string>> = { same: "flow.kept.same", changed: "flow.kept.changed", gone: "flow.kept.gone" };

interface KeptOfferProps {
  relation: KeptRelation;
  resumeRef: Ref<HTMLButtonElement>;
  onResume: () => void;
  onDiscard: () => void;
}

/** 지난번에 그리던 것이 있다 — 정하기 전에는 아래를 고치지 못한다(고치면 남긴 것을 덮는다). 닫으면 그대로 남는다 */
export function KeptOffer({ relation, resumeRef, onResume, onDiscard }: KeptOfferProps) {
  const t = useT();
  const textId = useId();
  return (
    <div data-testid="flow-kept" data-kind={relation} className="flex flex-wrap items-center gap-2 border-l-2 border-warn bg-sunken px-3 py-2 text-sm">
      <p id={textId} className="min-w-0 flex-1">
        {t(OFFER_KEYS[relation])}
      </p>
      <Button ref={resumeRef} variant="primary" size="sm" data-testid="flow-kept-resume" aria-describedby={textId} onClick={onResume}>
        {t("flow.kept.resume")}
      </Button>
      <Button size="sm" data-testid="flow-kept-discard" onClick={onDiscard}>
        {t("editor.kept.discard")}
      </Button>
    </div>
  );
}

/** 읽지 못한 줄 — 그래프에 없으니 적용하면 사라진다. 상자를 하나도 못 읽었으면 뒤엣줄은 이슈도 없이 버려지므로 블록 전체가 바뀐다고 알린다 */
export function LostLines({ issues }: { issues: readonly Issue[] }) {
  const t = useT();
  const lines = issues.filter(({ code }) => code === "flowchart_syntax");
  const isUnread = issues.some(({ code }) => code === "flowchart_empty");
  if (lines.length === 0 && !isUnread) return null;
  return (
    <div data-testid="flow-lost-lines" role="alert" className="border-l-2 border-warn bg-sunken px-3 py-2 text-sm">
      <p>{t(isUnread ? "flow.lost-all" : "flow.lost-lines")}</p>
      {lines.length > 0 ? (
        <ul className="mt-1 max-h-16 overflow-auto font-mono text-xs text-ink-2">
          {lines.map(({ line, args }) => (
            <li key={line} className="[overflow-wrap:anywhere]">
              {args.text}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

export type ApplyFailure =
  | { kind: "not-applied"; text: string } // 서버는 썼지만 원문에 넣지 못했다
  | { kind: "failed"; error: unknown; text: string | null };

interface FlowProblemProps {
  failure: ApplyFailure | null;
  drawError: unknown;
  isDrawn: boolean; // 앞의 그림이라도 보인다
  readOutline: (() => string) | null; // 서버가 쓴 글이 없을 때 복사할 상자 · 화살표 목록, 잃을 것이 없으면 null
  onDrawAgain: () => void;
  onSignIn: (() => boolean) | null; // 떠나지 못했으면(남기지 못함) false
}

function readProblemError({ failure, drawError }: Pick<FlowProblemProps, "failure" | "drawError">): unknown {
  if (failure === null) return drawError;
  return failure.kind === "failed" ? failure.error : null;
}

function describeProblem({ failure, drawError, isDrawn }: FlowProblemProps, t: Translate): string {
  if (failure?.kind === "not-applied") return t("flow.not-applied");
  const error = readProblemError({ failure, drawError });
  if (isTooBigToDraw(error)) return t("flow.too-big");
  const reason = describeApiError(error, t);
  if (failure) return t("flow.apply-failed", { reason });
  return t(isDrawn ? "flow.draw-failed" : "flow.draw-none", { reason });
}

export function FlowProblem(props: FlowProblemProps) {
  const t = useT();
  const { failure, drawError, readOutline, onDrawAgain, onSignIn } = props;
  const [isKeepFailed, setIsKeepFailed] = useState(false);
  const error = readProblemError(props);
  const written = failure?.text ?? null; // 원문에 그대로 붙일 수 있는 글 — 목록은 붙여도 흐름도가 되지 않으니 이름을 달리한다
  const readText = written === null ? readOutline : () => written;
  const isSignedOut = error instanceof ApiError && error.status === 401;
  const canDrawAgain = drawError !== null && !(drawError instanceof ApiError && drawError.code !== null); // 규칙으로 거절한 그래프는 다시 청해도 같은 답이다

  function handleSignIn() {
    if (onSignIn && !onSignIn()) setIsKeepFailed(true);
  }

  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <p data-testid="flow-error" role="alert" className="text-danger">
        {describeProblem(props, t)}
      </p>
      {isSignedOut && onSignIn ? (
        <>
          <p data-testid="flow-signin-note" role={isKeepFailed ? "alert" : undefined} className={isKeepFailed ? "text-danger" : "text-ink-2"}>
            {t(isKeepFailed ? "editor.auth.keep-failed" : "flow.signin-keeps")}
          </p>
          <Button variant="primary" size="sm" data-testid="flow-signin" onClick={handleSignIn}>
            {t("editor.auth.signin")}
          </Button>
        </>
      ) : null}
      {canDrawAgain ? (
        <Button size="sm" data-testid="flow-draw-again" onClick={onDrawAgain}>
          {t("flow.draw-again")}
        </Button>
      ) : null}
      {readText ? <CopyTextButton testId="flow-copy" size="sm" label={t(written === null ? "flow.copy-outline" : "flow.copy")} readText={readText} /> : null}
    </div>
  );
}
