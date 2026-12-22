// 미리보기 화면(/import/<id>) — 읽은 Word를 배치 · 언어 탭 · 미리보기 · 보고 · 모르는 아이콘 · 바꿀 그림 · 머리 칸으로 보이고, 만들기 · 버리기를 한다.
// 판정(배치 · 보고 · 검사 수 · 만들 수 있는지)은 서버가 보낸 칸이다. 주소만 알면 못 끝낸 들여오기로 돌아올 수 있다(목록은 두지 않는다).
"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { describeApiError, ApiError } from "@/lib/api";
import { listDepartments, listDocKinds, type DocLang } from "@/lib/api-documents";
import { changeImportLayout, createImportDocument, deleteImport, getImport, putImportIcons, type ImportLayout, type ImportView, type ReportItem } from "@/lib/api-imports";
import { copyText } from "@/lib/clipboard";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import {
  buildCountsText,
  buildCreateBody,
  buildIconChoice,
  EMPTY_META_EDITS,
  formatFileSize,
  guessDeptCode,
  guessKind,
  IMPORT_LAYOUTS,
  pickCreatedLang,
  type CreateError,
  type HeadField,
  type IconDraft,
  type MetaEdits,
} from "@/lib/import-model";
import { isAnswerLost } from "@/lib/review-errors";
import { useApiResource } from "@/lib/use-api-resource";
import type { ImportFocus } from "@/lib/use-import-focus";
import { useImportImages } from "@/lib/use-import-images";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";

import { IconChoices } from "./icon-choices";
import { ImageList } from "./image-list";
import { ImportPreview } from "./import-preview";
import { MetaForm } from "./meta-form";
import { ReportList } from "./report-list";

const LAYOUT_FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";
const LANG_TAB_CLASS =
  "inline-flex h-7 items-center px-2.5 text-xs whitespace-nowrap text-ink-2 hover:bg-hover aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-soft-ink";

type Busy = "layout" | "create" | "discard" | null;

