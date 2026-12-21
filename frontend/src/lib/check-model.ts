// 검사 칸의 모양 — 막음 먼저 · 경고 다음으로 나누고 검사 코드를 문구로. 판정은 서버(app/checks)가 하고 여기는 그리기만 정한다.
import type { Issue } from "./api-preview";
import { MESSAGES, type Translate } from "./i18n-messages";

/** 서버 차례(줄 · 막음 먼저 · 코드)를 두 무리 안에서 그대로 지킨다 */
export function groupChecks(checks: readonly Issue[]): { block: Issue[]; warn: Issue[] } {
  return { block: checks.filter((issue) => issue.severity === "block"), warn: checks.filter((issue) => issue.severity !== "block") };
}

/** check.<code>에 서버가 보낸 값을 끼운다. 이 화면이 모르는 코드(서버가 먼저 올라간 때)는 코드 이름으로 */
export function describeCheck(issue: Pick<Issue, "code" | "args">, t: Translate): string {
  const key = `check.${issue.code}`;
  if (!(key in MESSAGES.en)) return t("check-panel.unknown", { code: issue.code });
  return t(key, issue.args);
}
