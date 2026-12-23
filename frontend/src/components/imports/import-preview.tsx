// 들여오기 미리보기 — 서버가 그린 HTML을 지금 미리보기 부품(md-doc)으로 보이고, 그림은 들여오기의 그림 길로 채운다. 보고에서 누른 블록으로 굴러 간다.
// 부르는 쪽이 key={previewKey}로 세워 배치 · 아이콘 · 포기한 그림(그 자리가 문단이 된다)이 바뀌면 새로 읽고 그림 저장소도 새로 연다. 그림을 PNG로 바꿔 올리는 것은 키를 바꾸지 않고 그 그림만 다시 받는다.
"use client";

import { useMemo, useState } from "react";

import { describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { buildImportImagePath, getImportPreview } from "@/lib/api-imports";
import { followWithin, readPressedLink } from "@/lib/doc-links";
import { useT } from "@/lib/i18n";
import { sanitizePreviewHtml } from "@/lib/preview-html";
import { useImportFocus, type ImportFocus } from "@/lib/use-import-focus";
import { useKeptResource, useRereadUntilReached } from "@/lib/use-kept-resource";
import { useMediaBlobs, useMediaLoader, useMediaReload } from "@/lib/use-media-blobs";

interface ImportPreviewProps {
  importId: number;
  lang: DocLang;
  previewKey: string;
  focus: ImportFocus | null;
  reloadPaths: readonly string[]; // 지금 바꾸는 그림의 주소 — 목록에서 빠지는 그림만 다시 받는다(미리보기를 새로 세우지 않는다)
}

export function ImportPreview({ importId, lang, previewKey, focus, reloadPaths }: ImportPreviewProps) {
  const t = useT();
  const kept = useKeptResource(previewKey, () => getImportPreview(importId, lang));
  useRereadUntilReached(kept, { withFirst: true }); // 닿지 못한 읽기는 닿을 때까지 — 읽고 있던 화면이 낡은 채 남지 않게
  const loader = useMediaLoader({ assetPath: (assetId) => buildImportImagePath(importId, assetId) });
  useMediaReload(loader, reloadPaths);
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  // 객체째 고정한다(components/preview-html.tsx와 같은 까닭) — 새 객체면 채운 그림이 사라진다
  const safeHtml = useMemo(() => ({ __html: kept.data ? sanitizePreviewHtml(kept.data.html) : "" }), [kept.data]);
  useMediaBlobs(loader, root, safeHtml.__html);
  useImportFocus(root, safeHtml.__html, lang, focus);

  return (
    <div
      role="region"
      aria-label={t("imports.preview.title")}
      aria-busy={kept.isFetching}
      data-testid="import-preview"
      className="relative h-[70vh] min-h-64 overflow-auto rounded-md border border-line bg-surface px-5 py-4"
    >
      {kept.error ? (
        <p data-testid="import-preview-error" role="status" className="mb-2 text-xs text-warn">
          {t("imports.preview.error", { reason: describeApiError(kept.error, t) })}
        </p>
      ) : null}
      {kept.data === null && !kept.error ? (
        <p data-testid="import-preview-loading" className="text-sm text-ink-3">
          {t("imports.preview.loading")}
        </p>
      ) : (
        // 서버가 이스케이프하고 sanitizePreviewHtml이 허용한 태그 · 속성만 남긴 HTML이다
        <div
          ref={setRoot}
          onClick={(event) => {
            const link = readPressedLink(event.target);
            if (!link) return;
            event.preventDefault();
            followWithin(event.currentTarget, link.blockId);
          }}
          className="md-doc [&_[data-import-focus]]:outline-2 [&_[data-import-focus]]:outline-offset-4 [&_[data-import-focus]]:outline-accent"
          dangerouslySetInnerHTML={safeHtml}
        />
      )}
    </div>
  );
}
