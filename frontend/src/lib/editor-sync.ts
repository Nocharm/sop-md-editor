// 서버 저장 답을 편집기에 얹기 — 서버가 단 블록 표지(id_edits)를 보낸 뒤 사용자가 친 글 위로 옮긴다.
// 위치는 모두 UTF-16 code unit(서버 API · CodeMirror · 브라우저 문자열이 같다)이라 바꾸지 않는다.
import { Annotation, ChangeSet, Transaction, type ChangeSpec, type TransactionSpec } from "@codemirror/state";

import type { TextEdit } from "./api-documents";

/** 서버가 단 표지를 얹는 거래 — 저장할 글(dirty)로 세지 않는다 */
export const serverEditAnnotation = Annotation.define<true>();

/**
 * edits는 보낸 글 기준(서버가 오름차순 · 겹치지 않게 보낸다). 보낸 뒤 친 글(changesSinceSend)과 닿는 고침은 버리고 —
 * 그 자리는 이미 dirty라 다음 저장에서 서버가 다시 단다 — 나머지는 앞 끝은 뒤로, 뒤 끝은 앞으로 붙여 옮긴다.
 * 옮김은 순서를 지키므로 결과도 오름차순이다.
 */
export function mapServerEdits(edits: readonly TextEdit[], sentLength: number, changesSinceSend: ChangeSet): ChangeSpec[] {
  if (changesSinceSend.length !== sentLength) {
    throw new RangeError(`changes since send start from length ${changesSinceSend.length}, but the sent text had ${sentLength}`);
  }
  return edits
    .filter((edit) => !changesSinceSend.touchesRange(edit.start, edit.end))
    .map((edit) => ({ from: changesSinceSend.mapPos(edit.start, 1), to: changesSinceSend.mapPos(edit.end, -1), insert: edit.text }));
}

/**
 * 서버 고침을 얹는 거래 꼴 — 되돌리기 기록에 넣지 않아 Ctrl+Z가 사람이 친 글만 되돌린다.
 * 커서 자리에 단 표지는 커서 뒤로 들어간다(선택의 기본 옮김) — 이어 치는 글이 표지 앞에 붙어 표지가 블록 끝에 남는다.
 */
export function buildServerEditSpec(changes: readonly ChangeSpec[]): TransactionSpec {
  return { changes: [...changes], annotations: [serverEditAnnotation.of(true), Transaction.addToHistory.of(false)] };
}
