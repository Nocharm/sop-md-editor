// 커서가 선 낱말의 바탕 — 미리보기의 같은 낱말과 함께 표시해(use-cursor-word) 두 칸의 같은 글을 눈으로 잇는다. 글을 고치면 바로 거둔다.
import { StateEffect, StateField, type Extension } from "@codemirror/state";
import { Decoration, EditorView, type DecorationSet } from "@codemirror/view";

export const setCursorWord = StateEffect.define<{ from: number; to: number } | null>();

const WORD = Decoration.mark({ class: "cm-cursor-word" });

const wordField = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(marks, tr) {
    for (const effect of tr.effects) {
      if (effect.is(setCursorWord)) return effect.value ? Decoration.set(WORD.range(effect.value.from, effect.value.to)) : Decoration.none;
    }
    return tr.docChanged ? Decoration.none : marks;
  },
  provide: (field) => EditorView.decorations.from(field),
});

export function cursorWordExtension(): Extension {
  return [
    wordField,
    EditorView.baseTheme({ ".cm-cursor-word": { borderRadius: "2px", backgroundColor: "color-mix(in srgb, var(--accent) 20%, transparent)" } }), // 비치게 — 고른 글의 바탕은 그 아래에 그려진다. 미리보기는 app/motion.css의 같은 값
  ];
}
