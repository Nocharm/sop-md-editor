// 루트 레이아웃 — 글꼴 변수 · 언어 공급자 · 왼쪽 막대로 모든 화면을 감싼다(설계 6.6 배치 C).
import type { Metadata } from "next";

import "./globals.css";
import "./preview.css";
import "./review.css";
import "./compare.css";
import "./original.css";
import "./motion.css";

import { fontMono, fontUi } from "@/app/fonts";
import { Providers } from "@/components/providers";
import { Rail } from "@/components/rail";
import { TutorialLayer } from "@/components/tutorial/tutorial-layer";
import { MESSAGES } from "@/lib/i18n-messages";
import { LOOK_BOOT_SCRIPT } from "@/lib/look-boot";

export const metadata: Metadata = {
  title: MESSAGES.en["app.name"], // 두 언어가 같은 이름이다(설계 §15 S42)
  description: MESSAGES.en["app.name"],
};

interface RootLayoutProps {
  children: React.ReactNode;
}

export default function RootLayout({ children }: Readonly<RootLayoutProps>) {
  return (
    // lang · data-accent · data-text-size는 머리 스크립트가 이 브라우저의 저장값에 맞춰 바꾸므로 그 속성 차이만 허용한다
    <html lang="en" className={`${fontUi.variable} ${fontMono.variable}`} suppressHydrationWarning>
      <head>
        {/* 언어 · 색 · 글자 크기를 첫 그림 전에 — lib/look-boot.ts가 상수로만 지은 스크립트다 */}
        <script dangerouslySetInnerHTML={{ __html: LOOK_BOOT_SCRIPT }} />
      </head>
      <body className="min-h-screen">
        <Providers>
          <div className="flex min-h-screen">
            <Rail />
            <main className="min-w-0 flex-1 px-8 py-6">{children}</main>
          </div>
          <TutorialLayer />
        </Providers>
      </body>
    </html>
  );
}
