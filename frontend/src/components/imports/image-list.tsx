// 브라우저가 PNG로 바꿔야 하는 그림 — 바꾸는 동안의 모습. 못 바꾼 그림은 까닭과 그 자리에 무엇이 들어갈지를 알리고, 다시 · 그림 없이 계속은 어느 상태에서든 고른다.
// 올리기가 거절되거나 끊긴 그림은 바꾸기 실패와 다르다 — 서버가 말한 까닭을 그대로 보인다(그림이 나쁜 것이 아니다).
"use client";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { ImportImage } from "@/lib/api-imports";
import { useT } from "@/lib/i18n";
import { isAnswerLost } from "@/lib/review-errors";
import type { ImportImages } from "@/lib/use-import-images";

interface ImageListProps {
  images: readonly ImportImage[]; // needs_png인 것만
  work: ImportImages;
}

export function ImageList({ images, work }: ImageListProps) {
  const t = useT();
  const failedCount = images.filter((image) => ["failed", "upload_failed"].includes(work.statuses[image.asset_id] ?? "")).length;
  return (
    <section data-testid="import-images" aria-labelledby="import-images-title" className="flex flex-col gap-2">
      <h2 id="import-images-title" className="text-sm font-semibold">
        {t("imports.images.title", { count: images.length })}
      </h2>
      <p className="text-xs text-ink-3">{t("imports.images.help")}</p>
      <ul className="flex flex-col gap-1.5">
        {images.map((image, index) => {
          const status = work.statuses[image.asset_id] ?? "queued";
          const isFailed = status === "failed" || status === "upload_failed";
          const uploadError = work.uploadErrors[image.asset_id];
          let statusText = t(`imports.images.status.${status}`);
          if (status === "failed") statusText = t("imports.images.status.failed", { reason: t(`imports.images.failure.${work.failures[image.asset_id] ?? "failed"}`) });
          if (status === "upload_failed") statusText = t("imports.images.status.upload_failed", { reason: isAnswerLost(uploadError) ? t("imports.images.upload-lost") : describeApiError(uploadError, t) });
          return (
            <li key={image.asset_id} data-testid={`import-image-${index}`} data-status={status} className="flex flex-col gap-1 rounded-md border border-line p-2 text-xs">
              <p className="font-medium">{t("imports.images.item", { n: index + 1, kind: image.kind.toUpperCase() })}</p>
              <p data-testid={`import-image-${index}-status`} className={isFailed ? "text-warn" : "text-ink-2"}>
                {statusText}
              </p>
              {isFailed ? <p className="text-ink-3">{t("imports.images.skip-note")}</p> : null}
              <div className="flex gap-2">
                {isFailed ? (
                  <Button size="sm" data-testid={`import-image-${index}-retry`} onClick={() => work.retry(image.asset_id)}>
                    {t("imports.images.retry")}
                  </Button>
                ) : null}
                <Button size="sm" data-testid={`import-image-${index}-skip`} onClick={() => void work.skip(image.asset_id)}>
                  {t("imports.images.skip")}
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {failedCount > 1 ? (
        <Button size="sm" data-testid="import-images-skip-failed" onClick={() => void work.skipFailed()}>
          {t("imports.images.skip-failed")}
        </Button>
      ) : null}
      {work.skipError ? (
        <p data-testid="import-images-skip-error" role="alert" className="text-xs text-danger">
          {t("imports.images.skip-error", { reason: describeApiError(work.skipError, t) })}
        </p>
      ) : null}
    </section>
  );
}
