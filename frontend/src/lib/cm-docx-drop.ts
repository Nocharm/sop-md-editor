// 편집기에 Word 파일(.docx)을 놓으면 — 브라우저가 파일을 열어 버리지 않게 막고, 새 문서 창(Word에서)을 권한다. 이 원문은 바뀌지 않는다.
// 그림 놓기(cm-paste)와 따로 둔다: 파일 종류가 달라 서로 가로채지 않는다.
import type { Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";

import { isWordFile } from "./import-model";

export function docxDropExtension(onWordFile: (file: File) => void): Extension {
  return EditorView.domEventHandlers({
    dragover(event) {
      // 놓을 수 있다고 알려야 drop이 온다 — 끄는 중에는 파일 종류를 읽을 수 없어 파일이면 모두
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
      return false;
    },
    drop(event) {
      const file = Array.from(event.dataTransfer?.files ?? []).find((candidate) => isWordFile(candidate));
      if (!file) return false;
      event.preventDefault(); // 브라우저가 파일을 이 탭에서 열면 쓰던 글을 잃는다
      onWordFile(file);
      return true;
    },
  });
}
