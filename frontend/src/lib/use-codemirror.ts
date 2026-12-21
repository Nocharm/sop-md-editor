// CodeMirror 편집기 수명 — 붙일 자리(ref)가 생기면 만들고 떨어지면 없앤다, 읽기 전용은 그때그때 바꾼다.
import { Compartment, EditorState, type Extension } from "@codemirror/state";
import { EditorView, type ViewUpdate } from "@codemirror/view";
import { useEffect, useRef, useState, type RefCallback } from "react";

export interface UseCodeMirrorOptions {
  initial: string; // 만들 때 한 번만 읽는다 — 다른 글로 다시 열려면 부르는 쪽이 key로 새로 마운트한다
  readOnly: boolean;
  extensions: Extension[]; // 만들 때 한 번만 읽는다
  initialSelection?: number; // 만들 때 커서를 둘 자리(글 위치) — 있으면 그 자리가 보이게 굴린다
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

export function useCodeMirror({ initial, readOnly, extensions, initialSelection, onDocChange }: UseCodeMirrorOptions): UseCodeMirrorResult {
  const [view, setView] = useState<EditorView | null>(null);
  const docChangeRef = useRef(onDocChange); // CodeMirror 듣기는 effect 밖에서 불리므로 ref로 최신 처리기를 읽는다
  const [readOnlySlot] = useState(() => new Compartment());
  // ref 콜백은 다시 그릴 때마다 바뀌면 React가 떼었다 붙여 편집기를 새로 만든다 — 처음 값으로 한 번만 만든다
  const [ref] = useState<RefCallback<HTMLDivElement>>(() => (parent: HTMLDivElement | null) => {
    if (!parent) return;
    const created = new EditorView({
      parent,
      state: EditorState.create({
        doc: initial,
        selection: initialSelection === undefined ? undefined : { anchor: Math.min(initialSelection, initial.length) },
        extensions: [
          extensions,
          readOnlySlot.of(buildReadOnly(readOnly)),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) docChangeRef.current(update);
          }),
        ],
      }),
    });
    if (initialSelection !== undefined) created.dispatch({ effects: EditorView.scrollIntoView(created.state.selection.main.head, { y: "center" }) });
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

  return { ref, view };
}
