// vitest — desktop unit tests in plain Node: the pure modules only, so nothing here starts Electron or a window.
import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    include: ["test/**/*.test.ts"],
    environment: "node",
    globalSetup: ["test/build-dist.ts"], // the release scripts load the compiled modules (dist/), so tests start from a fresh build
  },
});
