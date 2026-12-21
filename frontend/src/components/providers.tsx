// 클라이언트 공급자 모음 — 언어, 그 안에 인증 층.
"use client";

import type { ReactNode } from "react";

import { AuthProvider } from "@/components/auth-provider";
import { I18nProvider } from "@/lib/i18n";

interface ProvidersProps {
  children: ReactNode;
}

export function Providers({ children }: ProvidersProps) {
  return (
    <I18nProvider>
      <AuthProvider>{children}</AuthProvider>
    </I18nProvider>
  );
}
