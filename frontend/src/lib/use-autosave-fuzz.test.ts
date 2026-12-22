// 자동 저장 제어기를 아무 차례로나 돌리는 시험 — 치기 · 지우기 · 되돌리기 · 저장 · flush · 받기가 뒤섞이고, 서버는 늦게 답하며 표지를 달고 글을 바꾸고 때로는 답을 잃는다.
// 어떤 차례에서도: "저장됨"이면 화면 글 · version이 서버와 같고, "저장 중"에 멈추지 않고, 친 글과 받은 글이 사라지지 않는다 — 떠난 뒤에는 서버에 없는 글이 남긴 글에 있다. 깨지면 씨앗(seed)이 그 차례다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { installRangeBoxes } from "@/test-utils/review-page";

import { ApiError } from "./api";
import { editorSetup } from "./cm-history";
import { startAutosave, type AutosaveStatus, type SaveBody, type ServerWriteAnswer } from "./use-autosave";

const SEEDS = 20; // 차례 — 늘리면 드문 차례까지 보고 그만큼 느리다(하나에 20ms 남짓)
const STEPS = 30;
const START = "가나다 0.5% 이내\n라마바 저울\n사아자 닦는다\n";

type Edit = ServerWriteAnswer["edits"][number];
type Pick = (limit: number) => number;

/** 씨앗마다 늘 같은 수들(mulberry32) — 0부터 limit 앞까지 */
function createPick(seed: number): Pick {
  let state = seed;
  return (limit) => {
    state = (state + 0x6d2b79f5) | 0;
    let mixed = Math.imul(state ^ (state >>> 15), 1 | state);
    mixed = (mixed + Math.imul(mixed ^ (mixed >>> 7), 61 | mixed)) ^ mixed;
    return ((mixed ^ (mixed >>> 14)) >>> 0) % limit;
  };
}

function applyEdits(text: string, edits: readonly Edit[]): string {
  return [...edits].reverse().reduce((current, { start, end, text: insert }) => current.slice(0, start) + insert + current.slice(end), text);
}

