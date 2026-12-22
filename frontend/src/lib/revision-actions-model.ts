// 판 단추 자리 — 서버 actions 가운데 지금 상태의 다음 걸음을 주 단추 하나로, 나머지는 ⋯ 메뉴로(설계 개편 6.6). 무엇이 있는지는 서버가 정하고, 여기서는 놓는 자리만 고른다. 거절이 "화면의 판이 낡았다"는 뜻인지도 여기서 읽는다.
import { ApiError } from "./api";
import type { AiState } from "./api-ai";
import type { RevisionAction } from "./api-documents";

const PRIMARY_ORDER: readonly RevisionAction[] = ["freeze", "publish", "open_next"]; // draft → Freeze, frozen → Publish, published → 다음 판

const STATE_REFUSALS: ReadonlySet<string> = new Set(["revision_not_draft", "not_frozen", "revision_open"]); // backend raise_rule 코드 — 얼린 판을 고치거나 얼리려 함 · 얼리지 않은 판을 풀거나 발행하려 함 · 다음 판이 이미 있음

export interface PlacedActions {
  primary: RevisionAction | null;
  rest: RevisionAction[]; // 받은 차례 그대로
}

export function pickPrimaryAction(actions: readonly RevisionAction[]): PlacedActions {
  const primary = PRIMARY_ORDER.find((action) => actions.includes(action)) ?? null;
  return { primary, rest: actions.filter((action) => action !== primary) };
}

/** 서버의 판이 화면이 아는 상태가 아니라고 거절했다(남이 얼리거나 풀었다 · 답이 끊긴 얼리기가 그 뒤에 됐다) — 판을 다시 읽어 화면을 맞춘다 */
export function isStateRefusal(error: unknown): boolean {
  return error instanceof ApiError && error.code !== null && STATE_REFUSALS.has(error.code);
}

/** 얼림 확인 창에 알릴 AI 번역 확인의 수 — 알리기만 하고 얼림을 막지 않는다(D80). 0인 것은 보이지 않고, AI가 꺼진 서버는 이미 있는 의심만(안 본 짝은 물을 수 없으니 알릴 일이 아니다).
 *  번역 확인을 한 번도 쓰지 않은 판에는 안 본 짝도 알리지 않는다 — 누를 때만 도는 도움인데, 쓰지 않는 사람의 얼림마다 창이 하나 더 뜬다. 알릴 것이 없으면 null */
export interface FreezeAiNotice {
  suspects: number;
  unseen: number;
}

export function buildFreezeAiNotice(state: AiState | null): FreezeAiNotice | null {
  if (state === null) return null;
  const suspects = state.check.suspects;
  const unseen = state.is_on && state.check.seen > 0 ? state.check.unseen : 0;
  return suspects > 0 || unseen > 0 ? { suspects, unseen } : null;
}
