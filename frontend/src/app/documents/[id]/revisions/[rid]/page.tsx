// 판 하나의 원문 편집 화면 — ?lang=ko|en(없거나 그 언어 원문이 없으면 화면 언어, 그것도 없으면 첫 원문 — 검토 화면과 같다) · ?line(0부터) · ?top(그 줄을 편집기 위에서 px, D26) · ?thread=<의견 id>(의견 칸을 열고 그 카드를 고른다) · ?import=check(들여온 초안의 확인 목록을 펼친 채). 머리의 경로 · 제목 · 메타는 여기서 짓고, 언어 탭 · 머리 단추 · 원문 · 미리보기 · 검사 알약은 SourceEditor가 그린다(원문을 읽는 동안은 단추 없는 머리).
// 언어를 더하면 판을 직접 다시 받아(getRevision) 그 판으로 그린 뒤 새 언어로 옮긴다 — 낡은 판에는 새 원문이 없어 첫 원문으로 떨어진다. 머리 칸(문서 번호 · 제목 · Rev.)이 바뀐 글이 저장되면 같은 길로 머리만 새로 그린다.
"use client";

import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { EditorWaiting } from "@/components/editor/editor-waiting";
import { SourceEditor, type EditorHeader, type ImportCheckState } from "@/components/editor/source-editor";
import { ImportedChip } from "@/components/imports/imported-chip";
import { PageHeader } from "@/components/page-header";
import { Placeholder } from "@/components/ui/placeholder";
import { StatusChip } from "@/components/ui/status-chip";
import { PublishedBanner } from "@/components/revisions/published-banner";
import { ApiError, describeApiError } from "@/lib/api";
import { getRevision, getSource, type DocLang, type RevisionDetail, type RevisionState } from "@/lib/api-documents";
import { formatRevisionLabel } from "@/lib/documents-model";
import { readFrontMatterText } from "@/lib/front-matter";
import { useLang, useT } from "@/lib/i18n";
import { buildSourceHref, buildThreadHref, buildViewHref, parseTop, type RevisionView } from "@/lib/lang-switch-model";
import { waitForLastSaves } from "@/lib/last-saves";
import { releaseBarOnLeave, releaseBarOnShow } from "@/lib/motion";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useKnownDocument } from "@/lib/use-known-document";
import { useSideWork, type SideWork } from "@/lib/use-side-work";

const WAITING_FRAME = "flex h-[calc(100dvh-3rem)] min-h-[36rem] flex-col gap-3"; // SourceEditor의 틀과 같은 높이

interface RevisionSourceProps {
  revision: RevisionDetail;
  header: EditorHeader;
  lang: DocLang;
  initialLine?: number;
  initialTop?: number;
  isStateNew: boolean;
  requestedThreadId: number | null;
  sideWork: SideWork;
  importCheck: ImportCheckState;
  onServerText: (lang: DocLang, source: string) => void; // 서버가 가진 글 — 읽었거나 저장이 받아들여졌다
  onRevisionChanged: () => void;
  onOpenedNext: (revisionId: number) => void;
  onOpenSource: (lang: DocLang, line: number, top?: number) => void;
  onOpenView: (view: RevisionView, blockId?: string) => void;
  onOpenThread: (lang: DocLang, threadId: number) => void;
  onLanguageAdded: (lang: DocLang, line: number, top?: number) => Promise<void>;
}

/** 판과, 그것이 몇 번째로 보낸 읽기의 답인지 — 늦게 온 앞 답이 새 답을 덮으면(더한 언어가 없는 판이 그려지면) 편집기가 첫 원문으로 떨어진다 */
interface ReadRevision {
  turn: number;
  revision: RevisionDetail;
}

