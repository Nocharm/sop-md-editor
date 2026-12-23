// ESLint — Next 기본 규칙 + effect · 타이머는 공용 훅(src/lib/use-*.ts)과 시험에서만.
// 출처: sop-archivist frontend/eslint.config.mjs (2026-12-21 복사 후 수정 — 기준선 파일 없이 처음부터 막는다)
import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const SHARED_HOOKS = "src/lib/use-*.ts";
const TESTS = ["src/**/*.test.ts", "src/**/*.test.tsx", "src/test-utils/**"]; // 시험 도우미도 시험 파일처럼

const EFFECT_MESSAGE =
  "useEffect/useLayoutEffect is limited to shared hooks (src/lib/use-*.ts). " +
  "Derive the value during render, act in the event handler, or put the subscription in a shared hook.";
const TIMER_MESSAGE =
  "setTimeout/setInterval/requestAnimationFrame is limited to shared hooks (src/lib/use-*.ts). " +
  "A timer usually hides an ordering problem: wait on the real event (a promise, ResizeObserver, transitionend) or use a shared hook.";

// React Flow는 흐름도 그리기 창의 그림 칸 하나만 들이고, 그 칸도 창을 열 때만 받는다 — 어디서 한 번이라도 그냥 들이면 편집 화면을 열 때마다 받는다
const FLOW_CANVAS = "src/components/editor/flow-canvas.tsx";
const LAZY_CANVAS_MESSAGE = "Load the canvas with next/dynamic (see flow-dialog.tsx); a static import puts React Flow into the editor page. Types may be imported with `import type`.";
const FLOW_LIBRARY_MESSAGE = "Only flow-canvas.tsx imports React Flow. Put the behaviour there and pass plain props and callbacks.";
const DOCX_PAINTER_MESSAGE = 'Load docx-preview with import("docx-preview") (see src/lib/original-render.ts); a static import puts it into the editor page. Types may be imported with `import type`.';
const PDF_PAINTER_MESSAGE = 'Load pdf.js with import("pdfjs-dist/legacy/build/pdf.mjs") (see src/lib/print-render.ts); a static import puts it into the editor page. Types may be imported with `import type`.';

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  { linterOptions: { reportUnusedDisableDirectives: "error" } },
  {
    files: ["src/**/*.ts", "src/**/*.tsx"],
    ignores: [SHARED_HOOKS, ...TESTS],
    rules: {
      "no-restricted-syntax": [
        "error",
        { selector: "CallExpression[callee.name=/^(useEffect|useLayoutEffect)$/]", message: EFFECT_MESSAGE },
        { selector: "CallExpression[callee.property.name=/^(useEffect|useLayoutEffect)$/]", message: EFFECT_MESSAGE },
      ],
      "no-restricted-globals": [
        "error",
        { name: "setTimeout", message: TIMER_MESSAGE },
        { name: "setInterval", message: TIMER_MESSAGE },
        { name: "requestAnimationFrame", message: TIMER_MESSAGE },
      ],
      "no-restricted-properties": [
        "error",
        { object: "window", property: "setTimeout", message: TIMER_MESSAGE },
        { object: "window", property: "setInterval", message: TIMER_MESSAGE },
        { object: "window", property: "requestAnimationFrame", message: TIMER_MESSAGE },
      ],
    },
  },
  {
    files: ["src/**/*.ts", "src/**/*.tsx"],
    ignores: [FLOW_CANVAS, ...TESTS],
    rules: {
      "@typescript-eslint/no-restricted-imports": [
        "error",
        {
          patterns: [
            { group: ["@xyflow/*"], message: FLOW_LIBRARY_MESSAGE },
            { group: ["**/flow-canvas"], message: LAZY_CANVAS_MESSAGE, allowTypeImports: true },
            { group: ["docx-preview"], message: DOCX_PAINTER_MESSAGE, allowTypeImports: true },
            { group: ["pdfjs-dist", "pdfjs-dist/*"], message: PDF_PAINTER_MESSAGE, allowTypeImports: true },
          ],
        },
      ],
    },
  },
  globalIgnores([".next/**", "out/**", "build/**", "next-env.d.ts"]),
]);

export default eslintConfig;
