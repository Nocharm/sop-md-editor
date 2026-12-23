// 미리보기 화면(/import/<id>) — 읽은 Word를 배치 · 언어 탭 · 미리보기 · 보고 · 모르는 아이콘 · 바꿀 그림 · 머리 칸으로 보이고, 만들기 · 버리기를 한다. 이미 있는 판에 다시 들여올 읽기면
// (view.target) 머리 칸을 고르는 대신 무엇이 바뀌고 지켜지는지를 보이고, 만들기 자리에 "적용"이 선다.
// 판정(배치 · 보고 · 검사 수 · 만들 수 있는지)은 서버가 보낸 칸이다. 주소만 알면 못 끝낸 들여오기로 돌아올 수 있다(목록은 두지 않는다).
"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { describeApiError, ApiError } from "@/lib/api";
import { listDepartments, listDocKinds, type DocLang } from "@/lib/api-documents";
import {
  applyImport,
  buildImportImagePath,
  changeImportLayout,
  createImportDocument,
  deleteImport,
  getImport,
  putImportIcons,
  type IconChoice,
  type ImportLayout,
  type ImportView,
  type NewLangChoice,
  type ReimportTarget,
  type ReportItem,
} from "@/lib/api-imports";
import { copyText } from "@/lib/clipboard";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import {
  buildCountsText,
  buildCreateBody,
  applyHeadEdit,
  buildIconChoice,
  collectPendingIconChoices,
  formatFileSize,
  guessDeptCode,
  guessKind,
  IMPORT_LAYOUTS,
  isHeadLinked,
  pickCreatedLang,
  setHeadLinked,
  type CreateError,
  type HeadField,
  type IconDraft,
} from "@/lib/import-model";
import { isAnswerLost } from "@/lib/review-errors";
import { useApiResource } from "@/lib/use-api-resource";
import type { ImportFocus } from "@/lib/use-import-focus";
import { useImportDraft } from "@/lib/use-import-draft";
import { useImportImages } from "@/lib/use-import-images";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";

import { IconChoices } from "./icon-choices";
import { ImageList } from "./image-list";
import { ImportPreview } from "./import-preview";
import { MetaForm } from "./meta-form";
import { NewLanguageDialog } from "./new-language-dialog";
import { ReimportPanel } from "./reimport-panel";
import { ReportList } from "./report-list";

const LAYOUT_FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";
const LANG_TAB_CLASS =
  "inline-flex h-7 items-center px-2.5 text-xs whitespace-nowrap text-ink-2 hover:bg-hover aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-soft-ink";

type Busy = "layout" | "create" | "apply" | "discard" | null;