export function ImportScreen({ importId }: { importId: number }) {
  const t = useT();
  const [uiLang] = useLang();
  const router = useRouter();
  const kept = useKeptResource(`import-${importId}`, () => getImport(importId));
  useRereadUntilReached(kept); // 읽다 끊겨도 닿을 때까지 — 3단계의 isAnswerLost 방식
  const kinds = useApiResource("doc-kinds", listDocKinds);
  const departments = useApiResource("departments", listDepartments);
  const view = kept.data;
  const [selectedLang, setSelectedLang] = useState<DocLang>("ko");
  const [focus, setFocus] = useState<ImportFocus | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [isAnswerLostShown, setIsAnswerLostShown] = useState(false);
  const [edits, setEdits] = useState<MetaEdits>(EMPTY_META_EDITS);
  const [fieldError, setFieldError] = useState<CreateError | null>(null);
  const [isDiscardAsked, setIsDiscardAsked] = useState(false);
  const [copyState, setCopyState] = useState<{ text: string; ok: boolean } | null>(null);

  const showView = (next: ImportView) => kept.update(() => next);
  const images = useImportImages(importId, view?.images ?? [], showView);

  // 서버가 하지 않았다고 말한 것이 아니면(답이 끊김) 이미 됐을 수 있다 — 다시 읽어 보인다
  function handleActionError(error: unknown) {
    if (isAnswerLost(error)) {
      setIsAnswerLostShown(true);
      kept.reload();
      return;
    }
    setActionError(error);
    if (error instanceof ApiError && (error.code === "import_used" || error.code === "import_not_found")) kept.reload();
  }

  function startAction(next: Busy) {
    setBusy(next);
    setActionError(null);
    setIsAnswerLostShown(false);
  }

  async function handleLayout(layout: ImportLayout) {
    if (!view || layout === view.layout) return;
    startAction("layout");
    try {
      showView(await changeImportLayout(importId, layout));
    } catch (error) {
      handleActionError(error);
    } finally {
      setBusy(null);
    }
  }

  async function handleApplyIcon(sha256: string, draft: IconDraft) {
    const choice = buildIconChoice(draft);
    if (choice === null) return;
    try {
      showView(await putImportIcons(importId, { [sha256]: choice }));
    } catch (error) {
      if (isAnswerLost(error)) {
        setIsAnswerLostShown(true);
        kept.reload();
        return;
      }
      throw error; // 그 카드 밑에 까닭을 보인다
    }
  }

  function handleGo(item: ReportItem) {
    if (item.line === null) return;
    const lang = item.lang ?? currentLang;
    setSelectedLang(lang);
    setFocus((previous) => ({ lang, line: item.line ?? 0, turn: (previous?.turn ?? 0) + 1 }));
  }

  const kindNames = (kinds.data ?? []).map((item) => item.kind);
  const kind = view ? (edits.kind ?? guessKind(view, kindNames)) : "";
  const deptCode = view ? (edits.deptCode ?? guessDeptCode(view, departments.data ?? [])) : "";
  const currentLang: DocLang = view ? (view.langs.includes(selectedLang) ? selectedLang : (view.langs[0] ?? "ko")) : selectedLang;

  async function handleCreate() {
    if (!view) return;
    const built = buildCreateBody(view, edits, kind, deptCode);
    if ("error" in built) {
      setFieldError(built.error);
      return;
    }
    setFieldError(null);
    startAction("create");
    try {
      const created = await createImportDocument(importId, built.body);
      router.push(`/documents/${created.document_id}/revisions/${created.revision_id}`); // 떠나는 화면 — 바쁜 채로 둬 두 번 누르지 못하게
    } catch (error) {
      if (isAnswerLost(error)) {
        // 만들어졌는지 모른다 — 한 번 다시 읽어 만들어졌으면 그 판으로 간다
        const fresh = await getImport(importId).catch(() => null);
        if (fresh?.document_id != null && fresh.revision_id != null) {
          router.push(`/documents/${fresh.document_id}/revisions/${fresh.revision_id}`);
          return;
        }
        if (fresh) showView(fresh);
      }
      handleActionError(error);
      setBusy(null);
    }
  }

  async function handleDiscard() {
    startAction("discard");
    setIsDiscardAsked(false);
    try {
      await deleteImport(importId);
      router.push("/");
    } catch (error) {
      handleActionError(error);
      setBusy(null);
    }
  }

  async function handleCopyCounts() {
    if (!view) return;
    const text = buildCountsText(view, new Date());
    setCopyState({ text, ok: await copyText(text) });
  }

  const pendingImages = view?.images.filter((image) => image.needs_png) ?? [];
  const previewKey = view
    ? `import-preview-${importId}-${currentLang}-${view.layout}-${view.icons.map((icon) => JSON.stringify(icon.choice)).join("")}-${view.images_pending === 0 ? "ready" : "converting"}`
    : "";
  const crumbs = [{ label: t("imports.page.back"), href: "/", testId: "import-back" }];

  return (
    <section className="mx-auto flex max-w-6xl flex-col gap-4">
      <PageHeader
        testId="import-header"
        crumbs={crumbs}
        title={t("imports.title")}
        meta={view ? <span data-testid="import-file-name" className="[overflow-wrap:anywhere]">{t("imports.page.meta", { name: view.file_name, size: formatFileSize(view.size) })}</span> : null}
      />
      {view?.state === "read" ? (
        <p data-testid="import-return-note" className="-mt-2 text-xs text-ink-3">
          {t("imports.page.reading-note")}
        </p>
      ) : null}
      {kept.error && !view ? (
        <p data-testid="import-error" role="alert" className="text-danger">
          {t("imports.error.not-loaded", { reason: describeApiError(kept.error, t) })}
        </p>
      ) : null}
      {kept.isLoading ? (
        <p data-testid="import-loading" className="text-ink-3">
          {t("imports.page.loading")}
        </p>
      ) : null}
      {isAnswerLostShown ? (
        <p data-testid="import-answer-lost" role="status" className="text-warn">
          {t("imports.answer-lost")}
        </p>
      ) : null}
      {actionError ? (
        <p data-testid="import-action-error" role="alert" className="text-danger">
          {describeApiError(actionError, t)}
        </p>
      ) : null}
      {view?.state === "created" ? (
        <div data-testid="import-created" className="flex flex-wrap items-center gap-3 rounded-md border border-line p-3 text-sm">
          <p>{t("imports.created.text")}</p>
          {view.document_id !== null && view.revision_id !== null ? (
            <Link data-testid="import-open-document" href={`/documents/${view.document_id}/revisions/${view.revision_id}`} className="underline">
              {t("imports.created.open")}
            </Link>
          ) : null}
        </div>
      ) : null}
      {view && view.state === "read" ? (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <div className="flex min-w-0 flex-col gap-2">
            <div role="group" aria-label={t("imports.preview.langs")} className="inline-flex w-fit divide-x divide-line-2 overflow-hidden rounded-md border border-line-2 bg-surface">
              {view.langs.map((lang) => (
                <button
                  key={lang}
                  type="button"
                  data-testid={`import-lang-${lang}`}
                  aria-current={lang === currentLang ? "page" : undefined}
                  onClick={() => setSelectedLang(lang)}
                  className={LANG_TAB_CLASS}
                >
                  {t(`lang.${lang}`)}
                </button>
              ))}
            </div>
            {busy === "layout" ? (
              <p data-testid="import-rereading" role="status" className="text-sm text-ink-2">
                {t("imports.layout.rereading")}
              </p>
            ) : (
              <ImportPreview key={previewKey} importId={importId} lang={currentLang} previewKey={previewKey} focus={focus} />
            )}
            <ul data-testid="import-checks" className="flex flex-col gap-0.5 text-xs text-ink-3">
              {view.langs.map((lang) => {
                const checks = view.checks[lang];
                return checks ? (
                  <li key={lang} data-testid={`import-checks-${lang}`}>
                    {t("imports.checks.line", { lang: t(`lang.${lang}`), block: checks.block, warn: checks.warn })}
                  </li>
                ) : null;
              })}
            </ul>
          </div>
          <div className="flex min-w-0 flex-col gap-5">
            <section data-testid="import-layout" className="flex flex-col gap-1.5">
              <label htmlFor="import-layout-select" className="text-sm font-semibold">
                {t("imports.layout.title")}
              </label>
              <select
                id="import-layout-select"
                data-testid="import-layout-select"
                className={LAYOUT_FIELD_CLASS}
                value={view.layout}
                disabled={busy !== null}
                onChange={(event) => void handleLayout(event.target.value as ImportLayout)}
              >
                {IMPORT_LAYOUTS.map((layout) => (
                  <option key={layout} value={layout}>
                    {t(`imports.layout.${layout}`)}
                  </option>
                ))}
              </select>
              <p data-testid="import-layout-origin" className="text-xs text-ink-3">
                {view.is_layout_pinned ? t("imports.layout.pinned") : t("imports.layout.guessed")}
              </p>
              <p className="text-xs text-ink-3">{t("imports.layout.help")}</p>
            </section>
            <ReportList items={view.report} onGo={handleGo} />
            {pendingImages.length > 0 ? <ImageList images={pendingImages} work={images} /> : null}
            {view.icons.length > 0 ? <IconChoices key={view.images_pending === 0 ? "ready" : "converting"} icons={view.icons} onApply={handleApplyIcon} /> : null}
            {view.same_file.length > 0 ? (
              <section data-testid="import-same" className="flex flex-col gap-1 rounded-md border border-line p-2 text-xs">
                <h2 className="text-sm font-semibold">{t("imports.same.title")}</h2>
                <p className="text-ink-2">{t("imports.same.text")}</p>
                <ul>
                  {view.same_file.map((same) => (
                    <li key={same.document_id}>
                      <Link data-testid={`import-same-${same.document_id}`} href={`/documents/${same.document_id}`} className="underline [overflow-wrap:anywhere]">
                        {same.doc_no ? `${same.doc_no} ` : ""}
                        {same.title}
                      </Link>{" "}
                      <span className="text-ink-3">{formatDateTime(same.created_at, uiLang)}</span>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
            <MetaForm
              view={view}
              edits={edits}
              kind={kind}
              deptCode={deptCode}
              createdLang={pickCreatedLang(view, edits.createdLang)}
              kinds={kindNames}
              departments={departments.data ?? []}
              error={fieldError}
              onEditHead={(lang: DocLang, field: HeadField, value: string) =>
                setEdits((previous) => ({ ...previous, head: { ...previous.head, [lang]: { ...previous.head[lang], [field]: value } } }))
              }
              onKind={(next) => setEdits((previous) => ({ ...previous, kind: next }))}
              onDeptCode={(next) => setEdits((previous) => ({ ...previous, deptCode: next }))}
              onCreatedLang={(next) => setEdits((previous) => ({ ...previous, createdLang: next }))}
            />
            {view.images_pending > 0 ? (
              <p data-testid="import-create-waiting" className="text-xs text-warn">
                {t("imports.create.waiting")}
              </p>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" data-testid="import-create" disabled={busy !== null || view.images_pending > 0} aria-busy={busy === "create"} onClick={() => void handleCreate()}>
                {busy === "create" ? t("imports.create.busy") : t("imports.create")}
              </Button>
              {isDiscardAsked ? (
                <span data-testid="import-discard-ask" className="flex flex-wrap items-center gap-2 text-xs">
                  {t("imports.discard.ask")}
                  <Button size="sm" data-testid="import-discard-confirm" onClick={() => void handleDiscard()}>
                    {t("imports.discard.confirm")}
                  </Button>
                  <Button size="sm" variant="ghost" data-testid="import-discard-keep" onClick={() => setIsDiscardAsked(false)}>
                    {t("imports.discard.keep")}
                  </Button>
                </span>
              ) : (
                <Button data-testid="import-discard" disabled={busy !== null} onClick={() => setIsDiscardAsked(true)}>
                  {t("imports.discard")}
                </Button>
              )}
            </div>
            <div className="flex flex-col gap-1">
              <Button data-testid="import-copy-counts" className="w-fit" onClick={() => void handleCopyCounts()}>
                {t("imports.copy-counts")}
              </Button>
              <p className="text-xs text-ink-3">{t("imports.copy-counts.help")}</p>
              {copyState?.ok ? (
                <p data-testid="import-copy-done" role="status" className="text-xs text-ink-2">
                  {t("imports.copy-counts.done")}
                </p>
              ) : null}
              {copyState && !copyState.ok ? (
                <>
                  <p data-testid="import-copy-failed" role="alert" className="text-xs text-warn">
                    {t("imports.copy-counts.failed")}
                  </p>
                  <textarea data-testid="import-copy-text" readOnly rows={8} value={copyState.text} className="w-full rounded-md border border-line-2 bg-surface p-2 font-mono text-xs" />
                </>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
    </section>
  );
}
