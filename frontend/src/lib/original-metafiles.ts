// 원래 Word 칸의 EMF · WMF 그림 — 브라우저가 모르는 그림이라 자리만 두고 문서를 먼저 보인 뒤, 들여오기와 같은 Web Worker(metafile.ts)로 하나씩 그려 채운다. React 없음.
// 들여올 때 올린 PNG를 서버에서 받지 않고 여기서 다시 그린다: 문서를 만들면 그 PNG는 문서의 그림이 되어 Word 속 어느 파일이었는지 남지 않고, 머리말 · 각주의 그림과
// 포기한 그림은 올린 적이 없다. 파일만 있으면 되니 서버의 사본도 그 파일 하나에서만 나온다.
// **그래서 틀리게 그려도 두 쪽이 똑같이 틀린다** — 그린 그림마다 원래 그림이 아니니 Word에서 견주라고 적는다(original-render의 REDRAWN_CLASS).
import { convertImageToPng, decodeBase64 } from "./metafile";

export const DRAW_DEADLINE_MS = 15000; // 그림 하나에 주는 시간(들여오기와 같다) — 늘리면 못 그리는 그림 하나가 다음 그림들을 오래 막는다

/** 번호표 → 아직 그리지 않은 그림 — 같은 파일은 몇 번 놓였든 하나다 */
export type Metafiles = Map<string, { kind: "emf" | "wmf"; url: string }>;

const METAFILE_RE = /^data:image\/x-(emf|wmf);base64,/;
const TICKET = "data:,metafile-"; // 그리개에 주소 대신 주는 번호표 — 쪽마다 되풀이되는 로고 하나가 몇 MB 글자를 쪽 수만큼 들지 않게

export function isTicket(url: string): boolean {
  return url.startsWith(TICKET);
}

/** 그리개가 그림의 주소로 쓸 것 — EMF · WMF면 따로 들고 번호표를 준다 */
export function holdMetafile(metafiles: Metafiles, url: string | null): string | null {
  const kind = METAFILE_RE.exec(url ?? "")?.[1];
  if (url === null || (kind !== "emf" && kind !== "wmf")) return url;
  const ticket = `${TICKET}${metafiles.size}`;
  metafiles.set(ticket, { kind, url });
  return ticket;
}

function readDataUrl(blob: Blob): Promise<string | null> {
  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onloadend = () => resolve(typeof reader.result === "string" ? reader.result : null);
    reader.readAsDataURL(blob);
  });
}

interface DrawOptions {
  signal: AbortSignal; // 칸을 떠나면 끊는다 — 남은 것은 돌아왔을 때 이어서
  onDrawn: (ticket: string, url: string) => void;
  convert?: typeof convertImageToPng; // 시험이 바꿔 끼운다
}

/** 남은 그림을 하나씩 그린다(한 번에 하나 — 메모리). 그리지 못한 것은 다시 하지 않는다: 그 자리에 "Word에서 보기"가 남는다 */
export async function drawMetafiles(metafiles: Metafiles, { signal, onDrawn, convert = convertImageToPng }: DrawOptions): Promise<void> {
  for (const [ticket, { kind, url }] of metafiles) {
    const { buffer } = decodeBase64(url.slice(url.indexOf(",") + 1));
    const result = await convert(buffer, kind, AbortSignal.any([signal, AbortSignal.timeout(DRAW_DEADLINE_MS)]));
    const drawn = "png" in result ? await readDataUrl(result.png) : null;
    if (signal.aborted) return;
    metafiles.delete(ticket);
    if (drawn !== null) onDrawn(ticket, drawn);
  }
}