function RevisionSource({ revision, header, lang, onServerText, ...editorProps }: RevisionSourceProps) {
  const t = useT();
  // 상태가 바뀌면(얼림 · 풀기 · 발행) can_write도 바뀐다 — 상태를 key에 넣어 원문을 다시 읽는다
  const kept = useKeptResource(`source-${revision.id}-${lang}-${revision.state}`, async () => {
    await waitForLastSaves(revision.id, [lang]);
    const source = await getSource(revision.id, lang);
    onServerText(lang, source.source);
    return source;
  });
  useRereadUntilReached(kept, { withFirst: true });
  const { data, error, reload } = kept;
  const errorLine = error ? (
    <p ref={releaseBarOnShow} data-testid="editor-error" className="text-danger">
      {describeApiError(error, t)}
    </p>
  ) : null;
  if (!data) {
    return (
      <div className={WAITING_FRAME}>
        <PageHeader testId="editor-header" {...header} />
        {revision.state === "published" ? <PublishedBanner revision={revision} /> : null}
        {errorLine ?? <EditorWaiting />}
      </div>
    );
  }
  return (
    <>
      {errorLine}
      <SourceEditor
        key={`${revision.id}-${lang}-${revision.state}-${data.version}`}
        revision={revision}
        header={header}
        source={data}
        onReload={reload}
        onSaved={(source) => onServerText(lang, source)}
        {...editorProps}
      />
    </>
  );
}

