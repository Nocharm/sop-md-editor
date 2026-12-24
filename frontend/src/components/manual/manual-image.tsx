// 매뉴얼의 그림 — 글 폭에 맞춰 줄고, 누르면 창에서 실제 크기로 본다(새 탭은 윈도우 앱에서 열리지 않는다).
"use client";

import { useState } from "react";

import { Modal } from "@/components/ui/modal";
import { useT } from "@/lib/i18n";
import { getImageUrl } from "@/lib/manual";

interface ManualImageProps {
  name: string;
  alt: string;
  size: { width: number; height: number } | undefined;
}

export function ManualImage({ name, alt, size }: ManualImageProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  // eslint-disable-next-line @next/next/no-img-element -- 크기를 아는 정적 파일이라 next/image의 변환 서버를 거칠 것이 없다
  const picture = (className: string) => <img src={getImageUrl(name)} alt={alt} width={size?.width} height={size?.height} loading="lazy" className={className} />;
  return (
    <figure>
      <button type="button" data-testid={`manual-image-${name}`} aria-label={t("manual.zoom", { name: alt })} onClick={() => setIsOpen(true)} className="block max-w-full cursor-zoom-in overflow-hidden rounded-md border border-line-2">
        {picture("h-auto max-w-full")}
      </button>
      <figcaption className="mt-1.5 text-sm text-ink-3">{alt}</figcaption>
      {isOpen ? (
        <Modal title={alt} size="full" testId="manual-image-dialog" onClose={() => setIsOpen(false)} isFlush>
          <div tabIndex={0} className="h-full overflow-auto bg-sunken p-4">
            {picture("mx-auto max-w-none")}
          </div>
        </Modal>
      ) : null}
    </figure>
  );
}
