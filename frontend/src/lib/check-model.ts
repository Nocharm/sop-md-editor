// 검사 칸의 모양 — 막음 먼저 · 경고 다음으로 나누고 검사 코드를 문구로. 판정은 서버(app/checks)가 하고 여기는 그리기만 정한다.
import type { Issue } from "./api-preview";
import { MESSAGES, type Translate } from "./i18n-messages";

/** 서버 차례(줄 · 막음 먼저 · 코드)를 세 무리 안에서 그대로 지킨다 — 의심은 경고에 세지 않는다(모르는 무게는 경고로) */
export function groupChecks(checks: readonly Issue[]): { block: Issue[]; warn: Issue[]; suspect: Issue[] } {
  return {
    block: checks.filter((issue) => issue.severity === "block"),
    warn: checks.filter((issue) => issue.severity !== "block" && issue.severity !== "suspect"),
    suspect: checks.filter((issue) => issue.severity === "suspect"),
  };
}

/** 고침이 지우는 이쪽 글(서버 args.lost — 흐름도를 다른 언어의 모양으로 맞출 때 물려줄 곳이 없는 상자 · 답), 지우지 않으면 빈 글. 글이 있으면 물은 뒤에 얹는다 */
export function readLostText(issue: Pick<Issue, "args">): string {
  return String(issue.args.lost ?? "");
}

/** 서버가 글이 아니라 이름으로 보내는 값 — 언어 · 머리 칸 · 문단 종류 · 상자 · 번호가 있는지. 이것만 화면 말로 바꾸고, 원문에서 온 글과 수는 그대로 둔다 */
const NAMED_ARGS: Record<string, readonly string[]> = {
  front_matter_missing: ["key"],
  pair_box: ["mine", "other"],
  pair_front_matter: ["field"],
  pair_header_lang: ["field"],
  pair_heading_number: ["mine", "other"],
  pair_kind: ["mine", "other"],
  pair_missing: ["lang"],
};

/** 이름(여럿이면 ", "로 이은 것)을 check-value.<이름> 문구로. 모르는 이름은 온 그대로 */
function nameValue(value: unknown, t: Translate): string {
  return String(value)
    .split(", ")
    .map((name) => (`check-value.${name}` in MESSAGES.en ? t(`check-value.${name}`) : name))
    .join(", ");
}

/** 서버가 보낸 값 하나를 화면 말로 */
export function readCheckArg({ code, args }: Pick<Issue, "code" | "args">, name: string, t: Translate): string {
  return (NAMED_ARGS[code] ?? []).includes(name) ? nameValue(args[name], t) : String(args[name] ?? "");
}

export const NO_VALUE = "—"; // 견줄 것이 한쪽에 없을 때 서버가 보내는 글자(backend app/pairs/check.py EMPTY_VALUE) — 화면에는 말로

/** check.<code>에 서버가 보낸 값을 끼운다. 이 화면이 모르는 코드(서버가 먼저 올라간 때)는 코드 이름으로 */
export function describeCheck(issue: Pick<Issue, "code" | "args">, t: Translate): string {
  const key = `check.${issue.code}`;
  if (!(key in MESSAGES.en)) return t("check-panel.unknown", { code: issue.code });
  const args = { ...issue.args };
  for (const name of NAMED_ARGS[issue.code] ?? []) if (name in args) args[name] = readCheckArg(issue, name, t);
  for (const [name, value] of Object.entries(args)) if (value === NO_VALUE) args[name] = t("check-value.none");
  return t(key, args);
}
