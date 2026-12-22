// 붙여넣기 · 끌어 놓기 — 그림 파일은 문서 자산으로 올려 그림 줄로, 서식 글(text/html)은 방언 마크다운으로(paste-model), 글만 오면 CodeMirror에 맡긴다.
// Word는 서식 글과 함께 그 글을 찍은 그림을 싣기도 해 서식 글이 있으면 그것을 쓰고, 그림만 남는 서식 글(웹 "그림 복사")일 때만 그림 파일을 올린다.
import { EditorSelection, StateEffect, StateField, type Extension } from "@codemirror/state";
import { ViewPlugin, type EditorView, type ViewUpdate } from "@codemirror/view";

import { dispatchInsertion } from "./cm-slash-menu";
import { formatImageMarkdown } from "./insert-model";
import { convertPastedHtml, placePastedMarkdown } from "./paste-model";

export type PasteNote =
  | { kind: "dropped-images"; count: number }
  | { kind: "convert-failed" }
  | { kind: "uploading" }
  | { kind: "upload-failed"; error: unknown }
  | { kind: "readonly" };

export interface PasteOptions {
  canUploadImages: boolean; // 그 원문의 작성자일 때만 — 서버가 다시 본다(403 not_author)
  uploadImage: (file: File) => Promise<string>; // 자산 id
  onNote: (note: PasteNote | null) => void;
}

interface UploadSpot {
  id: number;
  pos: number;
}

const addSpot = StateEffect.define<UploadSpot>();
const removeSpot = StateEffect.define<number>();

// 올리는 동안 친 글을 따라 그림이 들어갈 자리를 옮긴다
const uploadSpots = StateField.define<readonly UploadSpot[]>({
  create: () => [],
  update(spots, tr) {
    // 같은 자리에 먼저 들어간 그림 뒤로 간다 — 여러 장이 고른 차례대로 놓인다
    let next = tr.docChanged ? spots.map((spot) => ({ id: spot.id, pos: tr.changes.mapPos(spot.pos, 1) })) : spots;
    for (const effect of tr.effects) {
      if (effect.is(addSpot)) next = [...next, effect.value];
      else if (effect.is(removeSpot)) next = next.filter((spot) => spot.id !== effect.value);
    }
    return next;
  },
});

function readImageFiles(files: ArrayLike<File> | null | undefined): File[] {
  return Array.from(files ?? []).filter((file) => file.type.startsWith("image/"));
}

function insertPlainText(view: EditorView, text: string): void {
  view.dispatch(view.state.replaceSelection(text), { userEvent: "input.paste", scrollIntoView: true });
}

// 고른 범위마다 앞뒤 글을 보고 블록을 빈 줄로 가른다(placePastedMarkdown)
function insertConverted(view: EditorView, markdown: string): void {
  const { doc } = view.state;
  const transaction = view.state.changeByRange((range) => {
    const first = doc.lineAt(range.from);
    const last = doc.lineAt(range.to);
    const placed = placePastedMarkdown(markdown, {
      before: doc.sliceString(first.from, range.from),
      after: doc.sliceString(range.to, last.to),
      prevLineText: first.number > 1 ? doc.line(first.number - 1).text : undefined,
      nextLineText: last.number < doc.lines ? doc.line(last.number + 1).text : undefined,
    });
    return { changes: { from: range.from, to: range.to, insert: placed.text }, range: EditorSelection.cursor(range.from + placed.cursor) };
  });
  view.dispatch(transaction, { userEvent: "input.paste", scrollIntoView: true });
}

export function pasteExtension({ canUploadImages, uploadImage, onNote }: PasteOptions): Extension {
  let lastSpotId = 0;

  const plugin = ViewPlugin.fromClass(
    class {
      isDestroyed = false;
      waiting: { id: number; markdown: string }[] = []; // 다 올렸는데 원문이 잠겨 있다(의견 받기의 답을 기다림 등) — 풀리면 그 자리에 넣는다

      constructor(readonly view: EditorView) {}

      update({ startState, state }: ViewUpdate) {
        // 여기서 바로 넣을 수 없다 — CodeMirror는 갱신 도중의 갱신을 막는다
        if (startState.readOnly && !state.readOnly && this.waiting.length > 0) queueMicrotask(() => this.insertWaiting());
      }

      destroy() {
        this.isDestroyed = true;
      }

      upload(files: readonly File[], pos: number) {
        for (const file of files) {
          lastSpotId += 1;
          const id = lastSpotId;
          this.view.dispatch({ effects: addSpot.of({ id, pos }) });
          onNote({ kind: "uploading" });
          uploadImage(file).then(
            (assetId) => this.finish(id, formatImageMarkdown("", assetId), null),
            (error: unknown) => this.finish(id, null, error),
          );
        }
      }

      finish(id: number, markdown: string | null, error: unknown) {
        if (this.isDestroyed) return;
        if (markdown === null) {
          this.view.dispatch({ effects: removeSpot.of(id) });
          onNote({ kind: "upload-failed", error });
        } else if (this.view.state.readOnly) {
          this.waiting.push({ id, markdown });
        } else {
          this.insert(id, markdown);
        }
      }

      insertWaiting() {
        if (this.isDestroyed || this.view.state.readOnly) return;
        const ready = this.waiting;
        this.waiting = [];
        for (const { id, markdown } of ready) this.insert(id, markdown);
      }

      insert(id: number, markdown: string) {
        const spot = this.view.state.field(uploadSpots).find((found) => found.id === id);
        this.view.dispatch({ effects: removeSpot.of(id) });
        const isInserted = spot !== undefined && dispatchInsertion(this.view, "image", { at: spot.pos, payload: markdown });
        onNote(isInserted ? null : { kind: "readonly" });
      }

      handlePaste(event: ClipboardEvent): boolean {
        const data = event.clipboardData;
        if (!data || this.view.state.readOnly) return false;
        const images = canUploadImages ? readImageFiles(data.files) : [];
        const html = data.getData("text/html");
        if (html) {
          let converted;
          try {
            converted = convertPastedHtml(html);
          } catch (error) {
            // 붙인 글은 원문이라 로그에 싣지 않는다
            console.warn("paste: the formatted text could not be converted", { error: error instanceof Error ? error.name : typeof error });
            insertPlainText(this.view, data.getData("text/plain"));
            onNote({ kind: "convert-failed" });
            return true;
          }
          if (converted.markdown.trim() !== "") {
            insertConverted(this.view, converted.markdown);
            onNote(converted.droppedImages > 0 ? { kind: "dropped-images", count: converted.droppedImages } : null);
            return true;
          }
          if (images.length === 0 && converted.droppedImages > 0) {
            onNote({ kind: "dropped-images", count: converted.droppedImages });
            return true;
          }
        }
        if (images.length === 0) return false;
        this.upload(images, this.view.state.selection.main.head);
        return true;
      }

      handleDrop(event: DragEvent): boolean {
        const images = canUploadImages ? readImageFiles(event.dataTransfer?.files) : [];
        if (images.length === 0 || this.view.state.readOnly) return false;
        const pos = this.view.posAtCoords({ x: event.clientX, y: event.clientY }) ?? this.view.state.selection.main.head;
        this.upload(images, pos);
        return true;
      }
    },
    {
      // true를 돌려주면 CodeMirror가 기본 붙여넣기 · 놓기를 막는다
      eventHandlers: {
        paste(event) {
          return this.handlePaste(event);
        },
        drop(event) {
          return this.handleDrop(event);
        },
      },
    },
  );
  return [uploadSpots, plugin];
}
