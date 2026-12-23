// 서버가 그린 미리보기 HTML을 정화해 `md-doc`으로 보이는 공용 부품 — 판 비교 · 짝 보기 · 검토 화면이 같은 정화 · 같은 서식을 쓴다. 문서 안 링크를 누르면 그 블록으로 간다.
"use client";

import { useMemo, type MouseEvent } from "react";

import { followWithin, readPressedLink } from "@/lib/doc-links";
import { useT } from "@/lib/i18n";
import { nameDocumentFields, sanitizePreviewHtml } from "@/lib/preview-html";

interface PreviewHtmlProps {
  html: string;
  onFollow?: (blockId: string) => void; // 문서 안 링크를 눌렀다 — 없으면 이 글 안에서 그 블록을 찾는다
  picksBoxes?: boolean; // 흐름도 상자를 누르는 것이 고르기인 때 — 링크가 있는 상자도 따라가지 않는다
}

export function PreviewHtml({ html, onFollow, picksBoxes = false }: PreviewHtmlProps) {
  const t = useT();
  // 객체째 고정한다 — React 19는 글이 같아도 새 객체면 innerHTML을 다시 써서, 부모가 다시 그릴 때마다 고른 글 · 칠한 글 · 채운 그림이 사라진다
  const safeHtml = useMemo(() => ({ __html: sanitizePreviewHtml(nameDocumentFields(html, t)) }), [html, t]);

  function handleClick(event: MouseEvent<HTMLDivElement>) {
    const link = readPressedLink(event.target);
    if (!link || (link.isBox && picksBoxes)) return;
    event.preventDefault();
    event.stopPropagation(); // 링크를 누른 것은 둘레(그 행 고르기 · 의견 카드)를 누른 것이 아니다
    if (onFollow) onFollow(link.blockId);
    else followWithin(event.currentTarget, link.blockId);
  }

  // 서버가 이스케이프하고 sanitizePreviewHtml이 허용한 태그 · 속성만 남긴 HTML이다
  return <div className="md-doc" onClick={handleClick} dangerouslySetInnerHTML={safeHtml} />;
}
