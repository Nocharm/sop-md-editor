// 로그인한 사람과 그 사람의 설정 — 페이지에 하나다. 왼쪽 막대와 화면이 저마다 묻지 않고 한 번만 묻고, 바꾼 설정이 모든 곳에 함께 보인다. 훅은 use-me.ts.
// 물은 지 오래된 뒤 다른 화면을 열면 뒤에서 다시 묻는다 — 며칠 열어 둔 탭의 이름 · 관리자 여부가 낡지 않게. 서버는 이 물음을 "앱을 연 것"으로 센다(docs/architecture/usage-api.md).
// 설정의 원본은 서버다. 첫 그림에 쓰는 다섯(언어 · 색 · 글자 크기 · 줄 번호 · 커서 따라가기)은 이 브라우저에도 두고(kept-choice.ts), 서버의 답이 오면 서버의 것으로 맞춘다.
// 바꾸면 화면과 이 브라우저에는 바로, 서버에는 한 번에 요청 하나씩 간다. 저장하지 못한 것은 들고 있다가 다음에 바꿀 때 함께 보낸다 — 그동안은 서버의 답이 그것을 덮지 않는다.
import { accentChoice } from "./accent";
import { ApiError } from "./api";
import { getMe, savePreferences, type Me, type PreferenceChange, type Preferences } from "./api-me";
import { cursorFollowChoice, lineNumbersChoice, type SwitchValue } from "./editor-choices";
import type { KeptChoice } from "./kept-choice";
import { langChoice } from "./screen-lang";
import { textSizeChoice } from "./text-size";

const STALE_MS = 10 * 60_000; // 이보다 오래된 답이면 다음 화면이 다시 묻는다 — 사용량이 "이어 쓴 것"으로 보는 길이와 같다(backend app/usage/counter.py STRETCH)

export type SaveState = "saved" | "saving" | "failed";

export interface MeView {
  me: Me | null;
  error: unknown; // 누구인지 읽지 못한 까닭
  saveState: SaveState; // 바꾼 설정이 서버에 있는가
  saveError: unknown;
}

export const NOT_ASKED: MeView = { me: null, error: null, saveState: "saved", saveError: null };

interface Session {
  loginId: string | null;
  view: MeView;
  person: Me | null; // GET /api/me의 답
  preferences: Preferences | null; // 서버가 마지막으로 준 설정 — 읽기나 저장의 답
  sending: PreferenceChange;
  waiting: PreferenceChange; // 보내는 사이 바꿨거나 저장하지 못한 것
  askedAt: number; // person을 물은 때
  isAsking: boolean;
  isSaving: boolean;
  saves: number; // 저장의 답을 받은 횟수 — 그 전에 나간 읽기가 실어 온 설정은 낡았다
}

function openSession(loginId: string | null): Session {
  return { loginId, view: NOT_ASKED, person: null, preferences: null, sending: {}, waiting: {}, askedAt: -Infinity, isAsking: false, isSaving: false, saves: 0 };
}

let session = openSession(null);
const listeners = new Set<() => void>();

const hasAny = (change: PreferenceChange) => Object.keys(change).length > 0;
const isRefused = (error: unknown) => error instanceof ApiError && error.status === 422; // 다시 보내도 같은 답이다

/** 서버가 준 설정 위에, 아직 서버가 받지 않은 것을 얹은 것 */
function buildPreferences({ preferences, sending, waiting }: Session): Preferences | null {
  return preferences && { ...preferences, ...sending, ...waiting };
}

function show(here: Session, change: Partial<MeView> = {}): void {
  here.view = { ...here.view, me: here.person && { ...here.person, preferences: buildPreferences(here) ?? undefined }, ...change };
  if (here === session) listeners.forEach((notify) => notify()); // 그사이 다른 사람이 됐으면 보일 곳이 없다
}

function keep<Value extends string>(choice: KeptChoice<Value>, value: Value | null | undefined): void {
  if (value && choice.readKept() !== value) choice.write(value);
}

function toSwitch(isOn: boolean | undefined): SwitchValue | undefined {
  return isOn === undefined ? undefined : isOn ? "on" : "off";
}

