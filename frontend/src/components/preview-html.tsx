// 서버가 그린 미리보기 HTML을 정화해 `md-doc`으로 보이는 공용 부품 — 판 비교와 짝 보기가 같은 정화 · 같은 서식을 쓴다.
"use client";

import { useMemo } from "react";

import { sanitizePreviewHtml } from "@/lib/preview-html";

export function PreviewHtml({ html }: { html: string }) {
  const safeHtml = useMemo(() => sanitizePreviewHtml(html), [html]);
  // 서버가 이스케이프하고 sanitizePreviewHtml이 허용한 태그 · 속성만 남긴 HTML이다
  return <div className="md-doc" dangerouslySetInnerHTML={{ __html: safeHtml }} />;
}
