// 들여오기 미리보기 — 주소(/import/<id>)만 알면 못 끝낸 들여오기로 돌아온다. 본문은 components/imports/import-screen.
"use client";

import { useParams } from "next/navigation";

import { ImportScreen } from "@/components/imports/import-screen";

export default function ImportPage() {
  const params = useParams<{ id: string }>();
  return <ImportScreen importId={Number(params.id)} />;
}
