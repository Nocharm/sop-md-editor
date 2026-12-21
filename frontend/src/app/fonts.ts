// 저장소에 넣은 글꼴 — 사내 서버는 빌드 때 외부에서 받지 못한다. CSS 변수로만 내보내고 tokens.css가 쓴다.
// 출처: sop-archivist frontend/src/app/fonts.ts (2026-12-21 복사 후 줄임 — Pretendard만), 2026-12-22 원문 칸 고정폭(설계 V7) 더함
import localFont from "next/font/local";

export const fontUi = localFont({
  src: "./fonts/PretendardVariable.woff2",
  weight: "45 920",
  variable: "--font-pretendard",
  display: "swap",
});

export const fontMono = localFont({
  src: "./fonts/JetBrainsMono-latin-wght.woff2", // latin 부분만 — 한글 · 그 밖은 tokens.css --font-mono가 Pretendard로 잇는다
  weight: "100 800",
  variable: "--font-jetbrains",
  display: "swap",
  adjustFontFallback: false, // 크기를 맞춘 Arial 대신 --font-mono 다음 글꼴(Pretendard · monospace)로 — 비례 글꼴이 고정폭 자리에 잠깐 끼지 않게
});
