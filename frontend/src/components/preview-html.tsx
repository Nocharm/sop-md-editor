// 서버가 그린 미리보기 HTML을 정화해 `md-doc`으로 보이는 공용 부품 — 판 비교 · 짝 보기 · 검토 화면이 같은 정화 · 같은 서식을 쓴다.
"use client";

import { useMemo } from "react";

import { useT } from "@/lib/i18n";
import { nameDocumentFields, sanitizePreviewHtml } from "@/lib/preview-html";

export function PreviewHtml({ html }: { html: string }) {
  const t = useT();
  // 객체째 고정한다 — React 19는 글이 같아도 새 객체면 innerHTML을 다시 써서, 부모가 다시 그릴 때마다 고른 글 · 칠한 글 · 채운 그림이 사라진다
  const safeHtml = useMemo(() => ({ __html: sanitizePreviewHtml(nameDocumentFields(html, t)) }), [html, t]);
  // 서버가 이스케이프하고 sanitizePreviewHtml이 허용한 태그 · 속성만 남긴 HTML이다
  return <div className="md-doc" dangerouslySetInnerHTML={safeHtml} />;
}
