// 클라이언트 공급자 모음 — 지금은 언어만. 인증 층(T17)이 여기에 붙는다.
"use client";

import type { ReactNode } from "react";

import { I18nProvider } from "@/lib/i18n";

interface ProvidersProps {
  children: ReactNode;
}

export function Providers({ children }: ProvidersProps) {
  return <I18nProvider>{children}</I18nProvider>;
}