function keepInBrowser(change: PreferenceChange): void {
  keep(langChoice, change.lang); // null(아직 고르지 않음)이면 이 브라우저에 있던 것을 둔다
  keep(accentChoice, change.accent);
  keep(textSizeChoice, change.text_size);
  keep(lineNumbersChoice, toSwitch(change.has_line_numbers));
  keep(cursorFollowChoice, toSwitch(change.is_cursor_followed));
}

/** 서버의 답이 왔을 때만 이 브라우저의 것을 맞춘다(only가 있으면 그 칸만) — 바꿀 때마다 가진 것을 모두 쓰면, 오래 열어 둔 탭이 다른 탭에서 바꾼 것을 되돌린다 */
function adoptServed(here: Session, only?: PreferenceChange): void {
  const preferences = buildPreferences(here);
  if (here !== session || !preferences) return;
  keepInBrowser(only ? Object.fromEntries(Object.entries(preferences).filter(([name]) => name in only)) : preferences);
}

async function ask(here: Session): Promise<void> {
  const askedAt = performance.now();
  if (here.isAsking || askedAt - here.askedAt < STALE_MS) return;
  here.isAsking = true;
  const { saves } = here;
  try {
    const answer = await getMe();
    here.person = answer;
    here.askedAt = askedAt;
    if (here.saves === saves) here.preferences = answer.preferences ?? null; // 기다리는 사이 저장의 답이 왔으면 그쪽이 새것이다
    adoptServed(here);
    show(here, { error: null });
    takeOverLang(here);
  } catch (error) {
    if (!here.person) show(here, { error }); // 다시 물은 것이면 앞의 답을 둔다
  } finally {
    here.isAsking = false;
  }
}

/** 처음 온 사람이 이 브라우저에서 이미 고른 언어는 그 사람의 것으로 — 저장해 두지 않으면 다른 PC에서는 다시 영어다 */
function takeOverLang(here: Session): void {
  const kept = langChoice.readKept();
  if (here === session && kept && buildPreferences(here)?.lang === null) changePreferences({ lang: kept });
}

async function save(here: Session): Promise<void> {
  if (here.isSaving) return; // 답이 오면 그사이 바꾼 것을 이어 보낸다
  here.isSaving = true;
  show(here, { saveState: "saving", saveError: null });
  let failure: unknown = null;
  let refusal: unknown = null;
  let canGoOn = true;
  // 그사이 다른 사람이 됐으면 보내지 않는다 — 앞사람의 것이 그 사람의 설정이 된다
  while (canGoOn && here === session && hasAny(here.waiting)) {
    const sent = here.waiting;
    here.sending = sent;
    here.waiting = {};
    try {
      here.preferences = await savePreferences(sent);
      here.saves += 1;
      failure = null;
      here.sending = {};
      adoptServed(here);
    } catch (error) {
      canGoOn = hasAny(here.waiting); // 기다리는 사이 또 바꿨으면 그것이 "다음에 바꿀 때"다
      here.sending = {};
      if (isRefused(error)) {
        refusal = error;
        adoptServed(here, sent); // 받아들여지지 않은 칸만 서버의 것으로 돌아간다
      } else {
        failure = error;
        here.waiting = { ...sent, ...here.waiting };
      }
    }
    show(here);
  }
  here.isSaving = false;
  const saveError = failure ?? refusal;
  show(here, { saveState: saveError === null ? "saved" : "failed", saveError });
}

/** 설정을 바꾸는 길은 이것 하나다 */
export function changePreferences(change: PreferenceChange): void {
  session.waiting = { ...session.waiting, ...change };
  keepInBrowser(change);
  show(session);
  void save(session);
}

export function readMe(loginId: string): MeView {
  return session.loginId === loginId ? session.view : NOT_ASKED;
}

/** 처음 듣는 화면이 묻는다. 읽지 못했거나 오래됐으면 다음 화면이 열릴 때 다시 */
export function subscribeMe(loginId: string, listener: () => void): () => void {
  if (session.loginId !== loginId) session = openSession(loginId); // 앞사람의 이름과 설정이 남지 않게
  listeners.add(listener);
  void ask(session);
  return () => listeners.delete(listener);
}

/** 페이지를 새로 연 것처럼 — 시험에서만 부른다 */
export function forgetMe(): void {
  session = openSession(null);
}
