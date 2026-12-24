// 매뉴얼 — /manual. 글은 public/manual/user-manual.md 한 벌이고 빌드 때 읽는다.
import type { Metadata } from "next";

import { ManualScreen } from "@/components/manual/manual-screen";
import { listImageNames, parseManual } from "@/lib/manual";
import { readImageSizes, readManualSource } from "@/lib/manual-files";

export const metadata: Metadata = { title: "Manual · SOP Editor" };

// 요청마다 디스크를 읽지 않는다 — standalone 이미지에는 빌드 때 그린 것만 있으면 된다
export const dynamic = "force-static";

export default async function ManualPage() {
  const sections = parseManual(await readManualSource());
  return <ManualScreen sections={sections} imageSizes={await readImageSizes(listImageNames(sections))} />;
}
