// 되돌리기 기록 비우기 — 서버가 원문을 쓴 뒤(의견 받기) 그 앞의 기록을 버린다. 기록은 서버 고침을 따라 옮겨지는데, 서버가 내가 친 글 안을 바꿨으면 조각만 되돌려져 글이 깨진다
// ("0.7% "를 친 뒤 0.3%로 받고 되돌리면 "3"만 남는다). CodeMirror에는 비우는 명령이 없어, 기록 조각만 칸(Compartment)에 넣어 뺐다가 다시 넣는다.
import { Compartment, type Extension } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";
import { basicSetup } from "codemirror";

// basicSetup(조각의 배열)의 첫째가 lineNumbers(), 넷째가 history() — codemirror 6.0.2. 차례가 바뀌면 cm-history.test.ts가 깨진다
const LINE_NUMBERS_INDEX = 0;
const HISTORY_INDEX = 3;

const setupParts = basicSetup as readonly Extension[];
const historySlot = new Compartment();

/** basicSetup 그대로 — 되돌리기 기록만 비울 수 있고, 줄 번호는 사람이 끌 수 있어 여기 없다(use-codemirror가 켠 사람에게만 넣는다). 접는 표시는 남는다 */
export const editorSetup: Extension = setupParts.flatMap((part, index) => (index === LINE_NUMBERS_INDEX ? [] : [index === HISTORY_INDEX ? historySlot.of(part) : part]));

/** 접어 둔 줄 · 찾기 칸 · 커서는 그대로 두고 되돌리기 · 다시 하기만 처음부터 */
export function clearHistory(view: EditorView): void {
  view.dispatch({ effects: historySlot.reconfigure([]) });
  view.dispatch({ effects: historySlot.reconfigure(setupParts[HISTORY_INDEX]) });
}
