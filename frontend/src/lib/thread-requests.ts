// 카드의 부탁(ThreadRequest)을 검토 API로 옮긴다 — 원문을 쓰지 않는 것만(답글 · 글 고치기 · 지우기 · 거절 · 닫기 · 다시 열기).
// 받기 · 받기 취소는 원문을 쓰는 일이라 편집기의 저장과 맞물려 use-editor-review가 한다.
import { addMessage, deleteMessage, rejectThread, reopenThread, resolveThread, updateMessage, type ThreadView } from "./api-review";
import type { ThreadRequest } from "./review-model";

/** 서버가 돌려준 의견 — 첫 글을 지워 의견째 사라졌으면 null */
export async function sendThreadRequest(thread: ThreadView, request: ThreadRequest): Promise<ThreadView | null> {
  switch (request.type) {
    case "reply":
      return addMessage(thread.id, request.body);
    case "edit": {
      const { messageId, body, suggestionText } = request;
      return updateMessage(messageId, suggestionText === null ? { body } : { body, suggestion_text: suggestionText });
    }
    case "delete":
      return (await deleteMessage(request.messageId)).thread;
    case "reject":
      return rejectThread(thread.id, request.body);
    case "resolve":
      return resolveThread(thread.id, request);
    case "reopen":
      return reopenThread(thread.id);
    default:
      throw new Error(`${request.type} writes the source and goes through the editor`);
  }
}
