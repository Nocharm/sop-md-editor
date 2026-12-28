// 이 창에서 받은 마지막 답 — 돌아온 화면이 빈칸 대신 떠날 때의 모습으로 먼저 서고, 새 답이 오면 바뀐다(설계 §15 S37 "화면"). 주인마다 따로 두고, 새로 고치면 없다. 서버에서는 쓰지 않아(읽기는 effect에서만) 늘 비어 있다.
const answers = new Map<string, { turn: number; data: unknown }>();
let lastTurn = 0;

const buildKey = (owner: string, key: string) => `${owner} ${key}`;

/** 읽기를 보낼 때 받아 둔다 — 답은 보낸 차례와 다르게 올 수 있다 */
export function takeTurn(): number {
  lastTurn += 1;
  return lastTurn;
}

/** 떠난 화면이 보낸 읽기의 답도 두되, 뒤에 보낸 읽기의 답은 덮지 않는다 */
export function keepAnswer(owner: string, key: string, data: unknown, turn: number): void {
  const place = buildKey(owner, key);
  if ((answers.get(place)?.turn ?? 0) < turn) answers.set(place, { turn, data });
}

/** 같은 key로 둔 것의 꼴은 부르는 쪽이 안다 — key 하나에 읽기 하나 */
export function readKeptAnswer<T>(owner: string, key: string): T | null {
  return (answers.get(buildKey(owner, key))?.data as T | undefined) ?? null;
}

export function forgetKeptAnswers(): void {
  answers.clear();
}