export default function RevisionEditorPage() {
  const t = useT();
  const [uiLang] = useLang();
  const params = useParams<{ id: string; rid: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();
  const revisionId = Number(params.rid);
  const reads = useRef(0); // 보낸 읽기의 수
  // 다시 읽다 끊겨도 지금 판을 둔다 — 얼림의 답이 끊긴 때처럼 망이 흔들릴 때 편집기가 오류 글로 바뀌면 치던 사람이 쫓겨난다
  const kept = useKeptResource(`revision-${revisionId}`, async () => {
    await waitForLastSaves(revisionId); // 방금 떠난 편집기가 보낸 저장이 문서 번호 · 제목을 바꿨을 수 있다
    return readRevision();
  });
  useRereadUntilReached(kept);
  const { data, error, isLoading, reload } = kept;
  const revision = data?.revision ?? null;
  const known = useKnownDocument(Number(params.id));
  const shownHeads = useRef<Partial<Record<DocLang, string | null>>>({}); // 언어마다 지금 머리가 따르는 원문의 머리 칸 — 따라가지 못했으면 null
  const [firstLang, setFirstLang] = useState<DocLang | null>(null); // 주소가 언어를 정하지 않으면 처음 연 언어에 머문다 — 그 사이 화면 언어를 바꾸거나 남이 언어를 더해도 쓰던 글이 바뀌지 않게
  const requested = searchParams.get("lang");
  const langs = revision?.sources.map((source) => source.lang) ?? [];
  const lang = langs.find((each) => each === requested) ?? langs.find((each) => each === firstLang) ?? langs.find((each) => each === uiLang) ?? langs.at(0);
  if (firstLang === null && lang !== undefined) setFirstLang(lang);
  const requestedLine = searchParams.get("line"); // 0부터 — 얼림 막힘 목록이 다른 언어 원문의 그 줄로 보낼 때
  const initialLine = requestedLine !== null && /^\d+$/.test(requestedLine) ? Number(requestedLine) : undefined;
  const initialTop = parseTop(searchParams.get("top"));
  const requestedThread = searchParams.get("thread"); // 검토 화면의 "편집 화면에서 열기" · 얼리기 앞의 "의견 보기"
  const requestedThreadId = requestedThread !== null && /^\d+$/.test(requestedThread) ? Number(requestedThread) : null;
  // 언어를 바꾸거나 얼리거나 저장된 글로 다시 열면 편집기가 새로 뜬다(key) — 보던 칸은 여기서 들어 남긴다. 쓰던 의견 · 답글은 다른 화면에 다녀와도 남는다(unsent-work)
  const sideWork = useSideWork(revisionId, lang ?? null, requestedThreadId !== null);
  const [isImportCheckOpen, setIsImportCheckOpen] = useState(searchParams.get("import") === "check"); // 판 목록의 얼리기가 막힌 자리에서 왔다
  const [importCheckId, setImportCheckId] = useState<string | null>(null);
  const importCheck: ImportCheckState = {
    isOpen: isImportCheckOpen,
    setOpen: setIsImportCheckOpen,
    currentId: importCheckId,
    setCurrentId: setImportCheckId,
  };

  // 이 화면에서 확정 · 발행 · 확정 해제가 일어났다 — 새로 뜬 편집기의 표시가 그때만 움직인다. 언어를 바꾸면 지난 일이다
  const [shownState, setShownState] = useState<{ state: RevisionState | null; lang: DocLang | undefined; isNew: boolean }>({ state: null, lang: undefined, isNew: false });
  const state = revision?.state ?? null;
  if (state !== null && (state !== shownState.state || lang !== shownState.lang)) setShownState({ state, lang, isNew: shownState.state !== null && state !== shownState.state });

  function openSource(nextLang: DocLang, line: number, top?: number) {
    router.push(buildSourceHref(params.id, revisionId, nextLang, line, top));
  }

  function openThread(nextLang: DocLang, threadId: number) {
    sideWork.showTab("threads");
    router.push(buildThreadHref(params.id, revisionId, nextLang, threadId));
  }

  async function readRevision(): Promise<ReadRevision> {
    const turn = (reads.current += 1);
    return { turn, revision: await getRevision(revisionId) };
  }

  // 화면을 둔 채 판을 다시 받아 그린다 — reload는 다 읽기를 기다릴 수 없다. update가 그 앞에 나간 읽기의 늦은 답을 버리고 한 번 더 읽는다
  async function rereadRevision(): Promise<void> {
    const fresh = await readRevision();
    kept.update((shown) => (shown.turn > fresh.turn ? shown : fresh));
  }

  async function handleLanguageAdded(nextLang: DocLang, line: number, top?: number) {
    await rereadRevision();
    openSource(nextLang, line, top);
  }

  // 머리의 번호 · 제목 · Rev.는 서버가 저장된 글의 머리 칸에서 읽는다 — 서버의 글이 그 칸에서 달라졌을 때만 다시 받는다. 못 받으면 옛 머리를 두고 다음 저장 때 다시 한다
  async function syncHeader(textLang: DocLang, source: string) {
    const head = readFrontMatterText(source);
    const shown = shownHeads.current[textLang];
    shownHeads.current[textLang] = head;
    if (shown === undefined || shown === head) return; // 처음 읽은 글이면 판도 방금 읽었다
    try {
      await rereadRevision();
    } catch (error) {
      shownHeads.current[textLang] = null;
      console.warn("editor header: the revision could not be read again after a save", { status: error instanceof ApiError ? error.status : null });
    }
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
            <span className={revision.document.doc_no ? "font-mono text-xs [overflow-wrap:anywhere]" : ""}>{revision.document.doc_no ?? t("docs.no-number")}</span>
            <span className="text-ink-2">{formatRevisionLabel(revision, t)}</span>
            {/* 눈에는 켜진 언어 탭이 말한다 */}
            {lang ? (
              <span data-testid="editor-lang" className="sr-only">
                {t(`lang.${lang}`)}
              </span>
            ) : null}
            <StatusChip state={revision.state} testId="revision-state" isNew={shownState.isNew} />
            {revision.imported && !revision.imported.is_confirmed && revision.state === "draft" ? <ImportedChip /> : null}
          </>
        ),
      }
    : null;

  return (
    <section ref={releaseBarOnLeave} className="flex flex-col gap-3">
      {error ? <p data-testid="editor-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {isLoading ? (
        <div className={WAITING_FRAME}>
          {/* 목록에서 본 문서면 제목이 먼저 선다 */}
          <PageHeader crumbs={[{ label: t("rail.documents"), href: "/" }, { label: known?.doc_no ?? "" }]} title={known?.title ?? <Placeholder className="h-8 w-72" />} meta={<Placeholder className="h-[1.875rem] w-96" />} />
          <EditorWaiting />
        </div>
      ) : null}
      {revision && header ? (
        lang ? (
          <RevisionSource
            revision={revision}
            header={header}
            lang={lang}
            initialLine={initialLine}
            initialTop={initialTop}
            isStateNew={shownState.isNew}
            requestedThreadId={requestedThreadId}
            sideWork={sideWork}
            importCheck={importCheck}
            onServerText={syncHeader}
            onRevisionChanged={reload}
            onOpenedNext={(nextId) => router.push(`/documents/${params.id}/revisions/${nextId}`)}
            onOpenSource={openSource}
            onOpenView={(view, blockId) => router.push(buildViewHref(view, params.id, revisionId, blockId))}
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
