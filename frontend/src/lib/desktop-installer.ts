// 윈도우 앱의 설치 파일이 이 서버에 있는가 — 앱이 업데이트를 찾는 목록(/desktop/latest.yml, docs/specs/2026-12-22-desktop-app-design.md W10)에서 파일 이름을 읽는다. 목록은 electron-builder가 쓴다(desktop/README.md "올리기").
import { fetchPublicText } from "./api";
import { readDesktopBridge } from "./desktop-bridge";

const FEED = "/desktop/";
const NAME_RE = /^\w[\w .()+-]*\.exe$/i; // 이 폴더의 파일 하나 — 다른 곳을 가리키는 주소나 경로가 아니다

/** 목록에 적힌 설치 파일의 이름, 없으면 null — 없는 주소에 화면(HTML)을 돌려주는 서버의 답도 */
export function readInstallerName(feed: string): string | null {
  const written = Array.from(feed.matchAll(/^(?:[ \t]*- url|path):[ \t]*(['"]?)(.+?)\1[ \t]*\r?$/gm), (found) => found[2]);
  return written.find((name) => NAME_RE.test(name)) ?? null;
}

/** 내려받을 주소 — 목록이 없는 서버거나 이미 그 앱 안이면 null */
export async function findInstallerHref(): Promise<string | null> {
  if (readDesktopBridge() !== null) return null;
  const name = readInstallerName((await fetchPublicText(`${FEED}latest.yml`)) ?? "");
  return name === null ? null : `${FEED}${encodeURIComponent(name)}`;
}
