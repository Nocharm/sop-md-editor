// 판 하나의 원문 편집 화면 — ?lang=ko|en(없거나 그 언어 원문이 없으면 첫 원문) · ?line(0부터) · ?top(그 줄을 편집기 위에서 px, D26) · ?thread=<의견 id>(의견 칸을 열고 그 카드를 고른다). 머리의 경로 · 제목 · 메타는 여기서 짓고, 언어 탭 · 머리 단추 · 원문 · 미리보기 · 검사 알약은 SourceEditor가 그린다(원문을 읽는 동안은 단추 없는 머리).
// 언어를 더하면 판을 직접 다시 받아(getRevision) 그 판으로 그린 뒤 새 언어로 옮긴다 — 낡은 판에는 새 원문이 없어 첫 원문으로 떨어진다.
"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { SourceEditor, type EditorHeader } from "@/components/editor/source-editor";
import { PageHeader } from "@/components/page-header";
import { StatusChip } from "@/components/ui/status-chip";
import { PublishedBanner } from "@/components/revisions/published-banner";
import { describeApiError } from "@/lib/api";
import { getRevision, getSource, type DocLang, type RevisionDetail } from "@/lib/api-documents";
import { formatRevisionLabel } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { buildSourceHref, buildThreadHref, parseTop } from "@/lib/lang-switch-model";
import { waitForLastSaves } from "@/lib/last-saves";
import { useApiResource } from "@/lib/use-api-resource";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useSideWork, type SideWork } from "@/lib/use-side-work";

interface RevisionSourceProps {
  revision: RevisionDetail;
  header: EditorHeader;
  lang: DocLang;
  initialLine?: number;
  initialTop?: number;
  requestedThreadId: number | null;
  sideWork: SideWork;
  onRevisionChanged: () => void;
  onOpenedNext: (revisionId: number) => void;
  onOpenSource: (lang: DocLang, line: number, top?: number) => void;
  onOpenPairs: () => void;
  onOpenThread: (lang: DocLang, threadId: number) => void;
  onLanguageAdded: (lang: DocLang, line: number, top?: number) => Promise<void>;
}

/** 언어를 더한 뒤 직접 받은 판 — 화면의 판(base)이 그대로인 동안만 쓴다. 판을 다시 읽으면(얼림 등) 새 판이 이긴다 */
interface AddedRevision {
  base: RevisionDetail | null;
  fresh: RevisionDetail;
}

function RevisionSource({ revision, header, lang, ...editorProps }: RevisionSourceProps) {
  const t = useT();
  // 상태가 바뀌면(얼림 · 풀기 · 발행) can_write도 바뀐다 — 상태를 key에 넣어 원문을 다시 읽는다
  const { data, error, reload } = useApiResource(`source-${revision.id}-${lang}-${revision.state}`, async () => {
    await waitForLastSaves(revision.id, [lang]);
    return getSource(revision.id, lang);
  });
  if (!data) {
    return (
      <>
        <PageHeader testId="editor-header" {...header} />
        {revision.state === "published" ? <PublishedBanner /> : null}
        {error ? (
          <p data-testid="editor-error" className="text-danger">
            {describeApiError(error, t)}
          </p>
        ) : (
          <p data-testid="editor-loading" className="text-ink-3">
            {t("common.loading")}
          </p>
        )}
      </>
    );
  }
  return (
    <SourceEditor
      key={`${revision.id}-${lang}-${revision.state}-${data.version}`}
      revision={revision}
      header={header}
      source={data}
      onReload={reload}
      {...editorProps}
    />
  );
}

