// 원문 :icon[키] 뒤에 작은 그림(1em) — 보기일 뿐, 없는 키 · 임시 · 합침 판정은 서버 검사 칸이 한다(그림을 못 받으면 아무것도 붙이지 않는다).
import { StateEffect, type Extension } from "@codemirror/state";
import { Decoration, EditorView, MatchDecorator, ViewPlugin, WidgetType, type DecorationSet, type ViewUpdate } from "@codemirror/view";

// backend ICON_RE(app/dialect/inline_icons.py, 키 꼴 ICON_KEY_PATTERN)와 같은 꼴 — 그 밖의 글에는 그림을 붙이지 않아 사람이 틀린 꼴을 본다
const ICON_RE = /:icon\[([a-z0-9][a-z0-9-]{0,39})\]/g;

/** 그림을 받았으니 장식을 다시 계산하라 — 그림 저장소(use-media-blobs)가 보낸다 */
export const refreshIconPreview = StateEffect.define<null>();

class IconPictureWidget extends WidgetType {
  constructor(readonly url: string) {
    super();
  }

  eq(other: IconPictureWidget): boolean {
    return other.url === this.url;
  }

  toDOM(): HTMLElement {
    const img = document.createElement("img");
    img.src = this.url;
    img.alt = ""; // 키 글이 바로 앞에 있다 — 그림은 꾸밈
    img.className = "cm-icon-preview";
    return img;
  }
}

const iconTheme = EditorView.baseTheme({
  // display를 적지 않으면 Tailwind의 바탕 규칙(img는 block)이 그림 앞뒤에서 줄을 꺾는다
  ".cm-icon-preview": { display: "inline", height: "1em", width: "auto", marginLeft: "2px", verticalAlign: "-0.15em" },
});

/** readIconUrl은 받아 둔 그림 주소를 주고, 아직이면 받기를 시작하고 null — 받으면 refreshIconPreview가 다시 그리게 한다 */
export function iconPreviewExtension(readIconUrl: (key: string) => string | null): Extension {
  const decorator = new MatchDecorator({
    regexp: ICON_RE,
    decorate: (add, _from, to, match) => {
      const url = readIconUrl(match[1]);
      if (url !== null) add(to, to, Decoration.widget({ widget: new IconPictureWidget(url), side: 1 }));
    },
  });
  const plugin = ViewPlugin.fromClass(
    class {
      decorations: DecorationSet;

      constructor(view: EditorView) {
        this.decorations = decorator.createDeco(view);
      }

      update(update: ViewUpdate) {
        const isRefresh = update.transactions.some((tr) => tr.effects.some((effect) => effect.is(refreshIconPreview)));
        this.decorations = isRefresh ? decorator.createDeco(update.view) : decorator.updateDeco(update, this.decorations);
      }
    },
    { decorations: (plugin) => plugin.decorations },
  );
  return [plugin, iconTheme];
}
