// 저장소에 넣은 글꼴 — 사내 서버는 빌드 때 외부에서 받지 못한다. CSS 변수로만 내보내고 tokens.css가 쓴다.
// 출처: sop-archivist frontend/src/app/fonts.ts (2026-12-21 복사 후 줄임 — Pretendard만)
import localFont from "next/font/local";

export const fontUi = localFont({
  src: "./fonts/PretendardVariable.woff2",
  weight: "45 920",
  variable: "--font-pretendard",
  display: "swap",
});
