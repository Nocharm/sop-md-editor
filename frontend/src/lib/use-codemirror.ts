// CodeMirror 편집기 수명 — 붙일 자리(ref)가 생기면 만들고 떨어지면 없앤다. 읽기 전용과 줄 번호는 그때그때 바꾼다 — 칸(Compartment)만 갈아 끼워 되돌리기 기록과 커서는 그대로다.
import { Compartment, EditorState, type Extension } from "@codemirror/state";
import { EditorView, lineNumbers, type ViewUpdate } from "@codemirror/view";
import { useEffect, useRef, useState, type RefCallback } from "react";

import { showArrival } from "./cm-arrival";
import { refreshFrontMatter } from "./cm-front-matter";
import type { Lang } from "./i18n-messages";
import { isCalm, MOTION, releaseBar } from "./motion";
import type { TextSize } from "./text-size";

export interface UseCodeMirrorOptions {
  initial: string; // 만들 때 한 번만 읽는다 — 다른 글로 다시 열려면 부르는 쪽이 key로 새로 마운트한다
  readOnly: boolean;
  hasLineNumbers: boolean;
  extensions: Extension[]; // 만들 때 한 번만 읽는다
  initialSelection?: number; // 만들 때 커서를 둘 자리(글 위치) — 있으면 그 자리가 보이게 굴린다
  initialTop?: number; // px — 있으면 커서 줄을 편집기 위에서 이만큼 아래에(언어를 바꿔 같은 높이로 올 때, D26), 없으면 가운데
  onDocChange: (update: ViewUpdate) => void;
}

export interface UseCodeMirrorResult {
  ref: RefCallback<HTMLDivElement>;
  view: EditorView | null;
}

function buildReadOnly(readOnly: boolean): Extension {
  // editable은 두고 readOnly만 — 읽기 전용이어도 커서 · 고르기 · 복사가 된다
  return EditorState.readOnly.of(readOnly);
}

function buildLineNumbers(hasLineNumbers: boolean): Extension {
  return hasLineNumbers ? lineNumbers() : [];
}

export function useCodeMirror({ initial, readOnly, hasLineNumbers, extensions, initialSelection, initialTop, onDocChange }: UseCodeMirrorOptions): UseCodeMirrorResult {
  const [view, setView] = useState<EditorView | null>(null);
  const docChangeRef = useRef(onDocChange); // CodeMirror 듣기는 effect 밖에서 불리므로 ref로 최신 처리기를 읽는다
  const [readOnlySlot] = useState(() => new Compartment());
  const [lineNumbersSlot] = useState(() => new Compartment());
  // ref 콜백은 다시 그릴 때마다 바뀌면 React가 떼었다 붙여 편집기를 새로 만든다 — 처음 값으로 한 번만 만든다
  const [ref] = useState<RefCallback<HTMLDivElement>>(() => (parent: HTMLDivElement | null) => {
    if (!parent) return;
    const created = new EditorView({
      parent,
      state: EditorState.create({
        doc: initial,
        selection: initialSelection === undefined ? undefined : { anchor: Math.min(initialSelection, initial.length) },
        extensions: [
          lineNumbersSlot.of(buildLineNumbers(hasLineNumbers)), // 맨 앞 — 왼쪽 끝이 줄 번호, 그 옆이 접는 표시다
          extensions,
          readOnlySlot.of(buildReadOnly(readOnly)),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) docChangeRef.current(update);
          }),
        ],
      }),
    });
    if (initialSelection !== undefined) {
      const head = created.state.selection.main.head;
      // y "start" + yMargin = 그 줄 머리를 굴림 칸 위에서 yMargin px 아래에 세운다
      const isSwitched = initialTop !== undefined;
      created.dispatch({
        effects: [EditorView.scrollIntoView(head, isSwitched ? { y: "start", yMargin: initialTop } : { y: "center" }), showArrival.of([{ from: head, isStill: isSwitched }])],
      });
      // 언어를 바꿔 왔다 — 막대는 제자리에 있고 글만 바뀐다(설계 §15 S37)
      if (isSwitched) {
        releaseBar();
        if (!isCalm()) created.contentDOM.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: MOTION.base, easing: "ease-out" }); // jsdom에는 없다
      }
    }
    setView(created);
    return () => {
      created.destroy();
      setView(null);
    };
  });

  useEffect(() => {
    docChangeRef.current = onDocChange;
  });

  useEffect(() => {
    view?.dispatch({ effects: readOnlySlot.reconfigure(buildReadOnly(readOnly)) });
  }, [view, readOnly, readOnlySlot]);

  useEffect(() => {
    view?.dispatch({ effects: lineNumbersSlot.reconfigure(buildLineNumbers(hasLineNumbers)) });
    view?.requestMeasure(); // 글의 폭이 달라져 줄이 다시 감긴다
  }, [view, hasLineNumbers, lineNumbersSlot]);

  return { ref, view };
}

/** 글자 크기는 CSS만 바꾼다(tokens.css --text-scale) — 편집기는 스스로 알지 못하니 줄 높이를 다시 재게 한다. 재지 않으면 줄 번호와 굴림 맞춤이 옛 높이에 선다 */
export function useTextSizeMeasure(view: EditorView | null, textSize: TextSize): void {
  useEffect(() => {
    view?.requestMeasure();
  }, [view, textSize]);
}

/** 화면 언어가 바뀌면 문서 머리의 칸 이름을 다시 그리게 한다 — 편집기 확장은 만들 때 한 번 짜인다 */
export function useFrontMatterLabels(view: EditorView | null, lang: Lang): void {
  useEffect(() => {
    view?.dispatch({ effects: refreshFrontMatter.of(null) });
  }, [view, lang]);
}
