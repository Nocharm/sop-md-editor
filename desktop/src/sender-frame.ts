// What main reads of an IPC sender: the URL of the frame that sent the message — the only input of the trust checks. Pure: no electron import.
import { readErrorName } from "./error-name";

/** The part of IpcMainEvent · IpcMainInvokeEvent that is read — electron's events fit, and so do the tests' fakes */
export interface SenderEvent {
  readonly senderFrame: { readonly url: string } | null;
}

export interface SyncSenderEvent extends SenderEvent {
  returnValue: unknown;
}

/** undefined when the frame is gone: senderFrame is null once it navigated away, and its url getter throws once it was disposed */
export function readSenderFrameUrl(event: SenderEvent): string | undefined {
  try {
    return event.senderFrame?.url;
  } catch (error) {
    console.warn("sender frame unreadable", { error: readErrorName(error) }); // the caller then refuses the message
    return undefined;
  }
}
