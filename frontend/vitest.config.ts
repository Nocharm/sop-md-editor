// vitest 설정 — 단위 시험(jsdom). tsconfig의 `@/*`→`src/*` alias를 미러한다.
// 출처: sop-archivist frontend/vitest.config.ts (2026-12-21 복사)

import { resolve } from "node:path";

import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: { "@": resolve(import.meta.dirname, "src") },
  },
  test: {
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    environment: "jsdom",
  },
});
