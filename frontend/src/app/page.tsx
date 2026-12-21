// 임시 홈 — T10이 문서 목록으로 바꾼다.
"use client";

import { useT } from "@/lib/i18n";

export default function HomePage() {
  const t = useT();
  return (
    <section data-testid="home-placeholder">
      <h1 className="text-xl font-semibold">{t("home.title")}</h1>
      <p className="text-ink-2">{t("home.placeholder")}</p>
    </section>
  );
}
