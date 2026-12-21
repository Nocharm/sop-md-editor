// 판 단추 자리 — 서버 actions 가운데 지금 상태의 다음 걸음을 주 단추 하나로, 나머지는 ⋯ 메뉴로(설계 개편 6.6). 무엇이 있는지는 서버가 정하고, 여기서는 놓는 자리만 고른다.
import type { RevisionAction } from "./api-documents";

const PRIMARY_ORDER: readonly RevisionAction[] = ["freeze", "publish", "open_next"]; // draft → Freeze, frozen → Publish, published → 다음 판

export interface PlacedActions {
  primary: RevisionAction | null;
  rest: RevisionAction[]; // 받은 차례 그대로
}

export function pickPrimaryAction(actions: readonly RevisionAction[]): PlacedActions {
  const primary = PRIMARY_ORDER.find((action) => actions.includes(action)) ?? null;
  return { primary, rest: actions.filter((action) => action !== primary) };
}
