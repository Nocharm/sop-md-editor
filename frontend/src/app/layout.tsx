// 루트 레이아웃 — 글꼴 변수 · 언어 공급자 · 상단 막대로 모든 화면을 감싼다.
import type { Metadata } from "next";

import "./globals.css";
import "./preview.css";

import { fontMono, fontUi } from "@/app/fonts";
import { Providers } from "@/components/providers";
import { TopBar } from "@/components/top-bar";

export const metadata: Metadata = {
  title: "SOP Editor",
  description: "SOP Editor",
};

interface RootLayoutProps {
  children: React.ReactNode;
}

export default function RootLayout({ children }: Readonly<RootLayoutProps>) {
  return (
    // lang은 I18nProvider가 저장값에 맞춰 바꾸므로 그 속성 차이만 허용한다
    <html lang="en" className={`${fontUi.variable} ${fontMono.variable}`} suppressHydrationWarning>
      <body className="flex min-h-screen flex-col">
        <Providers>
          <TopBar />
          <main className="flex-1 p-4">{children}</main>
        </Providers>
      </body>
    </html>
  );
}