/** 메모리의 서버 — 저장하면 어떤 줄 끝에 표지를 달고, 받으면 몇 글자를 바꾼다. 답은 4초 안의 아무 때나 */
function createServer(pick: Pick, takeLetter: () => string, canLoseAnswers: boolean) {
  const server = { text: START, version: 1, isAhead: false, accepted: [] as string[], save, accept }; // isAhead = 썼는데 답을 잃어 화면이 모른다
  let markers = 0;

  function answer<T>(run: () => T): Promise<T> {
    return new Promise((resolve, reject) => {
      setTimeout(() => {
        try {
          resolve(run());
        } catch (error) {
          reject(error);
        }
      }, pick(4000));
    });
  }

  function ensureLatest(version: number) {
    if (version !== server.version) throw new ApiError(409, "version_conflict", { current_version: server.version }, "conflict");
  }

  function commit(source: string, edits: Edit[]) {
    server.text = applyEdits(source, edits);
    server.version += 1;
    if (!canLoseAnswers || pick(6) > 0) return;
    server.isAhead = true;
    throw new ApiError(0, null, {}, "the answer was lost");
  }

  function save({ source, base_version: version }: SaveBody) {
    return answer(() => {
      if (canLoseAnswers && pick(8) === 0) throw new ApiError(0, null, {}, "never reached the server");
      ensureLatest(version);
      const edits: Edit[] = [];
      let end = 0;
      for (const line of source.split("\n")) {
        end += line.length;
        if (line && !/\{#b-\d+\}$/.test(line) && pick(2) === 0) edits.push({ start: end, end, text: ` {#b-${(markers += 1)}}` });
        end += 1;
      }
      commit(source, edits);
      return { version: server.version, id_edits: edits, saved_at: `t${server.version}` };
    });
  }

  function accept(version: number, typed: ReadonlySet<string>) {
    return answer((): ServerWriteAnswer => {
      if (pick(6) === 0) throw new ApiError(409, "review_suggestion_changed", {}, "refused");
      ensureLatest(version);
      const places = [...new Set([pick(server.text.length), pick(server.text.length)])].sort((a, b) => a - b);
      const edits = places
        .filter((at) => server.text[at] !== "\n" && !typed.has(server.text[at]) && !server.accepted.includes(server.text[at]))
        .map((at) => ({ start: at, end: at + 1, text: takeLetter() }));
      server.accepted.push(...edits.map(({ text }) => text));
      commit(server.text, edits);
      return { version: server.version, edits, saved_at: `t${server.version}` };
    });
  }

  return server;
}

interface Scenario {
  hasUndo: boolean;
  canLoseAnswers: boolean;
}

async function runOnce(seed: number, { hasUndo, canLoseAnswers }: Scenario) {
  const pick = createPick(seed);
  let letter = 0xe000; // 사설 영역 — 넣은 글자마다 달라 어디서 왔는지 안다
  const takeLetter = () => String.fromCharCode((letter += 1));
  const server = createServer(pick, takeLetter, canLoseAnswers);
  const typed = new Set<string>();
  const view = new EditorView({ parent: document.body, state: EditorState.create({ doc: START, extensions: hasUndo ? [editorSetup] : [] }) });
  let status: AutosaveStatus | null = null;
  const kept = new Set<string>(); // 떠나며 남긴 글 — 서버에 들어갔다고 하면 뺀다
  const controller = startAutosave({
    view,
    baseVersion: 1,
    save: server.save,
    onStatus: (next) => (status = next),
    onLeave: (text) => {
      kept.add(text);
      return () => kept.delete(text);
    },
  });
  const readState = () => (status as AutosaveStatus | null)?.state ?? "idle";
  const pending: Promise<unknown>[] = [];
  let accepts = 0; // 답을 기다리는 받기 — 그동안 화면은 원문을 잠근다

  function checkSaved() {
    if (readState() !== "idle" || server.isAhead) return;
    expect({ seed, text: view.state.doc.toString(), version: controller.readVersion() }).toEqual({ seed, text: server.text, version: server.version });
  }

  function press(key: "z" | "y") {
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key, code: `Key${key.toUpperCase()}`, ctrlKey: true, bubbles: true, cancelable: true }));
  }

  function edit(action: number) {
    const at = pick(view.state.doc.length + 1);
    if (action < 4) {
      const text = takeLetter();
      typed.add(text);
      view.dispatch({ changes: { from: at, insert: text }, userEvent: "input.type" });
    } else if (action < 6) {
      press("z");
    } else if (action === 6) {
      press("y");
    } else {
      view.dispatch({ changes: { from: at, to: Math.min(at + 2, view.state.doc.length) }, userEvent: "delete.backward" });
    }
  }

  function askServer(action: number) {
    if (action === 0) controller.saveNow();
    else if (action === 1) pending.push(controller.flush().then(({ ok }) => (ok ? checkSaved() : undefined)));
    else {
      accepts += 1;
      const settle = () => (accepts -= 1);
      pending.push(controller.applyServerWrite((version) => server.accept(version, typed)).then(settle, settle));
    }
  }

  for (let step = 0; step < STEPS; step += 1) {
    if (pick(2) === 0) askServer(pick(3));
    else if (accepts === 0) edit(pick(hasUndo ? 8 : 4));
    await vi.advanceTimersByTimeAsync(pick(2500));
    checkSaved();
  }
  const isClosedEarly = pick(3) === 0; // 남은 글을 떠나며 보낸다
  const shown = view.state.doc.toString();
  if (isClosedEarly) pending.push(controller.stop());
  await vi.advanceTimersByTimeAsync(200_000);
  await Promise.all(pending);

  if (isClosedEarly) {
    const gone = [...typed].filter((text) => shown.includes(text) && ![server.text, ...kept].some((place) => place.includes(text)));
    expect({ seed, gone }).toEqual({ seed, gone: [] });
  }
  if (!isClosedEarly) {
    expect({ seed, state: readState() }).not.toMatchObject({ state: expect.stringContaining("saving") as string });
    checkSaved();
  }
  if (!hasUndo && !canLoseAnswers) {
    expect({ seed, state: readState() }).not.toEqual({ seed, state: "conflict" }); // 답을 다 받았으면 어긋날 까닭이 없다
    const lost = [...typed, ...server.accepted].filter((text) => !server.text.includes(text));
    expect({ seed, lost, kept: kept.size }).toEqual({ seed, lost: [], kept: 0 }); // 다 들어갔으면 남긴 것도 없다
  }
  view.destroy();
}

beforeEach(() => {
  installRangeBoxes();
  vi.useFakeTimers();
  vi.spyOn(console, "warn").mockImplementation(() => {});
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("startAutosave — in any order", () => {
  it.each<[string, Scenario]>([
    ["typing only", { hasUndo: false, canLoseAnswers: false }],
    ["with deletes, undo and redo", { hasUndo: true, canLoseAnswers: false }],
    ["with lost answers", { hasUndo: false, canLoseAnswers: true }],
  ])("%s", async (_, scenario) => {
    for (let seed = 1; seed <= SEEDS; seed += 1) await runOnce(seed, scenario);
  }, 30_000); // 시험들이 함께 돌아 느릴 때도 끝까지
});
