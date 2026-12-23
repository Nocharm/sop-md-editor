// AI 탭의 순수 계산 — 까닭 · 문제 이름의 문구 열쇠, 걸린 시간 표시, 그리고 "수만 복사"의 글(주소 · 사람 · 문서가 들어올 길이 없게 AiAdmin의 칸만 읽는다).
import type { AiAdmin, AiUseRow } from "@/lib/api-admin";
import { MESSAGES, type Lang } from "@/lib/i18n-messages";

type LabelGroup = "problem" | "code" | "test" | "feature";

function hasMessage(key: string): boolean {
  return Object.hasOwn(MESSAGES.en, key);
}

/** 설정 문제 · 호출 코드 · 시험 결과 코드 · 기능 이름의 문구 열쇠 — 문구가 있는 것만, 없으면 null이라 화면은 서버가 준 글자 그대로 보인다 */
export function findAiLabelKey(group: LabelGroup, value: string): string | null {
  const key = `admin.ai.${group}.${value}`;
  return hasMessage(key) ? key : null;
}

/** 걸린 까닭 코드의 풀이 열쇠 — 호출의 결과 코드(admin.ai.code.*)를 먼저, 없으면 못 쓴 조각의 까닭(ai.reason.*, 초안 화면과 같은 글) */
export function findFailureHintKey(code: string): string | null {
  const own = findAiLabelKey("code", code);
  if (own) return own;
  const reason = `ai.reason.${code}`;
  return hasMessage(reason) ? reason : null;
}

/** 걸린 시간을 초 한 자리로 — 0.1초가 안 돼도 0으로 적지 않는다 */
export function toSeconds(ms: number): string {
  return Math.max(0.1, ms / 1000).toFixed(1);
}

export function formatLatency(ms: number | null, lang: Lang = "en"): string {
  return ms === null ? "-" : `${toSeconds(ms)}${lang === "ko" ? "초" : " s"}`;
}

/** 많이 물은 기능부터 — 막대가 긴 것이 위에 선다 */
export function orderUses(uses: readonly AiUseRow[]): AiUseRow[] {
  return [...uses].sort((a, b) => b.items - a.items || a.feature.localeCompare(b.feature));
}

/** 까닭별 수를 많은 것부터(같으면 코드 순) — 화면과 복사 글이 같은 차례 */
export function sortFailures(failed: Readonly<Record<string, number>>): [string, number][] {
  return Object.entries(failed)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

function describeUse(use: AiUseRow): string {
  const failed = sortFailures(use.failed)
    .map(([code, count]) => `${code}=${count}`)
    .join(" ");
  return `- ${use.feature}: calls ${use.calls}, pieces ${use.items}, sent back ${failed || "none"}, median ${formatLatency(use.median_ms)}, tokens ${use.tokens}`;
}

/**
 * 회사에서 프롬프트를 고칠 때 가져올 유일한 재료 — 사람이 읽고 붙여 넣기 좋은 영어 글. 까닭 이름은 코드 그대로.
 * 모델 이름과 수 · 시각 · 코드뿐이다(AiAdmin에 주소 · 사람 · 글이 없고 여기서도 그 칸들만 읽는다).
 */
export function buildAiUsageText(data: AiAdmin): string {
  const lines = [`AI usage, last ${data.days} days (KST)`, `state: ${data.is_on ? "on" : "off"}`, `problems: ${data.problems.join(", ") || "none"}`, "models:"];
  if (data.models.length === 0) lines.push("- none");
  for (const model of data.models) {
    const failed = model.last_failed_at ? `${model.last_failed_at} (${model.last_code ?? "unknown"})` : "never";
    lines.push(`- ${model.name}: last ok ${model.last_ok_at ?? "never"}, last failed ${failed}`);
  }
  lines.push("features:");
  if (data.uses.length === 0) lines.push("- none");
  for (const use of data.uses) lines.push(describeUse(use));
  return lines.join("\n");
}