// 화면이 본 것과 서버가 다르다고 거절했다 — 다시 읽어 지금 것을 보인다(다른 탭에서 바꿨거나, 이미 만들었거나, 그 사이 원문이 바뀌고 판이 확정 · 발행되고 작성자가 바뀌었다)
const STALE_CODES: ReadonlySet<string> = new Set(["import_used", "import_not_found", "import_changed", "import_new_lang", "version_conflict", "import_not_allowed_now", "not_allowed"]);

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
  const store = useImportDraft(importId); // 친 것은 이 탭에 남는다 — 떠났다 돌아와도 · 새로 고쳐도 그대로, 창을 닫을 때는 브라우저가 묻는다
  const edits = store.draft.edits;
  const [iconErrors, setIconErrors] = useState<Record<string, unknown>>({});
  const [fieldError, setFieldError] = useState<CreateError | null>(null);
  const [isDiscardAsked, setIsDiscardAsked] = useState(false);
  const [isNewLangAsked, setIsNewLangAsked] = useState(false); // 지금 판에 없는 언어도 든 Word — 더하면 뺄 수 없어, 적용을 누르면 먼저 고른다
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
    if (error instanceof ApiError && error.code !== null && STALE_CODES.has(error.code)) kept.reload();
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
      setFocus(null); // 옛 배치에서 누른 줄의 표시는 새 미리보기에 맞지 않는다
    } catch (error) {
      handleActionError(error);
    } finally {
      setBusy(null);
    }
  }

  function setIconDraft(sha256: string, draft: IconDraft) {
    store.update((previous) => ({ ...previous, icons: { ...previous.icons, [sha256]: draft } }));
  }

  function dropIconDrafts(shas: readonly string[]) {
    store.update((previous) => ({ ...previous, icons: Object.fromEntries(Object.entries(previous.icons).filter(([sha]) => !shas.includes(sha))) }));
  }

  // 고름을 서버에 보낸다 — 성공하면 그 고름은 서버의 것이 된다. 거절이면 던진다(만들기는 멈추고 카드 밑에 까닭을 보인다)
  async function sendIconChoices(choices: Record<string, IconChoice>): Promise<ImportView> {
    const updated = await putImportIcons(importId, choices);
    showView(updated);
    dropIconDrafts(Object.keys(choices));
    setIconErrors({});
    return updated;
  }

  async function handleApplyIcon(sha256: string) {
    const draft = store.draft.icons[sha256];
    const choice = draft === undefined ? null : buildIconChoice(draft);
    if (choice === null) return;
    try {
      await sendIconChoices({ [sha256]: choice });
    } catch (error) {
      if (isAnswerLost(error)) {
        setIsAnswerLostShown(true);
        kept.reload();
        return;
      }
      setIconErrors((previous) => ({ ...previous, [sha256]: error })); // 그 카드 밑에 까닭을 보인다
    }
  }

  function handleGo(item: ReportItem) {
    if (item.line === null) return;
    const lang = item.lang ?? currentLang;
    setSelectedLang(lang);
    setFocus((previous) => ({ lang, line: item.line ?? 0, turn: (previous?.turn ?? 0) + 1 }));
  }

  const listError = kinds.error ?? departments.error; // 못 읽으면 종류를 짐작도 못 하고 부서는 조용히 빠진다 — 까닭을 보이고 만들기를 막는다
  const kindNames = (kinds.data ?? []).map((item) => item.kind);
  const kind = view ? (edits.kind ?? guessKind(view, kindNames)) : "";
  const deptCode = view ? (edits.deptCode ?? guessDeptCode(view, departments.data ?? [])) : "";
  const currentLang: DocLang = view ? (view.langs.includes(selectedLang) ? selectedLang : (view.langs[0] ?? "ko")) : selectedLang;
  const target = view?.target ?? null; // 다시 들여올 읽기 — 머리 칸은 지금 판의 것이 지켜지니 고르지 않는다

  // 적용하지 않은 아이콘 고름을 먼저 보낸다 — 안 그러면 만든 문서에 고른 것이 빠진다. 거절이면 까닭을 보이고 false
  async function sendPendingIcons(shown: ImportView): Promise<boolean> {
    const pending = collectPendingIconChoices(shown.icons, store.draft.icons);
    if (Object.keys(pending).length === 0) return true;
    try {
      await sendIconChoices(pending);
      return true;
    } catch (error) {
      if (!isAnswerLost(error)) setIconErrors(Object.fromEntries(Object.keys(pending).map((sha) => [sha, error])));
      handleActionError(error);
      setBusy(null);
      return false;
    }
  }

  // 만들거나 적용하고 그 판으로 간다 — 떠나는 화면이라 바쁜 채로 둬 두 번 누르지 못하게. 답이 끊겼으면 한 번 다시 읽어 이미 됐는지 본다
  async function finish(send: () => Promise<{ document_id: number; revision_id: number }>) {
    if (!view || !(await sendPendingIcons(view))) return;
    try {
      const made = await send();
      store.forget(); // 친 것은 이제 문서 안에 있다
      router.push(`/documents/${made.document_id}/revisions/${made.revision_id}`);
    } catch (error) {
      if (isAnswerLost(error)) {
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

  async function handleCreate() {
    if (!view) return;
    const built = buildCreateBody(view, edits, kind, deptCode);
    if ("error" in built) {
      setFieldError(built.error);
      return;
    }
    setFieldError(null);
    startAction("create");
    await finish(() => createImportDocument(importId, built.body));
  }

  // 갈래 · version은 누른 화면이 보인 것을 보낸다(아이콘을 보낸 답이 새 화면이라도) — 그 사이 달라졌으면 서버가 거절하고 지금 것을 다시 보인다
  async function handleApply(shown: ImportView, into: ReimportTarget, newLang?: NewLangChoice) {
    setIsNewLangAsked(false);
    startAction("apply");
    const versions = Object.fromEntries(into.sources.map(({ lang, version }) => [lang, version]));
    await finish(() => applyImport(importId, { versions, layout: shown.layout, mode: into.mode, new_lang: newLang }));
  }

  async function handleDiscard() {
    startAction("discard");
    setIsDiscardAsked(false);
    try {
      await deleteImport(importId);
      store.forget();
      router.push(target ? `/documents/${target.document_id}/revisions/${target.revision_id}` : "/");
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
  // 바꿀 그림의 주소 — 목록에서 빠지는 그림만 다시 받는다(하나가 못 바뀌어도 나머지는 새 바이트로). 모르는 아이콘 카드는 image.url로, 미리보기는 들여오기의 그림 길로 받는다
  const reloadPaths = pendingImages.flatMap((image) => [image.url, buildImportImagePath(importId, image.asset_id)]);
  const previewKey = view
    ? `import-preview-${importId}-${currentLang}-${view.layout}-${view.icons.map((icon) => JSON.stringify(icon.choice)).join("")}-${images.skippedCount}`
    : "";
  const crumbs = [
    { label: t("imports.page.back"), href: "/", testId: "import-back" },
    ...(target ? [{ label: target.doc_no ?? target.title, href: `/documents/${target.document_id}/revisions/${target.revision_id}`, testId: "import-back-revision" }] : []),
  ];

  return (
    <section className="mx-auto flex max-w-6xl flex-col gap-4">
      <PageHeader
        testId="import-header"
        crumbs={crumbs}
        title={t(target ? "imports.reimport.title" : "imports.title")}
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
          {/* 오른쪽이 훨씬 길다 — 아이콘과 머리 칸을 고르는 동안에도 미리보기가 보이게 붙여 둔다 */}
          <div className="flex min-w-0 flex-col gap-2 lg:sticky lg:top-4 lg:self-start">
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
              <ImportPreview key={previewKey} importId={importId} lang={currentLang} previewKey={previewKey} focus={focus} reloadPaths={reloadPaths} />
            )}
            <ul data-testid="import-checks" className="flex flex-col gap-0.5 text-xs text-ink-3">
              {[...view.langs, ...(target?.kept_langs ?? [])].map((lang) => {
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
            {target ? <ReimportPanel target={target} langs={view.langs} /> : null}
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
            {view.icons.length > 0 ? (
              <IconChoices reloadPaths={reloadPaths} icons={view.icons} drafts={store.draft.icons} errors={iconErrors} onDraft={setIconDraft} onApply={(sha) => void handleApplyIcon(sha)} />
            ) : null}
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
            {target ? null : (
              <MetaForm
                view={view}
                edits={edits}
                kind={kind}
                deptCode={deptCode}
                createdLang={pickCreatedLang(view, edits.createdLang)}
                kinds={kindNames}
                departments={departments.data ?? []}
                error={fieldError}
                isLinked={isHeadLinked(view, edits)}
                listError={listError}
                onLinked={(next) => store.update((previous) => ({ ...previous, edits: setHeadLinked(view, previous.edits, next) }))}
                onEditHead={(lang: DocLang, field: HeadField, value: string) => store.update((previous) => ({ ...previous, edits: applyHeadEdit(view, previous.edits, lang, field, value) }))}
                onKind={(next) => store.update((previous) => ({ ...previous, edits: { ...previous.edits, kind: next } }))}
                onDeptCode={(next) => store.update((previous) => ({ ...previous, edits: { ...previous.edits, deptCode: next } }))}
                onCreatedLang={(next) => store.update((previous) => ({ ...previous, edits: { ...previous.edits, createdLang: next } }))}
              />
            )}
            {view.images_pending > 0 ? (
              <p data-testid="import-create-waiting" className="text-xs text-warn">
                {t("imports.create.waiting")}
              </p>
            ) : null}
            <div className="flex flex-wrap items-center gap-2">
              {target ? (
                <Button
                  variant="primary"
                  data-testid="import-apply"
                  disabled={busy !== null || view.images_pending > 0 || target.refusal !== null}
                  aria-busy={busy === "apply"}
                  onClick={() => {
                    if (target.added_langs.length > 0) setIsNewLangAsked(true);
                    else void handleApply(view, target);
                  }}
                >
                  {busy === "apply" ? t("imports.reimport.applying") : t("imports.reimport.apply")}
                </Button>
              ) : (
                <Button variant="primary" data-testid="import-create" disabled={busy !== null || view.images_pending > 0 || listError !== null} aria-busy={busy === "create"} onClick={() => void handleCreate()}>
                  {busy === "create" ? t("imports.create.busy") : t("imports.create")}
                </Button>
              )}
              {target && isNewLangAsked && target.added_langs[0] && target.sources[0] ? (
                <NewLanguageDialog
                  added={target.added_langs[0]}
                  current={target.sources[0].lang}
                  onChoose={(choice) => void handleApply(view, target, choice)}
                  onClose={() => setIsNewLangAsked(false)}
                />
              ) : null}
              {isDiscardAsked ? (
                <span data-testid="import-discard-ask" className="flex flex-wrap items-center gap-2 text-xs">
                  {t("imports.discard.ask")}
                  <Button size="sm" data-testid="import-discard-confirm" disabled={busy !== null} onClick={() => void handleDiscard()}>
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
