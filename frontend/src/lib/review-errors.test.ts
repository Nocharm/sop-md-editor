// 검토 부탁이 안 된 까닭 시험 — 답이 끊긴 것(이미 됐을 수 있다) · 서버가 하지 않았다고 한 것 · 친 글을 저장하지 못해 보내지도 않은 것을 가른다.
import { describe, expect, it } from "vitest";

import { ApiError } from "./api";
import { UnsavedTypingError } from "./autosave-model";
import { interpolateMessage } from "./i18n";
import { MESSAGES } from "./i18n-messages";
import { describeReviewError, isAnswerLost } from "./review-errors";

const t = (key: string, args?: Record<string, string | number>) => interpolateMessage(MESSAGES.en[key] ?? key, args);

describe("describeReviewError", () => {
  it.each<[string, unknown]>([
    ["never reached the server, or the line broke", new ApiError(0, null, {}, "x")],
    ["the proxy gave up", new ApiError(504, null, {}, "x")],
    ["the body was cut short", new SyntaxError("Unexpected end of JSON input")],
  ])("says it may be done already when no answer came: %s", (_, error) => {
    expect(isAnswerLost(error)).toBe(true);
    expect(describeReviewError(error, t)).toBe(MESSAGES.en["review.answer-lost"]);
  });

  it.each<[string, unknown, string]>([
    ["a rule", new ApiError(409, "review_thread_closed", {}, "x"), "rule.review_thread_closed"],
    ["a sign-in that ended", new ApiError(401, null, {}, "x"), "status.401"],
    ["a request that was not valid", new ApiError(422, null, {}, "x"), "status.422"],
    ["a busy server that said why (503 with a code)", new ApiError(503, "import_busy", {}, "x"), "rule.import_busy"],
  ])("gives the server's own reason when it refused: %s", (_, error, key) => {
    expect(isAnswerLost(error)).toBe(false);
    expect(describeReviewError(error, t)).toBe(MESSAGES.en[key]);
  });

  it("says the typing was not saved when nothing was sent for that reason", () => {
    const error = new UnsavedTypingError(new ApiError(0, null, {}, "x"));
    expect(isAnswerLost(error)).toBe(false);
    expect(describeReviewError(error, t)).toBe(`Your latest typing could not be saved first — ${MESSAGES.en["error.network"]}`);
  });
});
