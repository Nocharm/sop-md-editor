// 검토에서 부탁이 안 된 까닭을 말로 — 두 화면의 새 의견 쓰기와 카드가 같이 쓴다. 규칙 거절은 describeApiError 그대로.
import { ApiError, describeApiError } from "./api";
import { UnsavedTypingError } from "./autosave-model";
import type { Translate } from "./i18n-messages";

/** 서버가 하지 않았다고 말한 것이 아니다 — 닿지 못했거나 답이 오다 끊겼다(0 · 5xx · 깨진 본문). 이미 했을 수 있어, 그냥 다시 보내면 두 번이 된다 */
export function isAnswerLost(error: unknown): boolean {
  if (error instanceof UnsavedTypingError) return false; // 보내지도 않았다
  if (!(error instanceof ApiError)) return true;
  if (error.code !== null) return false; // 서버가 이유를 말했다(503 import_busy 같은) — 답이 끊긴 것이 아니라 거절이다
  return error.status === 0 || error.status >= 500;
}

export function describeReviewError(error: unknown, t: Translate): string {
  if (error instanceof UnsavedTypingError) return t("revision.action.save-failed", { reason: describeApiError(error.failure, t) });
  return isAnswerLost(error) ? t("review.answer-lost") : describeApiError(error, t);
}
