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
  globalIgnores([".next/**", "out/**", "build/**", "next-env.d.ts"]),
]);

export default eslintConfig;