export default function RevisionEditorPage() {
  const t = useT();
  const params = useParams<{ id: string; rid: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const revisionId = Number(params.rid);
  // 다시 읽다 끊겨도 지금 판을 둔다 — 얼림의 답이 끊긴 때처럼 망이 흔들릴 때 편집기가 오류 글로 바뀌면 치던 사람이 쫓겨난다
  const kept = useKeptResource(`revision-${revisionId}`, async () => {
    await waitForLastSaves(revisionId); // 방금 떠난 편집기가 보낸 저장이 문서 번호 · 제목을 바꿨을 수 있다
    return getRevision(revisionId);
  });
  useRereadUntilReached(kept);
  const { data: loaded, error, isLoading, reload } = kept;
  const [added, setAdded] = useState<AddedRevision | null>(null);
  const revision = added && added.base === loaded ? added.fresh : loaded;
  const requested = searchParams.get("lang");
  const lang = revision ? (revision.sources.find((source) => source.lang === requested) ?? revision.sources[0])?.lang : undefined;
  const requestedLine = searchParams.get("line"); // 0부터 — 얼림 막힘 목록이 다른 언어 원문의 그 줄로 보낼 때
  const initialLine = requestedLine !== null && /^\d+$/.test(requestedLine) ? Number(requestedLine) : undefined;
  const initialTop = parseTop(searchParams.get("top"));
  const requestedThread = searchParams.get("thread"); // 검토 화면의 "편집 화면에서 열기" · 얼리기 앞의 "의견 보기"
  const requestedThreadId = requestedThread !== null && /^\d+$/.test(requestedThread) ? Number(requestedThread) : null;
  // 언어를 바꾸거나 얼리거나 저장된 글로 다시 열면 편집기가 새로 뜬다(key) — 보던 칸은 여기서 들어 남긴다. 쓰던 의견 · 답글은 다른 화면에 다녀와도 남는다(unsent-work)
  const sideWork = useSideWork(revisionId, lang ?? null, requestedThreadId !== null);

  function openSource(nextLang: DocLang, line: number, top?: number) {
    router.push(buildSourceHref(params.id, revisionId, nextLang, line, top));
  }

  function openThread(nextLang: DocLang, threadId: number) {
    sideWork.showTab("threads");
    router.push(buildThreadHref(params.id, revisionId, nextLang, threadId));
  }

  // useApiResource의 reload는 다 읽기를 기다릴 수 없다 — 판을 직접 받아 그 판으로 그린 뒤에 옮긴다
  async function handleLanguageAdded(nextLang: DocLang, line: number, top?: number) {
    const base = loaded;
    const fresh = await getRevision(revisionId);
    setAdded({ base, fresh });
    openSource(nextLang, line, top);
  }

  const header: EditorHeader | null = revision
    ? {
        crumbs: [
          { label: t("rail.documents"), href: "/" },
          { label: revision.document.doc_no ?? t("docs.no-number"), href: `/documents/${params.id}`, testId: "editor-back" },
        ],
        title: revision.document.title,
        meta: (
          <>
            <span className="font-mono text-xs [overflow-wrap:anywhere]">{revision.document.doc_no ?? t("docs.no-number")}</span>
            <span aria-hidden="true">·</span>
            <span>{formatRevisionLabel(revision, t)}</span>
            {lang ? (
              <>
                <span aria-hidden="true">·</span>
                <span data-testid="editor-lang">{t(`lang.${lang}`)}</span>
              </>
            ) : null}
            <StatusChip state={revision.state} testId="revision-state" />
          </>
        ),
      }
    : null;

  return (
    <section className="flex flex-col gap-3">
      {error ? <p data-testid="editor-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? <p data-testid="editor-loading" className="text-ink-3">{t("common.loading")}</p> : null}
      {revision && header ? (
        lang ? (
          <RevisionSource
            revision={revision}
            header={header}
            lang={lang}
            initialLine={initialLine}
            initialTop={initialTop}
            requestedThreadId={requestedThreadId}
            sideWork={sideWork}
            onRevisionChanged={reload}
            onOpenedNext={(nextId) => router.push(`/documents/${params.id}/revisions/${nextId}`)}
            onOpenSource={openSource}
            onOpenPairs={() => router.push(`/documents/${params.id}/revisions/${revisionId}/pairs`)}
            onOpenThread={openThread}
            onLanguageAdded={handleLanguageAdded}
          />
        ) : (
          <>
            <PageHeader testId="editor-header" {...header} />
            <p data-testid="editor-no-source" className="text-ink-3">{t("rule.source_not_found")}</p>
          </>
        )
      ) : null}
    </section>
  );
}
