// 왼쪽 막대(56px, 모든 화면) — 앱 표시(버전은 툴팁) · 문서 목록 · 관리(관리자만), 아래 "나" 메뉴(이름 · 버전 · 화면 언어 · dev 사용자 고르기). 옛 상단 막대의 것을 그대로 옮겼다(설계 6.6).
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { ACCENT_IDS } from "@/lib/accent";
import { useAccent } from "@/lib/use-accent";
import { LOCAL_USERS, readDevUser, writeDevUser } from "@/lib/dev-auth";
import { displayPersonNameForLang } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useMe } from "@/lib/use-me";

const SELECT_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm text-ink";
const ITEM_CLASS = "flex size-10 items-center justify-center rounded-md text-ink-2 hover:bg-hover hover:text-ink";
const CURRENT_CLASS = "bg-accent-soft text-accent-soft-ink hover:bg-accent-soft hover:text-accent-soft-ink";

interface RailTipProps {
  label: string;
  children: ReactNode;
  isSuppressed?: boolean; // 연 메뉴 위에 겹치지 않게 — 메뉴가 열린 동안 연 단추에 포커스가 남아 상자가 뜬다
}

/** 아이콘만 있는 항목의 설명 상자 — 호버 · 포커스 때 오른쪽에(title 대신 보이는 상자). 뜻은 항목의 aria-label이 말해 상자는 aria-hidden */
function RailTip({ label, children, isSuppressed = false }: RailTipProps) {
  if (isSuppressed) return <span className="relative flex">{children}</span>;
  return (
    <span className="group relative flex">
      {children}
      <span
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 left-full z-50 ml-2 -translate-y-1/2 rounded-md bg-primary px-2 py-1 text-xs whitespace-nowrap text-on-primary opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100"
      >
        {label}
      </span>
    </span>
  );
}

interface RailLinkProps {
  href: string;
  icon: IconName;
  label: string;
  testId: string;
  isCurrent: boolean;
}

function RailLink({ href, icon, label, testId, isCurrent }: RailLinkProps) {
  return (
    <RailTip label={label}>
      <Link href={href} data-testid={testId} aria-label={label} aria-current={isCurrent ? "page" : undefined} className={`${ITEM_CLASS} ${isCurrent ? CURRENT_CLASS : ""}`}>
        <Icon name={icon} className="size-[18px]" />
      </Link>
    </RailTip>
  );
}

export function Rail() {
  const t = useT();
  const [lang, setLang] = useLang();
  const [accent, setAccent] = useAccent();
  const { me, error } = useMe();
  const pathname = usePathname();

  function handleDevUserChange(loginId: string) {
    const switchUser = () => writeDevUser(loginId);
    window.addEventListener("pagehide", switchUser, { once: true }); // 정말 떠날 때 바꾼다 — 쓰던 글이 있어 브라우저가 묻고 사람이 머물면, 이 화면은 앞사람의 것 그대로다
    window.addEventListener("pointerdown", () => window.removeEventListener("pagehide", switchUser), { once: true }); // 머물렀다 — 나중에 새로 고칠 때 바뀌지 않게
    window.location.reload(); // 사용자가 바뀌면 화면이 읽은 것 전부가 낡는다 — 다시 불러오는 것이 가장 단순하고 확실하다
  }

  const myName = me ? displayPersonNameForLang(me, lang) : null; // 직원 행이 아직 없으면 name이 ""라 로그인 id까지 내려간다
  const version = t("app.version", { version: process.env.APP_VERSION ?? "" });
  const isAdminPath = pathname.startsWith("/admin");
  const isDocumentsPath = pathname === "/" || pathname.startsWith("/documents");

  return (
    <nav data-testid="rail" aria-label={t("rail.label")} className="sticky top-0 z-30 flex h-screen w-14 shrink-0 flex-col items-center gap-1 border-r border-rail-line bg-rail py-3">
      <RailTip label={`${t("app.name")} ${version}`}>
        <span data-testid="rail-mark" className="mb-3 flex size-9 items-center justify-center rounded-md bg-primary text-sm font-bold text-on-primary select-none">
          S
        </span>
      </RailTip>
      <RailLink href="/" icon="document" label={t("rail.documents")} testId="rail-documents" isCurrent={isDocumentsPath} />
      {me?.is_sysadmin ? <RailLink href="/admin" icon="admin" label={t("rail.admin")} testId="rail-admin" isCurrent={isAdminPath} /> : null}
      <span className="flex-1" />
      <Menu
        testId="rail-me-menu"
        label={t("rail.me")}
        placement="right"
        align="end"
        panelClassName="w-64 p-3"
        trigger={(props) => (
          <RailTip label={myName ?? t("rail.me")} isSuppressed={props["aria-expanded"]}>
            <button {...props} type="button" data-testid="rail-me" aria-label={t("rail.me")} className={ITEM_CLASS}>
              <Icon name="person" className="size-[18px]" />
            </button>
          </RailTip>
        )}
      >
        <div className="flex flex-col gap-3">
          <div className="flex flex-col">
            <span data-testid="rail-user" className="font-medium [overflow-wrap:anywhere]">
              {myName ?? (error ? t("rail.me.error") : t("rail.me.loading"))}
            </span>
            <span data-testid="rail-version" className="text-xs text-ink-3">
              {t("app.name")} {version}
            </span>
          </div>
          <label className="flex flex-col gap-1 text-xs text-ink-3">
            {t("rail.language")}
            <select data-testid="rail-lang" className={SELECT_CLASS} value={lang} onChange={(event) => setLang(event.target.value === "ko" ? "ko" : "en")}>
              <option value="en">{t("lang.en")}</option>
              <option value="ko">{t("lang.ko")}</option>
            </select>
          </label>
          <div className="flex flex-col gap-1.5 text-xs text-ink-3">
            <span id="rail-accent-label">{t("rail.accent")}</span>
            <div role="group" aria-labelledby="rail-accent-label" className="flex items-center gap-2">
              {ACCENT_IDS.map((id) => (
                <RailTip key={id} label={t(`accent.${id}`)}>
                  <button
                    type="button"
                    data-testid={`rail-accent-${id}`}
                    data-accent={id} // 견본은 자기 덩이의 --accent로 칠한다 — 색 값은 tokens.css에만
                    aria-label={t(`accent.${id}`)}
                    aria-pressed={accent === id}
                    onClick={() => setAccent(id)}
                    className={`size-6 rounded-full bg-accent ring-offset-2 ring-offset-surface ${accent === id ? "ring-2 ring-ink" : "hover:ring-2 hover:ring-line-2"}`}
                  />
                </RailTip>
              ))}
            </div>
          </div>
          {me?.auth_mode === "dev" ? (
            <label className="flex flex-col gap-1 text-xs text-ink-3">
              {t("rail.dev-user")}
              <select data-testid="rail-dev-user" className={SELECT_CLASS} value={readDevUser()} onChange={(event) => handleDevUserChange(event.target.value)}>
                {LOCAL_USERS.map((user) => (
                  <option key={user.loginId} value={user.loginId}>
                    {user.name}
                  </option>
                ))}
              </select>
            </label>
          ) : null}
        </div>
      </Menu>
    </nav>
  );
}
