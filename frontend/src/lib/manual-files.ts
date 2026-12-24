// 매뉴얼 글을 디스크에서 읽는다 — 서버 컴포넌트(빌드 때 한 번)와 내용 시험만 쓴다. node:fs라 브라우저 쪽 코드가 들이면 빌드가 깨진다.
import { readFile } from "node:fs/promises";
import { join } from "node:path";

// next build · next dev · vitest 모두 frontend/에서 돈다. standalone 실행 때는 화면이 빌드 때 이미 그려져 있어 다시 읽지 않는다
const MANUAL_FILE = join(process.cwd(), "public", "manual", "user-manual.md");

export function readManualSource(): Promise<string> {
  return readFile(MANUAL_FILE, "utf8");
}
