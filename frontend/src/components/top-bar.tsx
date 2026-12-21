// 상단 막대 — 이름 · 버전 · (dev 모드) 사용자 고르기 · 언어 · 내 이름.
"use client";

import Link from "next/link";

import { LOCAL_USERS, readDevUser, writeDevUser } from "@/lib/dev-auth";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

const SELECT_CLASS = "h-7 rounded-md border border-chrome-line bg-chrome px-2 text-xs text-chrome-ink";

export function TopBar() {
  const t = useT();
  const [lang, setLang] = useLang();
  const { me, error } = useMe();

  function handleDevUserChange(loginId: string) {
    writeDevUser(loginId);
    window.location.reload(); // 사용자가 바뀌면 화면이 읽은 것 전부가 낡는다 — 다시 불러오는 것이 가장 단순하고 확실하다
  }

  const myName = me ? displayPersonNameForLang(me, lang) : null; // 직원 행이 아직 없으면 name이 ""라 로그인 id까지 내려간다

  return (
    <header data-testid="top-bar" className="flex h-11 items-center gap-3 bg-chrome px-4 text-chrome-ink">
      <span data-testid="top-bar-name" className="font-semibold">{t("app.name")}</span>
      <span data-testid="top-bar-version" className="text-xs text-chrome-ink-2">
        {t("app.version", { version: process.env.APP_VERSION ?? "" })}
      </span>
      <span className="flex-1" />
      {me?.is_sysadmin ? (
        <Link href="/admin" data-testid="top-bar-admin" className="text-sm text-chrome-ink hover:underline">
          {t("top-bar.admin")}
        </Link>
      ) : null}
      {me?.auth_mode === "dev" ? (
        <select
          data-testid="top-bar-dev-user"
          aria-label={t("top-bar.dev-user")}
          className={SELECT_CLASS}
          value={readDevUser()}
          onChange={(event) => handleDevUserChange(event.target.value)}
        >
          {LOCAL_USERS.map((user) => (
            <option key={user.loginId} value={user.loginId}>{user.name}</option>
          ))}
        </select>
      ) : null}
      <select
        data-testid="top-bar-lang"
        aria-label={t("top-bar.language")}
        className={SELECT_CLASS}
        value={lang}
        onChange={(event) => setLang(event.target.value === "ko" ? "ko" : "en")}
      >
        <option value="en">{t("lang.en")}</option>
        <option value="ko">{t("lang.ko")}</option>
      </select>
      <span data-testid="top-bar-user" className="text-sm">
        {myName ?? (error ? t("top-bar.me.error") : t("top-bar.me.loading"))}
      </span>
    </header>
  );
}
